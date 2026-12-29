/* A second, standalone reading of the recorded Vendure orders.
   No imports from the checkout, Python verifier or website. Node 22+ or browser. */
'use strict';
// Distinguish broken evidence from an incomplete export. Neither permits a retry.
class MissingEvidence extends Error {}
function need(ok,why) { if(!ok) throw new MissingEvidence(why) }
function fields(o,keys) {
  need(o && typeof o==='object' && !Array.isArray(o) &&
    keys.split(' ').every(k=>Object.hasOwn(o,k)), 'Incomplete evidence. Expected '+keys)
}
function same(x,y) {
  if(x===y) return true
  return !!x && !!y && typeof x==='object' && typeof y==='object' &&
    Array.isArray(x)===Array.isArray(y) && Object.keys(x).length===Object.keys(y).length &&
    Object.keys(x).every(k=>Object.hasOwn(y,k) && same(x[k],y[k]))
}
const shapes={race:[8],restart:[1,6,1],parallel:[6],repeat:[1,3],overtake:[1,4,2],
  buyers:[2],twins:[2,6],unpaid:[1,3,1,4,2],late:[1,3,1,1],inflight:[1,3,1],
  lost:[1,3,1,1,2],declined:[1,3,1,2],uncertain:[1,3,2]}
const outcomes={
  race:'confirmed blocked blocked blocked blocked blocked blocked blocked',
  restart:'exit_after_commit recovered recovered recovered recovered blocked blocked blocked',
  parallel:'confirmed confirmed blocked blocked blocked blocked',repeat:'confirmed confirmed blocked recovered',
  overtake:'exit_after_commit confirmed recovered recovered pending blocked blocked',
  buyers:'confirmed confirmed',twins:'exit_after_commit exit_after_commit recovered recovered blocked blocked blocked blocked'
}
const snapshots={unpaid:[1,2],late:[2,3],inflight:[3],lost:[1,2],declined:[1,2],uncertain:[1]}
function requireTrace(t) {
  fields(t,'name case approvals orders workers permits renewals snapshots payments_http')
  for(const key of ['approvals','orders','workers','permits','renewals','snapshots','payments_http'])
    need(Array.isArray(t[key]),'Missing '+key)
  const shape=shapes[t.case], lengths=snapshots[t.case]||[]
  need(t.workers.length>=shape.reduce((x,y)=>x+y),'Missing worker or retry')
  need(t.snapshots.length>=lengths.length && t.approvals.length && t.orders.length,'Missing observations')
  for(const a of t.approvals) fields(a,'action ns buyer purchase cents')
  for(const a of t.renewals) fields(a,'action ns cents accepted issued event')
  for(const s of t.snapshots) {
    fields(s,'ns orders permits')
    need(Array.isArray(s.orders)&&s.orders.length&&Array.isArray(s.permits),'Missing snapshot')
  }
  for(const order of t.orders.concat(t.snapshots.flatMap(s=>s.orders))) {
    fields(order,'order buyer customer active placed state payments lines currency shipping subtotal')
    need(Array.isArray(order.lines)&&order.lines.length&&Array.isArray(order.payments),'Missing order detail')
    for(const l of order.lines) fields(l,'sku quantity price placed')
    for(const p of order.payments) fields(p,'id method amount purchase state')
  }
  for(const p of t.permits.concat(t.snapshots.flatMap(s=>s.permits))) fields(p,'cart generation event')
  for(const w of t.workers) {
    fields(w,'action buyer proposal mode wave events label fault exit cents')
    need(Array.isArray(w.events)&&w.events.length>=2,'Incomplete worker')
    for(const e of w.events) {
      fields(e,'event ns')
      if(e.event==='finish') fields(e,'status receipt')
      if(['prepared','resumed_cart','acknowledged','refused_by_shop'].includes(e.event)) fields(e,'order')
      if(e.event==='send') fields(e,'purchase')
    }
    need(w.events.at(-1).event==='finish','Incomplete worker outcome')
  }
  for(const h of t.payments_http) fields(h,'label start end status')
}
// One monotonic clock per scenario. HTTP windows have their own zero.
function verifyTrace(t,assert) {
  const {case:k,workers:ws,approvals,orders,snapshots:ss,renewals:rs,payments_http:http}=t
  const start=w=>w.events[0].ns, finish=w=>w.events.at(-1), end=w=>finish(w).ns
  const wave=n=>ws.filter(w=>w.wave===n), stamp=v=>Number.isSafeInteger(v)&&v>=0
  const phases=shapes[k], sizes=snapshots[k]||[], special=sizes.length>0
  const last=ws.filter(w=>w.wave===phases.length)
  const allows=['unpaid','late','lost'].includes(k)
  const actions=new Map(approvals.map(a=>[a.action,a]))
  const expected=approvals.map((a,i)=>[t.name+(i&&k==='buyers'?'-b':'-a'),i&&k!=='buyers'?'B':'A'])
  assert(same(approvals.map(a=>[a.buyer,a.purchase]).sort(),expected),'Buyer instructions changed')
  assert(orders.every(o=>Number.isSafeInteger(o.customer)&&o.customer>0)&&
    new Set(orders.map(o=>o.customer)).size===(k==='buyers'?2:1),'Customer identity mismatch')
  assert(approvals.concat(ss,rs).every(a=>stamp(a.ns)),'Invalid approval or observation time')
  assert(phases.every((n,i)=>wave(i+1).length===n) && ws.every(w=>Number.isInteger(w.wave)&&w.wave>0&&w.wave<=phases.length),'Worker count')
  if(!special) assert(same(ws.map(w=>finish(w).status).sort(),outcomes[k].split(' ').sort()),'Unexpected worker outcome')
  const labels=new Set(), ready=new Map(), paid=new Map()
  for(const w of ws) {
    const ev=w.events, a=actions.get(w.action), out=finish(w).status
    assert(a && w.buyer===a.buyer && start(w)>=a.ns,'Worker preceded approval or belongs to another buyer')
    assert(typeof w.label==='string' && w.label && !labels.has(w.label),'Repeated worker')
    labels.add(w.label)
    assert(stamp(w.cents)&&ev.slice(0,-1).every(e=>!Object.hasOwn(e,'receipt')),'Unexpected receipt or price')
    assert(ev.every((e,i)=>stamp(e.ns)&&(!i||ev[i-1].ns<=e.ns)),'Worker clock moved backwards')
    assert(w.exit===(out==='exit_after_commit'?72:out==='exit_before_payment'?71:0) &&
      w.fault===(w.exit===72?'after':w.exit===71?'before':null),'Incorrect process exit')
    const steps=ev.map(e=>e.event).join(' ')
    const prepared=ev.find(e=>e.event==='prepared')
    if(prepared) ready.set(w.action,prepared)
    const request=ev.find(e=>e.event==='submit_payment')
    if(request && !ev.some(e=>e.event==='refused_by_shop')) {
      assert(!paid.has(w.action),'Two active payment requests')
      paid.set(w.action,request)
    }
    if(ev[1].event==='send') {
      const first=w.wave===1, resumed=special&&!first, refused=k==='late'&&first
      const unpaid=special&&first&&!['inflight','late'].includes(k)
      let path='start send '+(resumed?'resumed_cart':'prepared')
      if(k==='overtake'&&first) path+=' held resumed'
      if(!unpaid) path+=' submit_payment '+(refused?'refused_by_shop':'acknowledged')
      const lost=['restart','twins'].includes(k)||(k==='overtake'&&first)||(k==='lost'&&resumed)
      assert(steps===path+' finish' && ev[1].purchase===a.purchase && w.mode===(resumed?'continue':'submit') &&
        (!resumed||allows) && out===(unpaid?'exit_before_payment':refused?'pending':lost?'exit_after_commit':'confirmed'),'Invalid dispatch trace')
    } else if(w.mode==='close') {
      assert(special&&steps==='start lookup request_closure finish'&&out===(k==='inflight'?'pending':'closed'),'Closure trace')
    } else {
      if(!special) assert(w.mode===(out==='blocked'?'submit':'recover'),'Unexpected operation')
      assert((steps==='start finish'||steps==='start lookup finish') &&
        (out==='blocked'&&['submit','continue'].includes(w.mode)||out==='pending'&&['recover','continue'].includes(w.mode)||
        out==='recovered'&&w.mode==='recover'),'Invalid read or refusal')
    }
  }
  for(const w of ws) {
    const f=finish(w), cart=ready.get(w.action), send=paid.get(w.action)
    assert(w.events.every(e=>!Object.hasOwn(e,'order')||e.order===cart.order),'Wrong cart')
    if(f.receipt==null) continue
    assert(cart.ns<=f.ns,'Receipt before matching cart #'+cart.order)
    assert(send&&send.ns<=f.ns,'Receipt before matching payment request')
    const a=actions.get(w.action)
    assert(w.proposal===a.purchase&&w.cents===a.cents,'Recovered wrong purchase')
  }
  assert(http.every(h=>stamp(h.start)&&stamp(h.end)&&h.end>h.start),'Invalid payment request window')
  if(['buyers','twins','parallel'].includes(k))
    need(Math.max(...http.map(h=>h.start))<Math.min(...http.map(h=>h.end)),'No recorded overlap')
  const first=wave(1)[0], second=wave(2)
  const latest=workers=>Math.max(...workers.map(end)), earliest=workers=>Math.min(...workers.map(start))
  if(['twins','restart'].includes(k))
    assert(wave(1).every(w=>w.exit===72)&&latest(wave(1))<earliest(ws.filter(w=>w.wave>1)),'Session restart timing')
  if(k==='restart') assert(same(ws.filter(w=>finish(w).status==='blocked').map(w=>w.proposal+w.cents).sort(),['A18000','B18000','B18300']),'Missing retry type')
  if(k==='twins') assert(ws.filter(w=>w.proposal!==actions.get(w.action).purchase).length===2,'Missing relabeled retries')
  if(k==='race') {
    const winner=ws.find(w=>finish(w).status==='confirmed')
    need(ws.every(w=>start(w)<winner.events.at(-2).ns),'Missed payment race')
    assert(ws.every(w=>w.proposal==='A'&&w.cents===18000),'Race input')
  }
  if(k==='repeat') assert(end(first)<approvals.find(a=>a.purchase==='B').ns,'Second approval before first completion')
  if(k==='overtake') {
    const [hold,release]=first.events.slice(3,5)
    assert(hold.event==='held'&&release.event==='resumed'&&hold.ns<earliest(second)&&latest(second)<release.ns,'Incorrect release order')
    const id=p=>orders.find(o=>o.payments[0].purchase===p).payments[0].id
    assert(id('B')<id('A'),'Later purchase did not finish first')
  }
  if(['overtake','twins'].includes(k)) assert(new Set(ws.filter(w=>finish(w).status==='recovered').map(w=>w.action)).size===2,'Two recoveries expected')
  assert(ss.length===sizes.length && rs.length===(allows?1:k==='declined'?2:0),'Unexpected snapshot or approval')
  // Only fully joined phases must be sequential. The held and delayed workers overlap on purpose.
  for(let i=1;i<phases.length;i++) {
    if(i===1&&['overtake','late','inflight'].includes(k)) continue
    assert(latest(ws.filter(w=>w.wave<=i))<earliest(wave(i+1)),'Session phase order')
  }
  if(!special) return
  const order=orders[0]
  const open={...order,lines:[{sku:'S121-STUDIO',price:18000,quantity:1,placed:0}],
    state:'ArrangingPayment',active:true,placed:false,payments:[]}
  for(const [i,s] of ss.entries()) assert(same(s.orders,[open])&&same(s.permits,t.permits.slice(0,sizes[i])),
    'Original cart or permission changed during recovery')
  const delayed=['late','inflight'].includes(k)
  assert(latest(second)<ss[0].ns&&(delayed?
    first.pause===(k==='late'?'before':'after')&&first.events[3].ns<earliest(second)&&ss[0].ns<end(first):
    end(first)<earliest(second)&&ss[0].ns<earliest(wave(3))),'Snapshot timing')
  assert(ws.filter(w=>w.mode==='close').length===Number(k!=='uncertain'),'Missing closure')
  if(!delayed) assert(same(second.map(w=>finish(w).status).sort(),['blocked','blocked','pending']),'Unresolved baseline')
  if(k==='uncertain') assert(same(last.map(w=>finish(w).status).sort(),['blocked','pending']),'Hold without proof')
  if(ss.length===2) assert((delayed?end(first):latest(wave(3)))<ss[1].ns,'Closure observation too early')
  if(rs.length) {
    const next=wave(delayed?3:4)
    assert(new Set(rs.map(r=>r.event)).size===rs.length&&rs.every(r=>typeof r.event==='string'&&r.event&&r.event!==r.action&&
      r.action===approvals[0].action&&ss[1].ns<r.ns&&r.ns<earliest(next)&&next.some(w=>w.event===r.event))&&
      next.every(w=>w.mode==='continue'&&rs.some(r=>r.event===w.event)),'Fresh consent must follow closure and precede continuation')
    if(k==='declined') assert(same(rs.map(r=>[r.accepted,r.cents,r.issued]),[[false,18000,false],[true,18300,false]])&&
      next.every(w=>finish(w).status==='blocked'),'Decline or changed price')
  }
  if(k!=='declined'&&k!=='uncertain') assert(last.filter(w=>finish(w).status==='recovered').length===1&&
    latest(ws.filter(w=>w.wave<phases.length))<earliest(last),'Recovery reader timing')
}

function checkReceipts(report, expectedRounds) {
  function check(ok, message) { if (!ok) throw new Error(message) }
  const scenarios = ['race','restart','parallel','repeat','overtake','buyers','unpaid',
    'twins','late','inflight','lost','declined','uncertain']
  const paired = new Set(['parallel','repeat','overtake','buyers','twins'])
  const unpaid = new Set(['declined','uncertain'])
  const renewed = new Set(['unpaid','late','lost'])
  fields(report,'versions rounds scenarios shop_totals')
  fields(report.shop_totals,'order order_line payment payment_requests')
  need(Array.isArray(report.scenarios)&&report.versions?.vendure==='3.9.0'&&/^16\.2(?:[.\s]|$)/.test(report.versions.postgres),'Unsupported or incomplete checkout version')
  fields(report.versions,'files api_files')
  // Pin the fingerprints recorded by this harness. Python also reads local sources.
  const source={
  "api_files": {
    "api/resolvers/shop/shop-order.resolver.js": "614d138af57f53c3e167d6ffaf53ddc2d7f1e6eea35ac40630e8293b5c944a45",
    "config/payment/dummy-payment-method-handler.js": "6273f677db3439cfa77a2a96a3734a19581313c3d1b47b1b23309710695f9856",
    "service/services/order.service.js": "1a273e2addf7b6b601a37e119333f97bd8aa0fd5f3afed882e9de765be0d5f68",
    "service/services/payment.service.js": "15eba3ccf5b699539846866ea7a1772e1b11721bce99c33df4a1ee76aef4e723"
  },
  "files": {
    "bridge.py": "e9f9d629b8aa0d972dcc1d12ddacd650039f9675bab0d34b913149f5093df98a",
    "catalogue.csv": "4ab0800a739f310aa62142acd52a59c6ca5ed6e3ba68702cfbeb079de6b74d52",
    "continuation.py": "1835dd73847d801e69bfe714450deb66bda5e1ee6697a2b5f9b0f87d500f6ac6",
    "flight_mcp/purchase_guard.py": "b1ccd319b5fdc4841b7e5e1b4278bcfb633c3f0a2cec414f2a3e5e0bb5c7a619",
    "flight_mcp/settlement.py": "4f6478ec4b711a323fcba794d18fdb8c3b09aa5332acecb761eb8748a51d8eac",
    "flight_mcp/tau_guard.py": "e0bd22eeecc543fe9b59faf0e9ccbdca36fea166f0389c89858685f56427cbc0",
    "package-lock.json": "05e27c50a697bd356edbf01946684d47ad3bc06cdd6c6b6b9a68db5e909c94fd",
    "package.json": "e0a210143776965b62e72d447b9820ab089730280eb39d4808a64a659e920776",
    "permit.cjs": "5c27256f3088516a484f684e2229d0fa1e2856c2c87ccf164a200e969a90c5ca",
    "requirements.txt": "25341a5bde3018a00ee0e4c5f80c4328fa8d5353611209e5ffa73477f1a4d5cd",
    "run.py": "3737f35442b2a10f690d4dba6a1ae7d8ea76c304aedba892e7736715710cd870",
    "second121/approvals.py": "05634b243a7342a43319ca6be22bdcbd42d8b3beecdc3e61e571878210165cf8",
    "second121/transactions.py": "47eadf85627eb307a6b8ef11b340f0b6950ddfb9ae2a208999b3f5607a45bf6d",
    "shop.cjs": "4c10027f9acda69bf6af5d5f109a10e4e464521c2c1c959d62a5fbb0c38cb5b0",
    "shopper.py": "72f8b6011e2aa240e52d7a3b7f96c39320bcd2f46a49ba885599e87dcc756e5b",
    "store.py": "b48916319e331740a062f11293d15d3f99e9363c8b6b98132c6665086604682e",
    "test_approvals.py": "71a23f3e765aecc945ac1681aec339407d1a2ef3a63ecb45e6a028af7682616e"
  }
}
  for(const key of ['files','api_files']){
    need(Object.keys(source[key]).every(f=>Object.hasOwn(report.versions[key],f)),'Missing source fingerprint')
    check(same(report.versions[key],source[key]),'Different checkout or harness fingerprint')
  }
  const counts={order:0,order_line:0,payment:0,payment_requests:0}
  const n = report.rounds
  need(Number.isSafeInteger(n) && n > 0 && n === expectedRounds &&
    report.scenarios.length === n * scenarios.length, 'Incomplete set of rounds')
  const remaining = new Set()
  for (let i=1;i<=n;i++) for (const name of scenarios) remaining.add('r'+i+'-'+name)
  const carts = new Set(), payments = new Set(), approvals = new Set()
  let cents=0, held=0, resumed=0, receiptCount=0
  for (const trial of report.scenarios) {
    need(trial && typeof trial==='object','Missing scenario')
    const {name, orders, workers, permits, approvals: choices, renewals} = trial
    const kind = trial.case
    function insist(ok, message) { check(ok, name+' · '+message) }
    need(trial && typeof name==='string' && typeof kind==='string','Missing scenario')
    insist(remaining.delete(name) && name.split('-')[1] === kind, 'Missing or repeated scenario')
    requireTrace(trial)
    counts.order+=orders.length
    counts.order_line+=orders.reduce((v,o)=>v+o.lines.length,0)
    counts.payment+=orders.reduce((v,o)=>v+o.payments.length,0)
    counts.payment_requests+=trial.payments_http.length
    const count = paired.has(kind) ? 2 : 1
    need(choices.length>=count&&orders.length>=count,'Missing cart or approval')
    need(trial.payments_http.length>=(unpaid.has(kind)?0:count)+Number(kind==='late'),'Missing payment request')
    need(renewals.length>=(renewed.has(kind)?1:kind==='declined'?2:0),'Missing fresh approval')
    insist(choices.length === count && orders.length === count, 'One cart per purchase required')
    const assigned = new Map(), returned = new Set()
    const active = !unpaid.has(kind)
    const reopen = renewed.has(kind)
    const used = new Set()
    const requests = new Set()
    const id = v => Number.isSafeInteger(v) && v > 0
    for (const choice of choices) {
      const {buyer, action, purchase, cents: price} = choice
      insist(price === 18000 && buyer && typeof action==='string' && action && purchase && !approvals.has(action), 'Invalid original approval')
      approvals.add(action)
      const key = JSON.stringify([buyer,purchase])
      insist(!used.has(key), 'Repeated purchase identity')
      used.add(key)
      const matches = workers.filter(w=>w.action === action && w.events.some(e=>e.event === 'prepared'))
      const events = matches.flatMap(w=>w.events.filter(e=>e.event === 'prepared'))
      insist(events.length === 1, 'Expected one prepared cart')
      const cart = events[0].order
      const o = orders.find(item=>item.order === cart)
      insist(id(cart) && !carts.has(cart) && o && o.buyer === buyer, 'Wrong cart or buyer')
      carts.add(cart)
      assigned.set(action, {cart, buyer, price, purchase})
      const [item] = o.lines
      need(!active||o.payments.length,'Missing payment row')
      insist(o.currency === 'EUR' && o.shipping === 0 && o.subtotal === price && o.lines.length === 1 &&
        item.sku === 'S121-STUDIO' && item.price === price && item.quantity === 1, 'Different item or price')
      insist(o.placed === active && o.active === !active && item.placed === Number(active) &&
        o.state === (active ? 'PaymentSettled' : 'ArrangingPayment') &&
        o.payments.length === Number(active), 'Unexpected payment count or state')
      if (active) {
        const [p] = o.payments
        insist(id(p.id) && !payments.has(p.id) && p.amount === price && p.method === 'simulated' &&
          p.state === 'Settled' && p.purchase === purchase, 'Wrong, repeated or unapproved payment')
        cents+=p.amount
        payments.add(p.id)
      } else held++
      let sequence = 'opened1 admitted1'
      if (kind === 'declined') sequence='opened1 closed1'
      if (kind === 'uncertain') sequence='opened1'
      if (kind === 'inflight') sequence+=' too_late1'
      if (reopen) sequence='opened1 closed1 '+(kind==='late'?'refused1 ':'')+'approved_again2 reopened2 admitted2'
      need(permits.length>=(count===2?4:sequence.split(' ').length),'Missing payment permission')
      const expected=sequence.split(' ').map(item=>({cart,event:item.slice(0,-1),generation:Number(item.at(-1))}))
      insist(same(permits.filter(e=>e.cart===cart),expected), 'Payment permission out of sequence')
      if (reopen) {
        const [renewal] = renewals
        insist(renewals.length===1 && renewal.action===action && renewal.accepted===true &&
          renewal.issued===true && renewal.cents===price && renewal.event, 'Missing fresh approval')
        const again=workers.flatMap(w=>w.events.filter(e=>e.event==='resumed_cart').map(e=>[w,e]))
        insist(again.length===1 && again[0][0].event===renewal.event && again[0][1].order===cart &&
          again[0][1].ns>renewal.ns, 'Wrong cart or time for renewed approval')
        resumed++
      } else insist(!renewals.some(r=>r.issued), 'Unexpected renewal')
      if (kind==='unpaid') {
        insist(trial.snapshots.length===2 && trial.snapshots.every(s=>s.orders.length===1 &&
          s.orders[0].order===cart && s.orders[0].buyer===buyer && s.orders[0].payments.length===0 &&
          s.orders[0].subtotal===price && s.ns<renewals[0].ns), 'Original cart changed during recovery')
        insist(trial.snapshots[1].permits.some(e=>e.event==='closed' && e.cart===cart) &&
          workers.filter(w=>w.mode==='continue' && w.event===renewals[0].event).length===4, 'Incomplete retry evidence')
      }
    }
    insist(permits.every(e=>Number.isSafeInteger(e.generation)&&orders.some(o=>o.order===e.cart)), 'Unknown permission')
    for (const worker of workers) {
      const a = assigned.get(worker.action)
      const end=worker.events.at(-1)
      need(!['confirmed','recovered'].includes(end.status)||end.receipt!=null,'Incomplete worker outcome')
      insist(end.event==='finish' && (end.receipt!=null)===['confirmed','recovered'].includes(end.status), 'Incomplete worker outcome')
      for (const e of worker.events) {
        if (['prepared','resumed_cart','submit_payment','acknowledged'].includes(e.event) || e.receipt!=null) {
          insist(a && worker.buyer===a.buyer && worker.cents===a.price &&
            worker.proposal===a.purchase, 'Worker and approval disagree')
          if (e.event==='submit_payment') {
            insist(!requests.has(worker.label), 'Repeated payment request')
            requests.add(worker.label)
          } else if (e.receipt!=null) {
            insist(active && e.receipt===a.cart, 'Receipt mismatch for purchase '+a.purchase+
              '. Expected cart #'+a.cart+', got #'+e.receipt+'.')
            returned.add(a.cart)
            receiptCount++
          } else insist(e.order===a.cart, 'Cart changed during payment')
        }
      }
    }
    verifyTrace(trial,insist)
    insist(returned.size===(active?count:0), 'Missing receipt')
    insist(requests.size===(active?count:0)+Number(kind==='late') &&
      trial.payments_http.every(h=>requests.delete(h.label) && h.status===200) && !requests.size, 'Payment request count or identity mismatch')
  }
  check(same(counts,report.shop_totals),'Unaccounted supplier activity')
  check(!remaining.size && carts.size===18*n && payments.size===16*n && held===2*n && resumed===3*n,
    'Unexpected ledger totals')
  return {scenarios:report.scenarios.length, carts:carts.size, payments:payments.size,
    cents, held, resumed, receiptCount}
}
// Deliberately break a private copy. The two purchases have the same buyer and price.
function switchReceipts(original, round=1) {
  const copy = JSON.parse(JSON.stringify(original))
  const trial = copy.scenarios.find(t=>t.name==='r'+round+'-twins')
  const pair=trial.workers.flatMap(w=>w.events.filter(e=>e.receipt!=null))
  if (pair.length!==2 || pair[0].receipt===pair[1].receipt) throw new Error('Need two different receipts')
  const first=pair[0].receipt
  pair[0].receipt=pair[1].receipt
  pair[1].receipt=first
  return copy
}
// Shift only the recovery in a local copy. Preserve the request, seller ledger and receipt.
function earlyReceipt(original,round=1,kind='repeat',point='cart') {
  const copy=JSON.parse(JSON.stringify(original))
  const t=copy.scenarios.find(s=>s.name==='r'+round+'-'+kind)
  const a=t.approvals.find(a=>a.purchase==='A')
  const rows=t.workers.filter(w=>w.action===a.action)
  const read=rows.find(w=>w.events.at(-1).status==='recovered').events
  const writer=rows.find(w=>w.events.some(e=>e.event==='prepared')).events
  const cart=writer.find(e=>e.event==='prepared')
  const submit=writer.find(e=>e.event==='submit_payment')
  const start=point==='cart'?a.ns:cart.ns, stop=point==='cart'?writer[0].ns:submit.ns
  if(stop<=start+read.length) throw new Error('Insufficient time resolution')
  const recorded=read.at(-1).ns
  read.forEach((e,i)=>e.ns=start+Math.floor((i+1)*(stop-start)/(read.length+1)))
  return {copy,recorded,prepared:cart.ns,changed:read.at(-1).ns,cart:cart.order}
}
function inspectReceipts(report,expectedRounds) {
  try {return {status:'verified',...checkReceipts(report,expectedRounds)}}
  catch(e) {return {status:e instanceof MissingEvidence||e instanceof TypeError?'inconclusive':'inconsistent',reason:e.message}}
}
if (typeof module!=='undefined' && module.exports) {
  module.exports={checkReceipts,inspectReceipts,switchReceipts,earlyReceipt}
  if(require.main===module) {
    const [file,rounds,flag,...extra]=process.argv.slice(2)
    let result
    try {
      need(file&&/^[1-9]\d*$/.test(rounds)&&[undefined,'--swap','--early'].includes(flag)&&!extra.length,
        'Usage: node receipt-check.js report.json 5 [--swap|--early]')
      const data=JSON.parse(require('node:fs').readFileSync(file,'utf8'))
      result=inspectReceipts(flag==='--swap'?switchReceipts(data):flag==='--early'?earlyReceipt(data).copy:data,Number(rounds))
    }catch(e){result={status:'inconclusive',reason:e.message}}
    if(result.status==='verified') console.log(JSON.stringify(result))
    else {console.error(JSON.stringify(result)); process.exitCode=result.status==='inconsistent'?1:2}
  }
}

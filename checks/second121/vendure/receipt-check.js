/* A second, standalone reading of the recorded Vendure orders.
   No imports from the checkout, Python verifier or website. Node 22+ or browser. */
'use strict';
function checkReceipts(report, expectedRounds) {
  function check(ok, message) { if (!ok) throw new Error(message) }
  const scenarios = ['race','restart','parallel','repeat','overtake','buyers','unpaid',
    'twins','late','inflight','lost','declined','uncertain']
  const paired = new Set(['parallel','repeat','overtake','buyers','twins'])
  const unpaid = new Set(['declined','uncertain'])
  const renewed = new Set(['unpaid','late','lost'])
  check(report.versions.vendure === '3.9.0', 'Unexpected checkout version')
  const n = report.rounds
  check(Number.isSafeInteger(n) && n > 0 && n === expectedRounds &&
    report.scenarios.length === n * scenarios.length, 'Incomplete set of rounds')
  const remaining = new Set()
  for (let i=1;i<=n;i++) for (const name of scenarios) remaining.add('r'+i+'-'+name)
  const carts = new Set(), payments = new Set(), approvals = new Set()
  let cents=0, held=0, resumed=0, receiptCount=0
  for (const trial of report.scenarios) {
    const {name, orders, workers, permits, approvals: choices, renewals} = trial
    const kind = trial.case
    function insist(ok, message) { check(ok, name+' · '+message) }
    insist(remaining.delete(name) && name.split('-')[1] === kind, 'Missing or repeated scenario')
    const count = paired.has(kind) ? 2 : 1
    insist(choices.length === count && orders.length === count, 'One cart per purchase required')
    const assigned = new Map(), returned = new Set()
    const active = !unpaid.has(kind)
    const reopen = renewed.has(kind)
    const used = new Set()
    const requests = new Set()
    const id = v => Number.isSafeInteger(v) && v > 0
    for (const choice of choices) {
      const {buyer, action, purchase, cents: price} = choice
      insist(price === 18000 && buyer && action && purchase && !approvals.has(action), 'Invalid original approval')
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
      const steps=permits.filter(e=>e.cart===cart).map(e=>e.event+e.generation).join(' ')
      insist(steps===sequence, 'Payment permission out of sequence')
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
    insist(permits.every(e=>orders.some(o=>o.order===e.cart)), 'Unknown permission')
    for (const worker of workers) {
      const a = assigned.get(worker.action)
      const end=worker.events.at(-1)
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
    insist(returned.size===(active?count:0), 'Missing receipt')
    insist(requests.size===(active?count:0)+Number(kind==='late') &&
      trial.payments_http.every(h=>requests.delete(h.label) && h.status===200) && !requests.size, 'Payment request count or identity mismatch')
  }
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
if (typeof module!=='undefined' && module.exports) {
  module.exports={checkReceipts,switchReceipts}
  if (require.main===module) {
    const [file,rounds,flag]=process.argv.slice(2)
    if (!file || !rounds || (flag && flag!=='--swap')) throw new Error('Usage: node receipt-check.js report.json 5 [--swap]')
    const data=JSON.parse(require('node:fs').readFileSync(file,'utf8'))
    try {
      console.log(JSON.stringify(checkReceipts(flag?switchReceipts(data):data,Number(rounds))))
    } catch (e) { console.error(e.message); process.exitCode=1 }
  }
}

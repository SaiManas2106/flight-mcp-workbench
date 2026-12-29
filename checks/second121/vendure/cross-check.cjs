// Local regression test. Node generates independent copies and passes each to
// both readers. No network, shop, package installation or buyer data.
'use strict'
const fs=require('node:fs'),path=require('node:path')
const {spawnSync}=require('node:child_process')
const assert=require('node:assert/strict')
const {inspectReceipts,earlyReceipt}=require('./receipt-check.js')
const file=process.argv[2]||path.join(__dirname,'report.json')
const source=JSON.parse(fs.readFileSync(file,'utf8'))
const rounds=Number(process.argv[3]||5)
assert.equal(source.rounds,rounds)
const records=[]
function compare(group,title,expected,row) {
  const js=inspectReceipts(row,rounds)
  const run=spawnSync(process.env.PYTHON||'python3',['-B','-c',
    'import sys,json,verify; print(json.dumps(verify.inspect_evidence(json.load(sys.stdin),int(sys.argv[1]))))',String(rounds)],
    {cwd:__dirname,input:JSON.stringify(row),encoding:'utf8'})
  assert.equal(run.status,0,run.stderr)
  const python=JSON.parse(run.stdout)
  assert.equal(js.status,expected,title+' JS '+JSON.stringify(js))
  assert.equal(python.status,expected,title+' Python '+JSON.stringify(python))
  records.push({group,title,expected,js,python})
}
compare('control','recorded shop','verified',source)
const pick=(r,tag,i=1)=>r.scenarios.find(s=>s.name==='r'+i+'-'+tag)
const copy=()=>structuredClone(source)
// The 11 original changes, repeated independently in each round.
const trials={
 baseline:['twins',s=>{}],
 swap:['twins',s=>{const pair=s.workers.map(w=>w.events.at(-1)).filter(e=>e.receipt!=null);
   assert.equal(pair.length,2);[pair[0].receipt,pair[1].receipt]=[pair[1].receipt,pair[0].receipt]}],
 wrongCents:['race',s=>{s.orders[0].payments[0].amount+=1}],
 changedSKU:['unpaid',s=>{s.orders[0].lines[0].sku='S121-OTHER'}],
 lateBuyerDecision:['twins',s=>{s.approvals[1].ns=1+Math.max(...s.workers.map(w=>w.events.at(-1).ns))}],
 lateConsentAfterResumption:['lost',s=>{s.renewals[0].ns=1+Math.max(...s.workers.map(w=>w.events.at(-1).ns))}],
 newApprovalBeforeClosure:['lost',s=>{s.renewals[0].ns=s.snapshots[0].ns-1}],
 joinedCustomers:['buyers',s=>{s.orders[1].customer=s.orders[0].customer}],
 unaccountedPayment:['race',(s,r)=>{r.shop_totals.payment++}],
 wrongItemAtRetry:['unpaid',s=>{s.snapshots[1].orders[0].lines[0].sku='S121-OTHER'}],
 earlierRecovery:['repeat',s=>early(s)],
 overtakenRecovery:['overtake',s=>early(s)],
};
// Time values in approvals and worker events share one origin in run.py.
// Move one intact recovery sequence to after approval but before the original
// worker even started. The recovery claims to have found this cart's receipt.
function early(s){
 const a=s.approvals[0], w=s.workers.find(x=>x.action===a.action && x.events.at(-1).status==='recovered');
 const first=s.workers.find(x=>x.action===a.action && x.events.some(e=>e.event==='prepared'));
 const begin=a.ns, end=first.events[0].ns;
 assert.ok(end>begin+1000000);
 const oldStart=w.events[0].ns;
 const moveBy=oldStart-begin-100000;
 if(w.events.at(-1).ns-moveBy < end){
   w.events.forEach(e=>e.ns-=moveBy);
 }else{
   w.events.forEach((e,i)=>e.ns=begin+Math.floor((i+1)*(end-begin)/(w.events.length+1)));
 }
 assert.ok(w.events.at(-1).ns<first.events[0].ns);
 return {approved:begin,recovered:w.events.at(-1).ns,firstWorkerStart:end,
  prepared:first.events.find(e=>e.event==='prepared').ns,cart:w.events.at(-1).receipt};
}
for(const [title,[tag,change]] of Object.entries(trials)) {
  if(title==='baseline') continue
  for(let i=1;i<=rounds;i++){
    const r=copy(), s=pick(r,tag,i)
    change(s,r)
    compare('original',s.name+' '+title,'inconsistent',r)
  }
}
// Changes to time, identity, control flow and intermediate state.
for(const k of ['overtake','repeat']){
  const test=earlyReceipt(source,1,k,'payment')
  assert.ok(test.prepared < test.changed)
  compare('extra',k+' between cart and payment','inconsistent',test.copy)
}
function cases(group,expected,tests){
  for(const [title,fn] of Object.entries(tests)){
    const r=copy()
    fn(r)
    compare(group,title,expected,r)
  }
}
cases('extra','inconsistent',{
  'changed runner fingerprint':r=>r.versions.files['run.py']='different',
  'reversed request window':r=>{const h=pick(r,'late').payments_http[0];h.end=h.start-1},
  'fractional ns':r=>pick(r,'twins').approvals[0].ns=1.5,
  'negative ns':r=>pick(r,'race').approvals[0].ns=-1,
  'timestamp exceeds JS precision':r=>pick(r,'repeat').workers[0].events[1].ns=2**53,
  'worker clock reversal':r=>pick(r,'parallel').workers[0].events[1].ns=0,
  'reused worker label':r=>{const w=pick(r,'race').workers;w[1].label=w[0].label},
  'duplicate approval id':r=>pick(r,'declined').approvals[0].action=pick(r,'unpaid').approvals[0].action,
  'cart switches customer':r=>pick(r,'lost').snapshots[0].orders[0].customer++,
  'unpaid currency drift':r=>pick(r,'uncertain').snapshots[0].orders[0].currency='USD',
  'removed consent':r=>pick(r,'late').renewals[0].accepted=false,
  'unverified hold released':r=>pick(r,'uncertain').orders[0].placed=true,
  'late refusal relabeled':r=>pick(r,'late').workers[0].events.at(-2).event='acknowledged',
  'unaccounted line':r=>r.shop_totals.order_line++,
  'unaccounted request':r=>r.shop_totals.payment_requests++,
  'wrong receipt unit':r=>pick(r,'repeat').orders[0].lines[0].quantity=2,
  'renewal before last observation':r=>{const t=pick(r,'declined');t.renewals[0].ns=t.snapshots.at(-1).ns-1},
  'worker precedes consent':r=>{const t=pick(r,'unpaid');t.workers.find(w=>w.mode==='continue').events[0].ns=t.renewals[0].ns-1},
  'swapped overlap buyers':r=>{const rows=pick(r,'buyers').orders;[rows[0].buyer,rows[1].buyer]=[rows[1].buyer,rows[0].buyer]}
})
cases('unknown','inconclusive',{
  'missing payment row':r=>pick(r,'inflight').orders[0].payments.pop(),
  'missing receipt':r=>pick(r,'restart').workers.at(-1).events.at(-1).receipt=null,
  'missing source fingerprint':r=>delete r.versions.files['run.py'],
  'missing timestamp':r=>delete pick(r,'repeat').workers[0].events[1].ns,
  'missing request':r=>pick(r,'late').payments_http.pop(),
  'missing closure snapshot':r=>pick(r,'unpaid').snapshots.pop(),
  'missing renewal':r=>pick(r,'lost').renewals.pop(),
  'missing run':r=>r.scenarios.pop(),
  'missing total':r=>delete r.shop_totals.payment,
  'missing worker':r=>pick(r,'race').workers.pop(),
  'missing cart':r=>pick(r,'twins').orders.pop(),
  'missing approval':r=>pick(r,'buyers').approvals.pop(),
  'missing receipt field':r=>delete pick(r,'inflight').workers.at(-1).events.at(-1).receipt,
  'different checkout version':r=>r.versions.vendure='other',
  'failed to induce overlap':r=>{const [a,b]=pick(r,'buyers').payments_http;b.start=a.end+1;b.end=b.start+500}
})
cases('control','verified',{
  'reordered independent arrays':r=>{r.scenarios.reverse();for(const t of r.scenarios)for(const k of ['approvals','workers','orders','payments_http']) t[k].reverse()},
  'HTTP clock shifted independently':r=>{for(const t of r.scenarios)for(const h of t.payments_http){h.start+=5000000000;h.end+=5000000000}},
  'scenario clock shifted independently':r=>{for(const t of r.scenarios)for(const e of [...t.snapshots,...t.renewals,...t.approvals,...t.workers.flatMap(w=>w.events)])e.ns+=20000000},
  'unordered object keys':r=>{const s=pick(r,'unpaid').snapshots[1];s.orders[0]=Object.fromEntries(Object.entries(s.orders[0]).reverse())}
})
const counts=Object.fromEntries(['original','extra','unknown','control'].map(k=>[k,records.filter(r=>r.group===k).length]))
assert.equal(counts.original,rounds*11)
console.log(JSON.stringify({seed:source.seed,rounds,scenarios:source.scenarios.length,counts,records},null,2))

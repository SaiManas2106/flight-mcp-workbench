'use strict'
const {readFileSync}=require('node:fs')
const {test}=require('node:test')
const assert=require('node:assert/strict')
const {checkReceipts,switchReceipts}=require('./receipt-check.js')
const report=JSON.parse(readFileSync(process.env.EVIDENCE_FILE || 'report.json','utf8'))
const by=(r,key)=>r.scenarios.find(s=>s.name==='r1-'+key)
const fails=(label,key,mutate,re)=>test(label,()=>{
  const changed=structuredClone(report)
  mutate(by(changed,key))
  assert.throws(()=>checkReceipts(changed,5),re)
})
test('read all recorded orders and payments',()=>{
  assert.deepEqual(checkReceipts(report,5),{scenarios:65,carts:90,payments:80,cents:1440000,held:10,resumed:15,receiptCount:120})
})
test('swapped equal-price receipts fail in every round even when every order still balances',()=>{
  for (let i=1;i<=5;i++) {
    const changed=switchReceipts(report,i)
    assert.deepEqual(changed.scenarios.map(t=>t.orders),report.scenarios.map(t=>t.orders))
    assert.throws(()=>checkReceipts(changed,5),/Receipt mismatch/)
  }
  assert.equal(checkReceipts(report,5).payments,80)
})
test('missing round cannot be hidden by lowering the rounds field',()=>{
  const r={...report,rounds:4,scenarios:report.scenarios.filter(t=>!t.name.startsWith('r5-'))}
  assert.throws(()=>checkReceipts(r,5),/Incomplete set/)
})
fails('unrecorded second payment','race',t=>t.orders[0].payments.push({...t.orders[0].payments[0],id:777}),/payment count/)
fails('approval missing','unpaid',t=>t.renewals[0].issued=false,/fresh approval/)
fails('approval before closure','unpaid',t=>t.renewals[0].ns=1,/Original cart/)
fails('missing confirmation','unpaid',t=>t.workers.forEach(w=>{const f=w.events.at(-1);f.receipt=null}),/Incomplete worker/)
fails('late first attempt admitted','late',t=>t.permits[2].event='admitted',/permission/)
fails('continued on a different cart','lost',t=>t.workers.flatMap(w=>w.events).find(e=>e.event==='resumed_cart').order++,/Wrong cart/)
fails('wrong amount by a cent','repeat',t=>t.orders[0].payments[0].amount++,/payment/)
fails('receipt crosses buyers','buyers',t=>t.orders[0].buyer=t.orders[1].buyer,/buyer/)
fails('missing HTTP evidence','inflight',t=>t.payments_http.pop(),/request/)
fails('unpaid order silently presented as paid','uncertain',t=>t.orders[0].placed=true,/payment count/)
fails('duplicate ID with equal sums','twins',t=>t.orders[0].payments[0].id=t.orders[1].payments[0].id,/payment/)
fails('missing retry','unpaid',t=>t.workers.splice(t.workers.findIndex(w=>w.mode==='continue'),1),/retry|Missing receipt|time for renewed/)
fails('attempt closed without proof','uncertain',t=>t.permits.push({...t.permits[0],event:'closed'}),/permission/)

'use strict'
const {test}=require('node:test'), assert=require('node:assert/strict')
const {sweep,prices}=require('./sweep.cjs')
const fixed=require('./fixed.cjs')
const rules=require('./example-rules.cjs').alternatives
test('prices are deterministic and the seed matters',()=>{
  assert.deepEqual(prices(17),prices(17))
  assert.notDeepEqual(prices(17),prices(18))
})
test('the reference permits genuine repeat purchases, including after a price rise',()=>{
  for(const seed of [0,12141,421229]){
    const r=sweep(fixed,seed)
    assert.equal(r.histories,3168)
    assert.equal(r.failed,0)
    assert.equal(r.limitProbe,'pass')
  }
})
for (const [name,policy] of Object.entries(rules)) test(name+' replays consistently',()=>{
  const r=sweep(policy)
  if(name==='control'){assert.equal(r.firstFailure,null);return}
  assert.ok(r.firstFailure)
  assert.deepEqual(sweep(policy,r.seed,r.firstFailure.index).firstFailure,r.firstFailure)
  if(name==='unconditionalSecond'){
    assert.equal(r.failed,0)
    assert.equal(r.limitProbe,'fail')
  }else assert.ok(r.failed)
})
test('bad inputs cannot silently pass',()=>{
  for(const p of [null,async()=>{},()=>undefined]) assert.throws(()=>sweep(p))
  assert.throws(()=>sweep(fixed,3,1466))
})

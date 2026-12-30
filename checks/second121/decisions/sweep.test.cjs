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
    assert.equal(r.histories,10140)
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
test('discounts and exhausted first-seat limits have permanent replay IDs',()=>{
  const rows=prices(301226)
  assert.equal(rows.length,2535)
  const added=rows.slice(792)
  assert.equal(new Set(added.map(o=>JSON.stringify(o))).size,1743)
  for(const first of [399,4800,18000,18299,20000,24999]){
    for (const delta of [-1,0,1]){
      const next=Math.floor(first*85/100)+delta
      assert.ok(added.some(o=>o.first===first && o.limit===first && o.next===next && o.maxReplacement===next))
    }
  }
  for(const seed of [0,47,12141,301226,20261230]){
    for(const [index,rule,history,first,next] of [
      [1466,rules.deal,'saved',18000,15000],[1467,rules.pooled,'second',20000,18300]
    ]){
      const result=sweep(rule,seed,index)
      assert.equal(result.histories,4)
      assert.equal(result.firstFailure.history,history)
      assert.deepEqual(result.firstFailure.input,{first,next,limit:20000,maxReplacement:20000})
      assert.equal(sweep(fixed,seed,index).failed,0)
    }
  }
  assert.equal(sweep(fixed,0,3208).histories,4)
  for(const index of [3209,6976]) assert.equal(sweep(fixed,0,index).extraLimits.correct,1)
})
test('bad inputs cannot silently pass',()=>{
  for(const p of [null,async()=>{},()=>undefined]) assert.throws(()=>sweep(p))
  assert.throws(()=>sweep(fixed,3,6977))
})

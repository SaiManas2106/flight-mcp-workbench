'use strict'
const {test}=require('node:test')
const assert=require('node:assert/strict')
const {check,replay}=require('./check.cjs')
const rules=require('./example-rules.cjs').alternatives
const fixed=require('./fixed.cjs')

test('all suites and direct boundary case are required',()=>{
  const report=check(fixed,12141)
  assert.equal(report.status,'pass')
  assert.deepEqual([report.originalPassed,report.extendedPassed,report.generatedPassed,report.limitProbe],[52,76,2592,'pass'])
})
for(const [name,policy] of Object.entries(rules)) if(name!=='control') test('same saved case before and after repair · '+name,()=>{
  const report=check(policy,12141)
  assert.equal(report.status,'fail')
  const sample=JSON.parse(JSON.stringify(report.regression))
  assert.equal(replay(policy,sample).pass,false)
  assert.equal(replay(fixed,sample).pass,true)
  if(['relativeDiscount','samePriceInBudget','truncatedCents','priceRiseGuard'].includes(name)){
    assert.equal(report.extendedPassed,76)
    assert.ok(report.generatedPassed<2592)
  }
  if(name==='unconditionalSecond'){
    assert.equal(report.generatedPassed,2592)
    assert.equal(sample.history,'limit')
  }
})
test('unreadable saved cases do not pass',()=>{
  for(const sample of [null,{}, {version:'second121-decisions-v1',history:'saved',input:{}}]){
    assert.throws(()=>replay(fixed,sample))
  }
})

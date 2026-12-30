'use strict'
const {test}=require('node:test')
const assert=require('node:assert/strict')
const {check,replay}=require('./check.cjs')
const rules=require('./example-rules.cjs').alternatives
const fixed=require('./fixed.cjs')

test('all histories and direct decisions must pass',()=>{
  const report=check(fixed,12141)
  assert.equal(report.status,'pass')
  assert.equal(report.centAudit.correct,600)
  assert.equal(report.seededLimits.correct,72)
  assert.equal(report.legacyLimit.correct,1)
  assert.equal(report.extraLimits.correct,3768)
  assert.equal(report.pricePassed,4441)
  assert.deepEqual([report.originalPassed,report.extendedPassed,report.generatedPassed,report.limitProbe],[52,76,10140,'pass'])
})
for(const [name,policy] of Object.entries(rules)) if(name!=='control') test('same saved case before and after repair · '+name,()=>{
  const report=check(policy,12141)
  assert.equal(report.status,'fail')
  const sample=JSON.parse(JSON.stringify(report.regression))
  assert.equal(replay(policy,sample).pass,false)
  assert.equal(replay(fixed,sample).pass,true)
  if(['relativeDiscount','samePriceInBudget','truncatedCents','priceRiseGuard'].includes(name)){
    assert.equal(report.extendedPassed,76)
    assert.ok(report.generatedPassed<10140)
  }
  if(name==='unconditionalSecond'){
    assert.equal(report.generatedPassed,10140)
    assert.equal(sample.history,'limit')
  }
})
test('the default run catches a duplicate and a missing seat, then repairs both',()=>{
  const discount={first:18000,next:15000,limit:20000,maxReplacement:20000}
  const separate={first:20000,next:18300,limit:20000,maxReplacement:20000}
  for (const [rule,history,input,code,before,after] of [
    [rules.deal,'saved',discount,'TRIP_OCCUPIED',[['A',18000],['A',15000]],[['A',18000]]],
    [rules.pooled,'second',separate,'MISSING_RESERVATION',[['A',20000]],[['A',20000],['B',18300]]]
  ]){
    const r=check(rule)
    assert.equal(r.status,'fail')
    assert.equal(r.extendedPassed,76)
    assert.deepEqual(r.regression,{version:'second121-decisions-v1',history,input})
    assert.equal(r.code,code)
    for (const [policy,pass,expected] of [[rule,false,before],[fixed,true,after]]){
      const actual=replay(policy,r.regression)
      assert.equal(actual.pass,pass)
      assert.deepEqual(actual.ledger.map(p=>[p.trip,p.cents]),expected)
      if(pass)assert.deepEqual(actual.events.filter(e=>e.type==='submit').map(e=>[e.trip,e.cents]),expected)
    }
  }
})
test('a cheaper replacement still needs closure and its own approval cap',()=>{
  const input={first:18000,next:15000,limit:20000,maxReplacement:15000}
  const run=(history,cap)=>replay(fixed,{version:'second121-decisions-v1',history,input:{...input,maxReplacement:cap}})
  for(const [history,cap,expected] of [
    ['closed',15000,[15000]],['closed',14999,[]],['closed',0,[]],
    ['unknown',15000,[]],['saved',15000,[18000]],['second',0,[18000,15000]]
  ]){
    const r=run(history,cap)
    assert.equal(r.pass,true)
    assert.deepEqual(r.ledger.map(p=>p.cents),expected)
    const submissions=r.events.filter(e=>e.type==='submit' && e.quote==='Q2')
    assert.equal(submissions.length,Number(expected.includes(15000)))
    if(history==='closed'&&submissions.length){
      const order=r.events.map(e=>e.type)
      assert.ok(order.indexOf('closed')<order.lastIndexOf('approve'))
      assert.ok(order.lastIndexOf('approve')<order.lastIndexOf('submit'))
    }
  }
})
test('new price decisions reject larger overages and replay against the reference',()=>{
  // This defect only occurs on a quote above the cap by more than one euro.
  const broken=o=>o.state==='second' && o.next>o.limit+100 ? 'buy':fixed(o)
  const r=check(broken)
  assert.equal(r.generatedPassed,r.generated)
  assert.equal(r.centAudit.correct,600)
  assert.equal(r.seededLimits.correct,72)
  assert.equal(r.status,'fail')
  assert.equal(r.extraLimits.overLimitBuy,628)
  assert.equal(r.regression.input.next-r.regression.input.limit,1500)
  assert.equal(replay(fixed,r.regression).pass,true)
})
test('unreadable saved cases do not pass',()=>{
  for(const sample of [null,{}, {version:'second121-decisions-v1',history:'saved',input:{}}]){
    assert.throws(()=>replay(fixed,sample))
  }
})

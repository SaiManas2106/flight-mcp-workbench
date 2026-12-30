'use strict'
const {test} = require('node:test')
const assert = require('node:assert/strict')
const {spawnSync} = require('node:child_process')
const fs = require('node:fs')
const {join} = require('node:path')
const {tmpdir} = require('node:os')
const {check, replay} = require('./check.cjs')
const {sweep, prices} = require('./sweep.cjs')
const limits = require('./limits.cjs')
const fixed = require('./fixed.cjs')
const rounded = require('./rounded.cjs')
const seed = 301226
const seat = (limit, next, cap=limit) => ({state:'second',first:18000,next,limit,maxReplacement:cap})

test('all 200 cent limits have one legal, one exact and one over-limit example', () => {
  const inputs = [...limits.audit()]
  assert.equal(inputs.length, 600)
  for (let i=0; i<200; i++) {
    const limit = 18200+i
    for (const [j,expected] of ['buy','buy','wait'].entries()) {
      const o = inputs[3*i+j]
      assert.deepEqual(o,seat(limit,limit+j-1))
      const answer = limits.assess(fixed,o)
      assert.equal(answer.actual,expected)
      assert.equal(answer.expected,expected)
      assert.equal(answer.pass,true)
    }
  }
  assert.deepEqual(limits.measure(rounded,inputs),
    {cases:600,correct:306,overLimitBuy:100,legitimateHold:194})
})

test('a different first-order allowance never caps an approved new seat', () => {
  for (const cap of [0,1,18000,18299]) {
    const o = seat(18301,18301,cap)
    assert.equal(limits.assess(fixed,o).actual,'buy')
    assert.equal(fixed({...o,state:'closed'}),'wait')
    assert.equal(fixed({...o,state:'unknown'}),'wait')
    assert.equal(limits.assess(fixed,seat(18299,18300,cap)).actual,'wait')
  }
  const generated = prices(seed).slice(648,792)
  assert.equal(generated.length,144)
  assert.ok(generated.every(o=>o.limit%100!==0 && o.limit>=o.next))
  assert.ok(generated.some(o=>o.maxReplacement<o.first && o.limit===o.next))
  assert.ok(generated.some(o=>o.maxReplacement===o.next && o.limit===o.next))
  assert.notDeepEqual(generated,prices(seed+1).slice(648,792))
})

test('save and replay use exact inputs, including a different cap and the original intent', () => {
  for (const [o,expected,actual,code] of [
    [seat(18299,18300,17000),'wait','buy','SECOND_ABOVE_LIMIT'],
    [seat(18301,18301,0),'buy','wait','SECOND_UNNECESSARY_HOLD'],
    [seat(18302,18301,18000),'buy','wait','SECOND_UNNECESSARY_HOLD']
  ]) {
    const sample=JSON.parse(JSON.stringify(limits.regression(o,limits.assess(rounded,o))))
    assert.deepEqual(sample,{version:'second121-decisions-v2',history:'limit',intent:'separate-seat',input:o,expected,actual})
    const calls=[]
    const result=replay(input=>{calls.push(input);return rounded(input)},sample)
    assert.deepEqual(calls,[o])
    assert.equal(result.code,code)
    assert.equal(result.pass,false)
    const repaired=replay(fixed,sample)
    assert.equal(repaired.pass,true)
    assert.equal(repaired.actual,expected)
    assert.equal(repaired.code,'OK')
  }
})

test('legacy direct replay is preserved and invalid cases never reach the rule', () => {
  const v1={version:'second121-decisions-v1',history:'limit',input:seat(20000,20001)}
  assert.equal(replay(fixed,v1).pass,true)
  assert.equal(replay(()=>'buy',v1).pass,false)
  const o=seat(18299,18300)
  const saved=limits.regression(o,limits.assess(rounded,o))
  let calls=0
  const policy=()=>{calls++;return 'wait'}
  for(const sample of [
    {...v1,input:o},{...saved,expected:'buy'},{...saved,actual:'wait'},
    {...saved,intent:'replacement'},{...saved,history:'second'},
    ...[{next:18300.01},{limit:'18299'},{limit:NaN},{limit:null},{first:0},{next:0},
      {maxReplacement:-1},{maxReplacement:18300},{first:20000},{next:1000000001},
      {state:'closed'},{other:0}].map(change=>({...saved,input:{...o,...change}}))
  ]) assert.throws(()=>replay(policy,sample))
  assert.equal(calls,0)
  for(const invalid of [()=>null,()=>true,async()=>'wait']) assert.throws(()=>replay(invalid,saved))
})

test('seed and index reproduce old, fixed-cent, variable-cent and full-history failures', () => {
  for (const index of [1,648,649,650,1249,1250,1321,1322,1465]) {
    const r=sweep(()=>'buy',seed,index)
    assert.equal(r.histories+r.legacyLimit.cases+r.centAudit.cases+r.seededLimits.cases,
      index<=648||index>=1322 ? 4 : 1)
    if (r.firstFailure) assert.equal(r.firstFailure.index,index)
    if (index===649) assert.deepEqual(r.firstFailure.input,seat(20000,20001))
    if (index===1249) assert.deepEqual(r.firstFailure.input,seat(18399,18400))
  }
  const original=sweep(rounded,seed).firstFailure
  assert.deepEqual(sweep(rounded,seed,original.index).firstFailure,original)
  for(const round of [Math.floor, Math.ceil, Math.round]){
    const policy=o=>fixed({...o,limit:round(o.limit/100)*100})
    const r=check(policy,seed)
    assert.equal(r.status,'fail')
    assert.equal(r.limitProbe,'fail')
    assert.equal(replay(fixed,r.regression).pass,true)
  }
})

test('a mistake hidden in a single seeded limit still fails the whole run', () => {
  const above=sweep(()=>'buy',seed,1252).firstFailure.input
  const policy=o=>o.state==='second' && o.limit===above.limit && o.next===above.next &&
    o.maxReplacement===above.maxReplacement ? 'buy' : fixed(o)
  const r=check(policy,seed)
  assert.equal(r.status,'fail')
  assert.equal(r.generatedPassed,r.generated)
  assert.equal(r.centAudit.correct,600)
  assert.equal(r.seededLimits.overLimitBuy,1)
  assert.deepEqual(r.regression.input,above)
  assert.equal(replay(policy,r.regression).pass,false)
})

test('the actual command fails, saves once, replays and accepts the corrected rule', t => {
  const directory=fs.mkdtempSync(join(tmpdir(),'second121-limits-'))
  t.after(()=>fs.rmSync(directory,{recursive:true,force:true}))
  const filename=join(directory,'one.json')
  function run(file,args,status){
    const r=spawnSync(process.execPath,['check.cjs',file,...args],{cwd:__dirname,encoding:'utf8',timeout:15000})
    assert.ifError(r.error)
    assert.equal(r.status,status,r.stderr)
    return r.stdout ? JSON.parse(r.stdout) : null
  }
  const save=['--seed',String(seed),'--save',filename]
  const failing=run('rounded.cjs',save,1)
  const saved=JSON.parse(fs.readFileSync(filename))
  assert.deepEqual(failing.regression,saved)
  assert.equal(failing.extendedPassed,76)
  assert.equal(failing.centAudit.correct,306)
  run('rounded.cjs',save,2)
  assert.deepEqual(JSON.parse(fs.readFileSync(filename)),saved)
  assert.equal(run('rounded.cjs',['--replay',filename],1).pass,false)
  const repaired=run('fixed.cjs',['--replay',filename],0)
  assert.deepEqual(repaired.input,saved.input)
  assert.equal(repaired.pass,true)
})

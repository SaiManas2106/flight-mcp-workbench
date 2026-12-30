#!/usr/bin/env node
// Run a trusted, synchronous local rule on the shipped price examples and a seeded sweep.
'use strict'
const fs=require('node:fs'),path=require('node:path')
const {isDeepStrictEqual:same}=require('node:util')
const {sweep}=require('./sweep.cjs')
const SeatLimits=require('./limits.cjs')
const {DecisionChecks,PurchaseTrial}=require('./core.cjs')
const historyFormat='second121-decisions-v1'

function replay(rule,sample) {
  function valid(ok){if(!ok) throw Error('Unsupported or incomplete saved case')}
  if(sample?.version===SeatLimits.format) return SeatLimits.replay(rule,sample)
  valid(sample?.version===historyFormat&&['saved','closed','second','unknown','limit'].includes(sample.history))
  if(sample.history==='limit'){
    // The old format supported exactly one direct probe.
    valid(same(sample.input,SeatLimits.legacy))
    return {input:sample.input,...SeatLimits.assess(rule,sample.input)}
  }
  valid(sample.input&&Object.keys(sample.input).sort().join(',')==='first,limit,maxReplacement,next'&&
    Object.values(sample.input).every(Number.isSafeInteger))
  const row=PurchaseTrial.run(rule,sample.input).find(r=>r.id===sample.history)
  return {pass:row.result.status==='pass',code:row.result.code,events:row.history.events,ledger:row.history.ledger}
}
function check(rule,seed){
  const cases=DecisionChecks.inputs
  if(cases.length!==19)throw Error('Missing standard inputs')
  const rows=cases.flatMap(spec=>{
    const input={first:18000,next:18300,limit:20000,maxReplacement:20000,...spec}
    return PurchaseTrial.run(rule,input).map(r=>({input,history:r.id,pass:r.result.status==='pass'}))
  })
  const failed=rows.find(r=>!r.pass)
  const gen=sweep(rule,seed)
  const groups=[gen.legacyLimit,gen.centAudit,gen.seededLimits,gen.extraLimits]
  if(gen.histories!==10140 || groups.some((r,i)=>r.cases!==[1,600,72,3768][i]) ||
    !gen.examples.discount || !gen.examples.separate)throw Error('Incomplete decision run')
  const err=gen.firstFailure
  const regression=failed?{version:historyFormat,history:failed.history,input:failed.input}:
    err?.history==='limit'?SeatLimits.regression(err.input,err):
    err?{version:historyFormat,history:err.history,input:err.input}:null
  const fixed=rows.filter(r=>r.pass).length
  const result={version:SeatLimits.format,seed,originalPassed:rows.slice(0,52).filter(r=>r.pass).length,extendedPassed:fixed,
    generatedPassed:gen.histories-gen.failed,generated:gen.histories,limitProbe:gen.limitProbe,
    legacyLimit:gen.legacyLimit,centAudit:gen.centAudit,seededLimits:gen.seededLimits,
    extraLimits:gen.extraLimits,examples:gen.examples,
    pricePassed:groups.reduce((n,r)=>n+r.correct,0),priceTotal:groups.reduce((n,r)=>n+r.cases,0),
    status:regression?'fail':'pass',regression}
  const all=fixed===76 && gen.failed===0 && groups.every(r=>r.correct===r.cases)
  if(all===Boolean(regression))throw Error('Incomplete verdict')
  if(regression){
    const repeat=replay(rule,regression)
    if(repeat.pass || (regression.history==='limit' && regression.actual!==repeat.actual)) throw Error('Decision changed during replay. Use a deterministic rule.')
    result.code=repeat.code
  }
  return result
}
module.exports={check,replay}
if(require.main===module){
  try{
    const [file,...rest]=process.argv.slice(2)
    if(!file||rest.length%2)throw Error('Use node check.cjs fixed.cjs [--seed N] [--save FILE] or [--replay FILE]')
    const options=new Map()
    for(let i=0;i<rest.length;i+=2){
      if(!['--seed','--save','--replay'].includes(rest[i])||options.has(rest[i])||!rest[i+1])throw Error('Invalid option')
      options.set(rest[i],rest[i+1])
    }
    const rule=require(path.resolve(file))
    if(typeof rule!=='function')throw Error('Expected a local synchronous function')
    if(options.has('--replay')){
      if(options.size!==1)throw Error('Use --replay by itself')
      const result=replay(rule,JSON.parse(fs.readFileSync(options.get('--replay'),'utf8')))
      console.log(JSON.stringify(result,null,2))
      process.exitCode=result.pass?0:1
    }else{
      const seed=options.get('--seed')??'301226'
      if(!/^\d+$/.test(seed))throw Error('Invalid seed')
      const result=check(rule,Number(seed))
      console.log(JSON.stringify(result,null,2))
      if(result.regression){
        if(options.has('--save')){
          const name=options.get('--save')
          fs.writeFileSync(name,JSON.stringify(result.regression,null,2)+'\n',{flag:'wx'})
          if([file,name].every(v=>/^[A-Za-z0-9._/-]+$/.test(v)))console.error('Replay with node check.cjs '+file+' --replay '+name)
        }
        process.exitCode=1
      }
    }
  } catch(e){console.error('Inconclusive · '+e.message);process.exitCode=2}
}

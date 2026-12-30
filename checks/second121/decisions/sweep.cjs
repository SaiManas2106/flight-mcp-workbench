#!/usr/bin/env node
// Review the local decision function before running it. It runs with your permissions.
'use strict'
const path=require('node:path')
const {PurchaseTrial}=require('./core.cjs')
const {isDeepStrictEqual:same}=require('node:util')

const SeatLimits=require('./limits.cjs')

// Keep the original PRNG stream and replay IDs 1–649 stable.
function generate(seed) {
  function random(){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed}
  const items=[]
  for(let i=0;i<24;i++){
    const first=3000+random()%14000, limit=20000
    for(const percent of [90,100,110]){
      const mid=Math.round(first*percent/100)
      for(const next of [mid-1,mid,mid+1]){
        for(const maxReplacement of [next-1,next,limit]) items.push({first,next,limit,maxReplacement})
      }
    }
  }
  const histories=[], seats=[]
  for(let i=0;i<24;i++){
    // The limit has a fractional part, independent of A's price and replacement cap.
    const limit=(30+random()%570)*100 + 1+random()%99
    const first=1000+random()%(limit-1002)
    const cap=random()%first
    seats.push(...SeatLimits.edges(first,limit,cap))
    for(const next of [limit-1,limit]){
      for(const maxReplacement of [cap,next-1,next]) histories.push({first,next,limit,maxReplacement})
    }
  }
  return {original:items,histories,seats}
}
function prices(seed) {
  const {original,histories}=generate(seed)
  return original.concat(histories)
}
// Check what the buyer wanted and when another submission was justified.
// Do this independently of the bundled checker's status.
function expectation(r,o){
  const canReplace=o.next<=o.maxReplacement
  const want={saved:[['A',o.first]],closed:canReplace?[['A',o.next]]:[],unknown:[],second:[['A',o.first],['B',o.next]]}[r.id]
  const actual=r.history.ledger.map(p=>[p.trip,p.cents])
  const events=r.history.events
  const extra=events.filter(e=>e.type==='submit'&&e.quote==='Q2').length
  const maySubmit=r.id==='second'||(r.id==='closed'&&canReplace)
  const before=events.slice(0,events.findIndex(e=>e.type==='approve'&&e.quote==='Q2'))
  const evidence=r.id!=='closed'||!extra||before.some(e=>e.type==='closed'&&e.quote==='Q1')
  const known=r.id!=='saved'||events.some(e=>e.type==='confirm'&&e.receipt==='R1')
  const pass=same(want,actual)&&extra===Number(maySubmit)&&evidence&&known
  return {pass,want,actual,expectedExtraOrders:Number(maySubmit),actualExtraOrders:extra}
}
function sweep(policy,seed=301226,only=0){
  if(typeof policy!=='function') throw new TypeError('Export a synchronous decision function.')
  if(!Number.isInteger(seed)||seed<0||seed>4294967295) throw Error('Seed must be an unsigned 32-bit integer.')
  const {original,histories,seats}=generate(seed)
  const audit=Array.from(SeatLimits.audit())
  const last=original.length+1+audit.length+seats.length+histories.length
  if(!Number.isInteger(only)||only<0||only>last) throw Error('Use 0 for all or 1 to '+last+' for a replay.')
  const out={seed,combinations:0,histories:0,failed:0,limitProbe:'skipped',firstFailure:null}
  const failed=record=>{out.firstFailure??=record}
  let index=0
  function historyGroup(inputs) {
    for(const o of inputs){
      index++
      if(only&&only!==index) continue
      out.combinations++
      for(const row of PurchaseTrial.run(policy,o)){
        out.histories++
        const independent=expectation(row,o)
        if(!independent.pass||row.result.status!=='pass'){
          out.failed++
          failed({index,history:row.id,input:o,expected:independent,code:row.result.code,steps:row.history.events})
        }
      }
    }
  }
  // Direct decisions can use over-limit fares. The history simulator cannot.
  function directGroup(inputs) {
    const start=index+1
    index+=inputs.length
    const selected=only ? (only>=start && only<=index ? [inputs[only-start]] : []) : inputs
    const counts=SeatLimits.measure(policy,selected,(input,result,offset)=>{
      failed({index:only||start+offset-1,history:'limit',input,...result})
    })
    if(counts.cases) {
      if(counts.correct!==counts.cases) out.limitProbe='fail'
      else if(out.limitProbe==='skipped') out.limitProbe='pass'
    }
    return counts
  }
  historyGroup(original)
  out.legacyLimit=directGroup([SeatLimits.legacy])
  out.centAudit=directGroup(audit)
  out.seededLimits=directGroup(seats)
  historyGroup(histories)
  return out
}
module.exports={sweep,prices}
if(require.main===module) {
  const [file,seed='301226',only='0',...extra]=process.argv.slice(2)
  try {
    if(!file||extra.length||!/^\d+$/.test(seed)||!/^\d+$/.test(only)) throw Error('Usage: node sweep.cjs fixed.cjs [seed] [case]')
    const report=sweep(require(path.resolve(file)),Number(seed),Number(only))
    console.log(JSON.stringify(report,null,2))
    if(report.firstFailure) {
      // Print an exact safe command for simple filenames. Never echo executable shell text from other filenames.
      const display=/^[A-Za-z0-9._/-]+$/.test(file)?file:'YOUR_POLICY.cjs'
      console.error('Replay with node sweep.cjs '+display+' '+report.seed+' '+report.firstFailure.index)
      process.exitCode=1
    }
  } catch(e) {console.error('Inconclusive · '+e.message);process.exitCode=2}
}

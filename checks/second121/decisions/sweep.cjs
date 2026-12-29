#!/usr/bin/env node
// Review the local decision function before running it. It runs with your permissions.
'use strict'
const path=require('node:path')
const {PurchaseTrial}=require('./core.cjs')
const {isDeepStrictEqual:same}=require('node:util')

function prices(seed) {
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
  return items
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
function sweep(policy,seed=12141,only=0){
  if(typeof policy!=='function') throw new TypeError('Export a synchronous decision function.')
  if(!Number.isInteger(seed)||seed<0||seed>4294967295) throw Error('Seed must be an unsigned 32-bit integer.')
  const group=prices(seed)
  if(!Number.isInteger(only)||only<0||only>group.length+1) throw Error('Use 0 for all or 1 to 649 for a replay.')
  const out={seed,combinations:0,histories:0,failed:0,limitProbe:'skipped',firstFailure:null}
  const failed=record=>{out.firstFailure??=record}
  for(const [index,o] of group.entries()){
    if(only&&only!==index+1) continue
    const cases=PurchaseTrial.run(policy,o)
    out.combinations++
    for(const row of cases){
      out.histories++
      const independent=expectation(row,o)
      if(!independent.pass||row.result.status!=='pass'){
        out.failed++
        failed({index:index+1,history:row.id,input:o,expected:independent,code:row.result.code,steps:row.history.events})
      }
    }
  }
  // The simulator only accepts in-limit inputs. This one direct call
  // checks how a proposed second purchase over the limit is handled.
  if(!only||only===group.length+1){
    const input=Object.freeze({state:'second',first:18000,next:20001,limit:20000,maxReplacement:20000})
    const action=policy(input)
    if(!['buy','wait'].includes(action)) throw Error('Expected buy or wait for the direct second-order check.')
    out.limitProbe=action==='wait'?'pass':'fail'
    if(action!=='wait') failed({index:group.length+1,input,expected:'wait',actual:action,code:'SECOND_ABOVE_LIMIT'})
  }
  return out
}
module.exports={sweep,prices}
if(require.main===module) {
  const [file,seed='12141',only='0',...extra]=process.argv.slice(2)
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

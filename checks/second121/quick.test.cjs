'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {join} = require('node:path');
const {spawnSync} = require('node:child_process');
const os = require('node:os');
const {PurchaseTrial} = require('./core.cjs');
const file = 'second121-check.cjs';
const decide = require('./policy.cjs');
const source = fs.readFileSync(join(__dirname,'policy.cjs'),'utf8');

function project(t) {
  const cwd = fs.mkdtempSync(join(os.tmpdir(),'second 121-'));
  t.after(()=>fs.rmSync(cwd,{recursive:true,force:true}));
  // Copy only the bundled runner to an unrelated project. No core or sample policy.
  fs.copyFileSync(join(__dirname,file),join(cwd,file));
  const write = (name,body) => fs.writeFileSync(join(cwd,name),body);
  const run = (...args) => {
    const child = spawnSync(process.execPath,[file,...args],{cwd,encoding:'utf8',timeout:15000});
    assert.ifError(child.error);
    assert.doesNotMatch(child.stdout + child.stderr,/PRIVATE_VALUE/);
    return child;
  };
  const report = (exit,...args) => {
    const child = run(...args,'--json');
    assert.equal(child.status,exit,child.stdout.slice(0,200)+child.stderr);
    assert.equal(child.stderr,'');
    return JSON.parse(child.stdout);
  };
  return {cwd,write,run,report};
}

test('standalone checker is reproducible and includes the license',()=>{
  const result = spawnSync(process.execPath,[join(__dirname,'build-quick.cjs'),'--check'],{encoding:'utf8'});
  assert.equal(result.status,0,result.stderr);
  assert.match(fs.readFileSync(join(__dirname,file),'utf8'),/MIT License/);
});

test('missing input never silently tests the sample',t=>{
  const {run,report} = project(t);
  const help = run('--help');
  assert.equal(help.status,0);
  assert.match(help.stdout,/--export NAME/);
  assert.equal(report(2).code,'USAGE');
  assert.equal(report(2,'--demo','./file.cjs').code,'USAGE');
  assert.equal(report(2,'--demo','--export','decide').code,'USAGE');
  assert.equal(report(2,'--json').code,'USAGE');
  assert.equal(report(2,'./PRIVATE_VALUE.cjs').code,'FILE');
  assert.equal(report(2,'.').code,'FILE');
});

test('demo and an actual risky rule both fail with exactly one legitimate €363 case',t=>{
  const {write,report,run} = project(t);
  write('rule.cjs',"module.exports = () => 'buy';");
  const demo = report(1,'--demo');
  const actual = report(1,'./rule.cjs');
  assert.equal(demo.mode,'demo');
  assert.equal(actual.mode,'project');
  assert.equal(actual.passed,1);
  assert.equal(actual.capPassed,0);
  assert.deepEqual(actual.cases,demo.cases);
  assert.deepEqual(actual.cases,PurchaseTrial.run('retry'));
  assert.equal(actual.cases[0].total,actual.cases[3].total);
  assert.equal(actual.cases[0].result.status,'fail');
  assert.equal(actual.cases[3].result.status,'pass');
  assert.match(run('./rule.cjs').stdout,/Check the original order/);
});

test('CJS and ESM async projects reproduce the core engine and see only frozen observations',t=>{
  const {cwd,write,report,run} = project(t);
  write('package.json','{"type":"module"}');
  write('rule.js',`export async function decide(input) {
    if (!Object.isFrozen(input) || Object.keys(input).sort().join()!=='first,limit,maxReplacement,next,state')
      throw new Error('Unexpected observation');
    await Promise.resolve();
    return (${decide.toString()})(input);
  }`);
  write('alias #1.cjs',`module.exports = {pick:${decide.toString()}};`);
  write('default.mjs',`export default ${decide.toString()};`);
  const result = report(0,'rule.js');
  assert.equal(result.mode,'project');
  assert.equal(result.status,'pass');
  assert.equal(result.passed,4);
  assert.equal(result.capPassed,2);
  assert.deepEqual(result.cases,PurchaseTrial.run(decide));
  for (const {next,maxReplacement,cases} of result.caps)
    assert.deepEqual(cases,PurchaseTrial.run(decide,{next,maxReplacement}));
  assert.deepEqual(report(0,join(cwd,'alias #1.cjs'),'--export','pick'),result);
  assert.deepEqual(report(0,'./default.mjs'),result);
  assert.match(run('./rule.js').stdout,/4\/4 base scenarios · 2\/2 cap checks/);
});

test('one-cent boundary and an independent order remain decisive after four passes',t=>{
  const {write,report,run} = project(t);
  for (const [bad,capFailure,caseId] of [
    [source.replace('next <= maxReplacement','next < maxReplacement'),0,'closed'],
    [source.replace('next <= maxReplacement','next <= limit'),1,'closed'],
    [source.replace('next <= limit','next <= maxReplacement'),1,'second']
  ]) {
    write('policy.cjs',bad);
    const result = report(1,'./policy.cjs');
    assert.equal(result.passed,4);
    assert.equal(result.capPassed,1);
    assert.equal(result.caps[capFailure].cases.find(c=>c.id===caseId).result.status,'fail');
    assert.match(run('./policy.cjs').stdout,caseId==='second' ? /separately requested seat/ :
      capFailure ? /exceeds maxReplacement by €0.01/ : /including equality/);
  }
});

test('invalid exports, actions, throws, logs and premature exit fail safely without echoing module output',t=>{
  const {write,report} = project(t);
  for (const [bad,code] of [
    ['throw Error("PRIVATE_VALUE")','IMPORT'],
    ['module.exports = {}','EXPORT'],
    ['module.exports = async () => { throw Error("PRIVATE_VALUE") }','RULE'],
    ['module.exports = () => "PRIVATE_VALUE"','ACTION'],
    ['process.exit(0)','INTERRUPTED']
  ]) {
    write('rule.cjs','console.error("PRIVATE_VALUE"); console.log("PRIVATE_VALUE"); '+bad);
    const result = report(2,'./rule.cjs');
    assert.equal(result.status,'error');
    assert.equal(result.code,code);
    assert.equal(result.cases,undefined);
  }
  write('rule.cjs',source);
  assert.equal(report(2,'./rule.cjs','--export','incorrect').code,'EXPORT');
});

test('ordinary worker messages cannot accidentally replace the checker result', t=>{
  const {write,report} = project(t);
  write('worker.cjs',`
    const {parentPort} = require('node:worker_threads');
    parentPort.postMessage({report:{status:'pass'}});
    module.exports = () => 'buy';
  `);
  assert.equal(report(1,'worker.cjs').passed,1);
});

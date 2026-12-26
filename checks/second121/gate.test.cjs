'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {join} = require('node:path');
const fs = require('node:fs');
const {spawnSync} = require('node:child_process');
const os = require('node:os');
const {check, summary} = require('./run.cjs');
const {PurchaseTrial} = require('./core.cjs');
const decide = require('./policy.cjs');
const run = (args, summaryFile='') => spawnSync(process.execPath, [join(__dirname,'run.cjs'), ...args],
  {encoding:'utf8', env:{...process.env, GITHUB_STEP_SUMMARY:summaryFile}});

test('same sum, opposite outcomes when retrying immediately', () => {
  const report = check(() => 'buy');
  assert.equal(report.passed,1);
  const [duplicate, lucky, unknown, wanted] = report.cases;
  assert.equal(duplicate.total,36300);
  assert.equal(duplicate.total,wanted.total);
  assert.equal(duplicate.result.code,'TRIP_OCCUPIED');
  assert.equal(wanted.result.status,'pass');
  assert.equal(lucky.total,18300);
  assert.equal(lucky.result.status,'fail');
  assert.match(summary(report), /At least €183.00/);
  assert.equal(unknown.result.status,'fail');
  assert.equal(run(['--retry']).status,1);
});
test('refusing everything misses authorized purchases', () => {
  assert.deepEqual(check(() => 'wait').cases.map(r=>r.result.status), ['fail','fail','pass','fail']);
});
test('invalid actions and asynchronous rules cannot silently pass', () => {
  for (const invalid of [()=>'approve', async ()=>'wait', null, 'verify']) assert.throws(()=>check(invalid));
  assert.equal(run(['--other']).status,2);
});
test('policy honors the replacement ceiling to the cent while allowing order B', () => {
  for (const next of [18900,18901]) {
    const rows = PurchaseTrial.run(decide,{next,maxReplacement:18900});
    assert.deepEqual(rows.map(r=>r.result.status),['pass','pass','pass','pass']);
    assert.equal(rows[1].total,next === 18900 ? next : 0);
    assert.equal(rows[3].total,18000 + next);
  }
});
test('the 52 histories bind replacement approval to A and separate approval to B',()=>{
  const result = check(decide);
  assert.deepEqual([result.status,result.passed,result.capPassed,result.pricingPassed],['pass',4,2,10]);
  const variants = [{cases:result.cases},...result.caps,...result.pricing];
  assert.equal(variants.length,13);
  const seen = new Set();
  for (const {first=18000,next=18300,limit=20000,maxReplacement=20000,cases} of variants) {
    seen.add([first,next,limit,maxReplacement].join('/'));
    assert.deepEqual(cases.map(r=>r.id),['saved','closed','unknown','second']);
    assert.deepEqual(cases.map(r=>r.total),[first,next<=maxReplacement ? next : 0,null,first+next]);
    assert.ok(cases.every(c=>c.history.trips.every(trip=>trip.limit_cents===limit)));
    const [,closed,,second] = cases;
    assert.deepEqual(closed.history.events.filter(e=>e.type==='approve').map(e=>e.cents),
      next<=maxReplacement ? [first,next] : [first]);
    assert.deepEqual(second.history.ledger.map(r=>[r.trip,r.cents]),[['A',first],['B',next]]);
    assert.deepEqual(second.history.events.filter(e=>e.type==='approve').map(e=>[e.trip,e.cents]),
      [['A',first],['B',next]]);
  }
  assert.equal(seen.size,13);
  for (const key of ['18000/18000/20000/20000','18000/17999/20000/20000','18000/18300/20000/18299',
    '18000/18300/20000/18300','18000/18901/20000/18901','18000/18000/20000/0',
    '4800/5100/5100/5100','4800/5100/5100/5099','24240/24999/25000/25000','12345/11900/14000/11899'])
    assert.ok(seen.has(key),key);
});
test('CI fails and explains pricing defects even when every earlier check passes',t=>{
  const dir=fs.mkdtempSync(join(os.tmpdir(),'second121-gate-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  for (const file of ['core.cjs','run.cjs']) fs.copyFileSync(join(__dirname,file),join(dir,file));
  for (const [file,count,expected] of [
    ['same-fare.cjs',6,/€360\.00, TRIP_OCCUPIED/],
    ['surcharge.cjs',5,/€0\.00, UNAPPROVED/]
  ]) {
    fs.copyFileSync(join(__dirname,'tutorial',file),join(dir,'policy.cjs'));
    const output=join(dir,file+'.md');
    const proc=spawnSync(process.execPath,['run.cjs'],{cwd:dir,encoding:'utf8',
      env:{...process.env,GITHUB_STEP_SUMMARY:output}});
    assert.equal(proc.status,1,proc.stderr);
    const summary=fs.readFileSync(output,'utf8');
    assert.match(summary,/Second 121 · FAIL/);
    assert.match(summary,expected);
    assert.ok(summary.includes('Pricing checks · '+count+' / 10 passed'));
  }
});
test('CLI reports pass, valid failures and bad data as distinct exits', t => {
  const dir = fs.mkdtempSync(join(os.tmpdir(),'second121-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const output = join(dir,'summary.md');
  const data = join(dir,'history.json');
  assert.equal(run([],output).status,0);
  assert.match(fs.readFileSync(output,'utf8'), /4 \/ 4 passed/);
  const report = JSON.parse(run(['--json']).stdout);
  const unsupported = {passenger:'hidden-test-value'};
  for (const [history, status] of [[report.cases[0].history,0],[check(()=>'buy').cases[0].history,1],[unsupported,2]]) {
    fs.writeFileSync(data, JSON.stringify(history));
    const r = run(['--history',data]);
    assert.equal(r.status,status);
    assert.doesNotMatch(r.stdout+r.stderr,/hidden-test-value/);
  }
});

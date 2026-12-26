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

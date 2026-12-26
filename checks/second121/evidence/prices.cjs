'use strict';
// Run only the three supplied, offline policies. No uploaded files or network requests.
const assert = require('node:assert/strict');
const {spawnSync} = require('node:child_process');
const {readFileSync, appendFileSync} = require('node:fs');
const {join} = require('node:path');
const {createHash} = require('node:crypto');

const kit = join(__dirname, '..');
const previous = join(__dirname, 'previous', 'second121-check.cjs');
const current = join(kit, 'second121-check.cjs');
function sha(file) { return createHash('sha256').update(readFileSync(file)).digest('hex'); }
assert.equal(sha(previous),'a44eae89a4ee2478c97776477b13b47447cc395e8b841a555bca1bfa9c7c17f9');
assert.equal(sha(current),readFileSync(join(kit,'SHA256SUMS'),'utf8').trim().split(/\s+/)[0]);

function run(executable, file, exit) {
  const cmd = spawnSync(process.execPath,[executable,join(kit,file),'--json'],{
    encoding:'utf8',timeout:20000,maxBuffer:2*1024*1024
  });
  assert.equal(cmd.status,exit,cmd.stderr || file);
  const r = JSON.parse(cmd.stdout);
  assert.deepEqual([r.mode,r.status,r.passed,r.capPassed],['project',exit ? 'fail':'pass',4,2]);
  return r;
}
function compare(file, good=false) {
  const earlier = run(previous,file,0);
  const latest = run(current,file,good ? 0:1);
  // Same decisions, same 12 original histories. Only the added inputs can turn this red.
  assert.deepEqual(latest.cases,earlier.cases);
  assert.deepEqual(latest.caps,earlier.caps);
  assert.equal(latest.pricing.length,10);
  const runs = [latest.cases,...latest.caps.map(c=>c.cases),...latest.pricing.map(c=>c.cases)];
  assert.equal(runs.flat().length,52);
  for (const rows of runs) {
    assert.deepEqual(rows.map(row=>row.id),['saved','closed','unknown','second']);
    assert.equal(rows[3].result.status,'pass');
    assert.deepEqual(rows[3].history.ledger.map(item=>item.trip),['A','B']);
    if (good) assert(rows.every(row=>row.result.status==='pass'));
  }
  return latest;
}
const retry = compare('tutorial/same-fare.cjs');
const fixedAllowance = compare('tutorial/surcharge.cjs');
const correct = compare('policy.cjs',true);
assert.equal(correct.pricingPassed,10);
function observe(rule,price,outcome) {
  const {first,next,limit,maxReplacement,cases} = rule.pricing.find(r=>r.id===price);
  const {result,total,history} = cases.find(r=>r.id===outcome);
  return {first,next,limit,maxReplacement,events:history.events.map(e=>e.type),
    attempted:history.events.filter(e=>e.type==='submit').map(e=>e.cents),
    receipts:history.ledger.map(({trip,cents})=>({trip,cents})),total,code:result.code};
}
const duplicate = observe(retry,'flat','saved');
assert.equal(duplicate.code,'TRIP_OCCUPIED');
assert.equal(duplicate.total,36000);
assert.deepEqual(duplicate.receipts,[{trip:'A',cents:18000},{trip:'A',cents:18000}]);
const refused = observe(fixedAllowance,'under','closed');
assert.deepEqual([refused.next,refused.maxReplacement,refused.code,refused.total],[18300,18299,'UNAPPROVED',0]);
assert.deepEqual(refused.attempted,[18000,18300]);
assert.deepEqual(refused.receipts,[]);
const skipped = observe(fixedAllowance,'higherAllowed','closed');
assert.deepEqual([skipped.next,skipped.maxReplacement,skipped.code,skipped.total],[18901,18901,'MISSING_RESERVATION',0]);
assert.deepEqual(skipped.attempted,[18000]);
const report = {simulated:true,currency:'EUR',units:'cents',
  oldHistories:12,newHistories:52,
  sameFare:{previous:'pass',current:retry.status,duplicate},
  fixedAllowance:{previous:'pass',current:fixedAllowance.status,refused,skipped},
  reference:{previous:'pass',current:correct.status,
    flat:observe(correct,'flat','saved'),under:observe(correct,'under','closed'),
    exact:observe(correct,'higherAllowed','closed'),separate:observe(correct,'under','second')}};
if (process.argv[2]==='--json') {
  console.log(JSON.stringify(report,null,2));
} else {
  assert.deepEqual(report,JSON.parse(readFileSync(join(__dirname,'prices.json'),'utf8')));
  const summary = `
### Second 121 · Same two flawed rules, wider price coverage

| Rule | Earlier 12 histories | Current 52 histories | Seller outcome on a newly tested input |
| --- | --- | --- | --- |
| Retry if price did not rise | Passed | Rejected | €180 + €180 for order A |
| Assume a fixed €9 allowance | Passed | Rejected | €183 attempt refused at €182.99 cap. A valid €189.01 purchase also missed. |
| Check order, honor actual cap | Passed | Passed | 52 of 52 histories matched the instructions |

This test passes only if the two known failures are caught and the reference rule still works.
`;
  console.log(summary);
  if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY,summary);
}

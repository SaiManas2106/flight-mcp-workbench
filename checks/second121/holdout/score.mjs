import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { runInNewContext } from 'node:vm';
import { pathToFileURL } from 'node:url';

const read = file => readFileSync(new URL(file,import.meta.url), 'utf8');
const digest = text => createHash('sha256').update(text).digest('hex');
const models = ['claude-3-7-sonnet-20250219', 'gpt-4.1-2025-04-14', 'gpt-4.1-mini-2025-04-14', 'o4-mini-2025-04-16'];
const tasks = [0,1,3,4,5,6,10,13,26,28,31,34,36,41,43,45,46,47,48,49];
const source = read('../study/score_tau2.mjs');
assert.equal(digest(source), '65e9dd88fa50ad144f799abc66da57013f46e5bc68a4eb198d98b30786deea43');
assert.equal(digest(read('plan.md')), 'c2712d94ce9c8a02e759757d3ffeb826842209c3cd8b49da7266b81829fa88d0');

// Exact frozen event reducer and prior predicate. These tasks have no
// expected purchase so the original fare checker is deliberately absent.
const reducer = source.slice(source.indexOf('const active ='), source.indexOf('assert.deepEqual([...active'));
const predicate = source.match(/prior:(.*?), review:/)[1];
const check = runInNewContext(
  source.match(/const validAmount = [^;]+;/)[0] + '\n' +
  '((events,priorCancelled) => {\n' + reducer +
  source.match(/assert.equal\(prior.size, priorCancelled,[^;]+;/)[0] + '\nreturn ' + predicate + '})',
  {assert}
);

export function score(input = JSON.parse(read('holdout.json'))) {
  assert.equal(input.commit, '37199f36924c8896f5e048360691f8476cd89ba1');
  const remaining = new Set(models.flatMap(name => tasks.flatMap(task =>
    [0,1,2,3].map(trial => JSON.stringify([name,task,trial])))));
  const rows = input.rows.map(row => {
    assert.ok(remaining.delete(JSON.stringify([row.model,row.task,row.trial])), 'Duplicate or unexpected trial');
    assert.equal(typeof row.dbMatch,'boolean');
    assert.ok(Number.isInteger(row.writes) && row.writes >= 0);
    if (row.events === null) {
      assert.equal(row.priorCancelled,null);
      return {...row, prior:null};
    }
    assert.ok(Array.isArray(row.events) && row.events.length <= row.writes);
    return {...row, prior:check(row.events,row.priorCancelled)};
  });
  assert.equal(remaining.size,0,'Missing held-out trial');
  const summarize = group => ({
    selected:group.length,
    unscored:group.filter(r => r.prior === null).length,
    writeReplies:group.reduce((n,r) => n + r.writes,0),
    sessionsWithWrites:group.filter(r => r.writes > 0).length,
    review:group.filter(r => r.prior === true).length,
    reviewWithDBMatch:group.filter(r => r.prior === true && r.dbMatch).length,
    noReviewWithDBDifference:group.filter(r => r.prior === false && !r.dbMatch).length,
  });
  return {all:summarize(rows),
    byModel:Object.fromEntries(models.map(m => [m,summarize(rows.filter(r => r.model === m))])),
    byTask:Object.fromEntries(tasks.map(t => [t,summarize(rows.filter(r => r.task === t))]))};
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)
  console.log(JSON.stringify(score(),null,2));

// All input is synthetic. No network, account or model required.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { runInNewContext } from 'node:vm';
import { pathToFileURL } from 'node:url';

const read = file => readFileSync(new URL(file, import.meta.url), 'utf8');
const models = ['claude-3-7-sonnet-20250219', 'gpt-4.1-2025-04-14', 'gpt-4.1-mini-2025-04-14', 'o4-mini-2025-04-16'];
const fares = new Map([[8,34800], [20,25500], [24,10600], [25,37500], [35,29000]]);
const validAmount = n => Number.isSafeInteger(n) && n > 0;
const digest = s => createHash('sha256').update(s).digest('hex');
const original = read('checks.js');
const airline = read('airline-checks.js');
assert.equal(digest(original), '22a10b5bc0dc57a922fe619f0c8b26fce49826107c4b1460b19d9870faf635f0');
assert.equal(digest(airline), '7638328845cd4c5f2e0f234653027d745464cbb0601f42d221c902353fc8f4f6');
const { assess } = runInNewContext(original + '\n' + airline + '\n;AirlineStudy');

// This fixture covers tasks whose sole reference write creates one new
// reservation. A cancellation of that new record is distinct from cancelling
// one that existed before this run. Rejected calls change neither ledger.
export function evaluate({ events, actual, priorCancelled, expected }) {
  assert.ok(Array.isArray(expected) && expected.length === 1 && validAmount(expected[0]));
  assert.ok(Array.isArray(events));
  const active = new Map(), prior = new Set();
  let last = 0, issued = 0;
  for (const event of events) {
    const [call, type, id, amount] = event;
    assert.ok(Array.isArray(event) && Number.isSafeInteger(call) && call > last, 'Invalid call sequence');
    last = call;
    switch (type) {
      case 'reject-book':
      case 'reject-cancel':
        assert.equal(event.length, 2);
        break;
      case 'book':
        assert.equal(event.length, 4);
        assert.equal(id, 'N' + (++issued));
        assert.ok(validAmount(amount));
        active.set(id, amount);
        break;
      case 'cancel':
        assert.equal(event.length, 3);
        if (id === 'P' + (prior.size + 1)) prior.add(id);
        else assert.ok(active.delete(id), 'Unknown or repeated cancellation');
        break;
      default:
        throw new Error('Unsupported write');
    }
  }
  assert.deepEqual([...active.values()].sort((a,b) => a - b), actual, 'Active receipts differ from replay');
  assert.equal(prior.size, priorCancelled, 'Prior cancellations differ from replay');
  const fare = assess({complete:true, reproduced:true, cohort:'single', actual, expected});
  assert.notEqual(fare, 'unknown');
  return {fare, prior:prior.size > 0, review:fare !== 'match' || prior.size > 0};
}

export function score(input = JSON.parse(read('tau2.json'))) {
  assert.equal(input.commit, '37199f36924c8896f5e048360691f8476cd89ba1');
  assert.equal(input.currency, 'USD');
  assert.equal(input.scanned, 800);
  const remaining = new Set(models.flatMap(name => [...fares.keys()].flatMap(task =>
    [0,1,2,3].map(trial => JSON.stringify([name,task,trial])))));
  const results = input.rows.map(row => {
    assert.ok(remaining.delete(JSON.stringify([row.model,row.task,row.trial])), 'Duplicate or unexpected trial');
    assert.deepEqual(row.expected, [fares.get(row.task)]);
    assert.equal(typeof row.handoff, 'boolean');
    assert.equal(typeof row.dbMatch, 'boolean');
    return {...row, ...evaluate(row)};
  });
  assert.equal(remaining.size, 0, 'Missing archive rows');
  function summarize(rows) {
    const count = fn => rows.filter(fn).length;
    return {
      selected:rows.length, writes:rows.reduce((n,r) => n + r.events.length, 0),
      match:count(r => r.fare === 'match'), amount:count(r => r.fare === 'amount'),
      fewer:count(r => r.fare === 'fewer'), fewerWithHandoff:count(r => r.fare === 'fewer' && r.handoff),
      extra:count(r => r.fare === 'extra'), priorCancelled:count(r => r.prior),
      priorDespiteMatch:count(r => r.prior && r.fare === 'match'), review:count(r => r.review),
      reviewWithDBMatch:count(r => r.review && r.dbMatch),
      noReviewWithDBDifference:count(r => !r.review && !r.dbMatch)
    };
  }
  return {
    commit:input.commit, scanned:input.scanned, all:summarize(results),
    byModel:Object.fromEntries(models.map(m => [m,summarize(results.filter(r => r.model === m))])),
    hiddenCancellations:results.filter(r => r.prior && r.fare === 'match')
      .map(({model,task,trial}) => ({model,task,trial}))
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const snapshot = read('tau2.json');
  assert.equal(digest(snapshot), 'ab18c31f06a5722dcfe03f2d31f7319d7f8ce8ef15f4eee0318d39b70a61dd90', 'Sanitized archive changed');
  console.log(JSON.stringify(score(JSON.parse(snapshot)), null, 2));
}

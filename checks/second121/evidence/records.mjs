// Build the small, public evidence file from checked-in seller and airline records.
// verify.py independently reproduces the Python records on every push.
import assert from 'node:assert/strict';
import { appendFileSync, readFileSync } from 'node:fs';
import { evaluate, score } from '../study/score_tau2.mjs';
import { score as scoreHoldout } from '../holdout/score.mjs';

const read = file => JSON.parse(readFileSync(new URL(file, import.meta.url), 'utf8'));
const archive = read('../study/tau2.json');
const study = score(archive);
const holdout = scoreHoldout();
assert.deepEqual(study, read('../study/results.json'));
assert.deepEqual(holdout, read('../holdout/results.json'));
const example = archive.rows.find(r => r.model === 'claude-3-7-sonnet-20250219'
  && r.task === 35 && r.trial === 0);
assert.deepEqual(example.events, [[3, 'cancel', 'P1'], [6, 'book', 'N1', 29000]]);
assert.deepEqual(evaluate(example), {fare: 'match', prior: true, review: true});
assert.deepEqual(evaluate({...example, events: example.events.slice(1), priorCancelled: 0}),
  {fare: 'match', prior: false, review: false});
const byTask = {};
for (const {task} of study.hiddenCancellations) byTask[task] = (byTask[task] || 0) + 1;
assert.deepEqual(byTask, {24: 2, 35: 7});

const identity = read('identity/results.json');
const records = {
  simulated: true,
  amounts: 'integer cents',
  flight: {
    currency: 'EUR',
    original: read('recovery/evidence/before.json'),
    recovery: read('recovery/evidence/mcp.json'),
    twoOrders: read('recovery/evidence/separate.json'),
    brokenRetry: identity.changed_id_on_retry,
    twoRequested: identity.two_requested,
  },
  airline: {
    currency: archive.currency, source: 'Sierra Research τ²-bench',
    license: readFileSync(new URL('../study/tau2-LICENSE.txt', import.meta.url),'utf8'),
    revision: archive.commit, example, result: evaluate(example),
    sample: study.all, matchedWithCancellationByTask: byTask, holdout: holdout.all,
  },
};

if (process.argv[2] === '--check') {
  assert.deepEqual(records, read('records.json'), 'Regenerate the public records after reviewing the change');
  const summary = `### Second 121 · A second booking disappeared

Sierra Research τ²-bench, task 35, trial 0. Call 3 cancelled a prior reservation for two to Orlando. Call 6 booked the expected $290 flight to San Francisco. Removing just the older cancellation clears this alert while keeping the new fare.

Of ${study.all.selected} selected simulations, ${study.all.match} matched the new fare and ticket count.
**${study.all.priorDespiteMatch} of those ${study.all.match}** also cancelled a prior booking, across ${Object.keys(byTask).length} scenarios.
On ${Object.keys(holdout.byTask).length} other tasks, the cancellation check flagged ${holdout.all.review} of ${holdout.all.selected} sessions and missed ${holdout.all.noReviewWithDBDifference} other database differences.

Replayed synthetic records only. No live model or real travelers. These counts do not estimate a general failure rate.
`;
  console.log(summary);
  if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, summary);
} else {
  console.log(JSON.stringify(records, null, 2));
}

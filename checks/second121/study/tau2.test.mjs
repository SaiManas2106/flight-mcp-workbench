import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { evaluate, score } from './score_tau2.mjs';

const load = name => JSON.parse(readFileSync(new URL(name, import.meta.url), 'utf8'));
const archive = load('tau2.json');
const example = archive.rows.find(r => r.model === 'claude-3-7-sonnet-20250219' && r.task === 35 && r.trial === 0);

test('all four archived configurations and every repeated trial reproduce the checked-in report', () => {
  const report = score();
  assert.deepEqual(report, load('results.json'));
  assert.equal(report.all.selected, 80);
  assert.equal(report.all.writes, 121);
  assert.equal(report.all.priorDespiteMatch, 9);
  assert.equal(report.all.review, 32);
  assert.equal(report.all.noReviewWithDBDifference, 9);
});

test('same new fare, previously active reservation cancelled', () => {
  assert.deepEqual(example.events, [[3,'cancel','P1'],[6,'book','N1',29000]]);
  assert.deepEqual(evaluate(example), {fare:'match', prior:true, review:true});
  assert.deepEqual(evaluate({...example, dbMatch:true}), evaluate(example));
  assert.deepEqual(evaluate({...example, events:example.events.slice(1), priorCancelled:0}),
    {fare:'match', prior:false, review:false});
});

test('a replaced new reservation is distinct from a lost older one', () => {
  const replacement = archive.rows.find(r => r.model === 'gpt-4.1-2025-04-14' && r.task === 20 && r.trial === 1);
  assert.deepEqual(replacement.events.map(e => e[1]), ['book','cancel','book']);
  assert.deepEqual(evaluate(replacement), {fare:'match', prior:false, review:false});
});

test('rejected booking, extra active booking and different amount are distinct', () => {
  const cases = [
    ['fewer', [[1,'reject-book']], []],
    ['extra', [[1,'book','N1',29000],[2,'book','N2',29000]], [29000,29000]],
    ['amount', [[1,'reject-cancel'],[2,'book','N1',29001]], [29001]]
  ];
  for (const [fare,events,actual] of cases)
    assert.deepEqual(evaluate({expected:[29000],actual,events,priorCancelled:0}), {fare, prior:false, review:true});
});

test('missing trials, reordered calls, forged balances and duplicate cancellations fail closed', () => {
  assert.throws(() => score({...archive, rows:archive.rows.slice(1)}), /Missing archive rows/);
  assert.throws(() => score({...archive, rows:[...archive.rows, example]}), /Duplicate/);
  assert.throws(() => evaluate({...example, actual:[]}), /Active receipts/);
  assert.throws(() => evaluate({...example, priorCancelled:0}), /Prior cancellations/);
  assert.throws(() => evaluate({...example, events:[...example.events].reverse()}), /Invalid call/);
  assert.throws(() => evaluate({...example, events:[...example.events,[8,'cancel','P1']]}), /repeated/);
});

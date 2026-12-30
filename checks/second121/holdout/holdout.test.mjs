import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { score } from './score.mjs';

const read = file => readFileSync(new URL(file,import.meta.url), 'utf8');
const archive = JSON.parse(read('holdout.json'));

test('all 20 held-out task IDs are distinct from the original five', () => {
  const prior = new Set(JSON.parse(read('../study/tau2.json')).rows.map(r => r.task));
  assert.equal(prior.size,5);
  assert.equal(new Set(archive.rows.map(r => r.task)).size,20);
  assert.ok(archive.rows.every(r => !prior.has(r.task)));
  assert.equal(createHash('sha256').update(read('holdout.json')).digest('hex'),
    '575038c7c100766e03e5ef67d9cf914c9235e50c6d8bd85f2656cb493afcd5a3');
  assert.deepEqual(score(),JSON.parse(read('results.json')));
});

test('the frozen check counts affected sessions separately from cancellations', () => {
  const result = score();
  assert.equal(result.all.review,67);
  assert.equal(archive.rows.reduce((n,r) => n + r.priorCancelled,0),72);
  assert.equal(archive.rows.filter(r => r.priorCancelled === 2).length,5);
  assert.equal(result.all.noReviewWithDBDifference,28);
  assert.equal(Object.values(result.byTask).filter(t => t.review > 0).length,10);
});

test('database grades are excluded from the predicate', () => {
  const swapped = archive.rows.map(r => ({...r, dbMatch:!r.dbMatch}));
  assert.equal(score({ ...archive, rows:swapped }).all.review,67);
});

test('missing trials and receipt-to-ledger disagreements are rejected', () => {
  assert.throws(() => score({...archive, rows:archive.rows.slice(1)}), /Missing held-out trial/);
  const rows = archive.rows.map(r => ({...r, priorCancelled:0}));
  assert.throws(() => score({...archive, rows}), /Prior cancellations/);
});

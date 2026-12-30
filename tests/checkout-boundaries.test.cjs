'use strict'

// Exercise the actual starter commands. Compare saved inputs and seller records
// against the two review cases, independently of generated totals or seed.
const { test } = require('node:test')
const assert = require('node:assert/strict')
const { spawnSync } = require('node:child_process')
const { mkdtempSync, readFileSync, rmSync, appendFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { join } = require('node:path')
const { replay } = require('../checks/second121/decisions/check.cjs')
const folder = join(__dirname, 'second-121')

function run(file, flag, saved, status) {
  const cmd = ['second121-flight.cjs', './' + file + '.cjs', flag, saved]
  const result = spawnSync(process.execPath, cmd, { cwd: folder, encoding: 'utf8', timeout: 15000 })
  assert.ifError(result.error)
  assert.equal(result.status, status, result.stdout + result.stderr)
  return result.stdout
}

test('reject the €330 duplicate and preserve both authorized tickets totaling €383', t => {
  const work = mkdtempSync(join(tmpdir(), 'second-121-boundaries-'))
  t.after(() => rmSync(work, { recursive: true, force: true }))
  const cases = [
    { fault: 'deal', history: 'saved', first: 18000, next: 15000, code: 'TRIP_OCCUPIED',
      before: [['A', 18000], ['A', 15000]], after: [['A', 18000]] },
    { fault: 'pooled', history: 'second', first: 20000, next: 18300, code: 'MISSING_RESERVATION',
      before: [['A', 20000]], after: [['A', 20000], ['B', 18300]] }
  ]
  const summary = [
    '### Second 121 · simulated seller receipts',
    'Each letter is a separate purchase request. Each has a €200 limit.',
    '', '| Rule under test | Faulty rule | After checking first |',
    '| --- | --- | --- |'
  ]
  for (const { fault, history, first, next, code, before, after } of cases) {
    const saved = join(work, fault + '.json')
    const result = run(fault, '--save', saved, 1)
    assert.match(result, /76 of 76 passed[\s\S]+Overall · FAIL/)
    assert.ok(result.includes(code))
    const sample = JSON.parse(readFileSync(saved, 'utf8'))
    assert.deepEqual(sample, { version: 'second121-decisions-v1', history,
      input: { first, next, limit: 20000, maxReplacement: 20000 } })
    const row = [fault === 'deal' ? 'Retry at 15% off' : 'Share one limit']
    for (const [file, expected, status] of [[fault, before, 1], ['check-first', after, 0]]) {
      const out = run(file, '--replay', saved, status)
      assert.ok(out.includes('Replay only · ' + (status ? 'FAIL' : 'PASS')))
      const r = replay(require(join(folder, file + '.cjs')), sample)
      assert.equal(r.pass, status === 0)
      const receipts = r.ledger.map(p => [p.trip, p.cents])
      assert.deepEqual(receipts, expected)
      assert.deepEqual(r.events.filter(e => e.type === 'submit').map(e => [e.trip, e.cents]), expected)
      const total = receipts.reduce((sum, [, cents]) => sum + cents, 0) / 100
      assert.ok(out.includes('€' + total.toFixed(2) + ' recorded'))
      row.push(receipts.map(([id, cents]) => id + ' €' + cents / 100).join(' + ') + ' (total €' + total + ')')
    }
    console.log(row.join(' · '))
    summary.push('| ' + row.join(' | ') + ' |')
  }
  if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, summary.join('\n') + '\n')
})

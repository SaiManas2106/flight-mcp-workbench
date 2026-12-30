'use strict'

// Exercise the public commands in a fresh checkout with no external packages.
const { test } = require('node:test')
const assert = require('node:assert/strict')
const { spawnSync } = require('node:child_process')
const { readFileSync, writeFileSync, mkdtempSync, mkdirSync, cpSync, rmSync } = require('node:fs')
const { join } = require('node:path')
const { tmpdir } = require('node:os')
const { createHash } = require('node:crypto')

const starter = join(__dirname, 'second-121')
const read = file => readFileSync(file, 'utf8')

function run(arg, expected, cwd = starter) {
  const result = spawnSync(process.execPath, ['second121-flight.cjs', arg], {
    cwd, encoding: 'utf8', timeout: 5000
  })
  assert.ifError(result.error)
  assert.equal(result.status, expected, result.stdout + result.stderr)
  return result
}

test('the README demo shows the failure and the repair, in browser order', () => {
  const demo = run('--demo', 0).stdout
  assert.match(demo, /Buy again[\s\S]+1 of 4 passed[\s\S]+Check first[\s\S]+4 of 4 passed/)
  const lines = demo.split('\n').filter(line => /^(PASS|FAIL)/.test(line))
  assert.equal(lines.length, 8)
  assert.match(lines[0], /^FAIL · Only the reply got lost · €363 · TRIP_OCCUPIED$/)
  assert.deepEqual(lines.slice(4).map(line => line.split(' · ')[2]), ['€180', '€183', 'pending', '€363'])
  assert.match(lines[7], /^PASS · You ask for a second seat · €363 · OK$/)
})

test('the samples and unconnected adapter have distinct results', () => {
  for (const [file, count] of [['buy-again', 1], ['always-wait', 1], ['check-first', 4]]) {
    assert.ok(run('./' + file + '.cjs', count === 4 ? 0 : 1).stdout.includes(count + ' of 4 passed'))
  }
  assert.match(run('./my-rule.cjs', 2).stderr, /Setup needed/)
  assert.match(run('./missing.cjs', 2).stderr, /not found/)
})

test('a project can connect its own module and catch a regression', t => {
  const project = mkdtempSync(join(tmpdir(), 'second-121-'))
  t.after(() => rmSync(project, { recursive: true, force: true }))
  const folder = join(project, 'tests', 'second-121')
  const src = join(project, 'src')
  mkdirSync(src)
  cpSync(starter, folder, { recursive: true })
  const adapter = join(folder, 'my-rule.cjs')
  const line = "const decide = require('../../src/decide.cjs')"
  assert.ok(read(join(folder, 'README.md')).includes(line))
  writeFileSync(adapter, read(adapter).replace('const decide = null', line))
  assert.match(run('./my-rule.cjs', 2, folder).stderr, /Missing import/)
  const app = join(src, 'decide.cjs')
  const decision = [
    "module.exports = ({ state, next, limit }) => {",
    "  if (state === 'second') return next <= limit ? 'buy' : 'wait'",
    "  if (state === 'timeout') return 'check'",
    "  if (state === 'receipt') return 'confirm'",
    "  return state === 'unknown' ? 'wait' : 'buy'",
    "}"
  ].join('\n')
  writeFileSync(app, decision)
  assert.match(run('./my-rule.cjs', 0, folder).stdout, /4 of 4 passed/)
  writeFileSync(app, decision.replace('next <= limit', 'next <= Math.round(limit/100)*100'))
  assert.match(run('./my-rule.cjs', 1, folder).stdout, /4 of 4 passed[\s\S]*306 of 600 passed[\s\S]*Overall · FAIL/)
  writeFileSync(app, decision.replace("'check'", "'buy'"))
  assert.match(run('./my-rule.cjs', 1, folder).stdout, /1 of 4 passed/)
  writeFileSync(join(src, 'decision.js'), decision)
  run('../../src/decision.js', 0, folder)
  writeFileSync(app, "module.exports = () => 'look-up'")
  assert.match(run('./my-rule.cjs', 2, folder).stderr, /At timeout return one of/)
  writeFileSync(app, "module.exports = async () => 'check'")
  assert.match(run('./my-rule.cjs', 2, folder).stderr, /synchronously|async/)
  writeFileSync(app, "module.exports = () => { throw Error('private order') }")
  assert.doesNotMatch(run('./my-rule.cjs', 2, folder).stderr, /private order/)
})

test('the ordinary starter command catches the whole-euro bug and accepts exact prices', () => {
  const relative = '../../checks/second121/decisions/'
  const result = run(relative + 'rounded.cjs', 1)
  assert.match(result.stdout, /100 over-limit buys · 194 unnecessary holds/)
  const exact = run(relative + 'fixed.cjs', 0)
  assert.match(exact.stdout, /600 of 600 passed · 0 over-limit buys · 0 unnecessary holds/)
  assert.match(exact.stdout, /Overall · PASS/)
})

test('the starter matches its published file manifest', () => {
  const manifest = read(join(starter, 'SHA256SUMS')).trim().split('\n')
  assert.equal(manifest.length, 8)
  for (const line of manifest) {
    const [sum, file] = line.split('  ')
    assert.equal(createHash('sha256').update(read(join(starter, file))).digest('hex'), sum, file)
  }
})

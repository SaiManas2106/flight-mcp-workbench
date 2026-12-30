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
  const result = spawnSync(process.execPath, ['second121-flight.cjs', ...(Array.isArray(arg)?arg:[arg])], {
    cwd, encoding: 'utf8', timeout: 15000
  })
  assert.ifError(result.error)
  assert.equal(result.status, expected, result.stdout + result.stderr)
  return result
}

test('the README demo shows the failure and the repair, in browser order', () => {
  const demo = run('--demo', 0).stdout
  assert.match(demo, /Buy again[\s\S]+1 of 4 passed[\s\S]+Check first[\s\S]+4 of 4 passed/)
  const lines = demo.split('\n').filter(line => /^(PASS|FAIL)/.test(line))
  assert.equal(lines.length, 20)
  assert.match(demo, /Retry at the same fare[\s\S]*4 of 4 passed[\s\S]*€360.00 recorded[\s\S]*Overall · FAIL[\s\S]*Check first[\s\S]*Overall · PASS/)
  assert.match(demo, /Retry at 15% off[\s\S]*€330\.00 recorded[\s\S]*Share one limit[\s\S]*€200\.00 recorded[\s\S]*Check first[\s\S]*total €383\.00 · PASS/)
  assert.match(lines[0], /^FAIL · Only the reply got lost · €363 · TRIP_OCCUPIED$/)
  assert.deepEqual(lines.slice(16).map(line => line.split(' · ')[2]), ['€180', '€183', 'pending', '€363'])
  assert.match(lines[19], /^PASS · You ask for a second seat · €363 · OK$/)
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
    "module.exports = ({ state, next, limit, maxReplacement }) => {",
    "  if (state === 'second') return next <= limit ? 'buy' : 'wait'",
    "  if (state === 'timeout') return 'check'",
    "  if (state === 'receipt') return 'confirm'",
    "  return state === 'closed' && next <= maxReplacement ? 'buy' : 'wait'",
    "}"
  ].join('\n')
  writeFileSync(app, decision)
  assert.match(run('./my-rule.cjs', 0, folder).stdout, /4 of 4 passed/)
  writeFileSync(app, decision.replace('next <= maxReplacement', 'next <= limit'))
  assert.match(run('./my-rule.cjs', 1, folder).stdout, /4 of 4 passed[\s\S]*600 of 600 passed[\s\S]*UNAPPROVED[\s\S]*Overall · FAIL/)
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
  assert.equal(manifest.length, 11)
  for (const line of manifest) {
    const [sum, file] = line.split('  ')
    assert.equal(createHash('sha256').update(read(join(starter, file))).digest('hex'), sum, file)
  }
})


test('the default command catches 13 published faults and replays each saved case against the repair', t => {
  const cases = mkdtempSync(join(tmpdir(), 'second-121-replay-'))
  t.after(() => rmSync(cases, { recursive: true, force: true }))
  const suite = join(__dirname, '..', 'checks', 'second121', 'decisions')
  const {check} = require(join(suite, 'check.cjs'))
  const rules = join(suite, 'example-rules.cjs')
  const modules = new Map([
    ['same-fare', join(starter, 'same-fare.cjs')],
    ['surcharge', join(__dirname, 'examples', 'surcharge.cjs')],
    ['over-limit', join(__dirname, 'examples', 'over-limit.cjs')],
    ['rounded', join(suite, 'rounded.cjs')]
  ])
  for (const key of Object.keys(require(rules).alternatives)) {
    if (key === 'control') continue
    const file = join(cases, key+'.cjs')
    writeFileSync(file, 'module.exports = require('+JSON.stringify(rules)+').alternatives.'+key)
    modules.set(key, file)
  }
  assert.equal(modules.size, 13)
  const fixed = join(starter, 'check-first.cjs')
  const first = []
  for (const [name, file] of modules) {
    const saved = join(cases, name+'.json')
    const expected = check(require(file), 301226)
    const result = run([file, '--save', saved], 1).stdout
    assert.match(result, /Overall · FAIL/)
    assert.equal(expected.status, 'fail')
    assert.deepEqual(JSON.parse(read(saved)), expected.regression)
    assert.ok(result.includes(expected.code))
    if (/4 of 4 passed/.test(result) && /600 of 600 passed/.test(result)) first.push(name)
    assert.match(run([file, '--replay', saved], 1).stdout, /Replay only · FAIL/)
    assert.match(run([fixed, '--replay', saved], 0).stdout, /Replay only · PASS/)
    if (name==='same-fare') {
      assert.match(result,/€180\.00 \+ €180\.00 = €360\.00 recorded/)
      assert.match(run([fixed, '--replay', saved], 0).stdout,/€180\.00 recorded/)
    }
  }
  assert.equal(first.length, 10)
  const pass = run(fixed, 0).stdout
  assert.match(pass,/76 of 76 passed[\s\S]+10140 of 10140 passed · seed 301226[\s\S]+4441 of 4441 passed[\s\S]+Overall · PASS/)
  assert.match(run([fixed, '--seed', '0'], 0).stdout,/seed 0\b/)
})

test('incomplete setup or invalid replay never earns a pass or overwrites a file', t => {
  const folder = mkdtempSync(join(tmpdir(), 'second-121-invalid-'))
  t.after(() => rmSync(folder, {recursive:true, force:true}))
  const existing = join(folder, 'existing.json')
  writeFileSync(existing, '{"wrong":1}')
  for (const flags of [['--replay',existing],['--save',existing],['--seed','-1'],['--seed','4294967296'],
                        ['--replay',existing,'--seed','42'],['--seed','0','--seed','12'],['--save']]) {
    const result=run(['./same-fare.cjs',...flags],2)
    assert.doesNotMatch(result.stdout,/Overall · PASS/)
  }
  assert.equal(read(existing),'{"wrong":1}')
})

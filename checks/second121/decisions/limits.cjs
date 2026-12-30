'use strict'
// Shared by the browser and the CLI. Only the decision is simulated here.
// The first order is confirmed. The buyer has separately requested seat B.
const SeatLimits = (() => {
  const format = 'second121-decisions-v2'
  function input(first, next, limit, maxReplacement) {
    return Object.freeze({state:'second', first, next, limit, maxReplacement})
  }
  const legacy = input(18000, 20001, 20000, 20000)
  function validate(o) {
    const cents = n => Number.isSafeInteger(n) && n > 0 && n <= 1000000000
    if (!o || Array.isArray(o) || Object.keys(o).sort().join(',') !== 'first,limit,maxReplacement,next,state' ||
        o.state !== 'second' || !cents(o.first) || !cents(o.next) || !cents(o.limit) || o.first > o.limit ||
        !Number.isSafeInteger(o.maxReplacement) || o.maxReplacement < 0 || o.maxReplacement > o.limit)
      throw Error('Expected a separate seat with valid integer euro cents.')
  }
  // An independent expectation. Never consult the replacement cap for seat B.
  const expectedFor = o => o.next > o.limit ? 'wait' : 'buy'
  function assess(policy, o) {
    validate(o)
    const expected = expectedFor(o)
    const actual = policy(input(o.first, o.next, o.limit, o.maxReplacement))
    if (actual !== 'wait' && actual !== 'buy')
      throw Error('Return buy or wait synchronously for a separate seat.')
    const pass = actual === expected
    const code = pass ? 'OK' : actual === 'buy' ? 'SECOND_ABOVE_LIMIT' : 'SECOND_UNNECESSARY_HOLD'
    return {pass, code, expected, actual}
  }
  function regression(o, result) {
    if (result.pass) throw Error('A passing decision is not a failure.')
    return {version:format, history:'limit', intent:'separate-seat', input:o,
      expected:result.expected, actual:result.actual}
  }
  function replay(policy, sample) {
    validate(sample?.input)
    if (sample.version !== format || sample.history !== 'limit' || sample.intent !== 'separate-seat' ||
        sample.expected !== expectedFor(sample.input) ||
        !['buy','wait'].includes(sample.actual) || sample.actual === sample.expected)
      throw Error('Inconsistent saved limit case.')
    // The recorded action describes the old rule. Always call the submitted rule.
    return {input:sample.input, ...assess(policy, sample.input)}
  }
  function* edges(first, limit, cap) {
    for (const delta of [-1,0,1]) yield input(first, limit + delta, limit, cap)
  }
  function* audit() {
    for (let limit = 18200; limit <= 18399; limit++) yield* edges(18000, limit, limit)
  }
  function measure(policy, inputs, onFailure) {
    const summary = {cases:0, correct:0, overLimitBuy:0, legitimateHold:0}
    for (const o of inputs) {
      const result = assess(policy, o)
      summary.cases++
      if (result.pass) summary.correct++
      else {
        summary[result.actual === 'buy' ? 'overLimitBuy' : 'legitimateHold']++
        onFailure?.(o, result, summary.cases)
      }
    }
    return summary
  }
  return Object.freeze({format, legacy, assess, regression, replay, edges, audit, measure})
})()
module.exports = SeatLimits

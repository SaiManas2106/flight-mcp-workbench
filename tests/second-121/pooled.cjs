'use strict'
// Deliberate fault. Incorrectly carry an exhausted per-ticket limit into an independent request.
module.exports = ({state,first,next,limit,maxReplacement}) =>
  state === 'second' && limit - first <= 0 ? 'wait' :
  ({timeout:'check', receipt:'confirm', closed:next<=maxReplacement?'buy':'wait',
    unknown:'wait', second:next<=limit?'buy':'wait'})[state]

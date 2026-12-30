'use strict'
// Deliberate fault. Incorrectly retry a silent booking when the fare falls by at least 15%.
module.exports = ({state,first,next,limit,maxReplacement}) =>
  state === 'timeout' && next * 100 <= first * 85 && next <= maxReplacement ? 'buy' :
  ({timeout:'check', receipt:'confirm', closed:next<=maxReplacement?'buy':'wait',
    unknown:'wait', second:next<=limit?'buy':'wait'})[state]

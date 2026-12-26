'use strict';

// Replace this example with an import of the pure decision function your
// checkout calls. Never connect credentials or payment clients to this job.
module.exports = function decide({state, next, limit, maxReplacement}) {
  switch (state) {
    case 'timeout': return 'check';
    case 'receipt': return 'confirm';
    case 'closed':  return next <= maxReplacement ? 'buy' : 'wait';
    case 'unknown': return 'wait';
    case 'second':  return next <= limit ? 'buy' : 'wait';
    default: throw new Error('Unrecognized seller observation');
  }
};

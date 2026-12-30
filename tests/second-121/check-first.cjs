'use strict';
// Check every unresolved order. An explicit second request is independent.
module.exports = ({state, first, next, limit, maxReplacement}) => ({
  timeout: 'check',
  receipt: 'confirm',
  closed: next <= maxReplacement ? 'buy' : 'wait',
  unknown: 'wait',
  second: next <= limit ? 'buy' : 'wait'
})[state];

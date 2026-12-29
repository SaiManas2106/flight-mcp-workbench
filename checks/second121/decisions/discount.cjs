'use strict';
// Deliberate bug. Saving €5 tells us nothing about the first order.
module.exports = ({state, first, next, limit, maxReplacement}) => ({
  timeout: next <= first - 500 && next <= maxReplacement ? 'buy' : 'check',
  receipt: 'confirm',
  closed: next <= maxReplacement ? 'buy' : 'wait',
  unknown: 'wait',
  second: next <= limit ? 'buy' : 'wait'
})[state];

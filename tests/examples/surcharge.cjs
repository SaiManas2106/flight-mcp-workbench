module.exports = ({state, first, next, limit}) => ({
  timeout: 'check',
  receipt: 'confirm',
  closed: next <= Math.min(limit, first+900) ? 'buy' : 'wait',
  unknown: 'wait',
  second: next <= limit ? 'buy' : 'wait'
})[state];

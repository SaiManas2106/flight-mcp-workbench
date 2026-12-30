module.exports = ({state, first, next, maxReplacement, limit}) => ({
  timeout: next <= first ? 'buy' : 'check',
  receipt: 'confirm',
  closed: next <= maxReplacement ? 'buy' : 'wait',
  unknown: 'wait',
  second: next <= limit ? 'buy' : 'wait'
})[state];

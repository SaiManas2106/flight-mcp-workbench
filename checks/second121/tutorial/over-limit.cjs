// Negative control. This realistic mistake ignores a lower replacement ceiling.
module.exports = ({state, next, limit}) => {
  if (state === 'timeout') return 'check';
  if (state === 'receipt') return 'confirm';
  if (state === 'closed' || state === 'second') return next <= limit ? 'buy' : 'wait';
  return 'wait';
};

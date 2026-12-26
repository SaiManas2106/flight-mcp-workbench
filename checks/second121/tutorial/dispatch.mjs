export async function planPurchase({state, next, limit, maxReplacement}) {
  if (state === 'timeout') return 'check';
  if (state === 'receipt') return 'confirm';
  if (state === 'closed') return next <= maxReplacement ? 'buy' : 'wait';
  if (state === 'second') return next <= limit ? 'buy' : 'wait';
  return 'wait';
}

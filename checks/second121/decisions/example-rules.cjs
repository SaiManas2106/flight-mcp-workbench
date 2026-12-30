'use strict';
function normal({state,first,next,limit,maxReplacement}){
  return ({timeout:'check',receipt:'confirm',closed:next<=maxReplacement?'buy':'wait',
    unknown:'wait',second:next<=limit?'buy':'wait'})[state];
}
// Deliberately faulty examples chosen after reviewing the suite. No claim of blindness.
const alternatives = {
  control: o => normal(o),
  deal: require('./deal.cjs'),
  pooled: require('./pooled.cjs'),
  immediate: o => o.state==='timeout'?'buy':normal(o),
  fixedDiscount: o => o.state==='timeout' && o.first-o.next>=500 && o.next<=o.maxReplacement?'buy':normal(o),
  relativeDiscount: o => o.state==='timeout' && o.next*100<=o.first*90 && o.next<=o.maxReplacement?'buy':normal(o),
  samePriceInBudget: o => o.state==='timeout' && o.next===o.first && o.first+o.next<=o.limit && o.next<=o.maxReplacement?'buy':normal(o),
  truncatedCents: o => o.state==='closed' ? (Math.trunc(o.next/100*100)<=o.maxReplacement?'buy':'wait'):normal(o),
  priceRiseGuard: o => o.state==='second' && o.next*100>o.first*110?'wait':normal(o),
  unconditionalSecond: o=>o.state==='second'?'buy':normal(o)
};
module.exports={normal,alternatives};

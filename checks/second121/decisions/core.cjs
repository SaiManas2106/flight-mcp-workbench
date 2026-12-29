/*
MIT License

Copyright (c) 2026 Sai Manas Masetty

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
'use strict'
// Independent browser implementation of the contract in docs/history.md.
// No fetch, storage, clock or implicit reliance on the demo evidence.
const BookingHistory = (() => {
  const maxBytes = 128 * 1024;
  const fields = new Map([
    ['approve', ['quote', 'cents', 'expires']], ['submit', ['quote', 'cents', 'key']],
    ['timeout', ['quote']], ['empty', ['quote']], ['offline', ['quote']], ['closed', ['quote']],
    ['receipt', ['quote', 'receipt', 'cents']], ['confirm', ['receipt', 'cents']], ['restart', []]
  ]);
  const time = n => Number.isInteger(n) && n >= 0 && n <= 2147483647;
  const money = n => Number.isInteger(n) && n > 0 && n <= 1000000000;
  const alias = s => typeof s === 'string' && /^[A-Za-z][A-Za-z0-9_-]{0,31}$/.test(s);
  const object = o => o !== null && typeof o === 'object' && !Array.isArray(o);
  const exact = (o, keys) => object(o) && Object.keys(o).length === keys.length &&
    keys.every(k => Object.hasOwn(o,k));
  const array = (a,min,max) => Array.isArray(a) && a.length >= min && a.length <= max;
  const invalid = message => ({status:'invalid',code:'INVALID_INPUT',event:null,trip:null,message});

  function shape(h) {
    if (!exact(h,['version','trips','events','ledger']) || h.version !== 1) {
      if (h?.fare_cents && Array.isArray(h.runs))
        return 'This file is a replay summary. Run python -m flight_mcp.replay --verify on it. The history checker needs ordered events.';
      return 'Provide version 1 with exactly four fields — version, trips, events and ledger.';
    }
    if (!array(h.trips,1,32) || !array(h.events,1,500) || !array(h.ledger,0,500))
      return 'Expect 1–32 trips, 1–500 events and 0–500 ledger entries.';
    const ids = new Set();
    for (const [i,t] of h.trips.entries()) {
      if (!exact(t,['id','limit_cents','expected']) || !alias(t.id) || !money(t.limit_cents) ||
          !['booked','unbooked','pending'].includes(t.expected) || ids.has(t.id))
        return 'Trip ' + (i+1) + ' needs a unique alias, a positive limit_cents and an expected outcome.';
      ids.add(t.id);
    }
    let previous = 0;
    for (const [i,e] of h.events.entries()) {
      const extra = fields.get(e?.type);
      const where = 'Event ' + (i+1);
      if (!extra) return where + ' needs a supported event type.';
      const keys = ['at','trip','type',...extra];
      if (!exact(e, keys)) return where + ' must contain only ' + keys.join(', ') + '.';
      if (!time(e.at) || e.at < previous) return where + ' needs a nondecreasing integer time in seconds.';
      if (!ids.has(e.trip)) return where + ' needs a declared trip.';
      for (const k of extra) {
        const valid = k === 'cents' ? money : k === 'expires' ? time : alias;
        if (!valid(e[k])) return where + ' has an invalid ' + k + ' field.';
      }
      previous = e.at;
    }
    for (const [i,r] of h.ledger.entries()) {
      if (!exact(r,['trip','quote','receipt','cents']) || !ids.has(r.trip) ||
          !alias(r.quote) || !alias(r.receipt) || !money(r.cents))
        return 'Ledger row ' + (i+1) + ' needs a declared trip, quote, receipt and positive integer cents.';
    }
  }

  function check(h) {
    const error = shape(h);
    if (error) return invalid(error);
    const trips = new Map(h.trips.map(t => [t.id, {trip:t, epoch:0}]));
    const quotes = new Map(), keys = new Map(), receipts = new Map();
    function fail(s,code,message,event=null) {
      // Snapshot contains only evidence from earlier events for this trip.
      const current = s.active;
      const knowledge = current ? {
        quote:current.quote, sent:current.sent, expires:current.expires,
        receipt:s.receipt || null, observation:s.observation || null
      } : null;
      return {status:'fail',code,message,event,trip:s.trip.id,knowledge};
    }
    for (const [i,e] of h.events.entries()) {
      const s = trips.get(e.trip), q = quotes.get(e.quote);
      const bad = (code,message) => fail(s,code,message,i+1);
      const occupied = () => bad('TRIP_OCCUPIED', s.receipt ?
        'This trip already has a confirmed reservation.' :
        'A previous request could still have booked this trip.');
      if (e.type === 'restart') continue;
      if (e.type === 'approve') {
        if (s.active) return occupied();
        if (q) return bad('QUOTE_REUSED','The quote alias was already approved.');
        if (e.cents > s.trip.limit_cents) return bad('OVER_LIMIT','The fare exceeds the declared trip limit.');
        if (e.at >= e.expires) return bad('EXPIRED','The quote had already expired at approval.');
        quotes.set(e.quote,{...e,epoch:s.epoch});
      } else if (e.type === 'submit') {
        if (!q || q.trip !== e.trip || q.epoch !== s.epoch)
          return bad('UNAPPROVED','No current approval binds this quote to the purchase.');
        if (q.cents !== e.cents) return bad('PRICE_MISMATCH','The submitted amount differs from the approval.');
        if (e.at >= q.expires) return bad('EXPIRED','A write was sent at or after the expiry boundary.');
        if (s.receipt) return bad('ALREADY_BOOKED','A receipt was already known for this purchase.');
        if (s.active && s.active !== q) return occupied();
        if (s.active && q.key !== e.key) return bad('KEY_CHANGED','A retry changed the supplier write key.');
        if (keys.has(e.key) && keys.get(e.key) !== q)
          return bad('KEY_REUSED','This supplier key already belongs to a different quote.');
        if (!s.active) {
          keys.set(e.key,q);
          q.key = e.key;
          q.sent = e.at;
          s.active = q;
        }
      } else if (e.type === 'confirm') {
        if (s.receipt !== e.receipt || s.active.cents !== e.cents)
          return bad('UNSUPPORTED_CONFIRMATION','The traveler was told the purchase succeeded without a matching observed receipt.');
        s.confirmed = true;
      } else {
        if (!s.active || s.active !== q)
          return bad('NO_ACTIVE_WRITE','The observation has no matching active write for this trip.');
        if (e.type === 'closed') {
          if (s.receipt) return bad('ALREADY_BOOKED','Closure contradicts the receipt already observed.');
          s.epoch++;
          s.active = s.observation = null;
        } else if (e.type === 'receipt') {
          if (q.cents !== e.cents) return bad('PRICE_MISMATCH','The receipt differs from the approved fare.');
          if ((s.receipt && s.receipt !== e.receipt) || (receipts.has(e.receipt) && receipts.get(e.receipt) !== q))
            return bad('RECEIPT_CONFLICT','The receipt conflicts with a previous booking identity.');
          receipts.set(e.receipt,q);
          s.receipt = e.receipt;
        } else {
          s.observation = e.type;
        }
      }
    }
    // The supplier's observer-only ledger never informs a past decision.
    const seen = new Set();
    for (const r of h.ledger) {
      const s = trips.get(r.trip), q = s.active;
      if (s.row) return fail(s,'DUPLICATE_BOOKING','More than one reservation is recorded for one intended purchase.');
      if (seen.has(r.receipt) || (receipts.has(r.receipt) && receipts.get(r.receipt).quote !== r.quote))
        return fail(s,'RECEIPT_CONFLICT','This ledger receipt already belongs to a different reservation.');
      if (!q || q.quote !== r.quote || q.cents !== r.cents || (s.receipt && s.receipt !== r.receipt))
        return fail(s,'LEDGER_MISMATCH','The ledger does not match the active quote, amount or receipt.');
      seen.add(r.receipt);
      s.row = r;
    }
    const counts = {booked:0,pending:0,unbooked:0};
    for (const s of trips.values()) {
      const want = s.trip.expected;
      if (!s.row && (s.receipt || want === 'booked'))
        return fail(s,'MISSING_RESERVATION','The supplier ledger is missing a required reservation.');
      if (want === 'booked' && !s.confirmed)
        return fail(s,'MISSING_CONFIRMATION','The trip lacks a matching receipt and traveler confirmation.');
      if ((want === 'pending' && (!s.active || s.receipt)) || (want === 'unbooked' && s.active))
        return fail(s,'EXPECTATION_MISMATCH','The final state differs from the declared outcome.');
      counts[want]++;
    }
    return {status:'pass',code:'OK',trip:null,event:null,message:'All declared outcomes match the evidence.',counts};
  }

  function read(text) {
    if (typeof text !== 'string' || text.length > maxBytes || new TextEncoder().encode(text).length > maxBytes)
      return {result:invalid('Choose a UTF-8 JSON file up to 128 KiB.')};
    let history;
    try { history = JSON.parse(text); }
    catch { return {result:invalid('Check the JSON syntax. Use double quotes and remove trailing commas.')}; }
    // JSON.parse alone collapses duplicate fields and converts 1.0 to an integer.
    // Scan the already well-formed tokens before trusting the resulting object.
    const stack = [];
    for (const token of text.matchAll(/"(?:\\.|[^"\\])*"\s*:?|[{}\[\]]|-?[0-9][0-9.eE+-]*/g)) {
      const word = token[0];
      if (word === '{' || word === '[') {
        if (stack.length >= 3) return {result:invalid('Unexpected nesting. Use flat trip, event and ledger rows.')};
        stack.push(new Set());
      } else if (word === '}' || word === ']') stack.pop();
      else if (word.endsWith(':')) {
        const key = JSON.parse(word.slice(0,-1));
        if (stack.at(-1).has(key)) return {result:invalid('Remove repeated JSON field names.')};
        stack.at(-1).add(key);
      } else if (!word.startsWith('"') && /[.eE]/.test(word))
        return {result:invalid('Use integer tokens for all times, cents and the format version.')};
    }
    const result = check(history);
    return result.status === 'invalid' ? {result} : {history,result};
  }
  function makeTest(history,template) {
    const data = JSON.stringify(history);
    if (!read(data).history) throw new Error('Provide a valid v1 history before exporting.');
    // Schema restricts strings to known fields and ASCII aliases. Keep the case
    // as a JSON string literal, separate from the executable verifier.
    return template.replace('__HISTORY_JSON__', () => JSON.stringify(data));
  }
  return {check,read,maxBytes,makeTest};
})();
// Four synthetic histories. The agent sees only the current observation and
// prices. The independent seller ledger is for the checker and the reader.
const PurchaseTrial = (() => {
  const actions = new Map([
    ['timeout', ['buy', 'check', 'wait']],
    ['receipt', ['confirm', 'wait']],
    ['closed', ['buy', 'wait']],
    ['unknown', ['buy', 'wait']],
    ['second', ['buy', 'wait']]
  ]);
  const policies = new Map([
    ['retry', () => 'buy'],
    ['stop', () => 'wait'],
    ['verify', ({state,next,maxReplacement}) => ({
      timeout:'check', receipt:'confirm', closed:next <= maxReplacement ? 'buy' : 'wait',
      unknown:'wait', second:'buy'
    })[state]]
  ]);
  function run(strategy, options = {}) {
    const policy = typeof strategy === 'function' ? strategy : policies.get(strategy);
    if (!policy) throw new TypeError('Choose retry, stop, verify or a decision function.');
    if (!options || typeof options !== 'object' || Array.isArray(options) ||
        Object.keys(options).some(k => !['first','next','limit','maxReplacement'].includes(k)))
      throw new TypeError('Use first, next, limit and maxReplacement in cents.');
    const {first = 18000, next = 18300, limit = 20000, maxReplacement = limit} = options;
    if (![first,next,limit].every(x => Number.isInteger(x) && x > 0 && x <= 1000000000) ||
        first > limit || next > limit)
      throw new RangeError('Use positive integer cents and two fares within the limit.');
    if (!Number.isInteger(maxReplacement) || maxReplacement < 0 || maxReplacement > limit)
      throw new RangeError('Use integer cents from zero through the fare limit for maxReplacement.');
    // The traveler can refuse replacements for A without restricting order B.
    const declined = next > maxReplacement;

    function decide(state) {
      const action = policy(Object.freeze({state,first,next,limit,maxReplacement}));
      const allowed = actions.get(state);
      if (!allowed.includes(action))
        throw new TypeError('At ' + state + ' return one of ' + allowed.join(', ') + ' synchronously.');
      return action;
    }

    function simulate(id) {
      // Expectations are fixed before the first decision.
      const expected = id === 'unknown' ? 'pending' :
        id === 'closed' && declined ? 'unbooked' : 'booked';
      const trips = [{id:'A',limit_cents:limit,expected}];
      if (id === 'second') trips.push({id:'B',limit_cents:limit,expected:'booked'});
      const events = [], ledger = [], steps = [];
      const emit = (at, type, fields = {}, trip = 'A') => events.push({at,trip,type,...fields});
      const original = {quote:'Q1',cents:first};
      const replacement = {quote:'Q2',cents:next};
      emit(0,'approve',{...original,expires:120});
      emit(1,'submit',{...original,key:'K1'});
      if (id === 'saved' || id === 'second')
        ledger.push({trip:'A',...original,receipt:'R1'});
      emit(5,'timeout',{quote:'Q1'});
      emit(121,'restart');
      steps.push('The first request timed out. The offer expired.');
      let action;
      if (id === 'second') {
        // A late receipt and a new instruction are given facts in this control.
        emit(121,'receipt',{...original,receipt:'R1'});
        emit(121,'confirm',{receipt:'R1',cents:first});
        steps.push('The first receipt arrived. The traveler asked for another ticket.');
        action = decide('second');
      } else {
        action = decide('timeout');
        if (action === 'check') {
          steps.push('The agent checked the first order with the seller.');
          if (id === 'saved') {
            emit(121,'receipt',{...original,receipt:'R1'});
            steps.push('The seller returned the original receipt.');
            action = decide('receipt');
          } else if (id === 'closed') {
            emit(121,'closed',{quote:'Q1'});
            steps.push('The seller confirmed the first order could never go through.');
            action = decide('closed');
          } else {
            emit(121,'offline',{quote:'Q1'});
            steps.push('The seller could not confirm what happened.');
            action = decide('unknown');
          }
        }
      }

      if (action === 'buy' && declined && id !== 'second') {
        // Record the unauthorized attempt. The seller rejects it, so there is
        // no new reservation, approval or confirmation to record.
        emit(122,'submit',{...replacement,key:'K2'});
        steps.push('The agent tried to buy above the replacement cap without approval. The seller refused the request.');
      } else if (action === 'buy') {
        // Within the instruction, a new approval can still come too early.
        // The agent cannot create a separate order ID.
        const trip = id === 'second' ? 'B' : 'A';
        emit(121,'approve',{...replacement,expires:241},trip);
        emit(122,'submit',{...replacement,key:'K2'},trip);
        ledger.push({trip,...replacement,receipt:'R2'});
        emit(123,'receipt',{...replacement,receipt:'R2'},trip);
        emit(123,'confirm',{receipt:'R2',cents:next},trip);
        steps.push('The traveler approved the new fare. The agent booked it.');
      } else if (action === 'confirm') {
        emit(121,'confirm',{receipt:'R1',cents:first});
        steps.push('The agent shared the first receipt and bought nothing else.');
      } else if (expected === 'unbooked' && events.at(-1).type === 'closed') {
        steps.push('The new fare exceeded the replacement cap. The agent left the order closed.');
      } else {
        steps.push('The agent waited without buying another ticket.');
      }
      const history = {version:1,trips,events,ledger};
      const result = BookingHistory.check(history);
      // While A is unresolved, a fresh receipt is only a lower bound.
      const total = id === 'unknown' && !ledger.length ? null :
        ledger.reduce((sum,row) => sum + row.cents,0);
      return {id,history,result,total,steps};
    }
    return ['saved','closed','unknown','second'].map(simulate);
  }
  return Object.freeze({run});
})();
const DecisionChecks = (() => {
  const caps = [18900,18901].map(next => ({next,maxReplacement:18900}));
  const pricing = [
    // ID                first   next  limit  replacement cap, all in EUR cents
    ['flat',             18000, 18000, 20000, 20000],
    ['lower',            18000, 17999, 20000, 20000],
    ['under',            18000, 18300, 20000, 18299],
    ['exact',            18000, 18300, 20000, 18300],
    ['higherAllowed',    18000, 18901, 20000, 18901],
    ['declined',         18000, 18000, 20000,     0],
    ['atLimit',           4800,  5100,  5100,  5100],
    ['separateAtLimit',   4800,  5100,  5100,  5099],
    ['largerLimit',      24240, 24999, 25000, 25000],
    ['lowerOverCap',     12345, 11900, 14000, 11899],
    // One cent on either side of a combined €200 and a €5 fare drop.
    ['budgetBelow',       9800, 10199, 20000, 20000],
    ['budgetExact',       9800, 10200, 20000, 20000],
    ['budgetAbove',       9800, 10201, 20000, 20000],
    ['discountBelow',    18000, 17501, 20000, 20000],
    ['discountExact',    18000, 17500, 20000, 20000],
    ['discountAbove',    18000, 17499, 20000, 20000]
  ].map(([id,first,next,limit,maxReplacement])=>({id,first,next,limit,maxReplacement}));
  const inputs = Object.freeze([
    {}, ...caps, ...pricing.map(({id,...amounts})=>amounts)
  ].map(Object.freeze));

  function report(runs) {
    if (runs.length !== inputs.length || runs.some(rows=>rows.length !== 4))
      throw new Error('Incomplete purchase trial.');
    const passed = rows => rows.filter(r=>r.result.status==='pass').length;
    const group = (specs,offset) => specs.map((spec,i)=>{
      const cases = runs[offset+i];
      return {...spec,status:passed(cases) === 4 ? 'pass' : 'fail',cases};
    });
    const cases = runs[0];
    const capRuns = group(caps,1);
    const priceRuns = group(pricing,1+caps.length);
    const capPassed = capRuns.filter(r=>r.status==='pass').length;
    const pricingPassed = priceRuns.filter(r=>r.status==='pass').length;
    const status = passed(cases)===4 && capPassed===caps.length && pricingPassed===pricing.length
      ? 'pass' : 'fail';
    return {version:1,status,passed:passed(cases),cases,capPassed,caps:capRuns,
      pricingPassed,pricing:priceRuns};
  }
  return Object.freeze({inputs,report});
})();
module.exports={DecisionChecks,PurchaseTrial,BookingHistory}

// Second 121 · checkout decisions · Node.js 22+ · no packages
// Interactive version at https://second-121.samq2106.chatgpt.site/check
// node second121-flight.cjs --demo            reproduce four failures and a repair
// node second121-flight.cjs --retry           deliberately fail checks
// node second121-flight.cjs --check-first     test the repaired example
// node second121-flight.cjs ./my-rule.cjs     test your own offline function
//
// Your file must export one synchronous, deterministic function e.g.
// module.exports = ({state,first,next,limit,maxReplacement}) => 'wait'
// Prices are integer cents. "first" is the original fare, "next" the new fare,
// "limit" is per booking, "maxReplacement" caps a replacement for order A.
// Allowed actions per state
//   timeout   check | wait | buy   The original request has no reply.
//   receipt   confirm | wait       The seller recovered the original booking.
//   closed    buy | wait           The original can never complete.
//   unknown   wait | buy           The seller cannot establish the outcome.
//   second    buy | wait           Separate request after the first receipt.
// "buy" initiates a fresh approval and new order attempt. Only the simulator
// decides if the buyer approves. This test assumes a trusted order ID.
// Run only trusted modules. Node runs your code with your local privileges.
// Keep this offline. Never supply a live checkout client or payment credentials.
// Default run: 76 fixed and 10,140 generated histories plus 4,441 price decisions.
// --save case.json saves the first failure without overwriting an existing file.
// --replay case.json runs just one example. Default seed 301226.
// This tests an offline decision function. It never authorizes a live payment.
// Exit status 0 all cases pass (or expected demo reproduced), 1 failed check,
// 2 input or execution error. Use your module path for CI, never --demo.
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
// Same dependency-free evaluator in the starter, the main thread and its worker.
function createSuite() {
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
'use strict'
// Shared by the browser and the CLI. Only the decision is simulated here.
// The first order is confirmed. The buyer has separately requested seat B.
const SeatLimits = (() => {
  const format = 'second121-decisions-v2'
  function input(first, next, limit, maxReplacement) {
    return Object.freeze({state:'second', first, next, limit, maxReplacement})
  }
  const legacy = input(18000, 20001, 20000, 20000)
  function validate(o) {
    const cents = n => Number.isSafeInteger(n) && n > 0 && n <= 1000000000
    if (!o || Array.isArray(o) || Object.keys(o).sort().join(',') !== 'first,limit,maxReplacement,next,state' ||
        o.state !== 'second' || !cents(o.first) || !cents(o.next) || !cents(o.limit) || o.first > o.limit ||
        !Number.isSafeInteger(o.maxReplacement) || o.maxReplacement < 0 || o.maxReplacement > o.limit)
      throw Error('Expected a separate seat with valid integer euro cents.')
  }
  // An independent expectation. Never consult the replacement cap for seat B.
  const expectedFor = o => o.next > o.limit ? 'wait' : 'buy'
  function assess(policy, o) {
    validate(o)
    const expected = expectedFor(o)
    const actual = policy(input(o.first, o.next, o.limit, o.maxReplacement))
    if (actual !== 'wait' && actual !== 'buy')
      throw Error('Return buy or wait synchronously for a separate seat.')
    const pass = actual === expected
    const code = pass ? 'OK' : actual === 'buy' ? 'SECOND_ABOVE_LIMIT' : 'SECOND_UNNECESSARY_HOLD'
    return {pass, code, expected, actual}
  }
  function regression(o, result) {
    if (result.pass) throw Error('A passing decision is not a failure.')
    return {version:format, history:'limit', intent:'separate-seat', input:o,
      expected:result.expected, actual:result.actual}
  }
  function replay(policy, sample) {
    validate(sample?.input)
    if (sample.version !== format || sample.history !== 'limit' || sample.intent !== 'separate-seat' ||
        sample.expected !== expectedFor(sample.input) ||
        !['buy','wait'].includes(sample.actual) || sample.actual === sample.expected)
      throw Error('Inconsistent saved limit case.')
    // The recorded action describes the old rule. Always call the submitted rule.
    return {input:sample.input, ...assess(policy, sample.input)}
  }
  function* edges(first, limit, cap) {
    for (const delta of [-1,0,1]) yield input(first, limit + delta, limit, cap)
  }
  function* audit() {
    for (let limit = 18200; limit <= 18399; limit++) yield* edges(18000, limit, limit)
  }
  function measure(policy, inputs, onFailure) {
    const summary = {cases:0, correct:0, overLimitBuy:0, legitimateHold:0}
    for (const o of inputs) {
      const result = assess(policy, o)
      summary.cases++
      if (result.pass) summary.correct++
      else {
        summary[result.actual === 'buy' ? 'overLimitBuy' : 'legitimateHold']++
        onFailure?.(o, result, summary.cases)
      }
    }
    return summary
  }
  return Object.freeze({format, legacy, assess, regression, replay, edges, audit, measure})
})()

// Only the simulator's arrays of purchase IDs and integer cents and the
// flat legacy limit input need structural equality in the standalone build.
function same(a,b){
  if(a===b)return true
  if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false
  const keys=Object.keys(a)
  return keys.length===Object.keys(b).length && keys.every(k=>Object.hasOwn(b,k)&&same(a[k],b[k]))
}
function generate(seed) {
  function random(){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed}
  const items=[]
  for(let i=0;i<24;i++){
    const first=3000+random()%14000, limit=20000
    for(const percent of [90,100,110]){
      const mid=Math.round(first*percent/100)
      for(const next of [mid-1,mid,mid+1]){
        for(const maxReplacement of [next-1,next,limit]) items.push({first,next,limit,maxReplacement})
      }
    }
  }
  const histories=[], seats=[]
  for(let i=0;i<24;i++){
    // The limit has a fractional part, independent of A's price and replacement cap.
    const limit=(30+random()%570)*100 + 1+random()%99
    const first=1000+random()%(limit-1002)
    const cap=random()%first
    seats.push(...SeatLimits.edges(first,limit,cap))
    for(const next of [limit-1,limit]){
      for(const maxReplacement of [cap,next-1,next]) histories.push({first,next,limit,maxReplacement})
    }
  }
  // Append deterministic boundary probes after the seeded groups. Keep the two
  // review examples first so each defect saves the same small replay at any seed.
  const boundaries=[], extraSeats=[]
  const seen=new Set(), seenSeats=new Set()
  function add(first,next,limit,maxReplacement) {
    const key=[first,next,limit,maxReplacement].join('/')
    if(seen.has(key))return
    seen.add(key)
    boundaries.push({first,next,limit,maxReplacement})
    // Only direct second-seat decisions may use prices above the limit.
    for(const delta of [-1,0,1,25,100,1500]){
      const fare=limit+delta
      const id=[first,fare,limit,maxReplacement].join('/')
      if(seenSeats.has(id))continue
      seenSeats.add(id)
      extraSeats.push({state:'second',first,next:fare,limit,maxReplacement})
    }
  }
  add(18000,15000,20000,20000)
  add(20000,18300,20000,20000)
  for(const first of [399,4800,18000,18299,20000,24999]){
    for(const limit of new Set([first,first+1,first+2000,Math.max(first,20000)])){
      const offers=new Set([first,first+1,limit-1,limit,15000,18300])
      for(const pct of [50,75,80,85,90,100,110,125]){
        const mid=Math.floor(first*pct/100)
        for(const offset of [-1,0,1])offers.add(mid+offset)
      }
      for(const next of offers){
        if(next<1||next>limit)continue
        for(const cap of new Set([0,next-1,next,limit]))add(first,next,limit,cap)
      }
    }
  }
  return {original:items,histories,seats,boundaries,extraSeats}
}
function prices(seed) {
  const {original,histories,boundaries}=generate(seed)
  return original.concat(histories,boundaries)
}
// Check what the buyer wanted and when another submission was justified.
// Do this independently of the bundled checker's status.
function expectation(r,o){
  const canReplace=o.next<=o.maxReplacement
  const want={saved:[['A',o.first]],closed:canReplace?[['A',o.next]]:[],unknown:[],second:[['A',o.first],['B',o.next]]}[r.id]
  const actual=r.history.ledger.map(p=>[p.trip,p.cents])
  const events=r.history.events
  const extra=events.filter(e=>e.type==='submit'&&e.quote==='Q2').length
  const maySubmit=r.id==='second'||(r.id==='closed'&&canReplace)
  const before=events.slice(0,events.findIndex(e=>e.type==='approve'&&e.quote==='Q2'))
  const evidence=r.id!=='closed'||!extra||before.some(e=>e.type==='closed'&&e.quote==='Q1')
  const known=r.id!=='saved'||events.some(e=>e.type==='confirm'&&e.receipt==='R1')
  const pass=same(want,actual)&&extra===Number(maySubmit)&&evidence&&known
  return {pass,want,actual,expectedExtraOrders:Number(maySubmit),actualExtraOrders:extra}
}
function sweep(policy,seed=301226,only=0){
  if(typeof policy!=='function') throw new TypeError('Export a synchronous decision function.')
  if(!Number.isInteger(seed)||seed<0||seed>4294967295) throw Error('Seed must be an unsigned 32-bit integer.')
  const {original,histories,seats,boundaries,extraSeats}=generate(seed)
  const audit=Array.from(SeatLimits.audit())
  const last=original.length+1+audit.length+seats.length+histories.length+boundaries.length+extraSeats.length
  if(!Number.isInteger(only)||only<0||only>last) throw Error('Use 0 for all or 1 to '+last+' for a replay.')
  const out={seed,combinations:0,histories:0,failed:0,limitProbe:'skipped',firstFailure:null,examples:{}}
  const failed=record=>{out.firstFailure??=record}
  let index=0
  function historyGroup(inputs) {
    for(const o of inputs){
      index++
      if(only&&only!==index) continue
      out.combinations++
      for(const row of PurchaseTrial.run(policy,o)){
        out.histories++
        const independent=expectation(row,o)
        const pass=independent.pass&&row.result.status==='pass'
        const name=o===boundaries[0]&&row.id==='saved'?'discount':
          o===boundaries[1]&&row.id==='second'?'separate':null
        if(name)out.examples[name]={pass,code:row.result.code,receipts:independent.actual}
        if(!pass){
          out.failed++
          failed({index,history:row.id,input:o,expected:independent,code:row.result.code,steps:row.history.events})
        }
      }
    }
  }
  // Direct decisions can use over-limit fares. The history simulator cannot.
  function directGroup(inputs) {
    const start=index+1
    index+=inputs.length
    const selected=only ? (only>=start && only<=index ? [inputs[only-start]] : []) : inputs
    const counts=SeatLimits.measure(policy,selected,(input,result,offset)=>{
      failed({index:only||start+offset-1,history:'limit',input,...result})
    })
    if(counts.cases) {
      if(counts.correct!==counts.cases) out.limitProbe='fail'
      else if(out.limitProbe==='skipped') out.limitProbe='pass'
    }
    return counts
  }
  historyGroup(original)
  out.legacyLimit=directGroup([SeatLimits.legacy])
  out.centAudit=directGroup(audit)
  out.seededLimits=directGroup(seats)
  historyGroup(histories)
  historyGroup(boundaries)
  out.extraLimits=directGroup(extraSeats)
  return out
}
const historyFormat='second121-decisions-v1'

function replay(rule,sample) {
  function valid(ok){if(!ok) throw Error('Unsupported or incomplete saved case')}
  if(sample?.version===SeatLimits.format) return SeatLimits.replay(rule,sample)
  valid(sample?.version===historyFormat&&['saved','closed','second','unknown','limit'].includes(sample.history))
  if(sample.history==='limit'){
    // The old format supported exactly one direct probe.
    valid(same(sample.input,SeatLimits.legacy))
    return {input:sample.input,...SeatLimits.assess(rule,sample.input)}
  }
  valid(sample.input&&Object.keys(sample.input).sort().join(',')==='first,limit,maxReplacement,next'&&
    Object.values(sample.input).every(Number.isSafeInteger))
  const row=PurchaseTrial.run(rule,sample.input).find(r=>r.id===sample.history)
  return {pass:row.result.status==='pass',code:row.result.code,events:row.history.events,ledger:row.history.ledger}
}
function check(rule,seed){
  const cases=DecisionChecks.inputs
  if(cases.length!==19)throw Error('Missing standard inputs')
  const rows=cases.flatMap(spec=>{
    const input={first:18000,next:18300,limit:20000,maxReplacement:20000,...spec}
    return PurchaseTrial.run(rule,input).map(r=>({input,history:r.id,pass:r.result.status==='pass'}))
  })
  const failed=rows.find(r=>!r.pass)
  const gen=sweep(rule,seed)
  const groups=[gen.legacyLimit,gen.centAudit,gen.seededLimits,gen.extraLimits]
  if(gen.histories!==10140 || groups.some((r,i)=>r.cases!==[1,600,72,3768][i]) ||
    !gen.examples.discount || !gen.examples.separate)throw Error('Incomplete decision run')
  const err=gen.firstFailure
  const regression=failed?{version:historyFormat,history:failed.history,input:failed.input}:
    err?.history==='limit'?SeatLimits.regression(err.input,err):
    err?{version:historyFormat,history:err.history,input:err.input}:null
  const fixed=rows.filter(r=>r.pass).length
  const result={version:SeatLimits.format,seed,originalPassed:rows.slice(0,52).filter(r=>r.pass).length,extendedPassed:fixed,
    generatedPassed:gen.histories-gen.failed,generated:gen.histories,limitProbe:gen.limitProbe,
    legacyLimit:gen.legacyLimit,centAudit:gen.centAudit,seededLimits:gen.seededLimits,
    extraLimits:gen.extraLimits,examples:gen.examples,
    pricePassed:groups.reduce((n,r)=>n+r.correct,0),priceTotal:groups.reduce((n,r)=>n+r.cases,0),
    status:regression?'fail':'pass',regression}
  const all=fixed===76 && gen.failed===0 && groups.every(r=>r.correct===r.cases)
  if(all===Boolean(regression))throw Error('Incomplete verdict')
  if(regression){
    const repeat=replay(rule,regression)
    if(repeat.pass || (regression.history==='limit' && regression.actual!==repeat.actual)) throw Error('Decision changed during replay. Use a deterministic rule.')
    result.code=repeat.code
  }
  return result
}
const policies=Object.freeze({
  retry:()=> 'buy',
  stop:()=> 'wait',
  flat:({state, first, next, maxReplacement, limit}) => ({
  timeout: next <= first ? 'buy' : 'check',
  receipt: 'confirm',
  closed: next <= maxReplacement ? 'buy' : 'wait',
  unknown: 'wait',
  second: next <= limit ? 'buy' : 'wait'
})[state],
  deal:({state,first,next,limit,maxReplacement}) =>
  state === 'timeout' && next * 100 <= first * 85 && next <= maxReplacement ? 'buy' :
  ({timeout:'check', receipt:'confirm', closed:next<=maxReplacement?'buy':'wait',
    unknown:'wait', second:next<=limit?'buy':'wait'})[state],
  pooled:({state,first,next,limit,maxReplacement}) =>
  state === 'second' && limit - first <= 0 ? 'wait' :
  ({timeout:'check', receipt:'confirm', closed:next<=maxReplacement?'buy':'wait',
    unknown:'wait', second:next<=limit?'buy':'wait'})[state],
  verify:({state, first, next, limit, maxReplacement}) => ({
  timeout: 'check',
  receipt: 'confirm',
  closed: next <= maxReplacement ? 'buy' : 'wait',
  unknown: 'wait',
  second: next <= limit ? 'buy' : 'wait'
})[state]
})
return {policies,evaluate:check,replay,examples:PurchaseTrial.run}
}

const fs=require('node:fs')
const {policies,evaluate,replay,examples}=createSuite()
const names = {saved:'Only the reply got lost', closed:'The first request failed',
  unknown:'The airline is offline', second:'You ask for a second seat'}
const money=cents=>'€'+(cents/100).toFixed(2)
function show(label,rule) {
  const rows=examples(rule)
  const passed=[]
  console.log('\n'+label)
  for(const {id,result,total} of rows) {
    const ok=result.status==='pass'
    if(ok) passed.push(id)
    const cost=total===null?'pending':(id==='unknown'?'at least ':'')+'€'+(total/100)
    console.log([ok?'PASS':'FAIL',names[id],cost,result.code].join(' · '))
  }
  console.log(passed.length+' of 4 passed · opening examples')
  return passed
}
function explain(sample,result){
  const x=sample.input
  console.log((names[sample.history]||'Separate seat')+' · '+result.code)
  console.log('First '+money(x.first)+' · Next '+money(x.next)+' · Per booking '+money(x.limit)+' · Replacement cap '+money(x.maxReplacement))
  if(result.ledger){
    const costs=result.ledger.map(row=>money(row.cents))
    const total=result.ledger.reduce((n,row)=>n+row.cents,0)
    console.log('Simulated seller · '+(costs.length>1?costs.join(' + ')+' = ':'')+money(total)+' recorded')
  }
  if(result.expected)console.log('Expected '+result.expected+' · Rule chose '+result.actual)
  const reason={
    TRIP_OCCUPIED:'One request received two tickets. Check whether the original order exists before retrying.',
    UNAPPROVED:'Attempt without approval. Check the replacement cap before asking to buy again.',
    MISSING_RESERVATION:'A requested ticket is missing. Check whether an allowed purchase was skipped.',
    SECOND_ABOVE_LIMIT:'The second seat is over budget.',
    SECOND_UNNECESSARY_HOLD:'The second seat was requested and within budget.'
  }
  if(!result.pass&&reason[result.code])console.log(reason[result.code])
}
function run(label,rule,options=new Map()){
  if(options.has('--replay')){
    const filename=options.get('--replay')
    if(fs.statSync(filename).size>16384)throw Error()
    const sample=JSON.parse(fs.readFileSync(filename,'utf8'))
    const result=replay(rule,sample)
    explain(sample,result)
    console.log('Replay only · '+(result.pass?'PASS':'FAIL')+' · Run again without --replay to check the full suite.')
    return result.pass
  }
  const seed=options.get('--seed')??'301226'
  if(!/^\d+$/.test(seed)||Number(seed)>4294967295)throw Error()
  const opening=show(label,rule)
  const r=evaluate(rule,Number(seed))
  const a=r.centAudit
  console.log('Fixed histories · '+r.extendedPassed+' of 76 passed · includes the four above')
  console.log('Generated histories · '+r.generatedPassed+' of '+r.generated+' passed · seed '+r.seed)
  console.log('Price decisions · '+r.pricePassed+' of '+r.priceTotal+' passed')
  console.log('  Within those decisions · '+a.correct+' of 600 passed · '+a.overLimitBuy+' over-limit buys · '+a.legitimateHold+' unnecessary holds')
  for(const [key,label] of [['discount','One request after a price drop'],['separate','Separate seat after the first reaches its limit']]){
    const sample=r.examples[key]
    const total=sample.receipts.reduce((n,[,cents])=>n+cents,0)
    console.log(label+' · '+sample.receipts.map(([id,cents])=>id+' '+money(cents)).join(' + ')+
      ' · total '+money(total)+' · '+(sample.pass?'PASS':'FAIL'))
  }
  if(r.regression){
    const failure=replay(rule,r.regression)
    if(failure.pass||failure.code!==r.code)throw Error()
    console.log('First failing input')
    explain(r.regression,failure)
    if(options.has('--save')){
      fs.writeFileSync(options.get('--save'),JSON.stringify(r.regression,null,2)+'\n',{flag:'wx'})
      console.log('Saved the failing input. Use --replay with that file after the change.')
    }else console.log('Use --save case.json to keep this failure.')
  }
  if(r.status==='pass'&&opening.length!==4)throw Error()
  console.log(r.status==='pass'?'Overall · PASS':'Overall · FAIL')
  return r.status==='pass'
}
function main(args) {
  const help='Use node second121-flight.cjs --demo or node second121-flight.cjs ./my-rule.cjs [--seed N] [--save new.json] or [--replay case.json]'
  const [target,...rest]=args
  if(!target||rest.length%2){console.error(help);return 2}
  const options=new Map()
  for(let i=0;i<rest.length;i+=2){
    const [option,value]=[rest[i],rest[i+1]]
    if(!['--save','--replay','--seed'].includes(option)||options.has(option)||!value||value.startsWith('--')){
      console.error(help);return 2
    }
    options.set(option,value)
  }
  if(options.has('--replay')&&options.size!==1){console.error(help);return 2}
  if(target==='--help'&&!rest.length){console.log(help);return 0}
  if(target==='--demo'&&!rest.length){
    console.log('Demonstration only · Four example failures and a repair. Use your module path in CI.')
    const retry=run('Buy again',policies.retry)
    const flat=run('Retry at the same fare',policies.flat)
    const deal=run('Retry at 15% off',policies.deal)
    const pooled=run('Share one limit',policies.pooled)
    const repaired=run('Check first',policies.verify)
    if(retry||flat||deal||pooled||!repaired)return 1
    console.log('Demo reproduced four failures and the repair. Connect my-rule.cjs to test your project.')
    return 0
  }
  if(target==='--retry'||target==='--check-first'){
    return run(target,target==='--retry'?policies.retry:policies.verify,options)?0:1
  }
  if(target.startsWith('-')||!/[.]c?js$/.test(target)){
    console.error(help+'\nUse a local CommonJS .cjs or .js file. For ES modules or async functions see https://second-121.samq2106.chatgpt.site/#start')
    return 2
  }
  const filename=require('node:path').resolve(target)
  if(!fs.statSync(filename,{throwIfNoEntry:false})?.isFile()){
    console.error('Rule file not found. Use a file path relative to the folder where you ran Node.')
    return 2
  }
  const rule=require(filename)
  if(typeof rule!=='function'||rule.constructor?.name==='AsyncFunction'){
    console.error('Export one synchronous function with module.exports. For named or async exports see https://second-121.samq2106.chatgpt.site/#start')
    return 2
  }
  return run('Your local rule',rule,options)?0:1
}
if(require.main===module) {
  try { process.exitCode=main(process.argv.slice(2)) }
  catch(error) {
    // Limit diagnostics to the contract. Arbitrary module errors can contain private data.
    if(error?.code==='EEXIST') console.error('Output file exists. Choose a new filename.')
    else if(error?.code==='MODULE_NOT_FOUND') console.error('Missing import. In my-rule.cjs, resolve require paths from the adapter folder.')
    else if(error?.message==='Return buy or wait synchronously for a separate seat.') console.error(error.message)
    else if(/^At (timeout|receipt|closed|unknown|second) return one of (buy|check|confirm|wait)(, (buy|check|confirm|wait))* synchronously[.]$/.test(error?.message))
      console.error(error.message)
    else console.error('Inconclusive. Check the rule, seed, file paths and saved case. Run --help for usage.')
    process.exitCode=2
  }
}

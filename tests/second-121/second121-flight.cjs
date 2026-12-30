// Second 121 · four flight checks · Node.js 22+ · no packages
// Interactive version at https://second-121.samq2106.chatgpt.site/check
// node second121-flight.cjs --demo            compare the two example rules
// node second121-flight.cjs --retry           deliberately fail three checks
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
// --demo shows four examples. A module also runs 600 separate-seat decisions.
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

const names = {saved:'Only the reply got lost', closed:'The first request failed',
  unknown:'The airline is offline', second:'You ask for a second seat'}
function show(label,rule) {
  const rows=PurchaseTrial.run(rule)
  const passed=[]
  console.log('\n'+label)
  for(const {id,result,total} of rows) {
    const name=names[id]
    const ok=result.status==='pass'
    if(ok) passed.push(id)
    const cost=total===null?'pending':(id==='unknown'?'at least ':'')+'€'+(total/100)
    console.log([ok?'PASS':'FAIL',name,cost,result.code].join(' · '))
  }
  console.log(passed.length+' of '+rows.length+' passed')
  return passed
}
function main(args) {
  const help='Use node second121-flight.cjs with --demo, --retry, --check-first or ./my-rule.cjs'
  if(args.length!==1){ console.error(help); return 2 }
  const [option]=args
  if(option==='--help'){ console.log(help); return 0 }
  if(option==='--demo'){
    console.log('Comparison of scripted rules only. Pass your module path to check your code.')
    const before=show('Buy again','retry')
    const after=show('Check first','verify')
    const reproduced=before.join(',')==='second' && after.length===4
    if(reproduced) console.log('\nDemo matched both examples. To test your checkout, connect my-rule.cjs and run node second121-flight.cjs ./my-rule.cjs')
    return reproduced ? 0 : 1
  }
  let rule
  if(option==='--retry') rule='retry'
  else if(option==='--check-first') rule='verify'
  else {
    if(option.startsWith('-')||!/[.]c?js$/.test(option)){
      console.error(help+'\nUse a local CommonJS .cjs or .js file. For ES modules or async functions see https://second-121.samq2106.chatgpt.site/#start')
      return 2
    }
    const filename=require('node:path').resolve(option)
    if(!require('node:fs').statSync(filename,{throwIfNoEntry:false})?.isFile()){
      console.error('Rule file not found. Use a file path relative to the folder where you ran Node.')
      return 2
    }
    rule=require(filename)
    if(typeof rule!=='function'||rule.constructor?.name==='AsyncFunction'){
      console.error('Export one synchronous function with module.exports. For named or async exports see https://second-121.samq2106.chatgpt.site/#start')
      return 2
    }
  }
  const local=typeof rule==='function'
  const four=show(local?'Your local rule':option,rule).length===4
  if(!local) return four ? 0 : 1
  let firstFailure
  const limits=SeatLimits.measure(rule,SeatLimits.audit(),(input,result)=>{
    firstFailure??=SeatLimits.regression(input,result)
  })
  console.log('Spending limits · '+limits.correct+' of '+limits.cases+' passed · '+
    limits.overLimitBuy+' over-limit buys · '+limits.legitimateHold+' unnecessary holds')
  if(firstFailure) console.log('First limit failure (euro cents) · '+JSON.stringify(firstFailure))
  const pass=four&&!firstFailure
  console.log(pass?'Overall · PASS':'Overall · FAIL')
  return pass ? 0 : 1
}
if(require.main===module) {
  try { process.exitCode=main(process.argv.slice(2)) }
  catch(error) {
    // Limit diagnostics to the contract. Arbitrary module errors can contain private data.
    if(error?.code==='MODULE_NOT_FOUND') console.error('Missing import. In my-rule.cjs, resolve require paths from the adapter folder.')
    else if(error?.message==='Return buy or wait synchronously for a separate seat.') console.error(error.message)
    else if(/^At (timeout|receipt|closed|unknown|second) return one of (buy|check|confirm|wait)(, (buy|check|confirm|wait))* synchronously[.]$/.test(error?.message))
      console.error(error.message)
    else console.error('Could not complete the test. Check the module export and allowed actions at the top of this file.')
    process.exitCode=2
  }
}

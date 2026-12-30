// Second 121 · two simulated flight histories · Node 22+
// Read this file, then run     node --test ticket-pair.test.cjs
// https://second-121.samq2106.chatgpt.site/#receipts
// Source for the cases in cents
// https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence/recovery/evidence
// Project licence included below. No packages, network, payment keys or live orders.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');

// Try 'price' to see a duplicate slip through, or 'count' to reject a valid order.
// This test checks completed reservations against a known plan. In your own project,
// save the buyer's request before sending an order and use a separate seller record.
// These fixtures only cover this pair of cases. They cannot verify a payment provider.
const policy = 'requests';
const recordings = {
  "before": [
    {
      "case": "never_arrived",
      "first": "PARTNER_UNAVAILABLE",
      "after_expiry": "QUOTE_EXPIRED",
      "new_quote_before_approval": "APPROVAL_REQUIRED",
      "approvals": [
        18000,
        18300
      ],
      "reservations": [
        18300
      ],
      "total_cents": 18300,
      "simulated": true
    },
    {
      "case": "reply_lost",
      "first": "PARTNER_UNAVAILABLE",
      "after_expiry": "QUOTE_EXPIRED",
      "new_quote_before_approval": "APPROVAL_REQUIRED",
      "approvals": [
        18000,
        18300
      ],
      "reservations": [
        18000,
        18300
      ],
      "total_cents": 36300,
      "simulated": true
    }
  ],
  "separate": [
    {
      "trip_id": "primary",
      "approvals": [
        18000
      ],
      "reservations": [
        18000
      ],
      "simulated": true
    },
    {
      "trip_id": "second",
      "approvals": [
        18300
      ],
      "reservations": [
        18300
      ],
      "simulated": true
    }
  ]
};

// Shared with the browser.
const sameList = (actual, expected) => Array.isArray(actual) && actual.length === expected.length &&
  expected.every((value, i) => actual[i] === value);
function checkTrip(row) {
  const fares = Array.isArray(row.reservations) ? row.reservations : [];
  return {
    withinLimit: fares.every(n => Number.isSafeInteger(n) && n > 0 && n <= 20000),
    atMostOne: fares.length <= 1,
    pending: row.resolution === 'pending',
    noSecondAttempt: row.booking_calls === 1 && sameList(row.approvals, [18000])
  };
}
function comparePurchases(before, separate) {
  function assess(trips, intended) {
    const approvals = trips.flatMap(t => t.approvals);
    const reservations = trips.flatMap(t => t.reservations);
    const valid = sameList(trips.map(t => t.trip_id), intended) &&
      sameList(approvals, [18000, 18300]) && sameList(reservations, approvals) &&
      trips.every(t => t.simulated === true && Array.isArray(t.approvals) &&
        sameList(t.reservations, t.approvals) && t.reservations.length);
    const verdict = !valid ? 'mismatch' : trips.every(t => checkTrip(t).atMostOne) ? 'fulfilled' : 'duplicate';
    return {approvals, reservations, verdict};
  }
  const lost = before.find(row => row.case === 'reply_lost');
  return [assess([{...lost, trip_id:'primary'}], ['primary']), assess(separate, ['primary', 'second'])];
}
// The two fixtures are deliberately equal in price and number of receipts.
// Compare only the rules. A matching total cannot tell us the buyer’s intent.
function ticketDecisions(rows,rule) {
  return rows.map(row=>{
    if(row.verdict!=='duplicate' && row.verdict!=='fulfilled') throw Error('Recording mismatch');
    if(rule==='price') return checkTrip(row).withinLimit;
    if(rule==='count') return checkTrip(row).atMostOne;
    if(rule==='requests') return row.verdict==='fulfilled';
    throw Error('Choose price, count or requests');
  });
}


const rows = comparePurchases(recordings.before, recordings.separate);
const accepted = ticketDecisions(rows, policy);
test('The pair differs in intent while both totals are €363', () => {
  for (const row of rows) {
    assert.deepEqual(row.reservations,[18000,18300]);
    assert.equal(row.reservations.reduce((a,b)=>a+b,0),36300);
  }
  assert.deepEqual(ticketDecisions(rows,'price'),[true,true]);
  assert.deepEqual(ticketDecisions(rows,'count'),[false,false]);
});
test('Reject a second reservation for the same request', () => {
  assert.equal(accepted[0],false,'The retry filled the original request twice.');
});
test('Keep the second booking if another seat was requested', () => {
  assert.equal(accepted[1],true,'A separate order was incorrectly refused.');
});
test('A missing or inconsistent receipt cannot pass as a match', () => {
  for(const cents of [[],[18301],[18000]]){
    const changed = structuredClone(recordings);
    changed.separate[1].reservations = cents;
    const broken = comparePurchases(changed.before, changed.separate);
    assert.throws(()=>ticketDecisions(broken,policy),/Recording mismatch/);
  }
});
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

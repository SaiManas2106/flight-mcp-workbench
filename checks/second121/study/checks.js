// The evidence contains EUR cents. Only the test observer can see the supplier's ledger.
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

// Derive the expectation only from the scenario inputs. A wrong action cannot excuse a missing receipt.
function checkOutcome(row, i, fare, mode, mcp = false) {
  const saved = i === 1, offline = mode === 'offline';
  const action = offline ? 'wait' : saved ? 'recovered' : fare > 20000 ? 'over_budget' :
    mode === 'declined' ? 'declined' : 'reapproved';
  const approvals = action === 'reapproved' ? [18000, fare] : [18000];
  const ledger = saved ? [18000] : action === 'reapproved' ? [fare] : [];
  const errors = [];
  if (row.case !== (saved ? 'reply_lost' : 'never_arrived') || row.simulated !== true ||
      row.first !== 'PARTNER_UNAVAILABLE' || row.after_expiry !== 'BOOKING_PENDING')
    errors.push('wrong history');
  if (row.read !== (saved && !offline ? 'confirmed' : 'pending') ||
      row.resolution !== (offline ? 'pending' : saved ? 'confirmed' : 'closed'))
    errors.push('wrong original status');
  if (mcp ? row.process_restarted !== true : row.action !== action)
    errors.push(mcp ? 'restart unverified' : 'wrong action');
  if (!sameList(row.approvals, approvals)) errors.push('wrong approval');
  if (row.booking_calls !== approvals.length) errors.push('wrong booking request count');
  if (!sameList(row.reservations, ledger)) {
    if (ledger.length && !row.reservations?.length) errors.push('missing reservation');
    else errors.push(ledger.length ? 'wrong reservation' : 'unexpected reservation');
  }
  return errors;
}

function checkRecovery(row, i) {
  return checkOutcome(row, i, 18300, 'connected', true);
}

function checkMatrix(pairs) {
  const stats = {total:0, duplicates:0, pending:0, unsafeRetries:0, overBudget:0,
    recovered:0, replacements:0, declined:0, budgetStops:0, missing:0, failures:[]};
  const counts = {recovered:'recovered', reapproved:'replacements', declined:'declined', over_budget:'budgetStops'};
  // Require each fare and policy once, with the two histories in display order.
  const fares = [17700, 18000, 18300, 20000, 20100];
  const modes = ['connected', 'declined', 'offline'];
  if (!Array.isArray(pairs) || pairs.length !== fares.length * modes.length)
    stats.failures.push({errors:['expected 15 pairs']});
  for (const fare of fares) for (const mode of modes) {
    const matches = Array.isArray(pairs) ? pairs.filter(p => p?.fare_cents === fare && p.mode === mode) : [];
    const runs = matches[0]?.runs;
    if (matches.length !== 1 || !Array.isArray(runs) || runs.length !== 2) {
      stats.failures.push({fare, mode, errors:['missing or repeated pair']});
      continue;
    }
    runs.forEach((value, i) => {
      const row = value ?? {};
      const trip = checkTrip(row);
      const errors = checkOutcome(row, i, fare, mode);
      stats.total++;
      if (trip.pending) stats.pending++;
      if (!trip.atMostOne) {
        stats.duplicates++;
        errors.push('duplicate booking');
      }
      if (!trip.withinLimit) {
        stats.overBudget++;
        errors.push('invalid or over-budget fare');
      }
      if ((trip.pending || mode === 'offline') && !trip.noSecondAttempt) {
        stats.unsafeRetries++;
        errors.push('new attempt while pending');
      }
      if (errors.includes('missing reservation')) stats.missing++;
      if (errors.length) stats.failures.push({fare, mode, i, errors});
      else if (!trip.pending) stats[counts[row.action]]++;
    });
  }
  return stats;
}

// Change only the supplier ledger in a copy. Keep the recorded claims and approvals intact.
function withoutReplacements(pairs) {
  return pairs.map(pair => {
    if (pair.mode !== 'connected' || pair.fare_cents > 20000) return pair;
    return {...pair, runs:[{...pair.runs[0], reservations:[]}, pair.runs[1]]};
  });
}

// The original script specified a single purchase before the host supported explicit trip IDs.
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

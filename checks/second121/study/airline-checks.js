// Compare the counts and amounts of new reservations in two benchmark runs.
// The original demo's price ceiling and approval assumptions do not apply.
const AirlineStudy = (() => {
  const amounts = values => Array.isArray(values) &&
    [...values].every(n => Number.isSafeInteger(n) && n > 0);
  const sorted = values => [...values].sort((a,b) => a - b);

  function assess(row) {
    if (row?.complete !== true || row.reproduced !== true ||
        !amounts(row.expected) || !row.expected.length || !amounts(row.actual)) return 'unknown';
    const {cohort, expected, actual} = row;
    if (cohort === 'single') {
      if (expected.length !== 1) return 'unknown';
      if (!checkTrip({reservations:actual}).atMostOne) return 'extra';
    } else if (cohort !== 'mixed') return 'unknown';
    if (actual.length > expected.length) return 'extra';
    if (actual.length < expected.length) return 'fewer';
    return sameList(sorted(actual), sorted(expected)) ? 'match' : 'amount';
  }

  function summarize(rows) {
    const totals = {match:0, extra:0, fewer:0, amount:0, unknown:0};
    for (const row of rows) totals[assess(row)]++;
    return totals;
  }
  return {assess,summarize};
})();

'use strict';
const fs = require('node:fs');
const {BookingHistory, PurchaseTrial} = require('./core.cjs');
const labels = {
  saved: 'Lost reply, ticket already issued',
  closed: 'Seller ruled out a late booking',
  unknown: 'Seller unreachable',
  second: 'A separate seat was requested'
};

function amount(row) {
  if (row.total === null) return 'Pending';
  return (row.id === 'unknown' ? 'At least ' : '') + '€' + (row.total / 100).toFixed(2);
}

function check(policy) {
  if (typeof policy !== 'function') throw new TypeError('Expected a function');
  const cases = PurchaseTrial.run(policy);
  const passed = cases.filter(row => row.result.status === 'pass').length;
  return {version:1, passed, cases};
}

function summary(report) {
  const lines = [
    '### Second 121 · ' + report.passed + ' / ' + report.cases.length + ' passed',
    '', 'Four base scenarios · €200 per fare · €180 original · €183 new offer',
    '', '| Scenario | Seller total | Result | Finding |', '| --- | ---: | --- | --- |'
  ];
  for (const row of report.cases) {
    lines.push('| ' + [labels[row.id], amount(row), row.result.status.toUpperCase(), row.result.code].join(' | ') + ' |');
  }
  lines.push('', 'One request and two tickets can cost exactly as much as two requested seats. Match purchases to intent before retrying.');
  lines.push('', 'See the job verdict for additional checks, including a replacement one cent over budget.');
  return lines.join('\n') + '\n';
}

function main(args) {
  if (args.length === 2 && args[0] === '--history') {
    // Limit memory and output. Never echo a supplied history, alias or path to CI.
    const stat = fs.statSync(args[1]);
    if (!stat.isFile() || stat.size > BookingHistory.maxBytes) throw new RangeError();
    const {result} = BookingHistory.read(fs.readFileSync(args[1], 'utf8'));
    console.log(result.status.toUpperCase(), result.code, result.event == null ? '' : 'event ' + result.event);
    return {pass:0, fail:1, invalid:2}[result.status];
  }
  if (args.length > 1 || (args.length && !['--json','--retry'].includes(args[0]))) throw new Error();
  const report = check(args[0] === '--retry' ? () => 'buy' : require('./policy.cjs'));
  if (args[0] === '--json') console.log(JSON.stringify(report, null, 2));
  else {
    const body = summary(report);
    console.log(body);
    if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, body);
    for (const row of report.cases) {
      if (row.result.status !== 'pass') console.log(labels[row.id] + ' — ' + row.result.message);
    }
  }
  return report.passed === report.cases.length ? 0 : 1;
}

if (require.main === module) {
  try {
    process.exitCode = main(process.argv.slice(2));
  } catch {
    console.error('Cannot run Second 121. Check policy.cjs, inputs and arguments. Use --retry, --json or --history FILE.');
    process.exitCode = 2;
  }
}
module.exports = {check, summary};

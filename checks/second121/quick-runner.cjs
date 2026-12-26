'use strict';
// Trusted local code only. A worker contains accidental logs and exits, not
// malicious code. It can access this machine. Never attach a payment client.
const {isMainThread, Worker, parentPort, MessageChannel} = require('node:worker_threads');
const {pathToFileURL} = require('node:url');
const {statSync} = require('node:fs');
const {PurchaseTrial, DecisionChecks} = require('./core.cjs');

const help = `Second 121 · Node.js 22+ · simulated purchases only
  node second121-check.cjs ./src/decision.js [--export NAME] [--json]
  node second121-check.cjs --demo [--json]   (intentionally fails)
  node second121-check.cjs --help

Load a trusted local ESM or CommonJS function (default export or decide).
Supply a pure decision rule with no payment calls, secrets or other side effects.
It receives {state, first, next, limit, maxReplacement}. Prices are EUR cents.
Return an action string or a promise for one. Allowed actions by state:
  timeout → check, wait, buy     receipt → confirm, wait
  closed  → buy, wait            unknown → wait, buy
  second  → buy, wait
The seller supplies approval for eligible purchases. maxReplacement applies
only to replacements. A separate requested seat has its own approval.
Exit 0 = passed, 1 = unsafe or missing outcome, 2 = invalid rule or usage.`;

const problems = {
  USAGE:'Provide one policy file or --demo. Run with --help for the contract.',
  FILE:'Expected a readable local JavaScript file. Check your working directory.',
  IMPORT:'Could not import that module. Check the syntax, dependencies and module format.',
  EXPORT:'Expected a function. Export default or decide, or use --export NAME.',
  RULE:'The decision function threw or rejected. Check each observation locally.',
  ACTION:'Invalid action for an observed state. See --help for allowed actions.',
  TIMEOUT:'The local rule took over 10 seconds. Use a pure function without external services.',
  INTERRUPTED:'The rule stopped before all checks finished. Check for process exits or unresolved promises.'
};
const labels = {
  saved:'Ticket already issued', closed:'First request closed',
  unknown:'Airline unreachable', second:'Separate seat requested'
};
function parse(args) {
  let file, name, demo = false, json = false;
  for (let i=0; i<args.length; i++) {
    const arg = args[i];
    if (arg === '--json' && !json) json = true;
    else if (arg === '--demo' && !demo) demo = true;
    else if (arg === '--export' && !name && /^[a-zA-Z_$][a-zA-Z_$0-9]*$/.test(args[i+1] || '')) name = args[++i];
    else if (arg && !arg.startsWith('-') && !file) file = arg;
    else throw 'USAGE';
  }
  if (demo ? file || name : !file) throw 'USAGE';
  if (demo) return {mode:'demo'};
  try {
    if (!statSync(file).isFile()) throw 'FILE';
    return {mode:'project',url:pathToFileURL(file).href,name};
  } catch { throw 'FILE'; }
}

async function resolvePolicy({mode,url,name}) {
  if (mode === 'demo') return () => 'buy';
  let mod;
  try { mod = await import(url); } catch { throw 'IMPORT'; }
  // CommonJS modules may expose an object through the default export.
  const fn = (obj,key) => obj != null && Object.hasOwn(obj,key) && typeof obj[key] === 'function'
    ? obj[key] : undefined;
  const named = key => fn(mod,key) ?? fn(mod.default,key);
  const target = name ? named(name) : named('default') ?? named('decide');
  if (!target) throw 'EXPORT';
  return target;
}

// Run the original synchronous engine unchanged. When a new decision is
// needed, await it and resume by replaying the recorded answers. Each real
// callback runs exactly once per observation. No future seller data is sent.
async function simulate(decide, options) {
  const request = Symbol('decision'), actions = [];
  for (;;) {
    let index = 0, pending;
    try {
      return PurchaseTrial.run(observation => {
        if (index < actions.length) return actions[index++];
        pending = observation;
        throw request;
      }, options);
    } catch (error) {
      if (error !== request) throw 'ACTION';
    }
    try { actions.push(await decide(pending)); } catch { throw 'RULE'; }
  }
}

async function check(opts) {
  const decide = await resolvePolicy(opts);
  const runs = [];
  for (const options of DecisionChecks.inputs) runs.push(await simulate(decide,options));
  return {...DecisionChecks.report(runs),mode:opts.mode};
}

function isolated(opts) {
  return new Promise((resolve,reject) => {
    const worker = new Worker(__filename,{stdout:true,stderr:true,stdin:true});
    // A project module may use parentPort itself. Receive only this checker's
    // output through a private channel created before loading the module.
    const {port1,port2} = new MessageChannel();
    worker.postMessage({opts,port:port2},[port2]);
    worker.stdout.resume();
    worker.stderr.resume();
    worker.stdin.end();
    const timer = setTimeout(()=>finish(reject,'TIMEOUT'),10000);
    let done = false;
    function finish(callback, result) {
      if (done) return;
      done = true;
      port1.close();
      clearTimeout(timer);
      callback(result);
      void worker.terminate();
    }
    worker.once('exit',()=>finish(reject,'INTERRUPTED'));
    worker.once('error',()=>finish(reject,'INTERRUPTED'));
    port1.once('message',message => {
      if (message.error) return finish(reject,message.error);
      if (!['pass','fail'].includes(message.report?.status)) return finish(reject,'INTERRUPTED');
      finish(resolve,message.report);
    });
  });
}

const euro = n => '€'+(n/100).toFixed(2);
const amount = ({total,id}) => total === null ? 'pending' : (id==='unknown'?'at least ':'')+euro(total);
function display(report) {
  console.log('Second 121 · '+(report.mode==='demo'?'DEMO · retry immediately':'PROJECT RULE')+' · simulated purchases');
  for (const row of report.cases) {
    console.log(row.result.status.toUpperCase(),labels[row.id],'·',amount(row),'·',row.result.code);
  }
  for (const cap of report.caps) {
    const failures = cap.cases.filter(r=>r.result.status!=='pass').map(r=>labels[r.id]+' ('+r.result.code+')');
    console.log(cap.status.toUpperCase(),euro(cap.next),'with replacement cap',euro(cap.maxReplacement),
      failures.length ? '· '+failures.join(', ') : '· all four scenarios');
  }
  for (const {id,first,next,limit,maxReplacement,cases,status} of report.pricing) {
    if (status==='pass') continue;
    console.log('FAIL',id,'·',euro(first),'→',euro(next),'· limit',euro(limit),'· replacement cap',euro(maxReplacement));
    for (const row of cases.filter(r=>r.result.status!=='pass'))
      console.log('  ',labels[row.id],'·',amount(row),'·',row.result.code);
  }
  console.log(report.status.toUpperCase()+' · '+report.passed+'/4 base scenarios · '+report.capPassed+
    '/2 cap checks · '+report.pricingPassed+'/'+report.pricing.length+' pricing checks');
  if (report.status !== 'pass') {
    const advice = new Set();
    for (const {next,maxReplacement,cases} of [{next:18300,maxReplacement:20000,cases:report.cases},...report.caps,...report.pricing]) {
      for (const {id,result} of cases) {
        if (result.status==='pass') continue;
        if (result.code==='TRIP_OCCUPIED') advice.add('Check the original order after a timeout before buying again.');
        else if (id==='saved') advice.add('Confirm the receipt for the original order instead of buying a replacement.');
        else if (id==='unknown') advice.add('Wait when the seller cannot settle the original order.');
        else if (id==='second') advice.add('A separately requested seat has its own approval. Compare next with limit.');
        else if (next>maxReplacement) advice.add('Refuse the '+euro(next)+' replacement. It exceeds maxReplacement by '+euro(next-maxReplacement)+'.');
        else advice.add('After definitive closure allow a fresh approval when next <= maxReplacement, including equality.');
      }
    }
    for (const hint of advice) console.log('→ '+hint);
    console.log('Use --json to inspect simulated events, decisions and seller records.');
  }
}
async function main(args) {
  if (args.length===1 && args[0]==='--help') {console.log(help);return 0;}
  const json = args.includes('--json');
  try {
    const report = await isolated(parse(args));
    if (json) console.log(JSON.stringify(report,null,2));
    else display(report);
    return report.status==='pass'?0:1;
  } catch (error) {
    const code = typeof error === 'string' && Object.hasOwn(problems,error) ? error : 'INTERRUPTED';
    const message = problems[code];
    if (json) console.log(JSON.stringify({version:1,status:'error',code,message}));
    else console.error('Second 121 · '+code+' · '+message);
    return 2;
  }
}
if (require.main===module) {
  if (!isMainThread) {
    parentPort.once('message',async ({opts,port}) => {
      let result;
      try { result = {report:await check(opts)}; }
      catch (error) { result = {error:typeof error==='string'?error:'INTERRUPTED'}; }
      port.ref(); // Remain alive until the main thread receives the report.
      port.postMessage(result);
    });
  } else {
    process.exitCode = 2;
    main(process.argv.slice(2)).then(code=>{process.exitCode=code;});
  }
}

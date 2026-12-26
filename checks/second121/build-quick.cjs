'use strict';
// Produce a single auditable file with no bundler or external packages.
const {readFileSync, writeFileSync} = require('node:fs');
const {join} = require('node:path');
const read = file => readFileSync(join(__dirname,file),'utf8').replaceAll('\r\n','\n');
const source = read('quick-runner.cjs');
const dependency = "const {PurchaseTrial, DecisionChecks} = require('./core.cjs');";
const core = read('core.cjs');
const end = 'module.exports = Object.freeze({BookingHistory, PurchaseTrial, DecisionChecks});';
if (!core.trimEnd().endsWith(end) || source.split(dependency).length!==2)
  throw new Error('Review the core or runner interface before rebuilding.');
const license = read('../../LICENSE').trimEnd();
const bundle = '// Second 121 · Run node second121-check.cjs --help\n/*\n'+license+'\n*/\n' +
  source.replace(dependency,()=>core.slice(0,core.lastIndexOf(end)).trimEnd());
const file = 'second121-check.cjs';
if (process.argv[2]==='--check') {
  if (read(file)!==bundle) throw new Error('Rebuild with node checks/second121/build-quick.cjs');
  console.log('Standalone runner matches its source and MIT license.');
} else if (process.argv.length===2) {
  writeFileSync(join(__dirname,file),bundle);
} else {
  throw new Error('Only --check is supported.');
}

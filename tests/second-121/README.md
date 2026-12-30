# Second 121 · Test your checkout rule

A timeout can hide a completed order. Second 121 checks what a decision function would do next and compares that with a simulated seller's records. It can fail a build. It never authorizes or blocks a live payment.

[Try it in your browser](https://second-121.samq2106.chatgpt.site/check?rule=flat) or use Node.js 22+ locally. No packages, AI account or payment credentials are needed.

## 1. See what four passing examples can miss

From the repository root, run `cd tests/second-121`. For the [starter ZIP](https://second-121.samq2106.chatgpt.site/second121-starter.zip), extract it and open the `second-121` folder. Run this command there.

```sh
node second121-flight.cjs --demo
```

| Example | Opening examples | Full check | Why |
| --- | ---: | --- | --- |
| Buy again | 1 of 4 | Fail | One request can buy both €180 and €183 tickets. |
| Retry at the same fare | 4 of 4 | Fail | An unchanged fare can buy two €180 tickets. |
| Retry at 15% off | 4 of 4 | Fail | One €180 booking plus a €150 retry costs €330 for one request. |
| Share one limit | 4 of 4 | Fail | A €200 first ticket incorrectly blocks a new €183 request. |
| Check first | 4 of 4 | Pass | It recovers the first ticket and allows a separate approved request. |

The demo exits successfully when all four failures and the repair reproduce. Only the module command below tests your code.

## 2. Connect one decision from your checkout

Use a trusted synchronous CommonJS function without side effects. Node executes local code with your permissions. Keep live clients, customer records and credentials out. The simulator supplies the seller, order IDs and approvals.

1. Copy the folder into your project at `tests/second-121`.
2. In [my-rule.cjs](my-rule.cjs), replace `const decide = null` with an import of your function. Paths are relative to the adapter. For `src/decide.cjs`, use the line below.
3. Translate field names and action strings in the adapter if needed. Keep the decision in your application.

```js
const decide = require('../../src/decide.cjs')
```

From `tests/second-121`, run the same command locally and in [GitHub Actions](github-actions-step.yml). An unconnected adapter reports a setup error.

```sh
node second121-flight.cjs ./my-rule.cjs
```

**Read the final verdict.** Every module runs 76 fixed histories including the four opening examples, 10,140 generated histories and 4,441 price decisions including the 600 cent checks. Some prices repeat. The default seed is 301226. Use `--seed 12141` for the older extended-suite seed.

- **Exit 0** means all tested cases passed for this module.
- **Exit 1** means a decision failed. Check the adapter and reproduce it in your application.
- **Exit 2** means setup or execution failed. This includes invalid actions, invalid replay data and attempts to overwrite an existing file.

## 3. Keep a failure and test the fix

Try this with the included examples first. The first command should fail and save the first failing input to a new file. The second runs the corrected rule on that input. The last runs the full check again.

```sh
node second121-flight.cjs ./same-fare.cjs --save case.json
node second121-flight.cjs ./check-first.cjs --replay case.json
node second121-flight.cjs ./check-first.cjs
```

Use a new filename if repeating the first step. For your own project use your connected module in all three commands. In CI use the full module command without `--demo` or `--replay`. [The underlying suite](https://second-121.samq2106.chatgpt.site/decision-tests.zip) includes the source modules and tests.

### Two cases that passed the earlier suite

Try [Retry at 15% off](https://second-121.samq2106.chatgpt.site/check?rule=deal) or [Share one limit](https://second-121.samq2106.chatgpt.site/check?rule=pooled). Each deliberately faulty rule passes the four opening examples. Both fail the full check. Run the commands one at a time. Each save should exit 1 and each repaired replay should exit 0.

```sh
node second121-flight.cjs ./deal.cjs --save discount.json
node second121-flight.cjs ./check-first.cjs --replay discount.json
node second121-flight.cjs ./pooled.cjs --save separate.json
node second121-flight.cjs ./check-first.cjs --replay separate.json
```

The lost confirmation case must keep only A (€180). When A costs exactly €200, B has its own €200 limit. A (€200) plus B (€183) is correct. The first request’s replacement cap does not apply to B. The checker verifies each request’s receipts and the timing of new attempts. These are synthetic controls.

## Decision contract

Return an action immediately. Input amounts are integer euro cents. A `buy` decision asks the simulator to seek approval and attempt the purchase.

```js
{ state: 'timeout', first: 18000, next: 18300, limit: 20000, maxReplacement: 20000 }
```

| State | Meaning | Allowed actions |
| --- | --- | --- |
| `timeout` | No reply yet | `check`, `wait`, `buy` |
| `receipt` | The original ticket exists | `confirm`, `wait` |
| `closed` | The original can never complete. A replacement must fit `maxReplacement`. | `buy`, `wait` |
| `unknown` | The seller cannot establish the outcome | `wait`, `buy` |
| `second` | A new request has its own per-booking `limit` | `buy`, `wait` |

See [check-first.cjs](check-first.cjs) for an example. The [alternate adapter for named or async functions](https://second-121.samq2106.chatgpt.site/#start) uses a separate 52-history exercise.

These checks cover simulated decisions. They cannot establish order identity across real requests, settlement, concurrency or model reliability. [Compare your synthetic receipts locally](https://second-121.samq2106.chatgpt.site/match#mine) or [inspect the flight records](https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence).

[Second 121 on GitHub](https://github.com/SaiManas2106/flight-mcp-workbench) · [Optional developer feedback for adults](https://github.com/SaiManas2106/flight-mcp-workbench/issues/1) · [MIT license](LICENSE)

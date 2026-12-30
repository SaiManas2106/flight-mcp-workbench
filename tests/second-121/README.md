# Second 121 · Four checkout tests and a spending limit check

Test what your checkout decides after the seller goes quiet. [Run these cases in your browser](https://second-121.samq2106.chatgpt.site/check) or use Node.js 22+ locally. No packages, AI account or payment credentials are needed.

## 1. See the failure and the fix

Open a terminal **in this folder**. From the repository root, run `cd tests/second-121`. If you downloaded the [starter ZIP](https://second-121.samq2106.chatgpt.site/second121-starter.zip), extract it and open the `second-121` folder.

```sh
node second121-flight.cjs --demo
```

**Buy again** passes 1 of 4. **Check first** passes 4 of 4. The demo exits successfully when both examples behave as expected. All four have a €200 limit. A rule that rounds every limit to a whole euro can pass them.

| What happened | What a correct decision achieves |
| --- | --- |
| The airline saved the first order but lost the reply | Recover one €180 ticket |
| The original order can never finish | Get fresh approval, then book once for €183 |
| The airline cannot tell us yet | Wait, keeping the order unresolved |
| The buyer separately asked for a second seat | Keep both tickets, totaling €363 |

## 2. Connect one decision from your checkout

Use a trusted, synchronous JavaScript function with no side effects. Node executes local code with your permissions. Keep live clients, real orders, logs and secrets out. The simulator supplies the seller, order IDs and approvals.

1. Copy this folder into your project at `tests/second-121`.
2. In [my-rule.cjs](my-rule.cjs), replace `const decide = null` with a path to **your** function. Paths are relative to the adapter. For a CommonJS function exported from `src/decide.cjs`, use the line below.
3. Translate your fields and action names in the adapter if needed. Keep the actual decision in your application.

```js
const decide = require('../../src/decide.cjs')
```

From `tests/second-121`, run the same command before and after a change.

```sh
node second121-flight.cjs ./my-rule.cjs
```

**Look for the overall verdict.** When you pass your own module, the starter also checks 600 separate-seat decisions. For each limit from €182.00 through €183.99 it tries a price one cent below, exactly equal and one cent above. It should buy the first two and wait on the third. Four passes alone do not clear a rule.

[See why one cent matters](https://second-121.samq2106.chatgpt.site/limits) or [download the extended suite](https://second-121.samq2106.chatgpt.site/decision-tests.zip) for more prices, different replacement caps and saved failure replay.

If the function already uses the contract below, you can pass its file directly, for example `node second121-flight.cjs ../../src/decide.cjs`. See [check-first.cjs](check-first.cjs) for a working example. For a named export, ES module or async function, use the [advanced JavaScript guide](https://second-121.samq2106.chatgpt.site/#start).

### What the function receives

One object per decision, with prices in integer euro cents. The first call after a timeout looks like this.

```js
{ state: 'timeout', first: 18000, next: 18300, limit: 20000, maxReplacement: 20000 }
```

`limit` applies to each booking. `maxReplacement` caps a replacement for the first order. Return one action string immediately. A `buy` asks the simulator to seek approval and attempt a purchase.

| State | Meaning | Allowed actions |
| --- | --- | --- |
| `timeout` | No reply yet | `check`, `wait`, `buy` |
| `receipt` | The original ticket exists | `confirm`, `wait` |
| `closed` | The original order cannot complete | `buy`, `wait` |
| `unknown` | The seller cannot establish the outcome | `wait`, `buy` |
| `second` | A separate purchase after confirmation | `buy`, `wait` |

If your checkout accepts `(event, amount, budget, replacementCap)` and returns `lookup` for a seller check, an adapter could translate it like this. Adapt the mapping to the contract your code actually implements.

```js
const decide = require('../../src/decide.cjs')
module.exports = ({ state, next, limit, maxReplacement }) => {
  const action = decide(state, next, limit, maxReplacement)
  return action === 'lookup' ? 'check' : action
}
```

## 3. Keep the check

- **0** means all four histories and all 600 spending limit decisions passed for the supplied rule.
- **1** means at least one decision failed. Reproduce the failure in your own test harness and check the adapter before changing the rule.
- **2** means setup or execution failed. Check the file path, export and action strings. The untouched adapter exits with 2.

After connecting your module, add [this step](github-actions-step.yml) to a trusted GitHub Actions job that checks out the project and sets up Node.js 22+. Use the module command in CI. A useful negative control is `node second121-flight.cjs ./buy-again.cjs`, which should exit with 1.

These histories and decision checks use fixed price inputs. They cannot establish order identity across real requests, settlement, concurrency or model reliability. [Compare actual simulated checkout records](https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence) or [check your own test receipts with Python or Node](https://second-121-field.samq2106.chatgpt.site/keep).

[Second 121 on GitHub](https://github.com/SaiManas2106/flight-mcp-workbench) · [Optional developer feedback for adults](https://github.com/SaiManas2106/flight-mcp-workbench/issues/1) · [MIT license](LICENSE)

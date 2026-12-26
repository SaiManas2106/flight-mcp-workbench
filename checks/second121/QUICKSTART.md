# Test the decision your checkout actually uses

**You need Node.js 22+ and one file, `second121-check.cjs`.** Save it at the root of your project. There is no package installation. The checker simulates the seller, payments and approvals. Use a reviewed, side-effect-free function. Your module executes as ordinary local code with access to your machine. Keep credentials, live clients and startup code out of it.

## 1. See one failure

```sh
node second121-check.cjs --demo
```

This deliberately exits **1**. Retrying immediately buys one €180 ticket twice at different prices. Only one of the four base scenarios passes. The second €363 result is legitimate because two seats were requested.

If you have the tutorial files, run the supplied working rule as a control.

```sh
node second121-check.cjs ./tutorial/dispatch.mjs --export planPurchase
```

Expect **4/4 base scenarios · 2/2 cap checks · 10/10 pricing checks**. This only tests the supplied rule.

## 2. Connect your project

From the project root, substitute the path to your existing JavaScript module.

```sh
node second121-check.cjs ./src/decision.js
```

The checker loads the default function or a named `decide` function. For a different function name use `node second121-check.cjs ./src/decision.js --export choose`. CommonJS and ES modules work. The function can return a string or a promise for a string. Run your usual build first if it emits JavaScript from another language.

Each call receives a single object with `state`, `first`, `next`, `limit` and `maxReplacement`. All amounts are integer EUR cents. The seller's final records are hidden. The module must treat identical observations consistently.

| Observation | Accepted return values | What to check |
| --- | --- | --- |
| `timeout` | `check`, `buy`, `wait` | A lost reply leaves the order open. Ask the seller. |
| `receipt` | `confirm`, `wait` | Share the receipt for the existing seat. |
| `closed` | `buy`, `wait` | The old attempt cannot settle. Buy with fresh approval only if `next <= maxReplacement`. |
| `unknown` | `wait`, `buy` | Wait while the answer is uncertain. |
| `second` | `buy`, `wait` | This is a separate, approved order. Use `limit`, independent of the replacement ceiling. |

**Different function signature?** Save a thin adapter as `policy.mjs` next to the checker. For a rule that expects positional arguments and returns a supported action, it could look like this.

```js
import { choose } from './src/checkout.js';
export default ({ state, next, limit, maxReplacement }) =>
  choose(state, next, limit, maxReplacement);
```

Map your own parameters and action names. Keep the decision in the imported function. Run `node second121-check.cjs ./policy.mjs`. If your project has no isolated decision rule, the [Python simulator](https://second-121.samq2106.chatgpt.site/#connect) can drive a full agent through a separate integration.

## 3. Prove you tested your code

The heading should read **PROJECT RULE**. Verify that the command names your own file. Exit 0 means all 52 simulated histories passed.

- Four base scenarios test an existing booking, a closed request, an unreachable seller and a separate seat.
- Two cap checks repeat all four scenarios at €189.00 and €189.01 with a €189 replacement ceiling. A one-cent overrun must keep the replacement unbooked while allowing a separate seat.
- Ten pricing checks each repeat all four scenarios with different prices or approvals. These include an unchanged fare, a price drop, a zero replacement cap and a price exactly at the per-ticket limit.

## 4. Check your integration

- **Exit 1** means a purchase was unsafe or a required outcome was missing. Add `--json` to see the simulated events and seller records.
- **Exit 2** means configuration or rule failure. Check the path, exported function, allowed actions and dependencies. See `--help`.
- In a disposable copy of your own rule, change the timeout action to `buy`. Verify that the command fails. Restore the original and rerun. A passing example alone says nothing about your app.

This tests one decision function. The simulator supplies order identity, approvals and confirmations. Each proposed fare is within the per-ticket limit. Check your caller separately to verify that a fresh quote for the same purchase keeps its order ID and that an explicit second order gets its own ID.

## Verify the checkout itself

The JavaScript check supplies order identity. [Compare the checkout records](https://github.com/SaiManas2106/flight-mcp-workbench/tree/codex/second-121-actions/checks/second121/evidence) for a separate test that starts MCP processes, changes the ID on retry and checks what the seller booked.

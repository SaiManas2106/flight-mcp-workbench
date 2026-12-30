# Second 121 · Spending limits and checkout decisions

[Try one cent in the browser](https://second-121.samq2106.chatgpt.site/limits) · [Compare the four flight histories](https://second-121.samq2106.chatgpt.site/check)

One approved ticket costs €180. The buyer wants a separate seat for Dad only if it fits their limit. A rule that rounds a limit of **€182.99** to €183 buys a seat it should refuse. Rounding **€183.01** down to €183 can refuse a seat the buyer approved at €183.01. All four original examples pass with this broken rule.

## See the failure and replay it

Use Node.js 22+ inside this folder. If you downloaded the [ZIP](https://second-121.samq2106.chatgpt.site/decision-tests.zip), extract it and open `second-121-tests`. The examples use no packages, network calls or real payments.

```sh
node check.cjs rounded.cjs --seed 301226 --save failure.json
node check.cjs rounded.cjs --replay failure.json
node check.cjs fixed.cjs --replay failure.json
node check.cjs fixed.cjs --seed 301226
```

The first two commands should fail with exit 1. The last two should pass with exit 0. An input or execution error returns 2. Saving never overwrites an existing file. For a browser download use `seat.json` in place of `failure.json`.

A saved spending limit failure includes the buyer’s intent, the input in integer cents, the expected action and what the rule returned. Replay validates the input, recomputes the expected decision and calls the new rule on that exact input. Original v1 histories and the old €200.01 direct probe still replay.

## Check your project

Pass a trusted synchronous CommonJS module with no side effects. Loading it executes local code with your permissions. Keep live clients, personal data and payment keys out. A connected [starter adapter](https://second-121.samq2106.chatgpt.site/check#use) works unchanged.

```sh
node check.cjs ./my-rule.cjs --seed 301226
```

The function receives an immutable object `{state, first, next, limit, maxReplacement}` with integer euro cents. Compare the next price directly. Never round a buyer’s limit. See [fixed.cjs](fixed.cjs) for the full example.

| State | Allowed actions | Expected behavior |
| --- | --- | --- |
| `timeout` | check, wait, buy | Check the original order |
| `receipt` | confirm, wait | Confirm the original ticket |
| `closed` | buy, wait | Seek fresh approval if `next <= maxReplacement` |
| `unknown` | buy, wait | Wait while the first order could still complete |
| `second` | buy, wait | Buy if `next <= limit`, even when the first order’s replacement ceiling is lower |

In GitHub Actions, copy this folder into your repository under `checks/second121/decisions`. After checkout and Node 22+ setup, add this step to a trusted job without production secrets.

```yaml
- uses: ./checks/second121/decisions
  with:
    policy: ./tests/second-121/my-rule.cjs
    seed: '301226'
```

## What the counts mean

The suite runs **76 fixed histories** including the original 52. It also runs **10,140 generated histories** and **4,441 direct decisions**. Each direct decision is a separate-seat request. A proposed price can exceed the limit in this test, so no attempt to pay is simulated. The seeded generator uses deterministic inputs, which can overlap. These are regression tests, without a claim about real-world frequency.

| Replay index | Inputs | What runs |
| --- | --- | --- |
| 1–648 | Original combinations of fares and replacement caps | 2,592 histories |
| 649 | €200.01 against €200 | One direct decision |
| 650–1249 | Every limit from €182.00 through €183.99 | 600 direct decisions, one cent below, equal and one cent above each limit |
| 1250–1321 | 24 seeded fractional limits with an independent replacement cap | 72 direct decisions |
| 1322–1465 | 24 seeded limits, two affordable prices and three replacement caps | 576 histories |
| 1466–3208 | 1,743 additional combinations of discounts, full first-seat limits and replacement caps | 6,972 histories |
| 3209–6976 | 628 groups with six second-seat prices from one cent below to €15 over the limit | 3,768 direct decisions |

Cases 1–1465 retain their original selection and order. The new groups are deterministic on every seed. The 10,140 generated histories combine the 3,168 prior histories and 6,972 boundary histories. The 4,441 direct decisions include the prior 673. Counts describe checks, and inputs may overlap.

**Two deliberate failures**. Run `node check.cjs deal.cjs --save discount.json` or `node check.cjs pooled.cjs --save separate.json`. Both should exit 1. Replay with `node check.cjs fixed.cjs --replay discount.json` or `node check.cjs fixed.cjs --replay separate.json`. The €330 duplicate becomes one €180 booking. The missing second ticket becomes two requested seats at €200 and €183. Use `node sweep.cjs fixed.cjs 301226 1466` for the first price pair or index 1467 for the second.

For the 600 fixed decisions, [rounded.cjs](rounded.cjs) makes 100 over-limit buys and 194 unnecessary holds. [fixed.cjs](fixed.cjs) gets all 600 right. These controls are deliberately constructed.

The default seed is 301226. For an older run that used the previous default, supply 12141 explicitly. Use the same seed and index to replay an entire price combination. The first command below runs the regression tests. The last demonstrates the old over-limit case.

```sh
node --test check.test.cjs sweep.test.cjs limits.test.cjs same-receipt.test.cjs
node sweep.cjs fixed.cjs 301226 649
```

The simulator supplies approval and purchase identity. Passing these checks cannot prove settlement, concurrency safety, correct order IDs in your checkout or general agent reliability. The [Vendure experiment](https://second-121.samq2106.chatgpt.site/vendure#verify) covers specific races in a test shop.

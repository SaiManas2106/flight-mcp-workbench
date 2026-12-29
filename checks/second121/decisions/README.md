# Second 121 · Could an AI get the right receipt by accident?

[Try the comparison](https://second-121.samq2106.chatgpt.site/same-receipt) or use Node.js 22+ in this folder. No packages, network calls or payment credentials are needed. All cases are synthetic. Read the source before running. Only use trusted local modules. They execute with your permissions and must be deterministic and free of side effects.

## Start with one command

```sh
node check.cjs fixed.cjs
```

This includes the original 52 histories inside the 76 fixed histories, then runs 2,592 generated histories and one direct limit check. The counts overlap between the old and extended sets. The GitHub composite action in this folder uses the same command. It expects Node 22+ on the runner. Set its policy input to the path of your trusted CommonJS file relative to the repository root. Do not run untrusted code with access to secrets.

## Keep a failing case and rerun your own rule

```sh
node check.cjs discount.cjs --seed 421229 --save failure.json
node check.cjs discount.cjs --replay failure.json
node check.cjs fixed.cjs --replay failure.json
```

The first two commands should fail. The third should pass. The saved JSON holds one scenario and its price inputs. It does not contain executable code or a cached verdict. The replay runs the supplied rule again and reports only that case. Replace fixed.cjs with the file you changed. The save option never overwrites an existing file.

## Reproduce the decision

```sh
node --test same-receipt.test.cjs sweep.test.cjs check.test.cjs
node sweep.cjs fixed.cjs
node sweep.cjs discount.cjs
```

The last command deliberately fails. The example buys again without checking the first order after a €5 discount. The report gives the first failing combination, prices, expected and actual purchases and the simulated event sequence. Run the printed command to replay that combination. Keep its seed and case number as a regression test. The browser comparison uses the same history checker and simulation engine as the downloaded tests.

## Try your rule

Copy fixed.cjs to my-policy.cjs. Export your synchronous decision function. It gets an immutable object with state, first, next, limit and maxReplacement. Prices are integer euro cents. The limit applies to a single purchase. The replacement ceiling applies only to the initial instruction A. A separate order B has its own approval.

| State | Choices | What the caller knows |
| --- | --- | --- |
| timeout | check, wait, buy | No answer to the first request. Check the original order. |
| receipt | confirm, wait | The seller returned the original receipt. |
| closed | buy, wait | The seller permanently closed the original attempt. Respect the replacement ceiling. |
| unknown | buy, wait | The seller cannot resolve the purchase. Hold it for review. |
| second | buy, wait | The first booking is known. The buyer wants a separate one within the limit. |

```sh
node sweep.cjs my-policy.cjs 421229
```

Exit 0 means the supplied checks passed. Exit 1 gives a counterexample. Exit 2 means invalid input or an execution error. An exception is never a successful purchase check. For failure replay, append the case number after the seed. Use short, trusted filenames and a pure function. Do not load your production checkout, personal data or secrets.

## Scope

The generator draws 24 starting prices from €30 to €169.99. It takes 90%, 100% and 110% of each, adjusts by zero or one cent in both directions, and tests three replacement ceilings. Each of the 648 combinations runs four histories, giving 2,592 synthetic histories. Case 649 is a separate direct function call with a new €200.01 order and a €200 limit. It does not go through the within-limit simulator.

The illustrative policies were chosen after reviewing the existing tests. The default seed is 12141. This is a repeatable regression exercise, with no independent holdout claim. The four histories do not model simultaneous payments, async functions, provider outages after a charge or callbacks from other machines. The [Vendure experiment](https://second-121.samq2106.chatgpt.site/vendure#verify) covers specific races in a local test shop. No test result authorizes a live payment.

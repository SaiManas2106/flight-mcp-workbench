# Would your AI pay twice?

[Watch one minute](https://second-121.samq2106.chatgpt.site/#watch) · [Try the checkout](https://second-121.samq2106.chatgpt.site/vendure) · [See the workflow](../../../.github/workflows/vendure.yml)

The buyer wants one pair of €180 headphones. The app freezes after payment. A retry risks a second pair. Waiting forever risks receiving nothing. Which record would let your AI tell the difference?

The **unpaid** experiment recreates five interrupted carts. The shop closes a request before payment, the buyer approves again, and four workers try to continue. Only one can pay. In **inflight**, the old request was already admitted. The agent waits for the original receipt. In **uncertain**, no closure evidence arrives and the cart stays unpaid.

## Challenge the result in seconds

From this folder with Node 24, run the following. The two checkers are separate implementations written for this project. The JavaScript check needs no installed packages. The second command should exit 1.

```sh
node receipt-check.js report.json 5
node receipt-check.js report.json 5 --swap
node --test receipt-check.test.cjs
```

The first command compares 90 original cart identities to approvals, submitted requests, merchant records and returned receipts. It finds 80 simulated payments and 10 intentionally unpaid carts. The next command switches two receipts for the same buyer, item and price in memory. All the money still adds up. A receipt belongs to the wrong purchase, so the checker must fail. The saved file stays intact.

## Reproduce the result in a new shop

The workflow uses a fresh GitHub-hosted runner and its run ID as the random seed for 26 more cases. It checks the raw rows with Python and JavaScript, then deliberately swaps receipts. To repeat a particular run locally, substitute its numeric run ID for the seed, use two rounds and run both checkers. Machine timing and cart IDs will vary.

The shop engine is [Vendure Core 3.9.0](https://github.com/vendure-ecommerce/vendure/tree/v3.9.0/packages/core). We supplied the integration, approval logic, scenarios, test payment wrapper and checks. The workflow demonstrates reproducibility. It cannot establish independent human validation, production safety or a Vendure endorsement.

---
# Second 121 × Vendure • One pair, one payment

A buyer approved €180 for one pair of headphones. The app closed. The store still shows an open cart. Can an agent finish the order even if the first request is on its way?

The earlier shop had no way to close that first attempt. Its five unpaid carts stayed pending. This replay creates five **new** copies of that case using the same scripted buyers, product, amount, interruption and retry pattern. Each one reached the original pending state. Only after the shop retired the first payment permission and the scripted buyer approved the exact terms again did the new integration finish each cart. The observer checked the same native cart ID before and after payment in each replay.

## Check the records offline

Run these commands from the extracted directory using Python 3.12. This check and the original approval and evidence tests need only the standard library.

```sh
python3.12 -B verify.py report.json
python3.12 -B -m unittest test_records test_approvals
```

The checker reads the recorded shop orders, payment rows, intermediate snapshots, merchant decisions, approval events, worker logs and HTTP windows. It checks the source hashes for the runner, the unmodified Second 121 approval and transaction modules, and fingerprints recorded for the published Vendure services. It checks consistency of the supplied evidence. It does not authenticate a third party's measurements.

## Run a fresh shop

Tested on Linux x86-64 as an ordinary non-root user, Python 3.12, Node.js 24 and npm 11. Use a short local temporary path for PostgreSQL sockets. Review dependencies before installation. The setup downloads pinned packages from npm and PyPI. The tests run locally with synthetic data. They need no accounts or payment credentials.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --ignore-scripts --no-audit --no-fund
.venv/bin/python -B -m unittest test_records test_approvals test_consent
.venv/bin/python -B run.py --rounds 5 --seed 121 --out replay.json
.venv/bin/python -B verify.py replay.json
```

Always run the verifier after collection. A nonzero exit indicates a failed check or an inconclusive trial, including missing timing overlap. Keep the output for inspection. Use a new filename each time. Try one round for a quick check or three rounds with seed 702 for a different launch order. Native IDs, timings and which worker wins may change.

## Read the results

The five recorded rounds cover 65 scenarios with 90 distinct carts. In each round, the eight original guarded cases cover 13 purchases. Three more cases test other interruption points. Two controls deliberately leave a cart unpaid.

| Case | Expected shop result in one round |
| --- | --- |
| unpaid | A worker dies before payment. Four processes race with one renewed approval. Exactly one pays the original cart. |
| race | Eight concurrent attempts share one approval. One payment. |
| restart | Confirmation lost. Exact, renamed and €183 retries blocked. Receipt recovered. |
| parallel | Two authorized purchases, three workers per purchase. Two overlapping payment requests. |
| repeat | A deliberate second purchase after confirmation succeeds. A relabeled retry fails. |
| overtake | A waits, B finishes first. Each receipt matches its own approval. |
| buyers | Two buyers both use label A. Two payments. |
| twins | Both purchases settle and both workers exit. Two receipts recovered correctly. |
| late | Closure wins inside the payment handler. The old request is refused, the fresh approval pays once. |
| inflight | The original payment wins the permission. Closure is refused, only the original payment completes. |
| lost | The resumed checkout loses its confirmation. A new process recovers the receipt. |
| declined | The buyer declines. A €183 proposal also fails. Zero payments. |
| uncertain | The host lacks closure capability. It cannot infer failure from an empty cart payment history. Zero payments. |

The primary replay recorded 65 settlements for the 65 approved purchases in the eight original cases. The three extra interruption cases produced 15 more single settlements. Ten control carts stayed unpaid. Vendure saw 85 payment requests across all cases, including five requests refused inside the handler. The database contained 80 payments. No real money moved.

## What makes a retry safe here

- The trusted host records the original instruction independently from any agent and keeps the existing Second 121 settlement journal. Only this host can accept a new confirmation. Scripted decisions stand in for a buyer.
- The host binds a single native cart before the first payment. The new `permit.cjs` is a Vendure PaymentMethodHandler extension and the only payment route in this shop. It checks the registered customer, cart, line, amount, currency, pickup, purchase and attempt. It calls Vendure's dummy handler only after winning an atomic transition from ready to claimed.
- The host can permanently close a ready permission under the same SQLite write lock. Once claimed, it cannot close it, even when Vendure shows no payment. A lookup alone cannot buy. An explicit closure check, matching fresh consent and a second journal claim allow at most one continuation on the very same cart. The original authority stays retired. `continuation.py` stores the anonymous cart session privately in the temporary shop for this purpose.
- The two delay cases pause requests inside the actual handler on opposite sides of its atomic transition. Worker exits 71 and 72 stop processes before payment and after the acknowledgement but before the guard receives it. Other processes continue. Observer queries read native PostgreSQL tables separately from the permission and approval journals. Doctoring a receipt, dropping closure or changing consent is tested in `test_records.py`. The timing tests use overlapping requests, without claiming simultaneous database commits.

## Boundaries

This is a local integration test designed and run by the project. Vendure Core 3.9.0 is independently developed. The payment extension, fault injection, shopper scripts and observer are ours. The tests use Vendure's Shop API, PostgreSQL 16.2, one machine, a trusted durable store and a single configured payment route. No external tester, live AI model, actual shopper or bank participated. The source of Vendure itself was unchanged.

Do not apply this recovery to a previous checkout that had no such permission in place. Mere absence of payment, a timeout, a lost session or an untrusted status is insufficient. A worker dying after the merchant claims permission but before settlement can still require manual reconciliation. Missing evidence, a changed cart or missing consent must stop automation. This is not a production payment service. Provider outages, rollback across machines, alternative payment routes and compromised storage are outside the experiment.

[Interactive replay](https://second-121.samq2106.chatgpt.site/vendure) · [Earlier experiment](https://second-121.samq2106.chatgpt.site/vendure-before.zip) · [Vendure](https://github.com/vendurehq/vendure)

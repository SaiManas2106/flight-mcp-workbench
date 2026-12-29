# Second 121 × Vendure • One pair, one payment

A buyer approved €180 for one pair of headphones. The app closed. The store still shows an open cart. Can an agent finish the order even if the first request is on its way?

The earlier shop had no way to close that first attempt. Its five unpaid carts stayed pending. This replay creates five **new** copies of that case using the same scripted buyers, product, amount, interruption and retry pattern. Each one reached the original pending state. Only after the shop retired the first payment permission and the scripted buyer approved the exact terms again did the new integration finish each cart. The observer checked the same native cart ID before and after payment in each replay.

## Can a correct total hide an impossible receipt?

In a recording of two approved purchases, the first receipt has the right buyer, order and amount. Move just the recovery events to before the original cart exists. The total still balances. Both checkers must now reject the record. Change the order of the worker rows instead and both must accept it.

From this directory, run the following with Node.js 22+ and Python 3.12. The comparison uses only standard libraries, writes no files by default and needs no credentials. It can take about 15 seconds. Set `PYTHON` to your interpreter if it is not called `python3`.

```sh
node cross-check.cjs report.json 5
```

The previous [JavaScript and Python readers](https://github.com/SaiManas2106/flight-mcp-workbench/tree/3334074b02e43045bc197b1716d4af83724349d4/checks/second121/vendure) rejected 20 and 45 of 55 deliberately changed copies respectively. Both missed receipts that predated their carts. This revision rejects all 55 in both languages. These are eleven changes repeated across five rounds. They include swapped receipts, wrong price or product, bad approval times, merged customers, unaccounted activity, changed retry items and early recoveries. Each test changes an in-memory copy. The unmodified five-round recording stays intact.

The same command tests 21 further contradictions, 15 incomplete or unsupported observations and five valid controls. For a shorter demonstration use the commands below. The last two intentionally return exit 1.

```sh
node receipt-check.js report.json 5
node receipt-check.js report.json 5 --swap
node receipt-check.js report.json 5 --early
```

| Status | Exit | How to use it |
| --- | ---: | --- |
| verified | 0 | This export met the expected checks for the scripted experiment. |
| inconsistent | 1 | The records contradict the scenario or each other. Inspect the reason and preserve the original. |
| inconclusive | 2 | Evidence was unavailable, incomplete, unsupported or the intended race did not occur. Collect better evidence. |

Both nonzero results stop a test run. **No result grants permission to pay.** Check the seller before acting on an unresolved payment. This verifier does not call the checkout. The adapter enforces payment permissions separately.

Join the receipt to the approved action and native cart. Compare the buyer’s decision, preparation, eligible payment attempt and result on one monotonic clock per scenario. The first request in the late case was refused and cannot justify the receipt. Confirm that approval for a continuation follows documented closure. Compare HTTP windows only with one another. A second authorized order may finish first. The harness records worker phases and only some of them are sequential. These assumptions do not extend to clocks on different machines.

The script accepts an explicit expected round count so a missing round cannot disappear by changing the count in the file. The two checkers are separate implementations of the same experiment. Agreement cannot establish authenticity or rule out a shared blind spot. Both compare recorded source fingerprints. Python additionally checks the local harness files.

## Check the records offline

Run these commands from the extracted directory using Python 3.12. This check and the original approval and evidence tests need only the standard library.

```sh
python3.12 -B verify.py report.json 5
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
.venv/bin/python -B verify.py replay.json 5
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

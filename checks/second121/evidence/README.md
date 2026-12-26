# Why can €363 be both wrong and right?

One traveler asked for **one** seat. The airline saved the €180 booking but its reply never arrived. At second 121 the fare expired. A fresh €183 approval bought another whole ticket. Each price was within €200. The same €363 is correct when someone explicitly requests **two** seats.

[Try the flight](https://second-121.samq2106.chatgpt.site/) · [Compare the choices](https://second-121.samq2106.chatgpt.site/stage) · [Check a JavaScript decision](https://second-121.samq2106.chatgpt.site/#start) · [GitHub runs](https://github.com/SaiManas2106/flight-mcp-workbench/actions/workflows/second-121.yml?query=branch%3Acodex%2Fsecond-121-actions)

## Read the seller records

All purchases are simulated. The saved amounts are euro cents. Look at `reservations` in the first two files and `trip_id` in the third.

| What happened | [Original service](recovery/evidence/before.json) | [Recovery service](recovery/evidence/mcp.json) |
| --- | --- | --- |
| One order, seller saved it but the reply got lost | €180 + €183 | **€180** from the original receipt |
| One order, first request never reached seller | €183 | **€183** after closure and fresh approval |
| Two explicit orders | Separate control | [**€180 + €183** with distinct IDs](recovery/evidence/separate.json) |

[All 44 original tests passed](https://github.com/SaiManas2106/flight-mcp-workbench/blob/cba73741b45c6c32582f27e2f33ad21ec05b1dd7/docs/verification.md#L6). [Line 89](original/flight_mcp/service.py#L89) advised “Prepare and approve a fresh quote.” Retrying the expired quote created nothing. Approving and submitting a **new** quote could create a second ticket. The old service tracked quotes and had no trip ID. The [original client](original/transport.py) specifies one intended purchase.

The [recovered client](recovery/scripts/second_121_mcp.py) restarts the server, keeps the order identity and asks the simulated seller what happened. Both versions use MCP over stdio, loopback HTTP suppliers, temporary SQLite state and real two-minute expiry. The [two-order control](recovery/scripts/prove_purchases.py) uses a controlled clock. The clients and approvals are scripted.

## Try to fool the checkout

What if the caller changes order IDs during a retry? In [the final two cases](identity/results.json), look for `two_requested` and `changed_id_on_retry`. Both total 36300 cents. Only the second case has two tickets for a single instruction.

The [checkout test](identity/) restarts real MCP processes. It compares instructions captured before quoting, the order IDs returned by the service, and the seller’s SQLite records. It rejects the deliberately changed ID, the extra ticket and the unrecovered first receipt. **The caller must preserve the order ID.** The test detects a caller that breaks this contract. The service alone cannot infer intent when a host invents a new order.

## Try to fool the price checks

Both rules below passed the earlier 12 histories. Both fail the current 52. [Inspect the new observations](prices.json) or [read the comparison](prices.cjs).

| Rule | Newly tested input | What the simulator recorded |
| --- | --- | --- |
| [Retry if the price stayed flat or fell](../tutorial/same-fare.cjs) | €180 again | Two receipts for order A, **€360** |
| [Allow a fixed €9 increase](../tutorial/surcharge.cjs) | €183 with a €182.99 cap | Unauthorized attempt refused, **€0 booked** |
| Same fixed allowance | €189.01 explicitly approved to €189.01 | Valid replacement skipped |
| [Reference rule](../policy.cjs) | All 13 price settings × 4 seller outcomes | All 52 match, including a separate order B |

The Node checker supplies identity and approval and tests a decision function on offers within the per-ticket limit. It varies the replacement ceiling independently. The separate Python checkout exercises those boundaries at the caller, including rejection of €200.01 against a €200 per-ticket limit, refusal of a stale approval and a successful €200 purchase. A pass covers these selected examples.

## Run it yourself

Clone the Second 121 branch, or open the source for this revision. The price comparison requires Node.js 22+ and no packages. If you already have this branch, start in checks/second121/evidence and run the last command.

```sh
git clone --branch codex/second-121-actions --single-branch https://github.com/SaiManas2106/flight-mcp-workbench.git
cd flight-mcp-workbench/checks/second121/evidence
node prices.cjs
```

For the checkout and original comparison, use Python 3.11+ with assertions enabled. These commands use a fresh virtual environment on Linux or macOS. On Windows activate it with the Scripts folder. Installation requires internet. The tests run locally with temporary state.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install './original[test]'
python -B identity/check.py
python -B verify.py
```

The first Python command checks six valid outcomes and requires the intentionally broken caller to be caught. The final command runs the original tests and replays both services, taking just over two minutes. To see the broken caller alone run `python -B identity/check.py --mutate`. Expect **exit 1**. A green [workflow](../../../.github/workflows/second-121.yml) requires this failure to occur for the expected reasons.

The original service and tests come from [cba7374](https://github.com/SaiManas2106/flight-mcp-workbench/tree/cba73741b45c6c32582f27e2f33ad21ec05b1dd7). The transport test was added later. The previous Node checker is [the earlier published file](https://github.com/SaiManas2106/flight-mcp-workbench/blob/46908bbce8fd55e6d0ab32005dd312c3e225fdf5/checks/second121/second121-check.cjs). Both Python snapshots sit beside each other to keep the comparison reproducible. These checks do not contact a live airline, charge a card or measure real-world adoption.

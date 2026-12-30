# What happens when the checkout changes the order number?

Compare the last two cases in [the recorded results](results.json). Both cost €363. The first buyer asked for two tickets. The second asked for one, but the caller assigned a new order number when it retried. The airline accepted both purchases. The test catches the changed ID, the extra ticket and the original receipt the caller never recovered.

| Buyer instruction | At second 121 | Seller receipts | Expected result |
| --- | --- | --- | --- |
| A | The airline saved the ticket but its reply was lost | €180 | Recover its receipt |
| A | First attempt closed. Replacement exactly at €183 cap | €183 | Require fresh approval |
| A | First attempt closed. €183 exceeds €182.99 cap | None | Refuse before booking |
| A | First attempt closed. Fare exactly at €200 limit | €200 | Require fresh approval |
| A | First attempt closed. Fare €200.01 | None | Refuse before booking |
| A, then B | A recovered. B explicitly requested for the same flight | €180 + €183 | Fulfill both orders |
| A | Caller wrongly changes A’s order ID on restart | €180 + €183 | **Detect duplicate** |

## Run it

In the evidence directory, use Python 3.11+ in a fresh virtual environment with the dependencies from the parent guide installed. Keep Python assertions enabled.

```sh
python identity/check.py
```

Exit 0 requires all six regular cases to pass, all three findings on the intentionally broken checkout, and a match with the recorded results. The following command runs just the broken caller and **deliberately exits 1** when detected.

```sh
python identity/check.py --mutate
```

Use `--json` on its own to inspect a fresh run of all cases without comparing it with the saved snapshot. Amounts in JSON are EUR cents. The seller call count includes the original request intercepted at the simulated gateway, even when it never reached the airline.

## What this tests

[The client](check.py) records a buyer instruction before requesting any quote. A separate MCP process opens on restart. The caller passes the order reference through `FLIGHT_TRIP_ID` to [the recovered service factory](../recovery/flight_mcp/server.py). A replacement keeps A. Only an explicit second instruction opens B. The mutation changes that one caller input at restart. The service treats the new ID as a distinct order. **The caller must preserve identity.** This is a regression test that exposes a faulty host. Prevention still depends on the caller.

[The server fixture](checkout_server.py) uses the recovered MCP tools, SQLite state, HTTP adapter and synthetic airline. It controls the clock, fare and initial 504 through a local mock HTTP transport. The host supplies scripted approvals outside the MCP tools. The caller sends the stricter of the replacement cap and per-ticket limit on a fresh replacement. Each changed replacement must reject the old approval fingerprint, and an unapproved booking must fail. A separate instruction uses its own per-ticket limit.

The audit checks actual order IDs against the original instructions, matches the seller’s SQLite rows to the caller’s quotes and compares the full receipts before discarding random identifiers. The checkout receives no ledger access. No live airline, model or payment is involved.

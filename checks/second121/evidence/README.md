# Second 121 · Reproduce both findings

[Recheck the receipts without installing anything](https://second-121.samq2106.chatgpt.site/evidence) · [Run #33](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52786733049) · [Downloadable records](records.json)

Open the linked run and read its **Summary**. The job named **Reproduce the duplicate, the recovery and the Orlando cancellation** writes both results there. A green run means the original failure was reproduced and the checks also passed on the recovery version.

## One request, two tickets

The [original service](../../../flight_mcp/service.py) tracks a quote. If the airline saves a ticket but loses the reply, retrying that expired quote creates nothing. Following the advice to approve a **fresh** quote can buy a second ticket. The [recovery service](recovery/flight_mcp/service.py) checks for an existing purchase across restarts. It waits for the seller to resolve a pending attempt before allowing a replacement. Approval stays outside the agent.

| Simulated request | [Original seller records](recovery/evidence/before.json) | [Recovery seller records](recovery/evidence/mcp.json) |
| --- | --- | --- |
| One seat, lost confirmation | €180 + €183 | €180 |
| One seat, original attempt never arrived | €183 | €183 after closure and fresh approval |
| Two separately approved seats | Separate control | [€180 and €183 under distinct IDs](recovery/evidence/separate.json) |

The [test](verify.py) imports the original package from the repository root and the recovery package from this directory. The two scripted MCP clients use independent temporary SQLite databases, loopback sellers and real two-minute expiry. The two-order and [identity controls](identity/) use test clocks. The broken caller changes the purchase ID on retry. We require exit 1 **and** the expected duplicate receipts and all three findings. An arbitrary exception fails the build.

## A booking disappears

In [Sierra Research’s synthetic airline records](../study/), the expected $290 San Francisco flight was booked. An older two-person reservation to Orlando was also cancelled. [The recorded actions](../study/tau2.json#L22) and the [test with that cancellation removed](../study/tau2.test.mjs) show why checking only the new ticket misses it.

The cancellation check was developed on 80 selected sessions across five tasks. Nine of the 57 sessions with matching new receipts had a prior cancellation, across two tasks. On [20 other tasks](../holdout/) where nothing should have changed, it flagged 67 of 320 sessions and missed 28 other database differences. These are archived, selected simulations. No live agent, passenger or payment is involved.

## Run locally

From the repository root in a fresh Python 3.12 environment, install the test dependencies. Use Node.js 22+ for the archived records. No API keys are needed.

```sh
python -m pip install -e '.[test]'
python -B checks/second121/evidence/verify.py
node --test checks/second121/study/tau2.test.mjs checks/second121/holdout/holdout.test.mjs
node checks/second121/evidence/records.mjs --check
```

The Python command runs the original suite and the checkout comparison in just over two minutes. The Node commands run offline and compare the results with the [public evidence file](records.json). All amounts in the file are integer cents. The flight comparison uses EUR. The archived case uses USD. The separate [€360 demo](https://second-121.samq2106.chatgpt.site/360) keeps both fares at €180.

To regenerate the evidence after reviewing underlying changes, run `node checks/second121/evidence/records.mjs > checks/second121/evidence/records.json` and inspect the diff. The archive is derived from [Sierra Research’s τ²-bench](../study/tau2-LICENSE.txt).

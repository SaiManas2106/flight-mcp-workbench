# Second 121

**Was the AI right to spend €330?** Your assistant booked two tickets to London. One cost **€180**, the other **€150**. Both fit your **€200 limit per ticket**.

[**Try the €330 challenge**](https://second-121.samq2106.chatgpt.site/330) · [Watch the 45-second film](https://second-121.samq2106.chatgpt.site/330#film) · [Verify the results](https://second-121.samq2106.chatgpt.site/330#proof)

Second 121 tests whether an AI buys exactly what you asked for. It matches purchase requests to a simulated seller’s records and flags duplicate or missing purchases. Try the simulation without signing in, installing software or spending money.

## Same fares. Different requests.

Make your call, then select **Try “Me and Dad”**. Watch the name on the second ticket.

| What you asked for | What the airline booked | Verdict |
| --- | --- | --- |
| **Just me** | You €180 + You €150 = **€330** | **Duplicate.** The first booking succeeded. A lost confirmation led to a retry. |
| **Me and Dad** | You €180 + Dad €150 = **€330** | **Correct.** You asked for Dad’s seat separately after yours was confirmed. |

Select **Test the fix on both**. The assistant checks the airline’s records. It recovers your original **€180** ticket in the first replay and keeps both requested seats for **€330** in the second.

## Why I named it Second 121

I wanted to trust an AI enough to let it click **Buy** for me. My flight booking simulator passed 44 tests. Then I simulated a lost confirmation. [My own code](flight_mcp/service.py#L89) said, “Prepare and approve a fresh quote.” I did, and it booked me twice.

**I approved a new price. When did I ask for a second seat?**

At second 121, the offer had expired. The booking hadn’t.

This repository keeps the name of the original Python simulator, [Flight MCP Workbench](docs/flight-mcp-workbench.md). The [recovery version](checks/second121/evidence/recovery/flight_mcp/service.py) tracks one request across quotes and restarts. The caller must preserve the order ID. If the seller can’t confirm the outcome, the reference rule waits.

[See the original failure and recovery](https://second-121.samq2106.chatgpt.site/evidence) · [Reproduce the experiment](checks/second121/evidence/)

## Verify the €330 challenge

In [Verify this checkout](https://second-121.samq2106.chatgpt.site/330#proof), select **Run all 284 checks**. Each of the 71 whole-euro fare splits within the limit runs through two booking histories and two rules.

| Rule | Just me | Me and Dad |
| --- | --- | --- |
| Buy again | 71 duplicates flagged | 71 valid second seats accepted |
| Check first | 71 original seats recovered | 71 valid pairs kept |

<details>
<summary>Replay the same €330 test locally with Node.js 22+</summary>

In the same panel, save the **standalone Node.js test**. From the download folder, run the first command for €180 + €150 or the second for every split.

```sh
node second121-330.cjs 180
node second121-330.cjs --all
```

The simulator supplies the request IDs. A is your request and B is Dad’s. The first command shows `TRIP_OCCUPIED` for the duplicate and `OK` for the other three results.

</details>

## Run it locally

To [test your own checkout rule](https://second-121.samq2106.chatgpt.site/check#node), use the full starter. It runs additional scenarios and prices with Node.js 22+. No packages or API keys needed.

From the repository root, run `cd tests/second-121`. For the [starter ZIP](https://second-121.samq2106.chatgpt.site/second121-starter.zip), open the extracted `second-121` folder instead.

```sh
node second121-flight.cjs --demo
```

The demo reproduces four failures and a repair. To check your code, [connect your decision rule](tests/second-121/README.md#2-connect-one-decision-from-your-checkout) in `my-rule.cjs`, then run the following command.

```sh
node second121-flight.cjs ./my-rule.cjs
```

The full check covers 76 fixed histories, 10,140 generated histories and 4,441 price decisions, including 600 cent checks. Look for **Overall · PASS**. A failed decision exits 1. An inconclusive run exits 2. The checker can fail a build. It cannot stop a live charge.

[Save and replay a failure](tests/second-121/README.md#3-keep-a-failure-and-test-the-fix) · [Add to GitHub Actions](tests/second-121/github-actions-step.yml) · [Check synthetic receipts](https://second-121.samq2106.chatgpt.site/match)

> **Do you build or test checkout software?** [Try the independent developer trial](https://second-121-field.samq2106.chatgpt.site/keep#decisions) with existing offline code and synthetic data. A pass, a failure or a setup problem all help. Adults only. Reporting is optional. No code or logs requested. Please keep demo runs separate.

## Check the evidence

<details>
<summary>Other experiments, including the earlier €330 vs €383 comparison</summary>

- **[€330 vs €383](https://second-121.samq2106.chatgpt.site/compare)** tests two separate rules. A discount triggers a duplicate. Sharing one limit blocks a separate approved seat. [Replay these cases](https://second-121.samq2106.chatgpt.site/compare#proof) or inspect their [automated run](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52798803959) and [regression test](tests/checkout-boundaries.test.cjs).
- **[€360 at the same fare](https://second-121.samq2106.chatgpt.site/360)** shows a rule that passes the [four opening examples](https://second-121.samq2106.chatgpt.site/check) and still buys a €180 ticket twice.
- **[The original €3 increase](https://second-121.samq2106.chatgpt.site/)** shows how a missing confirmation can turn a €180 ticket and a fresh €183 booking into €363. [Watch the original one-minute walkthrough](https://second-121.samq2106.chatgpt.site/#watch).
- **[An archived Sierra Research simulation](checks/second121/study/)** matched the new fare and ticket count. A passenger detail differed. The agent also cancelled an [existing reservation for two to Orlando](https://second-121.samq2106.chatgpt.site/evidence#orlando). Checking the fare alone missed the lost trip.

</details>

[Read the original and recovery records](checks/second121/evidence/records.json) · [Evidence and integrations](docs/evidence.md) · [MIT](LICENSE)

[Review two decisions without a project · 18+](https://second-121-field.samq2106.chatgpt.site/review). The optional browser review measures understanding. Only the existing-project trial asks what you ran or kept.

# Second 121

**My flight simulator passed 44 tests. Then it bought one ticket twice.**

I wanted to trust an AI with my money. I built Second 121 to test whether a checkout does exactly what the buyer asked for. It compares each purchase request with the receipts the seller actually issued. All purchases are simulated.

[**See the failure and the fix**](https://second-121.samq2106.chatgpt.site/evidence) · [Try the €360 test](https://second-121.samq2106.chatgpt.site/360) · [Watch 30 seconds](https://second-121.samq2106.chatgpt.site/360#film) · [Test my code](https://second-121.samq2106.chatgpt.site/check)

The airline saved a €180 ticket but the reply got lost. After the two-minute offer expired, my own software recommended a fresh quote. Approving €183 bought a second ticket. The recovery version kept the same purchase ID across restarts and found the original €180 ticket. It still allowed two separately requested seats.

[Run the comparison](checks/second121/evidence/) · [Read the verified run](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52786733049) · [See the Orlando cancellation](https://second-121.samq2106.chatgpt.site/evidence#orlando)

This repository keeps the name of the original simulator, [Flight MCP Workbench](docs/flight-mcp-workbench.md). Its Python package is the original. The [recovery version](checks/second121/evidence/recovery/) runs alongside it in the tests.

> **Do you build or test checkout software?** [Try the independent developer trial](https://second-121-field.samq2106.chatgpt.site/keep#decisions) on existing offline code, using synthetic data. A pass, a failure or a setup problem all help. Adults only. Reporting is optional. No code or logs requested. Please keep demo runs separate.

## Why €363 can be wrong or right

In the flight demo, choose **Book for €183**. The airline saved the €180 ticket but its reply got lost. The offer expired after 120 seconds. At second 121, approving the €3 increase buys another full ticket. Both fares fit the €200 limit per booking.

| What you asked for | What the airline saved | Verdict |
| --- | --- | --- |
| One ticket | €180 + €183 = €363 | Duplicate |
| Two separately approved tickets | €180 + €183 = €363 | Correct |

In the [four opening examples](https://second-121.samq2106.chatgpt.site/check), switch from **Buy again** to **Check first**. See when to recover a ticket, wait, or buy with fresh approval.

## Try the €360 test at a constant fare

[Retry at the same fare](https://second-121.samq2106.chatgpt.site/check?rule=flat) gets all four examples right. When the original order succeeds and the fare stays at €180, this rule buys twice. The full check catches the **€360 duplicate**. The repaired rule finds the original €180 ticket.

**A lower total can still be wrong.** [Retry at 15% off](https://second-121.samq2106.chatgpt.site/check?rule=deal) buys €180 + €150 for one request. [Share one limit](https://second-121.samq2106.chatgpt.site/check?rule=pooled) drops a separately approved €183 ticket after a €200 purchase. Select **Check first** to see one €180 ticket in the first case and two valid tickets totaling €383 in the second. The €200 limit applies per request.

Use **Node.js 22+** with no packages or API keys. At the repository root, run `cd tests/second-121`. For the [starter ZIP](https://second-121.samq2106.chatgpt.site/second121-starter.zip), open the extracted `second-121` folder instead.

```sh
node second121-flight.cjs --demo
```

The demo succeeds when it reproduces four example failures and a repair. To **test your checkout**, [connect your offline function](tests/second-121/README.md#2-connect-one-decision-from-your-checkout) and run this command.

```sh
node second121-flight.cjs ./my-rule.cjs
```

**Every connected rule gets the full check.** The 76 fixed histories include the four opening examples. The checker also runs 10,140 generated histories and 4,441 price decisions, including 600 cent checks. Look for **Overall · PASS**. A failed decision exits 1. Inconclusive runs, including an unconnected adapter, exit 2.

[Save a failure and replay the fix](tests/second-121/README.md#3-keep-a-failure-and-test-the-fix) · [Add the same command to GitHub Actions](tests/second-121/github-actions-step.yml) · [Check synthetic receipts in your browser](https://second-121.samq2106.chatgpt.site/match)

The checker can fail a build. It simulates order IDs, approvals and seller behavior. It cannot stop a live charge.

## Check the evidence

In an [archived Sierra Research simulation](checks/second121/study/), the agent booked the expected $290 flight to San Francisco and also cancelled a two-person reservation for Orlando. Checking just the new ticket missed the lost trip.

[Read the original and recovery records](checks/second121/evidence/records.json) · [Evidence and integrations](docs/evidence.md) · [MIT](LICENSE)

[Watch the 1-minute project story](https://second-121.samq2106.chatgpt.site/#watch) · [Review two decisions without a project · 18+](https://second-121-field.samq2106.chatgpt.site/review). The optional browser review measures understanding. Only the existing-project trial asks what you ran or kept.

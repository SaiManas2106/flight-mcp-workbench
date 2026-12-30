# Second 121

**Your AI reports €330 for one trip and €383 for another. Which checkout went wrong?**

[**Try both trips**](https://second-121.samq2106.chatgpt.site/compare) · [Watch 30 seconds](https://second-121.samq2106.chatgpt.site/compare#film) · [Test your checkout rule](https://second-121.samq2106.chatgpt.site/check#node)

Second 121 compares what a buyer asked for with what a seller recorded. In these simulated bookings the buyer sets a **€200 limit per ticket**.

| Buyer’s request | Airline records | Expected outcome |
| --- | --- | --- |
| “One seat for me.” | €180 + €150 = €330 for the same request | Find the original €180 ticket before retrying. |
| “One for me. One for Dad.” | €200 + €183 = €383 for two separate requests | Keep both approved seats. |

A lost confirmation can hide a completed order. A discount can trigger a duplicate. Sharing the first ticket’s limit can leave Dad without a seat. The checker catches both mistakes.

[**See the automated run**](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52798803959) · [Inspect the test](tests/checkout-boundaries.test.cjs) · [Replay both cases](https://second-121.samq2106.chatgpt.site/compare#proof)

## Why I named it Second 121

I wanted to trust an AI with my money. My flight booking app passed 44 tests. Then I simulated a lost reply. At second 121 the offer had expired. The booking hadn’t. [My own code](flight_mcp/service.py#L89) suggested a fresh quote. Approving a second price for one seat bought another ticket. The recovery version kept the purchase ID across quotes and restarts and found the original booking.

[See the original failure and recovery](https://second-121.samq2106.chatgpt.site/evidence) · [Run the comparison](checks/second121/evidence/)

This repository keeps the name of the original simulator, [Flight MCP Workbench](docs/flight-mcp-workbench.md). Its Python package is the original. The [recovery version](checks/second121/evidence/recovery/) runs alongside it in the tests.

> **Do you build or test checkout software?** [Try the independent developer trial](https://second-121-field.samq2106.chatgpt.site/keep#decisions) on existing offline code, using synthetic data. A pass, a failure or a setup problem all help. Adults only. Reporting is optional. No code or logs requested. Please keep demo runs separate.

## Why €363 can be wrong or right

In the [original flight demo](https://second-121.samq2106.chatgpt.site/), choose **Book for €183**. The airline saved the €180 ticket but its reply got lost. The offer expired after 120 seconds. At second 121, approving the €3 increase buys another full ticket. Both fares fit the €200 limit per booking.

| What you asked for | What the airline saved | Verdict |
| --- | --- | --- |
| One ticket | €180 + €183 = €363 | Duplicate |
| Two separately approved tickets | €180 + €183 = €363 | Correct |

In the [four opening examples](https://second-121.samq2106.chatgpt.site/check), switch from **Buy again** to **Check first**. See when to recover a ticket, wait, or buy with fresh approval.

## Run it locally

[Retry at the same fare](https://second-121.samq2106.chatgpt.site/360) gets all four examples right. When the original order succeeds and the fare stays at €180, this rule buys twice. The full check catches the **€360 duplicate**. The repaired rule finds the original €180 ticket.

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

In an [archived Sierra Research simulation](checks/second121/study/), the new fare and ticket count matched. A passenger detail differed. The agent also cancelled an [existing reservation for two to Orlando](https://second-121.samq2106.chatgpt.site/evidence#orlando). Checking the fare alone missed the lost trip.

[Read the original and recovery records](checks/second121/evidence/records.json) · [Evidence and integrations](docs/evidence.md) · [MIT](LICENSE)

[Watch the 1-minute project story](https://second-121.samq2106.chatgpt.site/#watch) · [Review two decisions without a project · 18+](https://second-121-field.samq2106.chatgpt.site/review). The optional browser review measures understanding. Only the existing-project trial asks what you ran or kept.

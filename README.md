# Second 121

**Would an AI buy your ticket twice if the airline lost its reply?** Second 121 tests whether a checkout does exactly what the buyer asked for. All orders are simulated.

[**Try the €360 test**](https://second-121.samq2106.chatgpt.site/360) · [Watch 30 seconds](https://second-121.samq2106.chatgpt.site/360#film) · [Original flight](https://second-121.samq2106.chatgpt.site/) · [Full checker](https://second-121.samq2106.chatgpt.site/check)

Four tests passed. All four raised the fare. Keep it at €180 and a faulty retry rule buys two tickets for one request. Check first and the buyer gets one ticket. Ask for two seats separately and the same €360 is correct.

> **Do you build or test checkout software?** [Try the independent developer trial](https://second-121-field.samq2106.chatgpt.site/keep#decisions) on existing offline code, using synthetic data. A pass, a failure or a setup problem all help. Adults only. Reporting is optional. No code or logs requested. Please keep demo runs separate.

I wanted to trust an AI with my money. My [original simulator, Flight MCP Workbench](docs/flight-mcp-workbench.md), passed 44 tests and still booked one trip twice. I built Second 121 to catch that mistake. The repository keeps the simulator’s name and its original Python code.

## Why €363 can be wrong or right

In the flight demo, choose **Book for €183**. The airline saved the €180 ticket but its reply got lost. The offer expired after 120 seconds. At second 121, approving the €3 increase buys another full ticket. Both fares fit the €200 limit per booking.

| What you asked for | What the airline saved | Verdict |
| --- | --- | --- |
| One ticket | €180 + €183 = €363 | Duplicate |
| Two separately approved tickets | €180 + €183 = €363 | Correct |

In the [four opening examples](https://second-121.samq2106.chatgpt.site/check), switch from **Buy again** to **Check first**. See when to recover a ticket, wait, or buy with fresh approval.

## Catch a duplicate the first four examples miss

[Retry at the same fare](https://second-121.samq2106.chatgpt.site/check?rule=flat) gets all four examples right. When the original order succeeds and the fare stays at €180, this rule buys twice. The full check catches the **€360 duplicate**. The repaired rule finds the original €180 ticket.

Use **Node.js 22+** with no packages or API keys. At the repository root, run `cd tests/second-121`. For the [starter ZIP](https://second-121.samq2106.chatgpt.site/second121-starter.zip), open the extracted `second-121` folder instead.

```sh
node second121-flight.cjs --demo
```

The demo succeeds when it reproduces two example failures and a repair. To **test your checkout**, [connect your offline function](tests/second-121/README.md#2-connect-one-decision-from-your-checkout) and run this command.

```sh
node second121-flight.cjs ./my-rule.cjs
```

**Every connected rule gets the full check.** The 76 fixed histories include the four opening examples. The checker also runs 3,168 generated histories and 673 price decisions, including 600 cent checks. Look for **Overall · PASS**. A failed decision exits 1. Inconclusive runs, including an unconnected adapter, exit 2.

[Save a failure and replay the fix](tests/second-121/README.md#3-keep-a-failure-and-test-the-fix) · [Add the same command to GitHub Actions](tests/second-121/github-actions-step.yml) · [Check synthetic receipts in your browser](https://second-121.samq2106.chatgpt.site/match)

The checker can fail a build. It simulates order IDs, approvals and seller behavior. It cannot stop a live charge.

## Check the evidence

[Compare original and repaired code](https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence) · [Evidence and integrations](docs/evidence.md) · [MIT](LICENSE)

[Watch the 1-minute project story](https://second-121.samq2106.chatgpt.site/#watch) · [Review two decisions without a project · 18+](https://second-121-field.samq2106.chatgpt.site/review). The optional browser review measures understanding. Only the existing-project trial asks what you ran or kept.

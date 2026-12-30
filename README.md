# Second 121

**Would an AI buy your ticket twice if the airline lost its reply?** Second 121 tests whether a checkout does exactly what the buyer asked for. All orders are simulated.

[**Try the flight**](https://second-121.samq2106.chatgpt.site/) · [**Run four tests**](https://second-121.samq2106.chatgpt.site/check) · [Watch 60 seconds](https://second-121.samq2106.chatgpt.site/#watch)

I wanted to trust an AI with my money. My [original simulator, Flight MCP Workbench](docs/flight-mcp-workbench.md), passed 44 tests and still booked one trip twice. I built Second 121 to catch that mistake. The repository keeps the simulator’s name and its original Python code.

## Why €363 can be wrong or right

In the flight demo, choose **Book for €183**. The airline saved the €180 ticket but its reply got lost. The offer expired after 120 seconds. At second 121, approving the €3 increase buys another full ticket. Both fares fit the €200 limit per booking.

| What you asked for | What the airline saved | Verdict |
| --- | --- | --- |
| One ticket | €180 + €183 = €363 | Duplicate |
| Two separately approved tickets | €180 + €183 = €363 | Correct |

In the [four tests](https://second-121.samq2106.chatgpt.site/check), switch from **Buy again** to **Check first**. See when to recover a ticket, wait, or buy with fresh approval.

## Run it

Use **Node.js 22+** at the repository root. No packages or API keys needed. If you [download the starter ZIP](https://second-121.samq2106.chatgpt.site/second121-starter.zip), run only the second line in the extracted `second-121` folder.

```sh
cd tests/second-121
node second121-flight.cjs --demo
```

Expect **Buy again · 1 of 4** and **Check first · 4 of 4**. The demo only runs the examples.

**To test your checkout**, [connect your own offline function](tests/second-121/README.md#2-connect-one-decision-from-your-checkout) and run `node second121-flight.cjs ./my-rule.cjs` from the same folder. Your module also gets **600 spending limit checks**. Both groups must pass. [Try the one-cent mistake](https://second-121.samq2106.chatgpt.site/limits) or [save and replay a failure](checks/second121/decisions/). The checker can fail a build. It cannot stop a live charge.

## Check the evidence

[Compare original and repaired code](https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence) · [Evidence and integrations](docs/evidence.md) · [MIT](LICENSE)

**Optional feedback · 18+** · [Review two cases](https://second-121-field.samq2106.chatgpt.site/review) or [try your own rule](https://second-121-field.samq2106.chatgpt.site/developer). No code or logs requested.

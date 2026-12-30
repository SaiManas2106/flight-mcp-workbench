# Second 121 · Evidence and integrations

[See the two cases](https://second-121.samq2106.chatgpt.site/evidence) · [Return to the quickstart](../README.md) · [Compare rules in the browser](https://second-121.samq2106.chatgpt.site/check) · [See the GitHub workflow](../.github/workflows/ci.yml)

## What changed in the flight service

My original [Flight MCP Workbench](flight-mcp-workbench.md) passed [44 tests](https://github.com/SaiManas2106/flight-mcp-workbench/blob/cba73741b45c6c32582f27e2f33ad21ec05b1dd7/docs/verification.md#L6). I followed its [retry advice](https://github.com/SaiManas2106/flight-mcp-workbench/blob/cba73741b45c6c32582f27e2f33ad21ec05b1dd7/flight_mcp/service.py#L89) after a lost reply. A new approved quote produced a new ticket for an existing request.

The [original service](../flight_mcp/service.py) recognized a retry of the same quote. The [repaired service](../checks/second121/evidence/recovery) keeps a stable purchase ID across quotes and restarts, checks the seller’s records and waits when the outcome is uncertain. [Reproduce the comparison](../checks/second121/evidence/#run-locally) with Python 3.12 and Node.js 22+.

| Buyer’s intent | Seller records in the simulation |
| --- | --- |
| One ticket, lost reply | [Before](../checks/second121/evidence/recovery/evidence/before.json) €180 + €183. [After](../checks/second121/evidence/recovery/evidence/mcp.json) one €180 ticket. |
| One ticket, order never reached the airline | One €183 replacement after permanent closure and fresh approval. |
| Two explicit orders | [Two receipts](../checks/second121/evidence/recovery/evidence/separate.json) for €180 + €183. This time €363 is correct. |

[Change the purchase ID on retry](../checks/second121/evidence/identity/results.json) and the bug returns. The test catches it, but the service depends on the caller preserving the original ID. [Inspect the checkout test](../checks/second121/evidence/identity) · [Review the earlier identity run](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52024944952)

[![Order A filled twice is a duplicate. Separately approved orders A and B are correct. Both total €363.](second-121-receipts.svg)](https://second-121.samq2106.chatgpt.site/#receipts)

## The new ticket matched, but a prior booking disappeared

One archived simulation booked the expected $290 San Francisco flight and also cancelled an existing two-person Orlando booking. See the [two recorded actions](../checks/second121/study/tau2.json#L22) and the [test that removes the cancellation](../checks/second121/study/tau2.test.mjs). Nine of 57 sessions with a matching new fare and ticket count also cancelled a prior reservation. Those nine came from two scenarios in an initial sample of 80 sessions. [Reproduce both experiments](../checks/second121/evidence/#run-locally).

## Can four successful checkouts still hide a duplicate?

[Retry at the same fare](https://second-121.samq2106.chatgpt.site/check?rule=flat) gets all four opening examples right. In each, the second fare is higher. It also checks the price of a separately requested seat correctly. When the original €180 ticket is saved and its reply is lost, a fresh €180 quote can still buy a second ticket. Run the [starter](../tests/second-121/#3-keep-a-failure-and-test-the-fix) to save this failure and try the same input with the repaired rule.

[The automated comparison](../tests/second-121.test.cjs) requires all 13 deliberately faulty examples to fail and the reference rule to pass. The examples share assumptions with the tests. This is a coverage check on synthetic decisions. It does not measure reliability in the field.

[Reproduce both receipt checks](../tests/checkout-boundaries.test.cjs) with **node --test tests/checkout-boundaries.test.cjs** from the repository root. Each example passes all 76 fixed histories. The expanded check catches two tickets for one request (€330) and the missing second ticket for two approved requests (€200 instead of €383). The test saves each input, replays both rules and compares the request IDs, amounts and order submissions.

## Which test should I use?

| Your question | Where to start |
| --- | --- |
| What will my rule decide after a timeout? | [76 fixed histories, 10,140 generated histories and 4,441 price decisions](../tests/second-121/) · [Add a CI step](../tests/second-121/github-actions-step.yml) |
| Can rounding cause an overpayment or reject an approved seat? | [Change the limit](https://second-121.samq2106.chatgpt.site/limits) · [Run the full price suite](../checks/second121/decisions/) |
| Could a receipt belong to the wrong order? | [Python or Node receipt check](https://second-121.samq2106.chatgpt.site/match#mine) |
| Do prices and replacement approvals change the result? | [52 simulated histories](https://second-121.samq2106.chatgpt.site/#start) for named or async JavaScript exports · [Adapter contract](https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/QUICKSTART.md) · [Pinned workflow](https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/purchase-safety.yml) |
| How can I test a complete agent? | [Python lab](https://second-121.samq2106.chatgpt.site/#connect) with synthetic failures and a local report |
| What if two receipts look identical? | [Compare two decisions](https://second-121.samq2106.chatgpt.site/same-receipt) and change what happened to the original request |

The [receipt example](../ticket-pair.test.cjs) compares recorded outcomes. Use it to check the receipts that the checkout actually returned. From the repository root with Node.js 22+, run this command.

```sh
node --test ticket-pair.test.cjs
```

## Replays and limits

- **Spending limits.** The original four examples, 76 fixed histories, 2,592 generated histories and one over-limit decision all missed a whole-euro rounding mistake. The sets overlap. With the new [600 cent checks](../checks/second121/decisions/limits.test.cjs), the [deliberately rounded rule](../checks/second121/decisions/rounded.cjs) buys above the limit 100 times and refuses 194 legitimate purchases. The [exact rule](../checks/second121/decisions/fixed.cjs) gets 600 right. These are constructed examples. [Run both and replay the failing input](../checks/second121/decisions/).
- **Replacement approval.** The first booking’s replacement cap and a separate seat’s limit mean different things. [Earlier GitHub check](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52021111729) · [Previous seeded suite](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52513019161). The current extended suite adds fractional limits and varies the replacement cap separately.
- **Django Oscar.** [Inspect the saved orders](https://second-121.samq2106.chatgpt.site/checkout-proof) after a restart. A changed ID produced a duplicate. The fix preserved the legitimate repeat order.
- **Vendure.** [Replay a frozen checkout](https://second-121.samq2106.chatgpt.site/vendure) or [change a receipt](https://second-121.samq2106.chatgpt.site/vendure#verify). In the [recorded run](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52511072985), 32 carts had one simulated payment each and four correctly stayed unpaid. Both evidence readers rejected all 55 deliberately altered copies of the reference report. [Inspect the integration](https://github.com/SaiManas2106/flight-mcp-workbench/tree/cc93513abeb153b145711577dbd7f6ecbfb122d1/checks/second121/vendure).
- **Agent behavior.** [Two Sierra implementations](https://second-121.samq2106.chatgpt.site/#proof) tried another card. Both issued a second $305 ticket on simulator copies using the same model family and scenario. [Archived sessions](../checks/second121/study) and [holdout cases](../checks/second121/holdout) show why counting bookings alone can miss cancellations.
- **Fulfillment.** [Replay five notification schedules](https://second-121.samq2106.chatgpt.site/notification-tests.zip) to check if one simulated charge could cause two shipment instructions. No goods shipped.

These are controlled experiments that I ran with synthetic data and Codex assistance. They do not establish production savings, independent adoption or safety beyond the cases tested. The [extended checker and replay source](https://github.com/SaiManas2106/flight-mcp-workbench/tree/codex/second-121-actions/checks/second121) live on a separate branch.

## Developer feedback

For adults who want to help, [review two checkout results](https://second-121-field.samq2106.chatgpt.site/review) or [try your JavaScript rule](https://second-121-field.samq2106.chatgpt.site/developer). [The invitation](https://github.com/SaiManas2106/flight-mcp-workbench/issues/1) explains how to report a result. Feedback is optional. Keep code, logs, personal data and credentials private.

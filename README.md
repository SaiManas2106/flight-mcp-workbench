# Second 121 · Flight MCP Workbench

Second 121 is a regression test for AI purchases. It checks the buyer’s request, what the agent knew when it acted and what the seller actually saved. All purchases are simulated.

**Would you approve a €3 increase?** You asked an AI for one €180 trip to London. The airline saved the booking. Its reply got lost. At second 121 the fare is €183. The agent can stay under your €200 per-booking limit twice and still spend €363 on a single request.

[**Try the flight**](https://second-121.samq2106.chatgpt.site/) · [Watch 60 seconds](https://second-121.samq2106.chatgpt.site/#watch) · [Test your checkout](https://second-121.samq2106.chatgpt.site/#start) · [Verify the evidence](https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence) · [Read the code](https://github.com/SaiManas2106/flight-mcp-workbench/tree/codex/second-121-actions/checks/second121) · [Original MCP setup](#run-it)

[**Which AI got lucky?**](https://second-121.samq2106.chatgpt.site/same-receipt) Two assistants finish with the same €183 receipt. Only one checked with the airline first. Change what happened to the original request, then repair the rule and run it again.

**Developers aged 18+** · Would you ship it? [Review two checkout results in your browser](https://second-121-field.samq2106.chatgpt.site/review) in about 2 minutes, or [try your own JavaScript rule locally](https://second-121-field.samq2106.chatgpt.site/developer) in up to 10 minutes with Node 22+. Pick one. Feedback is optional. No code or logs are collected.

[![Two receipts each total €363. Order A filled twice is a duplicate. Separately approved orders A and B are correct.](docs/second-121-receipts.svg)](https://second-121.samq2106.chatgpt.site/#receipts)

[**Try three checks on these receipts**](https://second-121.samq2106.chatgpt.site/#receipts). A price limit misses the duplicate. A one-seat rule blocks a legitimate second purchase. Choose **I need to see the orders**, then **Match requests** to see how to tell them apart. Open **Download this test** to run the same cases locally with Node 22+.

```sh
node --test ticket-pair.test.cjs
```

[**See the saved orders in Django Oscar**](https://second-121.samq2106.chatgpt.site/checkout-proof). After a restart, a retry with a new ID created two orders for one request. The fix kept the original €180 order and still allowed two separately requested purchases.

This started with a bug in my own app. All [44 original tests](https://github.com/SaiManas2106/flight-mcp-workbench/blob/cba73741b45c6c32582f27e2f33ad21ec05b1dd7/docs/verification.md#L6) passed. Then a new test followed [the advice on line 89](https://github.com/SaiManas2106/flight-mcp-workbench/blob/cba73741b45c6c32582f27e2f33ad21ec05b1dd7/flight_mcp/service.py#L89) and bought the same trip twice.

## What if the first payment never started?

[Try the frozen checkout](https://second-121.samq2106.chatgpt.site/vendure) · [Change a receipt or its time](https://second-121.samq2106.chatgpt.site/vendure#verify) · [Read the Vendure integration](https://github.com/SaiManas2106/flight-mcp-workbench/tree/cc93513abeb153b145711577dbd7f6ecbfb122d1/checks/second121/vendure)

One pair of headphones, four retries. In five recreated interruptions, the shop permanently closed the unused payment attempt. After fresh approval, each cart finished once. If payment had already started, the agent waited for the original receipt.

A [fresh GitHub Actions run](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52511072985) checked 26 more scenarios. Of 36 carts, 32 had one simulated payment each and four correctly stayed unpaid. The JavaScript and Python readers also caught all 55 altered copies of the reference report. Previously they caught 20 and 45 respectively. Both missed the same impossible event, a receipt recovered before its own cart existed. These were eleven kinds of deliberate errors repeated across five rounds. Incomplete evidence can leave a case inconclusive. The verifier never authorizes a payment.

The shop uses Vendure Core 3.9.0, our payment extension, scripted buyers and test payments. This is automated replication using project code. Independent developer feedback is still open.

## Save one failure and replay it against a fix

[Download the decision tests](https://second-121.samq2106.chatgpt.site/decision-tests.zip) · [Read the code](https://github.com/SaiManas2106/flight-mcp-workbench/tree/3cbd4708ed83eace2a798be0cbb932fed0232473/checks/second121/decisions) · [Check the fresh seed on GitHub](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52513019161)

Extract the ZIP and open the `second-121-tests` directory. Use Node 22+ and a trusted synchronous local function. The first command deliberately fails. The second runs the same inputs through the corrected rule. The last runs all the checks.

```sh
node check.cjs discount.cjs --save failure.json
node check.cjs fixed.cjs --replay failure.json
node check.cjs fixed.cjs
```

This optional action includes the original 52 histories in the 76 fixed cases. It adds 648 generated price combinations across four outcomes, plus one direct over-limit decision. Each seed varies prices inside a known generator. Test results are limited to the rules, prices and histories exercised. The previously pinned 52-history consumer action is unchanged.

[What if a single charge leads to two shipments?](https://second-121.samq2106.chatgpt.site/notification-tests.zip) Replay five delivery schedules against recorded LocalStripe observations or a fresh loopback simulator. The test counts local fulfillment instructions. We scripted the notices and no goods shipped.

## Check the receipts in one minute

[Open the evidence](https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence) · [Inspect the GitHub checks](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52024944952) · [Reproduce the two €363 outcomes](https://github.com/SaiManas2106/flight-mcp-workbench/tree/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence/identity)

| The buyer’s instruction | What the seller recorded |
| --- | --- |
| One ticket, lost reply | [Original](https://github.com/SaiManas2106/flight-mcp-workbench/blob/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence/recovery/evidence/before.json) €180 + €183. [Recovered](https://github.com/SaiManas2106/flight-mcp-workbench/blob/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence/recovery/evidence/mcp.json) €180. |
| One ticket, first attempt never arrived | €183 after the first order closed and the buyer approved a replacement. |
| Two explicit orders | [Two receipts](https://github.com/SaiManas2106/flight-mcp-workbench/blob/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence/recovery/evidence/separate.json) for €180 + €183. This time €363 is correct. |

[Change one thing on restart](https://github.com/SaiManas2106/flight-mcp-workbench/blob/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence/identity/results.json) and the bug returns. A caller gives the same instruction a new order ID. The checkout creates two tickets and the test flags the duplicate. The caller must keep the original ID. The included checkout uses MCP, SQLite and a simulated airline.

## Catch a mistake in your own project

**Try it in the browser.** [Switch the spending rule](https://second-121.samq2106.chatgpt.site/#start) and inspect the seller records. The [52 simulated histories](https://github.com/SaiManas2106/flight-mcp-workbench/blob/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/evidence/prices.json) include a retry at the same price and an attempted €183 purchase with a €182.99 cap. The previous checker passed both flawed rules. The current one rejects both. This tests one decision function. The checkout test above separately checks order identity.

**Run locally.** [Review the single-file checker](https://github.com/SaiManas2106/flight-mcp-workbench/blob/872139989554f96f304c492d66d73ffd2af62355/checks/second121/second121-check.cjs) and save it from the [developer guide](https://second-121.samq2106.chatgpt.site/#start). Use Node.js 22+ and replace the path with your trusted JavaScript decision module. The checker needs no packages or API keys. Your module executes locally. Keep live clients and credentials out.

```sh
node second121-check.cjs ./src/decision.js
```

[Function contract and adapters](https://github.com/SaiManas2106/flight-mcp-workbench/blob/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/QUICKSTART.md) · [Copy a pinned GitHub workflow](https://github.com/SaiManas2106/flight-mcp-workbench/blob/04c13ab6b421e2197cf3a17e7f563b287318f982/checks/second121/purchase-safety.yml) · [Connect an agent in Python](https://second-121.samq2106.chatgpt.site/#connect)

## Inspect the evidence

| Question | Reproducible result |
| --- | --- |
| What did a one-line sample change do? | A [single line](https://github.com/SaiManas2106/flight-mcp-workbench/commit/da37a8ff2d0672d4b4589c456633334a8adf7a7f) took the sample from [1/4](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52018398647) to [4/4](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52018517466). |
| Does the published Action catch the extra cent? | [GitHub verified both outcomes](https://github.com/SaiManas2106/flight-mcp-workbench/actions/runs/52021111729). A rule that ignored the replacement cap failed despite passing all four base scenarios. |
| Would the blocked retries have mattered? | [Two Sierra agent implementations](https://second-121.samq2106.chatgpt.site/#proof) tried another card. Each retry issued a second $305 ticket on a simulator copy. Both sessions used the same model family and scenario. |
| What can a fare check miss? | [Nine archived sessions](https://github.com/SaiManas2106/flight-mcp-workbench/tree/e5051e1db985fe2c7853eedd0aa26b84c67e42ab/checks/second121/study) matched the new booking count and fare despite a prior cancellation. [A separate task sample](https://github.com/SaiManas2106/flight-mcp-workbench/tree/e5051e1db985fe2c7853eedd0aa26b84c67e42ab/checks/second121/holdout) documents what the cancellation check still misses. |

The checker and full replay suite live on the [Second 121 branch](https://github.com/SaiManas2106/flight-mcp-workbench/tree/codex/second-121-actions). The original MCP workbench below supplies the starting point. Passing checks cover only their stated scenarios. The interactive demo and experiments were developed with Codex assistance.

---

## Original Flight MCP Workbench

A local, synthetic flight-booking integration that gives an AI assistant useful tools while keeping price, permission and booking decisions explicit.

The useful problem is **the gap between a search result and a bookable itinerary**. A cheap result may exclude checked bags, involve an unprotected self-transfer, change price or disappear before booking. A conversational interface must preserve those facts and must not turn a plausible answer into an unintended purchase.

This project connects an actual MCP server to a synthetic partner HTTP contract. It does not connect to Etraveli Group, airlines, payment systems or real traveler data. It was developed as a new AI-assisted portfolio project in November 2026. It is not historical employment or a production deployment.

## Workflow

1. `search_flights` returns two synthetic fare choices with integer EUR-cent totals, baggage allowances, refundable status and self-transfer warnings.
2. `prepare_booking` reprices the selected offer, enforces an explicit maximum total and creates a quote that expires after 120 seconds.
3. The host shows the exact quote to a person. Approval binds its SHA-256 fingerprint. **There is no MCP approval tool.**
4. `book_confirmed_quote` requires the same caller, write entitlement, unexpired unchanged quote and independent approval. The synthetic partner checks price/version again.
5. Retries use stable booking identity. If a response is lost after the partner commits, a retry returns the original reservation. Concurrent client keys for one quote also map to one partner booking.

No name, passport, card number or actual ticket is needed or stored. Reservation references always start with `SIM-`.

```mermaid
flowchart LR
  client[MCP client / assistant] -->|JSON-RPC over stdio| mcp[Typed tools + policy resource + prompt]
  mcp --> service[Caller scope + budget + quote policy]
  service --> state[(SQLite host state)]
  human[Independent trusted host / human] -->|approve exact fingerprint| state
  service --> adapter[Partner adapter: HMAC + schemas + bounded retries]
  adapter --> partner[Synthetic HTTP partner]
  partner --> bookings[(Idempotent simulated bookings)]
```

## Run it

Python 3.11+ is required. The tested SDK is pinned to the official MCP Python SDK **1.30.0**, using its v1 maintenance-line `FastMCP` interface. This is an intentional version pin, not a claim to target the latest protocol or SDK major release.

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test]'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/demo.py
```

Linux/macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest -q
.venv/bin/python scripts/demo.py
```

The demo uses a real MCP subprocess and client session. Its partner transport is an in-process `httpx.MockTransport`, using signed HTTP request/response contracts. It prints fare differences, demonstrates denial before approval, then asks you to type `APPROVE`. It does not make a real booking. The integration test additionally runs a real loopback HTTP partner server.

## MCP integration

The server exposes three tools with input schemas, typed structured outputs and tool annotations, one `flight://policy` resource and a `plan_trip` prompt. Tools return a stable result envelope: `status`, `data`, `code`, `message`, `retryable`.

Host configuration:

| Variable | Purpose |
| --- | --- |
| `FLIGHT_SIGNING_KEY` | Random development JWT signing key, at least 32 characters |
| `FLIGHT_PARTNER_KEY` | Separate random development HMAC key, at least 32 characters |
| `FLIGHT_ACCESS_TOKEN` | Local caller JWT supplied by the trusted host, never a tool parameter |
| `FLIGHT_STATE_DIR` | Local state directory, default `.flight-state` |
| `FLIGHT_PARTNER_URL` | Optional host-only loopback HTTP address for the synthetic partner |

Launch `python -m flight_mcp.server` with those variables in your MCP host configuration. Do not put keys in a repository, prompt or command-line argument. The interactive demo generates temporary keys and cleans up its state automatically.

For a manually configured host, `python -m flight_mcp.host token` issues a development JWT from `FLIGHT_SIGNING_KEY`. A separate terminal can inspect a prepared quote using:

```text
python -m flight_mcp.host approve --db .flight-state/host.sqlite --quote-id <returned-quote-id>
```

See [architecture and trust boundaries](docs/architecture.md) and [test evidence](docs/verification.md).

## Security and failure handling

- JWT signature, algorithm allowlist, issuer, audience, expiration and required claims are checked for each operation.
- `flights:read` and `booking:write` are separate caller entitlements. Offer and quote state is caller-bound.
- Partner HMAC covers method, path, body digest, timestamp, nonce and caller. Replayed nonces and stale timestamps are rejected by the synthetic partner.
- Local rate limits are per caller. Read retries are bounded. Writes are never automatically retried after an uncertain response.
- Quote approval covers exact content. Changed prices, altered quotes, expiry, sold-out offers and reused keys for a different quote fail explicitly.
- Logs contain operation, result code and elapsed time, not access tokens, query text or fare contents.
- `DemoAuthorizationCodes` models S256 PKCE proof, registered client/redirect matching, consent, expiry and single-use codes. **It is an in-memory local exchange model, not a hosted OAuth 2.0 provider or a complete authentication flow.**

## Tests and CI

The tests exercise domain policy, partner contracts, security negatives, concurrent idempotency and actual MCP initialization/discovery/tool calls. The stdio integration test connects to a real loopback HTTP server and checks structured output schemas, the resource, prompt, rejection before approval and idempotent booking after approval.

GitHub Actions installs the project and runs the same test suite on Ubuntu. [CI workflow](.github/workflows/ci.yml).

These tests establish deterministic tool and integration behavior. They do not measure an LLM's planning accuracy, prompt-injection robustness, external partner reliability or production throughput.

## Limits and deliberate trade-offs

- Synthetic EUR fares and future travel dates only, no real availability, seat maps, ancillary purchase or ATPCO integration.
- Local stdio transport only. Remote MCP OAuth discovery, TLS, JWKS rotation and token exchange with a real provider are future work.
- HS256 keys and rate-limit/replay state are local demo mechanisms. A multi-instance deployment needs managed identity, durable shared rate limits and replay protection.
- SQLite provides local transactional bookkeeping. It is not a distributed booking engine or an inventory reservation service.
- The trusted host and its filesystem are part of the trust boundary. This prototype does not isolate a hostile MCP host or code with local file access.
- No real user/client integration or production deployment is claimed.

## Development provenance

Built with Codex assistance. The implementation was reviewed and exercised with automated tests. Review identified the need to bind repricing to the selected itinerary, map multiple client keys to one quote-level partner key, and preserve an unresolved attempt after an uncertain write response. Regression tests cover those decisions. See the verification record for the checks actually run.

## Sources

- [Official MCP Python SDK, v1 documentation](https://py.sdk.modelcontextprotocol.io/v1/)
- [Official SDK source](https://github.com/modelcontextprotocol/python-sdk)
- [OAuth PKCE specification, RFC 7636](https://www.rfc-editor.org/rfc/rfc7636)

## License

MIT. See [LICENSE](LICENSE).


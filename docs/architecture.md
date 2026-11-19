# Architecture and trust boundaries

## Caller identity

The trusted local host provides an access token in the server environment. The tool schema cannot select its caller or change scopes. The service verifies the token on each operation and checks the specific read/write entitlement. A single server process represents one configured caller. Multi-tenant deployment, remote authentication and identity-provider integration are outside scope.

The S256 PKCE exchange model is separately testable and used by the demo to obtain a local token. It does not authenticate a person. Explicit local-host approval represents consent for this model.

## Search and quote state

Search results are stored against caller plus offer ID. An ID copied from another caller does not grant access. Preparing a quote reprices the saved offer, rejects a partner itinerary substitution and enforces the caller's stated budget. The quote records the complete offer, fingerprint and expiry.

## Approval and booking

The `flight-host approve` command displays the complete offer and asks for a human decision. It writes the fingerprint only after explicit confirmation. This function is not exposed as a tool, resource or prompt action. The MCP service checks both content integrity and approved fingerprint immediately before sending a booking request.

The partner idempotency key is derived from caller and quote ID. Thus retries with the same client key and accidental different keys for the same quote reach the same partner booking identity. A local attempt table binds each client key to exactly one quote. Partner transactions serialize creation and reject conflicting payloads.

If the partner commits then the response is lost, the local attempt remains unresolved. There is no automatic write retry. A repeat with the same quote/key retrieves the partner's original result. An expired unresolved quote requires manual investigation rather than a new booking attempt in this prototype. A production system needs a dedicated status/reconciliation endpoint and recovery workflow.

## HTTP adapter

Partner requests are POST requests with canonical JSON bodies. HMAC covers the caller as well as request details, timestamp and nonce. Each read retry is signed with a fresh nonce. A partner 429/502/503/504 or timeout gets at most two read attempts. Other errors are not retried. Booking gets one attempt per invocation.

Partner responses are treated as external data. Offer shapes, selected itinerary identity and confirmed total/currency are checked before use. No arbitrary endpoint URL is accepted from a tool. The optional networked fixture is configured by the host and restricted to loopback.

## Observability

Per-operation logs expose result code and elapsed milliseconds. This is diagnostic timing, not a performance benchmark. Tokens, request text and traveler data are excluded. A production deployment needs correlation IDs, retention controls, audit ownership, alerting and representative load tests.

## Responsibility split

- MCP SDK: JSON-RPC transport, discovery and tool schema generation.
- Service: caller permissions, rate limit, quote budget/integrity/approval/expiry policy.
- Adapter: signed partner contract, bounded retries and stable failures.
- Synthetic partner: fixture fare behavior and transactional booking idempotency.
- Human/trusted host: approval of exact price and fare conditions.


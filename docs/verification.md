# Verification record

## Local verification, 20 November 2026

- Windows, Python 3.12.14, official MCP SDK 1.30.0, httpx 0.28.1, PyJWT 2.15.1.
- `python -m pytest -q`: 44 tests pass, including parameterized security and domain cases and one subprocess/loopback HTTP protocol test.
- The protocol test uses the SDK client, initializes the server, discovers all three tools and their output schemas, reads the policy resource, obtains a prompt, searches and reprices an offer, observes rejection before host approval, and confirms an idempotent simulated reservation after approval.
- The booking tests cover concurrent calls, duplicate keys, caller isolation, quote expiry/tampering, repricing budgets and sold-out/changed offers.
- Adapter/security tests cover malformed partner data, substituted itineraries, bounded read retries, a lost response after booking commit, HMAC tampering/replay, JWT verification failures, scopes, rate limits and local PKCE proof checks.

The Windows execution sandbox could not complete the subprocess/loopback test. That test passed when run with local process/network access. This is an environment restriction, not a skipped assertion.

GitHub Actions runs the same checks on Ubuntu. See the repository's Actions tab for current results.

The tests are deterministic security, domain and protocol checks. No LLM quality score or production benchmark is claimed.


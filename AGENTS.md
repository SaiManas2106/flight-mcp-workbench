# Engineering instructions

This is a synthetic integration, not an airline client or a production booking service.

- Keep approval outside MCP tool discovery. Never add an agent-callable approval bypass.
- Amounts are integer minor currency units. Preserve baggage, refund and self-transfer facts.
- Reprice before preparing a quote. Never substitute a route or accept a higher total silently.
- Bind state to caller and approval to exact quote content. Avoid logging tokens or request contents.
- Keep write recovery idempotent across uncertain responses and concurrent keys for one quote.
- Run `python -m pytest -q` after behavior changes. Include a regression test for failure-path fixes.
- Update docs when public tool schemas, trust boundaries or run commands change.
- Do not add credentials, real passenger data or claims of production/LLM benchmark performance.


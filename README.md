# governed-gtm-action-gateway

Human-in-the-loop (HITL) execution boundary for revenue and operations agents touching CRM, billing, or outreach systems.

## Design Guarantees

1. **Deny-by-Default Tool Allowlist:** Any action outside the explicit allowlist (or attempting camelCase/alias bypasses) is rejected before payload inspection.
2. **Deterministic Commercial Policy Engine:** Enforces hard discount ceilings (`<=15%` standard rep approval; `>15%` blocked or escalated) and single-execution state transitions (`PENDING_APPROVAL` -> `EXECUTED` or `REJECTED`).
3. **Cryptographic Approval Tokens (`HMAC-SHA256`):** Agents can *propose* mutations (generating a Slack Block Kit approval card), but `execute_approved_action` requires a signed, non-expired token bound to `(proposal_id, approver_id)`.
4. **Immutable Audit Ledger:** Every proposal, rejection, policy violation, and execution writes an append-only row in SQLite/PostgreSQL.

## Quickstart

```bash
pip install pytest
pytest -v
```

# governed-gtm-action-gateway — Constitution

Non-negotiable engineering and domain invariants. All specs, PRs, and agent sessions must uphold these rules.

## Core Invariants
- Keep runtime `dependencies = []` (Python >=3.11 stdlib only) unless explicitly approved.
- Maintain strict deny-by-default tool allowlisting (no alias/camelCase bypasses).
- Never allow execution without a valid, non-expired `HMAC-SHA256` token bound to `(proposal_id, approver_id)` and single-use state transition.
- Audit ledger must remain strictly append-only (no `UPDATE`/`DELETE` on audit rows).

## Workflow Discipline
1. **Spec before code** for any multi-file feature or schema change (use `specs/TEMPLATE.md`).
2. **Deterministic verification** — every PR must pass CI (Pytest).
3. **Minimal diff & isolated scope** — keep PRs focused; log discovered side-issues in `.beads/tasks.jsonl`.
4. **Zero secret leakage** — never commit credentials, tokens, or real customer PII.

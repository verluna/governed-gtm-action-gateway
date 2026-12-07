# governed-gtm-action-gateway — Agent Operating Guide

Human-in-the-loop (HITL) revenue action gateway: deny-by-default write guards, HMAC-SHA256 approval tokens, Slack Block Kit proposals, and immutable SQLite/Postgres audit ledger.

## Stack & Environment
- **Language:** Python >= 3.11 (stdlib-only runtime; `dependencies = []`)
- **Test Runner:** `pytest>=8.0` (`pythonpath = ["src"]`, `testpaths = ["tests"]`)

## Executable Commands
- **Install Dev Deps:** `pip install -e ".[dev]"` (or `pip install pytest`)
- **Run Tests:** `pytest -v`
- **Single Test:** `pytest -v -k "<test_name>"`

## Repository Map
- `src/action_gateway/gateway.py` — Deny-by-default tool allowlist, commercial policy engine, HMAC-SHA256 approval token verification, and append-only audit ledger.
- `tests/test_gateway.py` — Security boundary, policy ceiling, token replay/expiry, and audit ledger tests.
- `specs/CONSTITUTION.md` — Non-negotiable engineering & domain invariants.
- `specs/TEMPLATE.md` — Spec-Driven Development template for non-trivial changes.
- `.beads/tasks.jsonl` — Git-backed task & dependency ledger for multi-session continuity.

## Working Agreements & Boundaries
### Always Do
- Keep runtime `dependencies = []` (Python >=3.11 stdlib only) unless explicitly approved.
- Maintain strict deny-by-default tool allowlisting (no alias/camelCase bypasses).
- Never allow execution without a valid, non-expired `HMAC-SHA256` token bound to `(proposal_id, approver_id)` and single-use state transition.
- Audit ledger must remain strictly append-only (no `UPDATE`/`DELETE` on audit rows).
- Write or update unit tests in `tests/` for every behavioral change or bug fix.
- Log out-of-scope bugs or follow-up work in `.beads/tasks.jsonl` rather than expanding PR scope.

### Ask First
- Adding any new third-party dependency to `pyproject.toml`.
- Changing public module APIs, CLI flags, or SQL/ledger schemas.
- Modifying `.github/workflows/*.md` or `.lock.yml` permissions/safe-outputs.

### Never Do
- Never log or commit HMAC signing secrets, Slack tokens, or CRM credentials.
- Never weaken discount ceilings (`<=15%`) or bypass approval verification for convenience.
- Never add third-party runtime dependencies without approval.

## Definition of Done
Before opening or updating a PR, run and verify all checks pass:
1. `pytest -v`

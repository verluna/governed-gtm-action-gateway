# Spec: Stdlib HITL HTTP Server, Slack Block Kit & JSON-RPC MCP Tool Server

- **Status:** Implemented
- **Owner:** Tolga Oral (@MonetixPayne)
- **Bead ID:** `bd-002`

## 1. Intent (What & Why)
Expose `GovernedActionGateway` over two clean, zero-dependency (`dependencies = []`) interfaces:
1. A **JSON-RPC 2.0 MCP Server (`mcp_server.py`)** allowing AI agents to *propose* allowlisted revenue actions and *read* the immutable audit log, while structurally preventing agents from ever invoking `execute_approved_action`.
2. A **Stdlib HTTP Server (`server.py`)** exposing `GET /health`, `POST /v1/actions/propose` (returning Slack Block Kit approval cards), and `POST /v1/actions/execute` (enforcing `HMAC-SHA256` human approval tokens and single-use execution).

## 2. Non-Goals (Out of Scope)
- No FastAPI, Slack SDK, or third-party MCP SDK dependencies (`dependencies = []` stdlib-only).
- No live outbound Slack/CRM network calls in `pytest`.

## 3. Technical Plan
- **Affected modules:**
  - Updated: `src/action_gateway/gateway.py` (`check_same_thread=False`, `build_slack_approval_blocks`)
  - New: `src/action_gateway/mcp_server.py` (JSON-RPC 2.0 MCP dispatcher + stdio loop)
  - New: `src/action_gateway/server.py` (stdlib `ThreadingHTTPServer` with lock-guarded gateway)
  - New: `tests/test_http_and_mcp.py` (live ephemeral-port HTTP + MCP security boundary tests)
- **Security & compliance invariants checked:**
  - MCP tool catalog deliberately omits `execute_approved_action` (agents can propose, never self-approve).
  - All write executions require valid `HMAC-SHA256(proposal_id, approver_id)` and fail closed (`403`) on forged/replayed tokens.
  - Append-only `audit_log` never executes `UPDATE` or `DELETE`.

## 4. Granular Tasks
- [x] Add Slack Block Kit builder and thread-safe SQLite flag to `gateway.py`
- [x] Implement JSON-RPC 2.0 MCP server in `mcp_server.py`
- [x] Implement stdlib HTTP server in `server.py`
- [x] Add comprehensive tests in `tests/test_http_and_mcp.py`

## 5. Verification
```bash
pytest -v
```

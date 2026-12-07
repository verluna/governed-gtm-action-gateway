"""Live HTTP + JSON-RPC 2.0 MCP security boundary tests for governed-gtm-action-gateway."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from typing import Iterator

import pytest

from action_gateway.gateway import GovernedActionGateway
from action_gateway.mcp_server import handle_mcp_request
from action_gateway.server import ActionGatewayHTTPServer, create_server


@pytest.fixture()
def gateway_server() -> Iterator[tuple[str, ActionGatewayHTTPServer]]:
    srv = create_server("127.0.0.1", 0, signing_secret="unit-test-hmac-secret-2027")
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}", srv
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=2)


def _post(url: str, payload: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_mcp_server_exposes_only_propose_and_audit_never_execute() -> None:
    gw = GovernedActionGateway(signing_secret="mcp-test-signing-secret-2027")

    listed = handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, gw)
    names = {t["name"] for t in listed["result"]["tools"]}
    assert names == {"propose_revenue_action", "list_audit_events"}
    assert "execute_approved_action" not in names

    # Attempting to call execute directly via MCP must return JSON-RPC -32601
    denied_exec = handle_mcp_request(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "execute_approved_action", "arguments": {}}},
        gw,
    )
    assert denied_exec["error"]["code"] == -32601

    # Valid proposal via MCP succeeds and returns Slack Block Kit card
    proposed = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "propose_revenue_action",
                "arguments": {
                    "action_type": "create_pilot_quote",
                    "account_id": "acct_mcp_1",
                    "payload": {"amount_eur": 7500, "discount_pct": 10.0},
                    "agent_id": "claude-gtm-agent",
                },
            },
        },
        gw,
    )
    assert proposed["result"]["isError"] is False
    parsed = json.loads(proposed["result"]["content"][0]["text"])
    assert parsed["proposal"]["status"] == "PENDING_APPROVAL"
    assert len(parsed["slack_blocks"]["blocks"]) == 3


def test_http_propose_returns_slack_blocks_and_execute_enforces_hmac(
    gateway_server: tuple[str, ActionGatewayHTTPServer],
) -> None:
    base_url, srv = gateway_server

    # Policy violation returns 403
    st_bad, err_bad = _post(
        f"{base_url}/v1/actions/propose",
        {
            "action_type": "create_pilot_quote",
            "account_id": "acct_http_1",
            "payload": {"amount_eur": 7500, "discount_pct": 30.0},
            "agent_id": "n8n-deal-room",
        },
    )
    assert st_bad == 403
    assert err_bad["error"] == "POLICY_VIOLATION"

    # Valid proposal succeeds with Slack Block Kit card
    st_p, res_p = _post(
        f"{base_url}/v1/actions/propose",
        {
            "action_type": "create_pilot_quote",
            "account_id": "acct_http_2",
            "payload": {"amount_eur": 7500, "discount_pct": 15.0},
            "agent_id": "n8n-deal-room",
        },
    )
    assert st_p == 200
    pid = res_p["proposal"]["proposal_id"]
    assert res_p["slack_blocks"]["blocks"][0]["type"] == "header"

    # Forged execution token returns 403
    st_forged, _ = _post(
        f"{base_url}/v1/actions/execute",
        {"proposal_id": pid, "approver_id": "coo_berlin", "approval_token": "fake"},
    )
    assert st_forged == 403

    # Valid HMAC human approval executes once, replay returns 403
    token = srv.gateway.sign_human_approval(pid, "coo_berlin")
    st_ok, res_ok = _post(
        f"{base_url}/v1/actions/execute",
        {"proposal_id": pid, "approver_id": "coo_berlin", "approval_token": token},
    )
    assert st_ok == 200
    assert res_ok["executed"]["status"] == "EXECUTED"

    st_replay, _ = _post(
        f"{base_url}/v1/actions/execute",
        {"proposal_id": pid, "approver_id": "coo_berlin", "approval_token": token},
    )
    assert st_replay == 403

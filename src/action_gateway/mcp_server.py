"""Stdlib JSON-RPC 2.0 MCP server exposing propose & audit tools ONLY (agents can never self-execute)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict
from typing import Any

from action_gateway import __version__
from action_gateway.gateway import GovernedActionGateway, PolicyViolationError, build_slack_approval_blocks

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "propose_revenue_action",
        "description": (
            "Propose an allowlisted revenue/CRM/billing write action behind human approval. "
            "Agents can only propose; execution requires an out-of-band signed human token."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action_type": {"type": "string"},
                "account_id": {"type": "string"},
                "payload": {"type": "object"},
                "agent_id": {"type": "string"},
            },
            "required": ["action_type", "account_id", "payload", "agent_id"],
        },
    },
    {
        "name": "list_audit_events",
        "description": "Read immutable append-only audit log entries for all proposals or a specific proposal_id.",
        "inputSchema": {
            "type": "object",
            "properties": {"proposal_id": {"type": "string"}},
        },
    },
]


def handle_mcp_request(request: dict[str, Any], gateway: GovernedActionGateway) -> dict[str, Any]:
    req_id = request.get("id")
    method = request.get("method", "")
    params = request.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "governed-gtm-action-gateway", "version": __version__},
                "capabilities": {"tools": {}},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}

    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}

        if name == "propose_revenue_action":
            try:
                prop = gateway.propose_action(
                    action_type=str(args.get("action_type", "")),
                    account_id=str(args.get("account_id", "")),
                    payload=dict(args.get("payload") or {}),
                    agent_id=str(args.get("agent_id", "mcp-agent")),
                )
                out = {"proposal": asdict(prop), "slack_blocks": build_slack_approval_blocks(prop)}
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(out)}], "isError": False},
                }
            except PolicyViolationError as e:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": f"POLICY_DENIED: {e}"}], "isError": True},
                }

        if name == "list_audit_events":
            events = gateway.audit_events(args.get("proposal_id"))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(events)}], "isError": False},
            }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Tool not allowed or unknown: {name}"},
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Unsupported method: {method}"},
    }


def main() -> None:
    secret = os.environ.get("ACTION_GATEWAY_SIGNING_SECRET", "")
    if len(secret) < 16:
        raise SystemExit("ACTION_GATEWAY_SIGNING_SECRET (>=16 chars) is required")
    gw = GovernedActionGateway(signing_secret=secret, db_path=os.environ.get("ACTION_GATEWAY_DB", "gateway.db"))
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        resp = handle_mcp_request(json.loads(line), gw)
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()

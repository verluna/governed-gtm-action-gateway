"""Stdlib-only HTTP server for HITL proposals (Slack Block Kit) and HMAC-verified execution."""
from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from action_gateway import __version__
from action_gateway.gateway import GovernedActionGateway, PolicyViolationError, build_slack_approval_blocks

MAX_BODY_BYTES = 65_536


class ActionGatewayHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], *, gateway: GovernedActionGateway) -> None:
        self.gateway = gateway
        self.lock = threading.Lock()
        super().__init__(server_address, ActionGatewayHandler)


class ActionGatewayHandler(BaseHTTPRequestHandler):
    server: ActionGatewayHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        if os.environ.get("ACTION_GATEWAY_VERBOSE_HTTP") == "1":
            super().log_message(format, *args)

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> tuple[int, dict[str, Any] | None]:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            return 400, None
        try:
            length = int(raw_len)
        except ValueError:
            return 400, None
        if length < 0 or length > MAX_BODY_BYTES:
            return 413, None
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return 400, None
        if not isinstance(data, dict):
            return 400, None
        return 200, data

    def do_GET(self) -> None:
        if self.path == "/health":
            with self.server.lock:
                audit_count = len(self.server.gateway.audit_events())
            self._send_json(200, {"status": "ok", "version": __version__, "audit_events": audit_count})
            return
        self._send_json(404, {"error": "NOT_FOUND"})

    def do_POST(self) -> None:
        if self.path not in ("/v1/actions/propose", "/v1/actions/execute"):
            self._send_json(404, {"error": "NOT_FOUND"})
            return

        code, data = self._read_json()
        if code != 200 or data is None:
            self._send_json(code, {"error": "INVALID_OR_OVERSIZED_BODY"})
            return

        if self.path == "/v1/actions/propose":
            try:
                with self.server.lock:
                    prop = self.server.gateway.propose_action(
                        action_type=str(data.get("action_type", "")),
                        account_id=str(data.get("account_id", "")),
                        payload=dict(data.get("payload") or {}),
                        agent_id=str(data.get("agent_id", "http-agent")),
                    )
                self._send_json(
                    200,
                    {"proposal": asdict(prop), "slack_blocks": build_slack_approval_blocks(prop)},
                )
            except PolicyViolationError as e:
                self._send_json(403, {"error": "POLICY_VIOLATION", "detail": str(e)})
            return

        # POST /v1/actions/execute
        try:
            with self.server.lock:
                executed = self.server.gateway.execute_approved_action(
                    proposal_id=str(data.get("proposal_id", "")),
                    approver_id=str(data.get("approver_id", "")),
                    approval_token=str(data.get("approval_token", "")),
                )
            self._send_json(200, {"executed": asdict(executed)})
        except PolicyViolationError as e:
            self._send_json(403, {"error": "APPROVAL_DENIED", "detail": str(e)})
        except KeyError as e:
            self._send_json(404, {"error": "PROPOSAL_NOT_FOUND", "detail": str(e)})


def create_server(
    host: str = "127.0.0.1",
    port: int = 8090,
    *,
    signing_secret: str,
    db_path: str = ":memory:",
    max_discount_pct: float = 15.0,
) -> ActionGatewayHTTPServer:
    gw = GovernedActionGateway(signing_secret=signing_secret, db_path=db_path, max_discount_pct=max_discount_pct)
    return ActionGatewayHTTPServer((host, port), gateway=gw)

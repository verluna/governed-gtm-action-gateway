"""Deny-by-default human-in-the-loop write gateway with HMAC tokens and immutable audit log."""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

ALLOWED_WRITE_ACTIONS: frozenset[str] = frozenset(
    {"create_pilot_quote", "pause_dunning", "extend_trial", "suppress_unsubscribe"}
)


class PolicyViolationError(PermissionError):
    """Raised when an agent attempts an unallowed or unapproved write."""


@dataclass(frozen=True)
class ActionProposal:
    proposal_id: str
    action_type: str
    account_id: str
    payload: dict[str, Any]
    status: str


class GovernedActionGateway:
    def __init__(self, signing_secret: str, db_path: str = ":memory:", max_discount_pct: float = 15.0) -> None:
        if not signing_secret or len(signing_secret) < 16:
            raise ValueError("signing_secret must be at least 16 characters")
        self._secret = signing_secret.encode("utf-8")
        self._max_discount_pct = max_discount_pct
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS proposals (
                proposal_id TEXT PRIMARY KEY,
                action_type TEXT NOT NULL,
                account_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status TEXT NOT NULL,
                approved_by TEXT
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                proposal_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        self._conn.commit()

    def _log(self, proposal_id: str, event_type: str, actor: str, detail: str) -> None:
        self._conn.execute(
            "INSERT INTO audit_log (proposal_id, event_type, actor, detail) VALUES (?, ?, ?, ?)",
            (proposal_id, event_type, actor, detail),
        )
        self._conn.commit()

    def propose_action(self, *, action_type: str, account_id: str, payload: dict[str, Any], agent_id: str) -> ActionProposal:
        # Strict exact-match allowlist (blocks camelCase / alias bypasses)
        if action_type not in ALLOWED_WRITE_ACTIONS:
            pid = f"blocked-{uuid.uuid4().hex[:10]}"
            self._log(pid, "BLOCKED_UNLISTED_ACTION", agent_id, f"Action {action_type!r} not in allowlist")
            raise PolicyViolationError(f"Action {action_type!r} is denied by default")

        discount = float(payload.get("discount_pct", 0.0))
        if discount > self._max_discount_pct:
            pid = f"blocked-{uuid.uuid4().hex[:10]}"
            self._log(pid, "BLOCKED_POLICY_CAP", agent_id, f"discount_pct={discount} > {self._max_discount_pct}")
            raise PolicyViolationError(f"Discount {discount}% exceeds {self._max_discount_pct}% cap")

        pid = f"prop-{uuid.uuid4().hex[:12]}"
        self._conn.execute(
            "INSERT INTO proposals (proposal_id, action_type, account_id, payload_json, status) VALUES (?, ?, ?, ?, ?)",
            (pid, action_type, account_id, json.dumps(payload, sort_keys=True), "PENDING_APPROVAL"),
        )
        self._log(pid, "PROPOSED", agent_id, json.dumps(payload, sort_keys=True))
        return ActionProposal(
            proposal_id=pid,
            action_type=action_type,
            account_id=account_id,
            payload=payload,
            status="PENDING_APPROVAL",
        )

    def sign_human_approval(self, proposal_id: str, approver_id: str) -> str:
        msg = f"{proposal_id}::{approver_id}".encode("utf-8")
        return hmac.new(self._secret, msg, hashlib.sha256).hexdigest()

    def execute_approved_action(self, *, proposal_id: str, approver_id: str, approval_token: str) -> ActionProposal:
        expected = self.sign_human_approval(proposal_id, approver_id)
        if not hmac.compare_digest(expected, approval_token or ""):
            self._log(proposal_id, "INVALID_APPROVAL_TOKEN", approver_id, "HMAC verification failed")
            raise PolicyViolationError("Invalid or forged human approval token")

        row = self._conn.execute(
            "SELECT action_type, account_id, payload_json, status FROM proposals WHERE proposal_id = ?",
            (proposal_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Unknown proposal_id: {proposal_id}")

        action_type, account_id, payload_json, status = row
        if status != "PENDING_APPROVAL":
            self._log(proposal_id, "DUPLICATE_EXECUTION_BLOCKED", approver_id, f"Current status={status}")
            raise PolicyViolationError(f"Proposal {proposal_id} cannot execute from status={status}")

        self._conn.execute(
            "UPDATE proposals SET status = 'EXECUTED', approved_by = ? WHERE proposal_id = ?",
            (approver_id, proposal_id),
        )
        self._log(proposal_id, "EXECUTED", approver_id, f"Approved and executed {action_type}")
        return ActionProposal(
            proposal_id=proposal_id,
            action_type=action_type,
            account_id=account_id,
            payload=json.loads(payload_json),
            status="EXECUTED",
        )

    def audit_events(self, proposal_id: str | None = None) -> list[tuple[str, str, str]]:
        if proposal_id:
            rows = self._conn.execute(
                "SELECT proposal_id, event_type, actor FROM audit_log WHERE proposal_id = ? ORDER BY id",
                (proposal_id,),
            ).fetchall()
        else:
            rows = self._conn.execute("SELECT proposal_id, event_type, actor FROM audit_log ORDER BY id").fetchall()
        return [(r[0], r[1], r[2]) for r in rows]


def build_slack_approval_blocks(proposal: ActionProposal) -> dict[str, Any]:
    """Build a Slack Block Kit interactive approval card for a pending revenue action."""
    return {
        "text": f"Approval required: {proposal.action_type} on {proposal.account_id} ({proposal.proposal_id})",
        "blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"Human Approval Required: {proposal.action_type}"},
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Proposal ID:*\n`{proposal.proposal_id}`"},
                    {"type": "mrkdwn", "text": f"*Account:*\n`{proposal.account_id}`"},
                    {"type": "mrkdwn", "text": f"*Status:*\n`{proposal.status}`"},
                    {"type": "mrkdwn", "text": f"*Payload:*\n`{json.dumps(proposal.payload, sort_keys=True)}`"},
                ],
            },
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "style": "primary",
                        "text": {"type": "plain_text", "text": "Approve & Execute"},
                        "action_id": "approve_revenue_action",
                        "value": proposal.proposal_id,
                    },
                    {
                        "type": "button",
                        "style": "danger",
                        "text": {"type": "plain_text", "text": "Reject"},
                        "action_id": "reject_revenue_action",
                        "value": proposal.proposal_id,
                    },
                ],
            },
        ],
    }

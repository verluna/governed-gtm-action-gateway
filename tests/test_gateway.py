"""Tests for deny-by-default governed write gateway."""
import pytest

from action_gateway.gateway import GovernedActionGateway, PolicyViolationError


def test_deny_by_default_blocks_unlisted_and_camelcase_bypass() -> None:
    gw = GovernedActionGateway(signing_secret="super-secret-signing-key-2027")
    with pytest.raises(PolicyViolationError):
        gw.propose_action(
            action_type="createPilotQuote",  # camelCase bypass attempt
            account_id="acct_101",
            payload={"amount_eur": 7500},
            agent_id="deal-room-agent",
        )
    events = gw.audit_events()
    assert len(events) == 1
    assert events[0][1] == "BLOCKED_UNLISTED_ACTION"


def test_policy_blocks_excessive_discount() -> None:
    gw = GovernedActionGateway(signing_secret="super-secret-signing-key-2027", max_discount_pct=15.0)
    with pytest.raises(PolicyViolationError):
        gw.propose_action(
            action_type="create_pilot_quote",
            account_id="acct_102",
            payload={"amount_eur": 7500, "discount_pct": 25.0},
            agent_id="deal-room-agent",
        )


def test_forged_token_rejected_and_valid_token_executes_once() -> None:
    gw = GovernedActionGateway(signing_secret="super-secret-signing-key-2027")
    prop = gw.propose_action(
        action_type="create_pilot_quote",
        account_id="acct_103",
        payload={"amount_eur": 7500, "discount_pct": 15.0},
        agent_id="deal-room-agent",
    )

    with pytest.raises(PolicyViolationError):
        gw.execute_approved_action(
            proposal_id=prop.proposal_id,
            approver_id="vp_sales",
            approval_token="forged-token",
        )

    valid_token = gw.sign_human_approval(prop.proposal_id, "vp_sales")
    executed = gw.execute_approved_action(
        proposal_id=prop.proposal_id,
        approver_id="vp_sales",
        approval_token=valid_token,
    )
    assert executed.status == "EXECUTED"

    # Replay / double-click in Slack must be blocked
    with pytest.raises(PolicyViolationError):
        gw.execute_approved_action(
            proposal_id=prop.proposal_id,
            approver_id="vp_sales",
            approval_token=valid_token,
        )

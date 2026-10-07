# ruff: noqa: E501  # dense one-line fixture calls (stub emails/passwords) read better unwrapped
"""Stub payloads vs the real v1.1 DTOs (UI_SPEC 7.5); skips until the DTOs expose v1.1."""

from __future__ import annotations

import time
from collections.abc import Callable
from types import ModuleType

import pytest


def _dtos() -> ModuleType:
    try:
        from agentboard.api import schemas
    except Exception as exc:
        pytest.skip(f"real DTOs not importable yet: {exc}")
    if "verification" not in schemas.StatusOut.model_fields:
        pytest.skip("v1.1 DTOs not landed")
    return schemas


def test_stub_status_matches_dto() -> None:
    schemas = _dtos()
    from tests.test_ui_stub import scenarios

    schemas.StatusOut.model_validate(scenarios.sony_history(time.time())[0])


def test_stub_queue_matches_dto() -> None:
    schemas = _dtos()
    from tests.test_ui_stub import scenarios

    q = scenarios.queue_objs(time.time())["q_sony"]
    q["latest_status"] = None
    schemas.QueueDetailOut.model_validate(q)


def test_stub_goal_target_matches_dto() -> None:
    schemas = _dtos()
    from tests.test_ui_stub import server

    memberships = server.me_payload("stub-r1", time.time())["memberships"]
    goal = schemas.GoalOut.model_validate(memberships[0]["goal"])
    assert goal.target is not None
    assert (goal.target.amount, goal.target.amount_minor) == ("250.00", 25000)


# ---------------------------------------------------------------------------------------------
# UI_SPEC 10.9 / DESIGN_ADDENDUM 18: accounts, the user-level /v1/me, consensus and worker names.
# Each check validates the stub against the real backend DTO and skips (with the reason) only while
# that DTO / field does not exist yet, so it switches on by itself when the backend package lands.
# ---------------------------------------------------------------------------------------------
def _account_schemas(*names: str) -> ModuleType:
    try:
        from agentboard.api import schemas
    except Exception as exc:
        pytest.skip(f"real DTOs not importable yet: {exc}")
    missing = [n for n in names if not hasattr(schemas, n)]
    if missing:
        pytest.skip(f"WP-ACCOUNTS DTOs not landed: {', '.join(missing)}")
    return schemas


SESSION = "stub-account_session_0123456789"
OK_LOGIN = {"email": "ok@example.test", "password": "correct horse battery"}


def _fresh_accounts() -> ModuleType:
    from tests.test_ui_stub import accounts

    accounts.reset()
    return accounts


def test_stub_account_responses_match_dtos() -> None:
    schemas = _account_schemas(
        "AccountOut", "LoginOut", "SignupOut", "KeyCreatedOut", "KeyRevealedOut", "OkOut"
    )
    accounts = _fresh_accounts()
    schemas.LoginOut.model_validate(accounts.login(**OK_LOGIN))
    schemas.AccountOut.model_validate(accounts.account(SESSION))
    schemas.AccountOut.model_validate(
        accounts.account("stub-account_key_abcdefghij")
    )  # key: session null
    schemas.SignupOut.model_validate(
        accounts.signup("new1@example.test", "a very long passphrase", True)
    )
    schemas.SignupOut.model_validate(
        accounts.signup("new2@example.test", "a very long passphrase", False)
    )
    schemas.KeyCreatedOut.model_validate(accounts.create_key(SESSION, OK_LOGIN["password"]))
    schemas.KeyRevealedOut.model_validate(accounts.reveal_key(SESSION, OK_LOGIN["password"]))
    schemas.OkOut.model_validate(accounts.logout(SESSION, everywhere=False))
    nokey = accounts.login("nokey@example.test", OK_LOGIN["password"])
    schemas.AccountOut.model_validate(accounts.account(nokey["session"]["token"]))


def test_stub_me_matches_dto() -> None:
    schemas = _account_schemas("MeResponse")
    accounts = _fresh_accounts()
    from tests.test_ui_stub import server

    now = time.time()
    accounts.login(**OK_LOGIN)
    session = schemas.MeResponse.model_validate(server.me_payload("stub-account", now, SESSION))
    assert session.agent is None
    assert session.agent_id is None
    key = schemas.MeResponse.model_validate(
        server.me_payload("stub-account", now, "stub-account_key_abcdefghij")
    )
    assert key.agent is not None
    assert all(m.held_by_me is False for m in session.memberships)
    assert any(m.holder_agent_name == "laptop" for m in key.memberships)
    consensus_me = schemas.MeResponse.model_validate(server.me_payload("stub-consensus", now))
    assert consensus_me.memberships


def test_stub_account_error_envelopes_use_the_documented_codes() -> None:
    """Codes and details of 10.2/10.4: asserted against the stub, which the console is built to."""
    from tests.test_ui_stub.errors import StubError

    accounts = _fresh_accounts()
    cases: list[tuple[Callable[[], object], int, str, str | None]] = [
        (lambda: accounts.login("ok@example.test", "wrong"), 401, "invalid_credentials", None),
        (
            lambda: accounts.login("ratelimit@example.test", "x"),
            429,
            "rate_limited",
            "login_failure",
        ),
        (
            lambda: accounts.signup("taken@example.test", "a very long passphrase", False),
            409,
            "email_taken",
            None,
        ),
        (
            lambda: accounts.signup("bad", "a very long passphrase", False),
            422,
            "invalid_email",
            None,
        ),
        (lambda: accounts.signup("w@example.test", "short", False), 422, "weak_password", None),
        (
            lambda: accounts.signup("closed@example.test", "a very long passphrase", False),
            403,
            "signup_disabled",
            None,
        ),
        (
            lambda: accounts.signup("busy@example.test", "a very long passphrase", False),
            429,
            "rate_limited",
            "signup",
        ),
    ]
    for call, status, code, bucket in cases:
        with pytest.raises(StubError) as err:
            call()
        assert (err.value.status, err.value.code) == (status, code)
        if bucket:
            assert err.value.details is not None
            assert err.value.details["bucket"] == bucket
            assert err.value.headers["Retry-After"] == "7"
    accounts.login(**OK_LOGIN)
    with pytest.raises(StubError) as nokey:
        nokey_token = accounts.login("nokey@example.test", OK_LOGIN["password"])["session"]["token"]
        accounts.reveal_key(nokey_token, OK_LOGIN["password"])
    assert nokey.value.code == "key_not_viewable"
    assert nokey.value.details == {"reason": "not_stored"}
    with pytest.raises(StubError) as key_kind:
        accounts.create_key("stub-account_key_abcdefghij", OK_LOGIN["password"])
    assert (key_kind.value.status, key_kind.value.code) == (403, "session_required")


def test_stub_consensus_statuses_match_dto_when_consensus_lands() -> None:
    """Switches on when `StatusOut` gains `consensus` (WP-CONSENSUS); validates every card state."""
    try:
        from agentboard.api import schemas
    except Exception as exc:
        pytest.skip(f"real DTOs not importable yet: {exc}")
    if "consensus" not in schemas.StatusOut.model_fields:
        pytest.skip("WP-CONSENSUS DTOs not landed: StatusOut.consensus")
    from tests.test_ui_stub import consensus

    world = consensus.world(time.time())
    statuses = [s for rows in world["latest"].values() for s in rows]
    assert {s["consensus"]["state"] for s in statuses} >= {
        "pending",
        "corroborated",
        "rejected",
        "expired",
        "no_validators",
    }
    debated_landed = "debated" in str(schemas.ConsensusOut.model_fields["state"].annotation)
    for s in statuses:
        if s["consensus"]["state"] == "weird_state":  # the deliberately unknown value of q_unk
            continue
        if s["consensus"]["state"] == "debated" and not debated_landed:
            continue  # addendum 18.11.1 (FC3) not landed yet: the stub's debated cards are skipped
        schemas.StatusOut.model_validate(s)


def test_stub_consensus_round_matches_dto_when_consensus_lands() -> None:
    """Switches on when `ConsensusRoundOut` exists; `QueueDetailOut` / `WorkerOut` carry the 18.4 fields."""
    try:
        from agentboard.api import schemas
    except Exception as exc:
        pytest.skip(f"real DTOs not importable yet: {exc}")
    if not hasattr(schemas, "ConsensusRoundOut"):
        pytest.skip("WP-CONSENSUS DTOs not landed: ConsensusRoundOut")
    from tests.test_ui_stub import server

    now = time.time()
    debated_landed = hasattr(schemas, "ConsensusAttemptOut")  # 18.11.1 (FC3)
    qids = ["q_sony", "q_pnext", "q_pclosed", "q_new", "q_lego", "q_exp"]
    qids += ["q_debated"] if debated_landed else []
    for qid in qids:
        detail = server.queue_detail(qid, "stub-consensus", now)
        schemas.QueueDetailOut.model_validate(detail)
        assert detail["consensus_round"] is not None
    assert server.queue_detail("q_cards", "stub-consensus", now)["consensus_round"] is None
    assert {"turn_kind", "current_assignee_name"} <= set(schemas.WorkerOut.model_fields)

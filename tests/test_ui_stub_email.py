# ruff: noqa: E501, PLR2004, S105  # dense stub fixture calls; fake tokens and passwords
"""`stub-email` (UI_SPEC 10.10.6): the stub follows DESIGN_ADDENDUM 18.10.4 / 18.10.5 and never leaks into the other scenarios."""

from __future__ import annotations

from collections.abc import Iterator
from types import ModuleType
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

PASSWORD = "correct horse battery"
VALID = "abv_stubVALID_0123456789abcdefghij"


@pytest.fixture
def client() -> Iterator[TestClient]:
    from tests.test_ui_stub.server import app

    with TestClient(app) as c:
        c.post("/stub/reset")
        yield c
        c.post("/stub/reset")


def _login(c: TestClient, email: str) -> str:
    r = c.post("/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return str(r.json()["session"]["token"])


def _h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_unverified_login_and_account_carry_the_two_fields(client: TestClient) -> None:
    r = client.post(
        "/v1/auth/login", json={"email": "unverified@example.test", "password": PASSWORD}
    ).json()
    assert r["email_verified_at"] is None
    assert r["email_verification_required"] is True
    token = r["session"]["token"]
    assert token.startswith("stub-email_session_")
    acct = client.get("/v1/account", headers=_h(token)).json()
    assert acct["email_verified_at"] is None
    assert acct["email_verification_required"] is True
    verified = _login(client, "verified@example.test")
    assert client.get("/v1/account", headers=_h(verified)).json()["email_verified_at"] is not None
    # a key sign-in of the scenario sees the unverified account
    key = client.get("/v1/account", headers=_h("stub-email_abcdefghijklmnopqrstu")).json()
    assert key["email_verified_at"] is None
    me = client.get("/v1/me", headers=_h(token)).json()
    assert me["agent_id"] is None
    assert (me["email_verified_at"], me["email_verification_required"]) == (None, True)


def test_other_scenarios_carry_no_verification_fields(client: TestClient) -> None:
    ok = _login(client, "ok@example.test")
    assert ok.startswith("stub-account_session_")
    body = client.get("/v1/account", headers=_h(ok)).json()
    assert "email_verified_at" not in body
    assert "email_verification_required" not in body
    assert (
        "email_verified_at"
        not in client.post(
            "/v1/auth/login", json={"email": "ok@example.test", "password": PASSWORD}
        ).json()
    )
    assert (
        client.get("/v1/account", headers=_h("stub-legacy_abcdefghijklmnopqrstu")).status_code
        == 404
    )


def test_resend_202_then_429_verify_email_with_retry_after(client: TestClient) -> None:
    token = _login(client, "unverified@example.test")
    first = client.post("/v1/account/email/resend-verification", headers=_h(token), json={})
    assert (first.status_code, first.json()) == (202, {"ok": True})
    second = client.post("/v1/account/email/resend-verification", headers=_h(token), json={})
    assert second.status_code == 429
    assert second.headers["Retry-After"] == "7"
    err = second.json()["error"]
    assert (err["code"], err["details"]["bucket"]) == ("rate_limited", "verify_email")
    verified = _login(client, "verified@example.test")
    again = client.post("/v1/account/email/resend-verification", headers=_h(verified), json={})
    assert (again.status_code, again.json()["error"]["code"]) == (409, "email_already_verified")
    # a key is not a session
    key = client.post(
        "/v1/account/email/resend-verification",
        headers=_h("stub-email_abcdefghijklmnopqrstu"),
        json={},
    )
    assert (key.status_code, key.json()["error"]["code"]) == (403, "session_required")
    assert client.post("/v1/account/email/resend-verification", json={}).status_code == 401


@pytest.mark.parametrize(
    ("token", "status", "reason"),
    [
        ("abv_stubEXPIRED_0123456789abcdefghij", 400, "expired"),
        ("abv_stubUSED_0123456789abcdefghijklm", 400, "used"),
        ("abv_somethingelse0123456789abcdefgh", 400, "invalid"),
        ("abr_stubVALID_0123456789abcdefghij", 400, "invalid"),
    ],
)
def test_verify_email_errors(client: TestClient, token: str, status: int, reason: str) -> None:
    r = client.post("/v1/auth/verify-email", json={"token": token})
    assert r.status_code == status
    assert r.json()["error"]["code"] == "invalid_email_token"
    assert r.json()["error"]["details"] == {"reason": reason}


def test_verify_email_needs_the_credential_of_the_tokens_account(client: TestClient) -> None:
    session = _login(client, "unverified@example.test")
    url = "/v1/auth/verify-email"
    none = client.post(url, json={"token": VALID})
    assert (none.status_code, none.json()["error"]["code"]) == (
        403,
        "email_verify_sign_in_required",
    )
    assert none.json()["error"]["details"] == {"reason": "no_credential"}
    other = client.post(url, json={"token": VALID}, headers=_h(_login(client, "ok@example.test")))
    assert (other.status_code, other.json()["error"]["details"]) == (
        403,
        {"reason": "other_account"},
    )
    assert client.get("/v1/account", headers=_h(session)).json()["email_verified_at"] is None
    r = client.post(url, json={"token": VALID}, headers=_h(session))
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["email_verified_at"]
    assert client.get("/v1/account", headers=_h(session)).json()["email_verified_at"] is not None
    assert (
        client.post(url, json={"token": VALID}, headers=_h(session)).status_code == 200
    )  # idempotent
    rate = client.post(url, json={"token": "abv_stubRATE_0123456789abcdefghij"})
    assert rate.json()["error"]["details"]["bucket"] == "email_token"
    assert client.post(url, json={}).status_code == 422


@pytest.mark.parametrize(
    ("token", "expect"),
    [
        (VALID, ("verify", "unverified@example.test")),
        ("abr_stubVALID_0123456789abcdefghij", ("reset", "ok@example.test")),
        ("abr_stubUNVERIFIED_0123456789abcdefghij", ("reset", "ok@example.test")),
    ],
)
def test_inspect_ok(client: TestClient, token: str, expect: tuple[str, str]) -> None:
    r = client.post("/v1/auth/email-token/inspect", json={"token": token})  # open, no Authorization
    assert r.status_code == 200
    body = r.json()
    assert (body["purpose"], body["email"]) == expect
    assert body["expires_at"]


@pytest.mark.parametrize(
    ("token", "reason"),
    [
        ("abv_stubEXPIRED_0123456789abcdefghij", "expired"),
        ("abr_stubUSED_0123456789abcdefghijklm", "used"),
        ("abv_somethingelse0123456789abcdefgh", "invalid"),
    ],
)
def test_inspect_errors(client: TestClient, token: str, reason: str) -> None:
    r = client.post("/v1/auth/email-token/inspect", json={"token": token})
    assert (r.status_code, r.json()["error"]["code"], r.json()["error"]["details"]["reason"]) == (
        400,
        "invalid_email_token",
        reason,
    )


def test_password_reset_request_is_uniform_except_the_rate_limited_address(
    client: TestClient,
) -> None:
    bodies = []
    for email in ("unverified@example.test", "nobody@example.test", "ok@example.test"):
        r = client.post("/v1/auth/password-reset", json={"email": email})
        assert r.status_code == 202
        bodies.append(r.json())
    assert bodies == [{"ok": True}] * 3
    limited = client.post("/v1/auth/password-reset", json={"email": "ratelimit@example.test"})
    assert (limited.status_code, limited.headers["Retry-After"]) == (429, "7")
    assert limited.json()["error"]["details"]["bucket"] == "password_reset"
    nomail = client.post("/v1/auth/password-reset", json={"email": "nomail@example.test"})
    assert (nomail.status_code, nomail.json()["error"]["code"]) == (503, "mail_unavailable")
    assert (
        client.post("/v1/auth/password-reset", json={"email": "bad"}).json()["error"]["code"]
        == "invalid_email"
    )


def test_password_reset_confirm_variants_and_session_revocation(client: TestClient) -> None:
    session = _login(client, "unverified@example.test")
    url = "/v1/auth/password-reset/confirm"
    good = "another long passphrase"
    weak = client.post(
        url, json={"token": "abr_stubVALID_0123456789abcdefghij", "new_password": "short"}
    )
    assert (weak.status_code, weak.json()["error"]["code"]) == (422, "weak_password")
    assert (
        client.get("/v1/account", headers=_h(session)).status_code == 200
    )  # a 422 revokes nothing
    for token, reason in (
        ("abr_stubEXPIRED_0123456789abcdefghij", "expired"),
        ("abr_stubUSED_0123456789abcdefghijklm", "used"),
        ("abr_zzzzzzzzzzzzzzzzzzzzzzzzzzz", "invalid"),
    ):
        r = client.post(url, json={"token": token, "new_password": good})
        assert (r.status_code, r.json()["error"]["details"]["reason"]) == (400, reason)
    ok = client.post(
        url, json={"token": "abr_stubVALID_0123456789abcdefghij", "new_password": good}
    )
    assert (ok.status_code, ok.json()) == (200, {"ok": True, "api_key_cleared": False})
    assert (
        client.get("/v1/account", headers=_h(session)).status_code == 401
    )  # the stub revoked its sessions
    other = client.post(
        url, json={"token": "abr_stubUNVERIFIED_0123456789abcdefghij", "new_password": good}
    )
    assert other.json() == {"ok": True, "api_key_cleared": True}
    revoked = client.post(
        url,
        json={
            "token": "abr_stubVALID_0123456789abcdefghij",
            "new_password": good,
            "revoke_api_key": True,
        },
    )
    assert revoked.json() == {"ok": True, "api_key_cleared": True}
    assert (
        client.post(
            url, json={"token": "abr_stubRATE_0123456789abcdefghij", "new_password": good}
        ).status_code
        == 429
    )


def test_the_eleven_posts_are_recorded_for_the_security_check(client: TestClient) -> None:
    client.post("/v1/auth/email-token/inspect", json={"token": VALID})
    client.post("/v1/auth/verify-email", json={"token": VALID})
    client.post("/v1/auth/password-reset", json={"email": "a@example.test"})
    stats = client.get("/stub/stats").json()
    assert {
        "POST /v1/auth/verify-email",
        "POST /v1/auth/password-reset",
        "POST /v1/auth/email-token/inspect",
    } <= set(stats["stub-email"]["routes"])


def _real(*names: str) -> ModuleType:
    try:
        from agentboard.api import schemas
    except Exception as exc:
        pytest.skip(f"real DTOs not importable yet: {exc}")
    missing = [n for n in names if not hasattr(schemas, n)]
    if missing:
        pytest.skip(f"WP-EMAIL DTOs not landed: {missing}")
    return schemas


def test_stub_email_payloads_match_the_18_10_5_dtos() -> None:
    """Switches on by itself when WP-EMAIL lands (the six new models; the four changed DTOs take the two fields)."""
    schemas = _real(
        "SignupOut",
        "LoginOut",
        "AccountOut",
        "MeResponse",
        "OkOut",
        "VerifyEmailBody",
        "VerifyEmailOut",
        "ResendVerificationBody",
        "PasswordResetRequestBody",
        "PasswordResetConfirmBody",
        "PasswordResetOut",
    )
    if "email_verified_at" not in schemas.LoginOut.model_fields:
        pytest.skip("WP-EMAIL fields not landed")
    import time

    from tests.test_ui_stub import accounts, mail, server

    accounts.reset()
    mail.reset()
    login = accounts.login("unverified@example.test", PASSWORD)
    token = login["session"]["token"]
    schemas.LoginOut.model_validate(login)
    schemas.AccountOut.model_validate(accounts.account(token))
    schemas.MeResponse.model_validate(server.me_payload("stub-email", time.time(), token))
    schemas.ResendVerificationBody.model_validate({})
    schemas.OkOut.model_validate(mail.resend(token))
    schemas.VerifyEmailBody.model_validate({"token": VALID})
    schemas.VerifyEmailOut.model_validate(mail.verify_email(VALID, token))
    schemas.PasswordResetRequestBody.model_validate({"email": "a@example.test"})
    schemas.OkOut.model_validate(mail.request_reset("a@example.test"))
    body = {
        "token": "abr_stubVALID_0123456789abcdefghij",
        "new_password": "another long passphrase",
        "revoke_api_key": True,
    }
    schemas.PasswordResetConfirmBody.model_validate(body)
    schemas.PasswordResetOut.model_validate(mail.confirm_reset(**cast("dict[str, Any]", body)))


def test_stub_inspect_matches_the_18_11_dtos() -> None:
    """Skips until FA5 adds `EmailTokenInspectBody` / `EmailTokenInfoOut` (addendum 18.11.5)."""
    schemas = _real("EmailTokenInspectBody", "EmailTokenInfoOut")
    from tests.test_ui_stub import mail

    schemas.EmailTokenInspectBody.model_validate({"token": VALID})
    for tok in (VALID, "abr_stubVALID_0123456789abcdefghij"):
        schemas.EmailTokenInfoOut.model_validate(mail.inspect(tok))


def test_inspect_done_is_already_confirmed_and_a_stale_session_gets_401(client: TestClient) -> None:
    r = client.post(
        "/v1/auth/email-token/inspect", json={"token": "abv_stubDONE_0123456789abcdefghij"}
    )
    assert (r.status_code, r.json()["email"], r.json()["already_confirmed"]) == (
        200,
        "ok@example.test",
        True,
    )
    fresh = client.post("/v1/auth/email-token/inspect", json={"token": VALID}).json()
    assert fresh["already_confirmed"] is False
    stale = client.post(
        "/v1/auth/verify-email", json={"token": VALID}, headers=_h("stub-email_session_STALE")
    )
    assert (stale.status_code, stale.json()["error"]["code"]) == (401, "invalid_key")

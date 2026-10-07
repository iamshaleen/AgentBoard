"""T-186 accounts / mail part (DESIGN_ADDENDUM §18.11.5-§18.11.8): verify needs a credential of
the token's account (SO-2/SL-9), the token inspect route (SO-3), per-/48 network buckets (SL-6),
and no verify job / token when mail is disabled (CR-7)."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator, Callable, Iterator
from datetime import timedelta

import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from agentboard.config import Settings, get_settings
from agentboard.db import utcnow
from agentboard.models import EmailToken, User
from agentboard.security.buckets import action_limit, aggregate_net
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import build_app, error_of, make_client
from tests.mail_helpers import drain_mail, latest_message, token_of

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

SM = async_sessionmaker[AsyncSession]
EMAIL = "squat@example.test"
OWNER = "owner@example.test"
PW = "correct horse battery staple"
NEW = "a brand new battery staple horse"


@pytest.fixture(autouse=True)
def _isolation(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    get_settings.cache_clear()
    get_default_store().reset()
    monkeypatch.setattr(get_settings(), "api_key_enc_key", [Fernet.generate_key().decode()])
    for name in (
        "rate_limit_signup_per_hour",
        "rate_limit_verify_email_per_hour",
        "rate_limit_password_reset_per_hour",
    ):
        monkeypatch.setattr(get_settings(), name, 1000)
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    get_default_store().reset()


@pytest_asyncio.fixture
async def app(db_sessionmaker: SM) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def signup(client: AsyncClient, email: str = EMAIL, *, key: bool = True) -> dict:  # type: ignore[type-arg]
    response = await client.post(
        "/v1/auth/signup", json={"email": email, "password": PW, "create_api_key": key}
    )
    assert response.status_code == 201, response.text  # noqa: PLR2004
    body: dict = response.json()  # type: ignore[type-arg]
    return body


async def verify_token(app: FastAPI, email: str = EMAIL) -> str:
    await drain_mail(app)
    return token_of(latest_message(app, to=email, kind="verify"))


async def token_rows(sm: SM) -> list[EmailToken]:
    async with sm() as session:
        return list((await session.execute(sa.select(EmailToken))).scalars().all())


def ipv6_client(app: FastAPI, address: str) -> AsyncClient:
    transport = ASGITransport(app=app, raise_app_exceptions=False, client=(address, 5000))
    return AsyncClient(transport=transport, base_url="http://test")


# --- SO-2 / SL-9 --------------------------------------------------------------------------------


async def test_verify_requires_a_credential_of_the_token_account(
    app: FastAPI, client: AsyncClient
) -> None:
    mine = await signup(client)
    other = await signup(client, "other@example.test")
    token = await verify_token(app)
    nothing = await client.post("/v1/auth/verify-email", json={"token": token})
    assert (nothing.status_code, error_of(nothing)["code"]) == (
        403,
        "email_verify_sign_in_required",
    )
    assert error_of(nothing)["details"] == {"reason": "no_credential"}
    wrong = await client.post(
        "/v1/auth/verify-email", json={"token": token}, headers=bearer(other["session"]["token"])
    )
    assert (wrong.status_code, error_of(wrong)["details"]) == (403, {"reason": "other_account"})
    wrong_key = await client.post(
        "/v1/auth/verify-email",
        json={"token": token},
        headers=bearer(other["api_key"]["api_key"]),
    )
    assert error_of(wrong_key)["details"] == {"reason": "other_account"}
    bad = await client.post(
        "/v1/auth/verify-email", json={"token": token}, headers=bearer("ab_AAAAAAAA_nope")
    )
    assert bad.status_code == 401  # noqa: PLR2004
    by_session = await client.post(
        "/v1/auth/verify-email", json={"token": token}, headers=bearer(mine["session"]["token"])
    )
    assert by_session.status_code == 200  # noqa: PLR2004


async def test_verify_with_the_accounts_own_api_key_works(
    app: FastAPI, client: AsyncClient
) -> None:
    mine = await signup(client)
    token = await verify_token(app)
    response = await client.post(
        "/v1/auth/verify-email", json={"token": token}, headers=bearer(mine["api_key"]["api_key"])
    )
    assert response.status_code == 200  # noqa: PLR2004


async def test_verify_403_does_not_spend_the_token(
    app: FastAPI, client: AsyncClient, db_sessionmaker: SM
) -> None:
    mine = await signup(client)
    token = await verify_token(app)
    assert (await client.post("/v1/auth/verify-email", json={"token": token})).status_code == 403  # noqa: PLR2004
    (row,) = await token_rows(db_sessionmaker)
    assert row.spent_at is None
    async with db_sessionmaker() as session:
        user = (await session.execute(sa.select(User))).scalar_one()
        assert user.email_verified_at is None
    ok = await client.post(
        "/v1/auth/verify-email", json={"token": token}, headers=bearer(mine["session"]["token"])
    )
    assert ok.status_code == 200  # noqa: PLR2004


async def test_idempotent_second_click_needs_no_credential(
    app: FastAPI, client: AsyncClient
) -> None:
    mine = await signup(client)
    token = await verify_token(app)
    first = await client.post(
        "/v1/auth/verify-email", json={"token": token}, headers=bearer(mine["session"]["token"])
    )
    second = await client.post("/v1/auth/verify-email", json={"token": token})
    assert (first.status_code, second.status_code) == (200, 200)
    assert first.json() == second.json()


async def test_token_errors_come_before_the_credential_check(
    app: FastAPI, client: AsyncClient, db_sessionmaker: SM
) -> None:
    await signup(client)
    token = await verify_token(app)
    async with db_sessionmaker() as session:
        await session.execute(
            sa.update(EmailToken).values(expires_at=utcnow() - timedelta(hours=1))
        )
        await session.commit()
    expired = await client.post("/v1/auth/verify-email", json={"token": token})
    assert (expired.status_code, error_of(expired)["details"]) == (400, {"reason": "expired"})


async def test_squatter_cannot_be_confirmed_by_the_mailbox_owner(
    app: FastAPI, client: AsyncClient
) -> None:
    """The squatter signs up with the owner's address; the owner gets the mail. Pressing Confirm
    without the squatter's password fails; taking the account over by reset removes the key."""
    squatter = await signup(client, OWNER)
    token = await verify_token(app, OWNER)
    pressed = await client.post("/v1/auth/verify-email", json={"token": token})
    assert error_of(pressed)["details"] == {"reason": "no_credential"}
    await client.post("/v1/auth/password-reset", json={"email": OWNER})
    await drain_mail(app)
    reset = token_of(latest_message(app, to=OWNER, kind="reset"))
    done = await client.post(
        "/v1/auth/password-reset/confirm", json={"token": reset, "new_password": NEW}
    )
    assert done.json()["api_key_cleared"] is True
    stale = await client.get("/v1/account", headers=bearer(squatter["session"]["token"]))
    assert stale.status_code == 401  # noqa: PLR2004
    key = await client.get("/v1/me", headers=bearer(squatter["api_key"]["api_key"]))
    assert key.status_code == 401  # noqa: PLR2004


# --- SO-3 / S-5 / S-6 ---------------------------------------------------------------------------


async def test_inspect_returns_the_full_email_and_writes_nothing(
    app: FastAPI,
    client: AsyncClient,
    db_sessionmaker: SM,
    db_engine: AsyncEngine,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await signup(client)
    token = await verify_token(app)
    writes: list[str] = []

    def spy(_c: object, _cur: object, statement: str, *_r: object) -> None:
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")):
            writes.append(statement)

    before = await token_rows(db_sessionmaker)
    logging.getLogger().addHandler(caplog.handler)
    event.listen(db_engine.sync_engine, "after_cursor_execute", spy)
    try:
        with caplog.at_level(logging.DEBUG):
            response = await client.post("/v1/auth/email-token/inspect", json={"token": token})
    finally:
        event.remove(db_engine.sync_engine, "after_cursor_execute", spy)
    assert response.status_code == 200, response.text  # noqa: PLR2004
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == {"purpose", "email", "expires_at", "already_confirmed"}
    assert (body["purpose"], body["email"], body["already_confirmed"]) == ("verify", EMAIL, False)
    assert writes == []
    assert [t.spent_at for t in await token_rows(db_sessionmaker)] == [t.spent_at for t in before]
    logged = "\n".join(r.getMessage() + str(r.__dict__) for r in caplog.records)
    assert EMAIL not in logged
    assert token not in logged


async def test_inspect_a_reset_token(app: FastAPI, client: AsyncClient) -> None:
    await signup(client)
    await client.post("/v1/auth/password-reset", json={"email": EMAIL})
    await drain_mail(app)
    reset = token_of(latest_message(app, to=EMAIL, kind="reset"))
    body = (await client.post("/v1/auth/email-token/inspect", json={"token": reset})).json()
    assert (body["purpose"], body["email"], body["already_confirmed"]) == ("reset", EMAIL, False)


async def test_inspect_classifies_like_confirm(
    app: FastAPI, client: AsyncClient, db_sessionmaker: SM
) -> None:
    created = await signup(client)
    token = await verify_token(app)
    await client.post("/v1/auth/password-reset", json={"email": EMAIL})
    await drain_mail(app)
    reset = token_of(latest_message(app, to=EMAIL, kind="reset"))

    async def reason(value: str) -> str:
        response = await client.post("/v1/auth/email-token/inspect", json={"token": value})
        assert response.status_code == 400, (value, response.text)  # noqa: PLR2004
        return str(error_of(response)["details"]["reason"])

    for junk in ("garbage", "abv_", "ab_AAAAAAAA_" + "x" * 43, "abv_AAAAAAAA_" + "x" * 43):
        assert await reason(junk) == "invalid"
    assert await reason(token[:-1] + ("A" if token[-1] != "A" else "B")) == "invalid"
    # expired
    async with db_sessionmaker() as session:
        await session.execute(
            sa.update(EmailToken).values(expires_at=utcnow() - timedelta(hours=1))
        )
        await session.commit()
    assert await reason(token) == "expired"
    assert await reason(reset) == "expired"
    # used (superseded verify token; spent reset)
    async with db_sessionmaker() as session:
        await session.execute(
            sa.update(EmailToken).values(
                expires_at=utcnow() + timedelta(hours=1),
                spent_at=utcnow(),
                spent_reason="superseded",
            )
        )
        await session.commit()
    assert await reason(token) == "used"
    assert await reason(reset) == "used"
    # disabled user -> invalid; no password -> invalid (reset only)
    async with db_sessionmaker() as session:
        await session.execute(sa.update(EmailToken).values(spent_at=None, spent_reason=None))
        await session.execute(sa.update(User).values(password_hash=None))
        await session.commit()
    assert await reason(reset) == "invalid"
    ok = await client.post("/v1/auth/email-token/inspect", json={"token": token})
    assert ok.status_code == 200  # noqa: PLR2004  # verify needs no password
    async with db_sessionmaker() as session:
        await session.execute(sa.update(User).values(disabled=True))
        await session.commit()
    assert await reason(token) == "invalid"
    assert created["user_id"]


async def test_inspect_already_confirmed_for_used_verify_token_of_verified_user(
    app: FastAPI, client: AsyncClient, db_sessionmaker: SM
) -> None:
    mine = await signup(client)
    token = await verify_token(app)
    await client.post(
        "/v1/auth/verify-email", json={"token": token}, headers=bearer(mine["session"]["token"])
    )
    response = await client.post("/v1/auth/email-token/inspect", json={"token": token})
    assert response.status_code == 200, response.text  # noqa: PLR2004
    assert response.json()["already_confirmed"] is True
    # a used reset token is a plain 400 used
    await client.post("/v1/auth/password-reset", json={"email": EMAIL})
    await drain_mail(app)
    reset = token_of(latest_message(app, to=EMAIL, kind="reset"))
    await client.post("/v1/auth/password-reset/confirm", json={"token": reset, "new_password": NEW})
    again = await client.post("/v1/auth/email-token/inspect", json={"token": reset})
    assert (again.status_code, error_of(again)["details"]) == (400, {"reason": "used"})
    # a superseded verify token of an unverified account is 400 used
    other = await signup(client, "second@example.test")
    first = await verify_token(app, "second@example.test")
    await client.post(
        "/v1/account/email/resend-verification", headers=bearer(other["session"]["token"])
    )
    await drain_mail(app)
    old = await client.post("/v1/auth/email-token/inspect", json={"token": first})
    assert (old.status_code, error_of(old)["details"]) == (400, {"reason": "used"})


async def test_inspect_spends_an_email_token_bucket_token(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await signup(client)
    token = await verify_token(app)
    store = get_default_store()
    before = len(store)
    await client.post("/v1/auth/email-token/inspect", json={"token": token})
    assert len(store) == before + 1  # the per-IP email_token bucket was created and spent
    monkeypatch.setattr(get_settings(), "rate_limit_email_token_per_hour", 2)
    get_default_store().reset()
    codes = [
        (await client.post("/v1/auth/email-token/inspect", json={"token": token})).status_code
        for _ in range(4)
    ]
    assert codes == [200, 200, 429, 429]


async def test_inspect_empty_body_is_422_not_401(client: AsyncClient) -> None:
    assert (await client.post("/v1/auth/email-token/inspect", json={})).status_code == 422  # noqa: PLR2004


# --- SL-6 / S-8 ---------------------------------------------------------------------------------


async def test_aggregate_net() -> None:
    assert aggregate_net("2001:db8:1:2::/64") == "2001:db8:1::/48"
    assert aggregate_net("2001:db8:1:ffff::/64") == "2001:db8:1::/48"
    assert aggregate_net("203.0.113.9") is None
    assert aggregate_net("unknown") is None


async def test_ipv6_net_bucket_caps_signup_across_64s_in_one_48(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_signup_per_hour", 2)
    monkeypatch.setattr(get_settings(), "rate_limit_ipv6_net_factor", 2)  # /48 cap = 4
    monkeypatch.setattr(get_settings(), "rate_limit_signup_global_per_hour", 1000)
    codes = []
    for n in range(6):  # six different /64s of 2001:db8:1::/48, one signup each
        async with ipv6_client(app, f"2001:db8:1:{n}::5") as http:
            r = await http.post(
                "/v1/auth/signup", json={"email": f"n{n}@example.test", "password": PW}
            )
            codes.append(r.status_code)
            last = r
    assert codes == [201, 201, 201, 201, 429, 429]
    assert error_of(last)["details"]["bucket"] == "signup"  # the per-IP bucket name


async def test_ipv4_has_no_net_bucket(app: FastAPI, client: AsyncClient) -> None:
    await signup(client, key=False)
    assert not [k for k in get_default_store()._buckets if "_net:" in k]


async def test_distinct_48s_do_not_share_a_net_bucket(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_signup_per_hour", 2)
    monkeypatch.setattr(get_settings(), "rate_limit_ipv6_net_factor", 1)
    codes = []
    for n in range(4):
        async with ipv6_client(app, f"2001:db8:{n}::5") as http:
            r = await http.post(
                "/v1/auth/signup", json={"email": f"d{n}@example.test", "password": PW}
            )
            codes.append(r.status_code)
    assert codes == [201, 201, 201, 201]


async def test_net_bucket_refusal_does_not_spend_the_per_ip_bucket(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_signup_per_hour", 5)
    monkeypatch.setattr(get_settings(), "rate_limit_ipv6_net_factor", 1)  # /48 cap = 5
    monkeypatch.setattr(get_settings(), "rate_limit_signup_global_per_hour", 1000)
    for n in range(5):
        async with ipv6_client(app, f"2001:db8:9:{n}::5") as http:
            await http.post("/v1/auth/signup", json={"email": f"s{n}@example.test", "password": PW})
    async with ipv6_client(app, "2001:db8:9:77::5") as http:
        refused = await http.post(
            "/v1/auth/signup", json={"email": "late@example.test", "password": PW}
        )
    assert refused.status_code == 429  # noqa: PLR2004
    per_ip = get_default_store()._buckets["signup:2001:db8:9:77::/64"]
    assert per_ip.tokens == per_ip.capacity  # all-or-nothing: refused, not charged


async def test_login_net_is_spent_and_refused_with_the_per_ip_bucket(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_login_per_hour", 2)
    monkeypatch.setattr(get_settings(), "rate_limit_ipv6_net_factor", 2)  # /48 cap = 4
    async with ipv6_client(app, "2001:db8:5:1::9") as http:
        await http.post("/v1/auth/signup", json={"email": EMAIL, "password": PW})
    store = get_default_store()
    store.reset()
    codes = []
    for n in range(4):  # successful logins: never refunded, per-/64 bucket (2) refuses the 3rd
        async with ipv6_client(app, f"2001:db8:5:{n // 2}::9") as http:
            r = await http.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
            codes.append(r.status_code)
    assert codes == [200, 200, 200, 200]  # two /64s x 2 logins each = the /48 cap of 4
    net = store._buckets["login_net:2001:db8:5::/48"]
    assert net.tokens < 1  # spent by every login, not refunded on success
    async with ipv6_client(app, "2001:db8:5:9::9") as http:
        refused = await http.post("/v1/auth/login", json={"email": EMAIL, "password": PW})
    assert refused.status_code == 429  # noqa: PLR2004
    assert error_of(refused)["details"]["bucket"] == "login"
    fresh = store._buckets["login:2001:db8:5:9::/64"]
    assert fresh.tokens == fresh.capacity  # the per-IP bucket was not charged either


async def test_net_factor_bounds(settings_factory: Callable[..., Settings]) -> None:
    from pydantic import ValidationError

    make = settings_factory
    assert make(rate_limit_ipv6_net_factor=256).rate_limit_ipv6_net_factor == 256  # noqa: PLR2004
    for bad in (0, 257):
        with pytest.raises(ValidationError):
            make(rate_limit_ipv6_net_factor=bad)
    s = Settings(_env_file=None)
    assert action_limit(s, "login_net").capacity == s.rate_limit_login_per_hour * 8


# --- CR-7 ---------------------------------------------------------------------------------------


async def test_disabled_backend_signup_mints_no_token(
    app: FastAPI, client: AsyncClient, db_sessionmaker: SM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "mail_backend", "disabled")
    created = await signup(client)
    assert app.state.mail.pending() == 0
    assert await token_rows(db_sessionmaker) == []
    assert f"verify_email:{created['user_id']}" not in get_default_store()._protected


async def test_config_warns_disabled_mail_with_required_verification(
    settings_factory: Callable[..., Settings],
) -> None:
    make = settings_factory
    warned = make(mail_backend="disabled", email_verification_required=True).config_warnings()
    assert any("MAIL_BACKEND=disabled" in w and "admin verify-user" in w for w in warned)
    quiet = make(mail_backend="disabled", email_verification_required=False).config_warnings()
    assert not any("MAIL_BACKEND=disabled" in w for w in quiet)
    closed = make(mail_backend="disabled", signup_enabled=False).config_warnings()
    assert not any("MAIL_BACKEND=disabled" in w for w in closed)

"""Internal pending-request contracts; isolated stores, no consent or public routes."""

from __future__ import annotations

# Quota/TTL/HTTP values are deliberate acceptance fixtures.
# ruff: noqa: PLR2004
import asyncio
import hashlib
import json
from dataclasses import FrozenInstanceError, dataclass
from datetime import timedelta
from typing import Any, cast
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

import pytest
import pytest_asyncio
from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.provider import AuthorizationParams, AuthorizeError
from mcp.shared.auth import InvalidRedirectUriError, InvalidScopeError, OAuthClientInformationFull
from pydantic import AnyUrl
from sqlalchemy import delete, event, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.requests import Request

from agents_collective.auth import authorization
from agents_collective.auth.authorization import (
    OAuthAuthorizationRequests,
    OAuthAuthorizationStoreUnavailable,
    validate_authorization_request,
)
from agents_collective.auth.client_info import collective_client
from agents_collective.auth.client_registry import OAuthClientRegistry
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models import AuthAdmission, OAuthClient, OAuthPendingAuthorization


def _client(**changes: Any) -> OAuthClientInformationFull:
    return OAuthClientInformationFull.model_validate(
        {
            "client_id": "synthetic-client",
            "token_endpoint_auth_method": "none",
            "application_type": "native",
            "redirect_uris": ["https://client.example/cb?x=1"],
            **changes,
        }
    )


def _params(**changes: Any) -> AuthorizationParams:
    return AuthorizationParams.model_validate(
        {
            "state": None,
            "scopes": None,
            "code_challenge": "A" * 43,
            "redirect_uri": AnyUrl("https://client.example/cb?x=1"),
            "redirect_uri_provided_explicitly": False,
            **changes,
        }
    )


def test_scope_default_is_request_not_grant(key_settings: CollectiveSettings) -> None:
    bound = validate_authorization_request(_client(), _params(), key_settings)
    assert bound.scopes == ("collective",)
    assert not hasattr(bound, "user_id")


_CANARY = "SYNTHETIC-PENDING-PRIVATE-CANARY"


@dataclass
class Store:
    service: OAuthAuthorizationRequests
    registry: OAuthClientRegistry
    factory: async_sessionmaker[AsyncSession]
    client: OAuthClientInformationFull
    settings: CollectiveSettings


@pytest_asyncio.fixture
async def store(isolated_auth_engine: AsyncEngine, key_settings: CollectiveSettings) -> Store:
    await upgrade_to_head_async(isolated_auth_engine)
    factory = async_sessionmaker(isolated_auth_engine)
    registry = OAuthClientRegistry(factory)
    client = _client()
    await registry.register_client(client)
    return Store(
        OAuthAuthorizationRequests(factory, key_settings), registry, factory, client, key_settings
    )


async def _rows(store: Store) -> list[OAuthPendingAuthorization]:
    async with store.factory() as session:
        return list(
            (
                await session.scalars(
                    select(OAuthPendingAuthorization).order_by(OAuthPendingAuthorization.id)
                )
            ).all()
        )


def _safe(error: BaseException) -> None:
    assert _CANARY not in str(error) + repr(error)
    assert error.__cause__ is error.__context__ is None


@pytest.mark.parametrize(
    ("host", "path"),
    [("127.0.0.1", "/cb?x=1"), ("[::1]", "/cb?x=1"), ("localhost", "/custom/cb?x=1")],
)
def test_redirect_exact_and_native_port_binding(host: str, path: str) -> None:
    client = collective_client(_client(redirect_uris=[f"http://{host}:1234{path}"]))
    uri = AnyUrl(f"http://{host}:54321{path}")
    assert client.validate_redirect_uri(uri) == uri
    for bad in [
        f"http://{host}:80{path}",
        f"http://{host}{path}",
        f"http://{host}:54321{path.split('?')[0]}?x=2",
        f"http://{host}:54321/other?x=1",
        f"http://{'localhost' if host != 'localhost' else '127.0.0.1'}:54321{path}",
        f"http://user@{host}:54321{path}",
        f"http://{host}:54321{path}#fragment",
    ]:
        with pytest.raises(InvalidRedirectUriError) as caught:
            client.validate_redirect_uri(AnyUrl(bad))
        _safe(caught.value)
    web = collective_client(_client(application_type="web"))
    assert (
        str(web.validate_redirect_uri(AnyUrl("https://client.example/cb?x=1")))
        == "https://client.example/cb?x=1"
    )
    for bad in [
        "https://client.example/cb?x=2",
        "https://client.example/cb/extra?x=1",
        "https://client.example:444/cb?x=1",
        "https://evil.example/cb?x=1",
    ]:
        with pytest.raises(InvalidRedirectUriError):
            web.validate_redirect_uri(AnyUrl(bad))


def test_redirect_implicit_selection(key_settings: CollectiveSettings) -> None:
    assert collective_client(_client()).validate_redirect_uri(None) == _params().redirect_uri
    multiple = _client(
        redirect_uris=["https://client.example/cb?x=1", "https://client.example/other"]
    )
    with pytest.raises(InvalidRedirectUriError):
        collective_client(multiple).validate_redirect_uri(None)
    with pytest.raises(AuthorizeError):
        validate_authorization_request(multiple, _params(), key_settings)
    with pytest.raises(AuthorizeError):
        validate_authorization_request(
            _client(), _params(redirect_uri="https://client.example/other"), key_settings
        )


@pytest.mark.parametrize(
    "scope", ["", "collective collective", "identity", "collective ", "collective\t", "other"]
)
def test_scope_rejected(scope: str) -> None:
    with pytest.raises(InvalidScopeError) as caught:
        collective_client(_client()).validate_scope(scope)
    _safe(caught.value)


def test_bound_request_copies_sdk_inputs(key_settings: CollectiveSettings) -> None:
    client, params = _client(), _params(scopes=["collective"], state="")
    bound = validate_authorization_request(client, params, key_settings)
    assert params.scopes is not None
    params.scopes.append("identity")
    params.state = _CANARY
    client.client_id = "mutated"
    assert (
        bound.scopes == ("collective",)
        and bound.state == ""
        and bound.client_id == "synthetic-client"
    )
    with pytest.raises(FrozenInstanceError):
        cast(Any, bound).state = "mutated"  # prove runtime immutability
    assert _CANARY not in repr(bound) and "code_challenge" not in repr(bound)


_BAD_PARAMS: list[tuple[str, Any]] = [
    ("resource", "https://evil.example/mcp"),
    ("resource", ["https://evil.example/mcp"]),
    ("resource", "https://evil.example/mcp#"),
    ("resource", 1),
    ("code_challenge", "A" * 42),
    ("code_challenge", "A" * 44),
    ("code_challenge", "A" * 42 + "B"),
    ("code_challenge", "+" * 43),
    ("code_challenge", "A" * 42 + "="),
    ("code_challenge", "雪" * 43),
    ("code_challenge", None),
    ("code_challenge", 1),
    ("scopes", []),
    ("scopes", ["collective", "collective"]),
    ("scopes", ["identity"]),
    ("scopes", "collective"),
    ("scopes", [1]),
    ("scopes", ("collective",)),
    ("redirect_uri_provided_explicitly", 1),
    ("redirect_uri_provided_explicitly", "false"),
    ("redirect_uri", "https://client.example/cb?x=1"),
    ("redirect_uri", None),
    ("state", 1),
    ("state", "\ud800"),
    ("state", "x" * 2049),
    ("state", "雪" * 683),
    ("state", "bad\n"),
    ("state", "bad\x7f"),
    ("state", "bad\x85"),
    ("state", "bad\x00"),
]


@pytest.mark.parametrize(("field", "value"), _BAD_PARAMS)
async def test_resource_and_pkce_rejected_without_writes(
    store: Store, field: str, value: Any
) -> None:
    params = _params().model_copy(update={field: value})
    with pytest.raises(AuthorizeError) as caught:
        await store.service.create(store.client, params)
    _safe(caught.value)
    assert await _rows(store) == []


@pytest.mark.parametrize("state", [None, "", "雪" * 682 + "xx", "x" * 2048])
async def test_state_boundaries_and_safe_errors(store: Store, state: str | None) -> None:
    result = await store.service.create(store.client, _params(state=state))
    loaded = await store.service.load(result.handle)
    assert loaded is not None and loaded.state == state
    assert loaded.scopes == ("collective",) and loaded.code_challenge_method == "S256"
    assert result.handle not in repr(result) and "AAAAA" not in repr(result.request)


async def test_authoritative_client_not_forged_metadata(store: Store) -> None:
    forged = _client(redirect_uris=["https://evil.example/cb"])
    with pytest.raises(AuthorizeError):
        await store.service.create(
            forged,
            _params(redirect_uri="https://evil.example/cb", redirect_uri_provided_explicitly=True),
        )
    for client_id in ["missing", "", "x" * 257]:
        with pytest.raises(AuthorizeError):
            await store.service.create(
                _client().model_copy(update={"client_id": client_id}), _params()
            )
    assert await _rows(store) == []
    # A passed object's unrelated bad metadata is irrelevant; its stored id is authoritative.
    result = await store.service.create(forged, _params())
    assert result.request.redirect_uri == str(_params().redirect_uri)


async def test_pending_roundtrip_restart_and_expiry(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = utcnow()
    monkeypatch.setattr(authorization, "utcnow", lambda: now)
    params = _params(scopes=["collective"], state=_CANARY)
    result = await store.service.create(store.client, params)
    params.state = "mutated"
    assert params.scopes is not None
    params.scopes.clear()
    other = OAuthAuthorizationRequests(store.factory, store.settings)
    assert await other.load(result.handle) == result.request
    (row,) = await _rows(store)
    assert row.handle_hash == hashlib.sha256(result.handle.encode()).hexdigest()
    assert result.handle not in json.dumps(
        {key: value for key, value in row.__dict__.items() if isinstance(value, str)}
    )
    assert result.expires_at == now + timedelta(seconds=300)
    monkeypatch.setattr(
        authorization, "utcnow", lambda: result.expires_at - timedelta(microseconds=1)
    )
    assert await other.load(result.handle) == result.request
    monkeypatch.setattr(authorization, "utcnow", lambda: result.expires_at)
    assert await other.load(result.handle) is None
    assert (await _rows(store))[0].expires_at == result.expires_at


async def test_expired_pending_is_invalid_but_retained_without_cleanup(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = await store.service.create(store.client, _params(state=_CANARY))
    monkeypatch.setattr(authorization, "utcnow", lambda: result.expires_at)
    assert await store.service.load(result.handle) is None
    assert (await _rows(store))[0].state == _CANARY
    await store.service.create(store.client, _params())
    assert len(await _rows(store)) == 1
    assert (await _rows(store))[0].handle_hash != hashlib.sha256(result.handle.encode()).hexdigest()


async def test_pending_discard_idempotent(store: Store) -> None:
    result = await store.service.create(store.client, _params())
    for handle in ["", "bad", "A" * 42 + "B", "\ud800", "A" * 43, result.handle, result.handle]:
        await store.service.discard(handle)
        if handle != result.handle:
            assert await store.service.load(handle) is None
    assert await _rows(store) == []


async def _seed(
    store: Store, counts: list[int], *, expired: bool, target: bool = False
) -> set[str]:
    now = utcnow()
    ids = set()
    # Register all parents before expired fixture rows: DCR now legitimately sweeps pending.
    if not target:
        for number in range(len(counts)):
            await store.registry.register_client(_client(client_id="foreign-" + str(number)))
    for number, count in enumerate(counts):
        client_id = store.client.client_id if target else "foreign-" + str(number)
        async with store.factory.begin() as db:
            for _ in range(count):
                identity = str(uuid4())
                ids.add(identity)
                db.add(
                    OAuthPendingAuthorization(
                        id=identity,
                        handle_hash=hashlib.sha256(identity.encode()).hexdigest(),
                        client_id=client_id,
                        redirect_uri=str(_params().redirect_uri),
                        redirect_uri_provided_explicitly=False,
                        resource=store.settings.public_base_url + "/mcp",
                        scope="collective",
                        code_challenge="A" * 43,
                        state=_CANARY,
                        created_at=now - timedelta(seconds=900),
                        expires_at=now + timedelta(seconds=100)
                        if not expired
                        else now - timedelta(seconds=100 if target else 200),
                    )
                )
    return ids


async def test_pending_target_cleanup_not_starved_by_older_foreign_rows(store: Store) -> None:
    old = await _seed(store, [20, 20, 20], expired=True)
    target = await _seed(store, [20], expired=True, target=True)
    result = await store.service.create(store.client, _params())
    remaining = {row.id for row in await _rows(store)}
    assert not remaining & target
    assert len((old | target) - remaining) == 50
    assert len(remaining) == 31
    assert await store.service.load(result.handle) == result.request


@pytest.mark.parametrize("failure", ["insert", "commit"])
async def test_pending_cap_and_cleanup_rollback(
    store: Store, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    old = await _seed(store, [20, 20, 20], expired=True)
    target = await _seed(store, [20], expired=True, target=True)

    def fail(*args: Any, **kwargs: Any) -> None:
        raise SQLAlchemyError(_CANARY)

    def insert_fail(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        if statement.startswith("INSERT INTO ac_oauth_pending_authorizations"):
            fail()

    engine = cast(AsyncEngine, store.factory.kw["bind"])
    with monkeypatch.context():
        if failure == "commit":
            event.listen(engine.sync_engine, "commit", fail)
        else:
            event.listen(engine.sync_engine, "before_cursor_execute", insert_fail)
        try:
            with pytest.raises(OAuthAuthorizationStoreUnavailable) as caught:
                await store.service.create(store.client, _params(state=_CANARY))
            _safe(caught.value)
        finally:
            if failure == "commit":
                event.remove(engine.sync_engine, "commit", fail)
            else:
                event.remove(engine.sync_engine, "before_cursor_execute", insert_fail)
    assert {row.id for row in await _rows(store)} == old | target


@pytest.mark.parametrize("cap", ["client", "global"])
async def test_pending_concurrent_admission(store: Store, cap: str) -> None:
    if cap == "client":
        await _seed(store, [19], expired=False, target=True)
    else:
        await _seed(store, [20] * 49 + [19], expired=False)

    async def attempt() -> bool:
        try:
            await OAuthAuthorizationRequests(store.factory, store.settings).create(
                store.client, _params()
            )
            return True
        except AuthorizeError:
            return False

    assert sum(await asyncio.gather(*(attempt() for _ in range(4)))) == 1
    assert len(await _rows(store)) == (20 if cap == "client" else 1000)
    with pytest.raises(AuthorizeError):
        await store.service.create(store.client, _params())


async def test_global_full_expired_cleanup_frees_slot(store: Store) -> None:
    await _seed(store, [20] * 50, expired=True)
    await store.service.create(store.client, _params())
    assert len(await _rows(store)) == 951


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("resource", "https://evil.example/mcp"),
        ("redirect_uri", "https://evil.example/cb"),
        ("redirect_uri", "not-a-url"),
        ("redirect_uri", "https://client.example/a/../cb?x=1"),
        ("code_challenge", "A" * 42 + "B"),
        ("state", "bad\n"),
    ],
)
async def test_pending_corrupt_row_fails_closed(store: Store, field: str, value: Any) -> None:
    result_handle = (await store.service.create(store.client, _params())).handle
    async with store.factory.begin() as db:
        await db.execute(update(OAuthPendingAuthorization).values(**{field: value}))
    assert await store.service.load(result_handle) is None


async def test_pending_changed_client_and_cascade(store: Store) -> None:
    result = await store.service.create(store.client, _params())
    async with store.factory.begin() as db:
        row = await db.get(OAuthClient, store.client.client_id)
        assert row is not None
        metadata = dict(row.client_metadata)
        metadata["scope"] = "identity"
        row.client_metadata = metadata
    assert await store.service.load(result.handle) is None
    with pytest.raises(AuthorizeError):
        await store.service.create(store.client, _params())
    async with store.factory.begin() as db:
        await db.execute(delete(OAuthClient))
    assert await _rows(store) == []
    assert await store.service.load(result.handle) is None


async def test_missing_admission_fails_closed(store: Store) -> None:
    async with store.factory.begin() as db:
        await db.execute(delete(AuthAdmission))
    with pytest.raises(OAuthAuthorizationStoreUnavailable) as caught:
        await store.service.create(store.client, _params())
    _safe(caught.value)
    assert await _rows(store) == []


@pytest.mark.parametrize("error_type", [SQLAlchemyError, OSError])
@pytest.mark.parametrize("operation", ["create", "load", "discard"])
@pytest.mark.parametrize("failure", ["entry", "query", "commit", "rollback", "close"])
async def test_pending_commit_and_database_failure_sanitized(
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    operation: str,
    failure: str,
    error_type: type[Exception],
) -> None:
    result = await store.service.create(store.client, _params(state=_CANARY))

    async def fail(*args: Any, **kwargs: Any) -> Any:
        try:
            raise OSError(_CANARY)
        except OSError as error:
            raise error_type(_CANARY) from error

    engine = cast(AsyncEngine, store.factory.kw["bind"])

    def sync_fail(*args: Any, **kwargs: Any) -> None:
        raise error_type(_CANARY)

    with monkeypatch.context() as patch:
        if failure == "commit":
            event.listen(engine.sync_engine, "commit", sync_fail)
        elif failure == "rollback":
            patch.setattr(AsyncSession, "execute" if operation == "discard" else "scalar", fail)
            event.listen(engine.sync_engine, "rollback", sync_fail)
        elif failure == "close":
            original = AsyncSession.close

            async def close_then_fail(session: AsyncSession) -> None:
                await original(session)
                await fail()

            patch.setattr(AsyncSession, "close", close_then_fail)
        else:
            patch.setattr(
                AsyncSession,
                "__aenter__"
                if failure == "entry"
                else "execute"
                if operation == "discard"
                else "scalar",
                fail,
            )
        try:
            with pytest.raises(OAuthAuthorizationStoreUnavailable) as caught:
                if operation == "create":
                    await store.service.create(store.client, _params())
                elif operation == "load":
                    await store.service.load(result.handle)
                else:
                    await store.service.discard(result.handle)
            _safe(caught.value)
            assert _CANARY not in caplog.text
        finally:
            if failure in ("commit", "rollback"):
                event.remove(engine.sync_engine, failure, sync_fail)


async def test_pending_never_grants_authority(store: Store) -> None:
    result = await store.service.create(store.client, _params())
    outcome = await asyncio.gather(
        store.service.load(result.handle), store.service.discard(result.handle)
    )
    assert outcome[0] in (None, result.request)
    assert await store.service.load(result.handle) is None
    assert not any(
        hasattr(result.request, name)
        for name in ["user_id", "grant", "token", "authorization_code"]
    )
    assert not hasattr(store.service, "approve")


class Adapter:
    """Two-method TEST-ONLY SDK bridge. No production provider or route is added."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.handles: list[str] = []

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return await self.store.registry.get_client(client_id)

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        result = await self.store.service.create(client, params)
        self.handles.append(result.handle)
        return "https://consent.example/pending?handle=" + result.handle


async def _handler(
    store: Store, fields: list[tuple[str, str]], method: str = "GET"
) -> tuple[Any, Adapter]:
    body = urlencode(fields).encode()

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": body, "more_body": False}

    request = Request(
        {
            "type": "http",
            "method": method,
            "path": "/authorize",
            "headers": [(b"content-type", b"application/x-www-form-urlencoded")],
            "query_string": body if method == "GET" else b"",
        },
        receive,
    )
    adapter = Adapter(store)
    response = await AuthorizationHandler(cast(Any, adapter)).handle(request)
    return response, adapter


def _fields(**changes: str | None) -> list[tuple[str, str]]:
    fields = {
        "client_id": "synthetic-client",
        "response_type": "code",
        "code_challenge": "A" * 43,
        **changes,
    }
    return [(key, value) for key, value in fields.items() if value is not None]


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("requested", [False, True])
@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("state", [None, "", "synthetic-state"])
async def test_sdk_authorization_handler_binds_get_and_post(
    store: Store, method: str, explicit: bool, state: str | None, requested: bool
) -> None:
    uri = "http://127.0.0.1:1234/cb?x=1"
    client = _client(client_id="sdk-client", redirect_uris=[uri])
    await store.registry.register_client(client)
    response, adapter = await _handler(
        store,
        _fields(
            client_id=client.client_id,
            state=state,
            scope="collective" if requested else None,
            resource=store.settings.public_base_url + "/mcp" if requested else None,
            code_challenge_method="S256" if requested else None,
            redirect_uri="http://127.0.0.1:54321/cb?x=1" if explicit else None,
        ),
        method,
    )
    assert response.status_code == 302 and len(adapter.handles) == 1
    bound = await store.service.load(adapter.handles[0])
    assert bound is not None
    assert bound.redirect_uri == ("http://127.0.0.1:54321/cb?x=1" if explicit else uri)
    assert bound.redirect_uri_provided_explicitly is explicit
    assert bound.scopes == ("collective",) and bound.state == state
    assert (
        bound.resource == store.settings.public_base_url + "/mcp"
        and bound.code_challenge == "A" * 43
    )
    assert bound.code_challenge_method == "S256"  # Actual SDK defaults omitted method.


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]"])
async def test_sdk_normalized_redirect_limits(store: Store, method: str, host: str) -> None:
    client = _client(client_id="normalized-client", redirect_uris=[f"http://{host}:1234/cb"])
    await store.registry.register_client(client)
    for port, expected in [(34567, 302), (80, 400)]:
        response, adapter = await _handler(
            store,
            _fields(client_id=client.client_id, redirect_uri=f"http://{host}:{port}/cb"),
            method,
        )
        assert response.status_code == expected
        assert bool(adapter.handles) is (expected == 302)
    for uri in ["https://client.example\\cb?x=1", "https://client.example/a/../cb?x=1"]:
        response, adapter = await _handler(store, _fields(redirect_uri=uri), method)
        assert response.status_code == 302 and len(adapter.handles) == 1
        bound = await store.service.load(adapter.handles[0])
        assert bound is not None and bound.redirect_uri == "https://client.example/cb?x=1"


@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_sdk_duplicate_resource_normalization(store: Store, method: str) -> None:
    good, bad = store.settings.public_base_url + "/mcp", "https://evil.example/mcp"
    for resources, accepted in [([bad, good], True), ([good, bad], False)]:
        before = len(await _rows(store))
        response, adapter = await _handler(
            store, _fields() + [("resource", value) for value in resources], method
        )
        assert (
            response.status_code == 302
        )  # SDK may redirect its error to the validated client URI.
        assert bool(adapter.handles) is accepted
        assert len(await _rows(store)) == before + int(accepted)


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize(
    ("field", "value", "direct"),
    [
        ("client_id", "missing", True),
        ("redirect_uri", "https://evil.example/cb", True),
        ("scope", "identity", False),
        ("scope", "", False),
        ("resource", "https://evil.example/mcp", False),
        ("code_challenge", "bad", False),
        ("code_challenge_method", "plain", False),
    ],
)
async def test_sdk_invalid_never_writes_or_redirects_to_attacker(
    store: Store, method: str, field: str, value: str, direct: bool
) -> None:
    response, adapter = await _handler(store, _fields(**{field: value}), method)
    assert response.status_code == (400 if direct else 302)
    assert not adapter.handles and await _rows(store) == []
    if direct:
        assert "location" not in response.headers
    else:
        location = urlsplit(response.headers["location"])
        assert location.hostname == "client.example" and "error" in parse_qs(location.query)


@pytest.mark.parametrize(
    "field",
    [
        "state",
        "resource",
        "code_challenge",
        "scopes",
        "redirect_uri",
        "redirect_uri_provided_explicitly",
    ],
)
def test_missing_constructed_fields_fail_closed(
    key_settings: CollectiveSettings, field: str
) -> None:
    params = _params()
    delattr(params, field)
    # resource has a safe SDK default, so explicit None/default is not malformed.
    if field == "resource":
        params = AuthorizationParams.model_construct(
            **{key: value for key, value in _params().__dict__.items() if key != field}
        )
        assert (
            validate_authorization_request(_client(), params, key_settings).resource
            == key_settings.public_base_url + "/mcp"
        )
    else:
        with pytest.raises(AuthorizeError) as caught:
            validate_authorization_request(_client(), params, key_settings)
        _safe(caught.value)


@pytest.mark.parametrize("suffix", ["/", "?x=1", "#fragment", "/other"])
async def test_exact_configured_resource(store: Store, suffix: str) -> None:
    with pytest.raises(AuthorizeError):
        await store.service.create(
            store.client, _params(resource=store.settings.public_base_url + "/mcp" + suffix)
        )
    assert await _rows(store) == []
    result = await store.service.create(
        store.client, _params(resource=store.settings.public_base_url + "/mcp")
    )
    different = OAuthAuthorizationRequests(
        store.factory,
        store.settings.model_copy(update={"public_base_url": "https://other.example"}),
    )
    assert await different.load(result.handle) is None


async def test_pending_hash_collision_sanitized(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = await store.service.create(store.client, _params(state=_CANARY))
    monkeypatch.setattr(
        "agents_collective.auth.authorization.secrets.token_urlsafe", lambda size: result.handle
    )
    with pytest.raises(OAuthAuthorizationStoreUnavailable) as caught:
        await store.service.create(store.client, _params(state=_CANARY))
    _safe(caught.value)
    assert len(await _rows(store)) == 1


async def test_quota_denial_rolls_back_foreign_cleanup(store: Store) -> None:
    old = await _seed(store, [20, 20, 20], expired=True)
    target = await _seed(store, [20], expired=False, target=True)
    with pytest.raises(AuthorizeError):
        await store.service.create(store.client, _params())
    assert {row.id for row in await _rows(store)} == old | target


async def test_false_explicit_flag_cannot_reselect_varying_port(store: Store) -> None:
    client = _client(client_id="flag-client", redirect_uris=["http://[::1]:1234/cb"])
    await store.registry.register_client(client)
    params = _params(redirect_uri="http://[::1]:54321/cb", redirect_uri_provided_explicitly=True)
    result = await store.service.create(client, params)
    assert (await store.service.load(result.handle)) == result.request
    with pytest.raises(AuthorizeError):
        await store.service.create(
            client, params.model_copy(update={"redirect_uri_provided_explicitly": False})
        )
    async with store.factory.begin() as db:
        await db.execute(
            update(OAuthPendingAuthorization).values(redirect_uri_provided_explicitly=False)
        )
    assert await store.service.load(result.handle) is None


@pytest.mark.parametrize(
    "changes", [{"scope": "identity"}, {"client_id": 1}, {"redirect_uris": None}]
)
def test_direct_validator_revalidates_bypassed_client(
    key_settings: CollectiveSettings, changes: dict[str, Any]
) -> None:
    with pytest.raises(AuthorizeError) as caught:
        validate_authorization_request(
            _client().model_copy(update=changes), _params(), key_settings
        )
    _safe(caught.value)

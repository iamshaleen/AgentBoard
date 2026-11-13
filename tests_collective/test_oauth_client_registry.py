"""Synthetic registry policy/storage contracts; no mounted OAuth provider or network."""

from __future__ import annotations

import asyncio
import json
import socket
import sqlite3
from contextlib import closing
from datetime import UTC, timedelta
from typing import Any, cast

import pytest
import pytest_asyncio
from mcp.server.auth.handlers.register import RegistrationHandler
from mcp.server.auth.provider import RegistrationError
from mcp.server.auth.settings import ClientRegistrationOptions
from mcp.shared.auth import OAuthClientInformationFull
from pydantic import ValidationError
from sqlalchemy import event, func, insert, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.requests import Request
from starlette.status import HTTP_201_CREATED

from agents_collective.auth.client_info import (
    MAX_METADATA_BYTES,
    CollectiveClientInformation,
    _validate_redirect_uri,
    validate_registration_client,
)
from agents_collective.auth.client_registry import (
    OAuthClientRegistry,
    OAuthClientStoreUnavailable,
    _duplicate_client_id,
)
from agents_collective.auth.oauth_clients import client_to_row
from agents_collective.db import utcnow
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models.oauth import OAuthClient, OAuthClientActivity

_CANARY = "SYNTHETIC-REGISTRY-PRIVATE-CANARY"


def _client(**changes: Any) -> OAuthClientInformationFull:
    return OAuthClientInformationFull.model_validate(
        {
            "client_id": "synthetic-client",
            "token_endpoint_auth_method": "none",
            "application_type": "native",
            "redirect_uris": ["https://client.example/callback?x=1"],
            "scope": "collective",
            **changes,
        }
    )


def _safe(error: BaseException) -> None:
    assert _CANARY not in str(error) + repr(error)
    assert error.__cause__ is None
    assert error.__context__ is None
    if isinstance(error, RegistrationError):
        assert error.error in ("invalid_client_metadata", "invalid_redirect_uri")
        assert error.error_description in (
            "Invalid OAuth client metadata.",
            "Invalid OAuth redirect URI.",
        )
    else:
        assert str(error) == "OAuth client store unavailable."


@pytest_asyncio.fixture
async def store(
    isolated_auth_engine: AsyncEngine,
) -> tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]]:
    await upgrade_to_head_async(isolated_auth_engine)
    factory = async_sessionmaker(isolated_auth_engine)
    return OAuthClientRegistry(factory), factory


async def _count(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        return int(await session.scalar(select(func.count()).select_from(OAuthClient)) or 0)


async def test_register_and_get_client_round_trip(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]],
) -> None:
    registry, factory = store
    client = _client(
        client_name="Synthetic 雪",
        client_uri="https://metadata.invalid/never-fetch",
        contacts=["synthetic@example.test"],
        logo_uri="https://metadata.invalid/logo",
        policy_uri="https://metadata.invalid/policy",
        tos_uri="https://metadata.invalid/tos",
        software_id="synthetic-software",
        software_version="1.0",
        client_id_issued_at=0,
    )
    before = client.model_dump(mode="json")
    await registry.register_client(client)
    assert client.model_dump(mode="json") == before
    saved = await registry.get_client(client.client_id)
    assert isinstance(saved, CollectiveClientInformation)
    assert saved is not None and saved.model_dump(mode="json") == before
    assert saved.contacts is not client.contacts
    assert saved.redirect_uris is not client.redirect_uris
    assert saved.contacts is not None
    saved.contacts.append("changed@example.test")
    again = await registry.get_client(client.client_id)
    assert again is not None and again.model_dump(mode="json") == before
    async with factory() as session:
        row = await session.get(OAuthClient, client.client_id)
        assert row is not None and row.created_at.tzinfo == UTC
        assert row.client_metadata == client_to_row(client).client_metadata


_INVALID: list[tuple[str, Any]] = [
    ("token_endpoint_auth_method", None),
    ("token_endpoint_auth_method", "client_secret_post"),
    ("token_endpoint_auth_method", "client_secret_basic"),
    ("token_endpoint_auth_method", "private_key_jwt"),
    ("client_secret", _CANARY),
    ("client_secret_expires_at", 0),
    ("application_type", None),
    ("application_type", "other"),
    ("grant_types", []),
    ("grant_types", ["refresh_token"]),
    ("grant_types", ["authorization_code", "authorization_code"]),
    ("grant_types", ["authorization_code", "client_credentials"]),
    ("grant_types", ["authorization_code", "implicit"]),
    ("grant_types", ["authorization_code", "urn:ietf:params:oauth:grant-type:jwt-bearer"]),
    ("response_types", []),
    ("response_types", ["code", "token"]),
    ("response_types", ["code", "code"]),
    ("scope", ""),
    ("scope", "collective identity:read"),
    ("scope", "collective "),
    ("issuer", "https://issuer.invalid/" + _CANARY),
    ("client_id_issued_at", -1),
    ("client_id_issued_at", True),
    ("jwks", {"keys": []}),
    ("jwks_uri", "https://key.invalid/" + _CANARY),
    ("redirect_uris", None),
    ("redirect_uris", []),
    ("redirect_uris", ["https://client.example/", "https://client.example/"]),
    ("redirect_uris", [f"https://client.example/{n}" for n in range(11)]),
    ("client_id", ""),
    ("client_id", None),
    ("client_id", 1),
    ("client_id", "x" * 257),
    ("client_id", "雪" * 86),
    ("client_id", "x\x00" + _CANARY),
    ("client_id", "x\x7f" + _CANARY),
    ("client_id", "\ud800"),
    ("client_name", "雪" * 6000),
    ("jwks", {"bad": float("nan")}),
]


@pytest.mark.parametrize(("field", "value"), _INVALID)
async def test_invalid_registration_never_writes(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]], field: str, value: Any
) -> None:
    registry, factory = store
    # Assignment deliberately exercises the registry even when SDK request parsing rejects it.
    client = _client(client_name=_CANARY)
    setattr(client, field, value)
    with pytest.raises(RegistrationError) as caught:
        await registry.register_client(client)
    _safe(caught.value)
    assert await _count(factory) == 0


@pytest.mark.parametrize(
    "grants", [["authorization_code"], ["refresh_token", "authorization_code"]]
)
@pytest.mark.parametrize("scope", [None, "collective"])
def test_optional_refresh_scope_and_issuance(grants: list[str], scope: str | None) -> None:
    validate_registration_client(_client(grant_types=grants, scope=scope))


@pytest.mark.parametrize("identity", ["x" * 256, "雪" * 85 + "x"])
async def test_exact_client_id_byte_bounds(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]], identity: str
) -> None:
    registry, _ = store
    await registry.register_client(_client(client_id=identity))
    assert await registry.get_client(identity) is not None


def test_exact_metadata_and_redirect_bounds() -> None:
    client = _client(client_name="x")
    size = len(json.dumps(client_to_row(client).client_metadata, ensure_ascii=False).encode())
    client.client_name = "x" * (MAX_METADATA_BYTES - size + 1)
    validate_registration_client(client)
    client.client_name += "x"
    with pytest.raises(RegistrationError) as caught:
        validate_registration_client(client)
    _safe(caught.value)
    prefix = "https://client.example/"
    validate_registration_client(_client(redirect_uris=[prefix + "x" * (2048 - len(prefix))]))
    with pytest.raises(RegistrationError) as caught:
        validate_registration_client(_client(redirect_uris=[prefix + "x" * (2049 - len(prefix))]))
    assert caught.value.error == "invalid_redirect_uri"
    validate_registration_client(
        _client(redirect_uris=[f"https://client.example/{n}" for n in range(10)])
    )


@pytest.mark.parametrize(
    ("uri", "app"),
    [
        ("https://client.example/cb?query=1", "web"),
        ("https://127.0.0.1/cb", "native"),
        ("http://127.0.0.1:1234/cb?x=1", "native"),
        ("http://[::1]:65535/cb", "native"),
        ("http://127.0.0.1:1/cb", "native"),
    ],
)
def test_redirect_registration_policy_accepts(uri: str, app: str) -> None:
    client = _client(redirect_uris=[uri], application_type=app)
    before = client.model_dump(mode="json")
    validate_registration_client(client)
    assert client.model_dump(mode="json") == before


_BAD_REDIRECTS = [
    "http://127.0.0.1:1234/cb",  # web is separately rejected below
    "http://localhost.:1234/cb",
    "http://127.0.0.2:1234/cb",
    "http://10.0.0.1:1234/cb",
    "http://example.test:1234/cb",
    "http://127.0.0.1/cb",
    "http://[::1]/cb",
    "http://127.0.0.1:0/cb",
    "https://user:password@client.example/cb",
    "https://client.example/cb#",
    "https://client.example/cb#fragment",
    "https://*.example/cb",
    "https://client.example/*",
    "https://[fe80::1%25eth0]/cb",
    "custom-app:/cb",
]


@pytest.mark.parametrize("uri", _BAD_REDIRECTS)
def test_redirect_registration_policy_rejects_serialized(uri: str) -> None:
    app = "web" if uri == _BAD_REDIRECTS[0] else "native"
    try:
        client = _client(redirect_uris=[uri], application_type=app)
    except ValidationError:
        return  # SDK rejects this shape before registry policy can see it.
    with pytest.raises(RegistrationError) as caught:
        validate_registration_client(client)
    _safe(caught.value)
    assert caught.value.error == "invalid_redirect_uri"


@pytest.mark.parametrize(
    "uri",
    [
        "/relative",
        "https:///",
        "https://client.example:65536/",
        "https://client.example:bad/",
        "https://client.example/has space",
        "https://client.example/\t",
        "https://client.example/\x7f",
        "https://client.example/\\cb",
        "https://[::1",
        "https://client.example:0/",
    ],
)
def test_redirect_parser_sanitizes_retained_invalid_values(uri: str) -> None:
    with pytest.raises(RegistrationError) as caught:
        _validate_redirect_uri(uri, "native")
    _safe(caught.value)


def test_sdk_normalization_is_not_raw_octet_validation() -> None:
    client = _client(redirect_uris=["HTTPS://CLIENT.EXAMPLE", "http://127.1:1234/cb"])
    assert [str(uri) for uri in client.redirect_uris or []] == [
        "https://client.example",
        "http://127.0.0.1:1234/cb",
    ]
    validate_registration_client(client)
    with pytest.raises(RegistrationError):
        validate_registration_client(
            _client(redirect_uris=["HTTPS://CLIENT.EXAMPLE", "https://client.example"])
        )


@pytest.mark.parametrize(
    "identity", ["missing", "", None, 1, "x" * 257, "雪" * 86, "x\n", "\ud800"]
)
async def test_lookup_invalid_and_missing_ids(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]], identity: Any
) -> None:
    registry, _ = store
    assert await registry.get_client(identity) is None


@pytest.mark.parametrize(
    "change",
    [
        {"token_endpoint_auth_method": "arbitrary"},
        {"application_type": None},
        {"scope": "identity:read"},
        {"client_secret_expires_at": 0},
        {"redirect_uris": None},
        {"client_id": "x" * 257},
        {"jwks": {"keys": []}},
    ],
)
async def test_lookup_rejects_historical_policy_without_mutation(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]], change: dict[str, Any]
) -> None:
    registry, factory = store
    historical = _client(**change)
    row = client_to_row(historical)
    expected = dict(row.client_metadata)
    async with factory.begin() as session:
        session.add(row)
    assert await registry.get_client(historical.client_id) is None
    async with factory() as session:
        saved = await session.get(OAuthClient, historical.client_id)
        assert saved is not None and saved.client_metadata == expected


async def test_lookup_corrupt_json_and_bound_id(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]],
    isolated_auth_engine: AsyncEngine,
) -> None:
    registry, factory = store
    async with factory.begin() as session:
        await session.execute(
            insert(OAuthClient).values(client_id="corrupt", client_metadata=[_CANARY])
        )
        parent = await session.get(OAuthClient, "corrupt")
        assert parent is not None
        session.add(
            OAuthClientActivity(
                client_id=parent.client_id,
                created_at=parent.created_at,
                idle_expires_at=parent.created_at + timedelta(days=30),
            )
        )
    assert await registry.get_client("corrupt") is None
    identity = "https://cimd.invalid/' OR 1=1 --" + _CANARY
    await registry.register_client(_client(client_id=identity))
    seen: list[tuple[str, Any]] = []

    def capture(
        conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        seen.append((statement, parameters))

    event.listen(isolated_auth_engine.sync_engine, "before_cursor_execute", capture)
    try:
        assert await registry.get_client(identity) is not None
    finally:
        event.remove(isolated_auth_engine.sync_engine, "before_cursor_execute", capture)
    assert seen and all(identity not in statement for statement, _ in seen)
    assert any(identity in str(parameters) for _, parameters in seen)


async def test_duplicate_and_concurrent_registration_preserve_original(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]],
) -> None:
    registry, factory = store
    await registry.register_client(_client(client_name="original"))
    with pytest.raises(RegistrationError) as caught:
        await registry.register_client(_client(client_name=_CANARY))
    _safe(caught.value)
    existing = await registry.get_client("synthetic-client")
    assert existing is not None and existing.client_name == "original"
    results = await asyncio.gather(
        *(
            registry.register_client(_client(client_id="race", client_name=name))
            for name in ("a", "b")
        ),
        return_exceptions=True,
    )
    assert sum(result is None for result in results) == 1
    failure = next(result for result in results if isinstance(result, RegistrationError))
    _safe(failure)
    winner = await registry.get_client("race")
    assert winner is not None
    assert winner.client_name == ("a" if results[0] is None else "b")
    await registry.register_client(_client(client_id="after-rejection"))
    assert await _count(factory) == len(["synthetic-client", "race", "after-rejection"])


class _FaultSession:
    """Injected storage lifecycle faults; no production provider simulation."""

    def __init__(self, stage: str, error: BaseException) -> None:
        self.stage, self.error = stage, error
        self.closed = False
        self.begun = False

    async def __aenter__(self) -> _FaultSession:
        if self.stage == "entry":
            raise self.error
        return self

    async def __aexit__(self, *args: Any) -> None:
        self.closed = True
        if self.stage == "close":
            raise self.error

    def begin(self) -> Any:
        session = self

        class Transaction:
            async def __aenter__(self) -> None:
                session.begun = True
                if session.stage == "begin":
                    raise session.error

            async def __aexit__(self, *args: Any) -> None:
                if session.stage in ("commit", "rollback"):
                    raise session.error

        return Transaction()

    def add(self, row: OAuthClient) -> None:
        if self.stage in ("execute", "cancel", "rollback"):
            raise self.error

    async def scalar(self, *args: Any) -> Any:
        if self.stage in ("execute", "cancel", "rollback"):
            raise self.error
        # Admission singleton, then missing-activity lookup and count queries.
        query = str(args[0])
        return object() if "ac_auth_admission" in query else None

    async def scalars(self, *args: Any) -> Any:
        class Empty:
            def all(self) -> list[Any]:
                return []

        return Empty()

    async def flush(self) -> None:
        if self.stage in ("execute", "cancel", "rollback"):
            raise self.error

    async def get(self, *args: Any) -> None:
        if self.stage in ("execute", "cancel", "rollback"):
            raise self.error


@pytest.mark.parametrize("method", ["register", "get"])
@pytest.mark.parametrize("stage", ["entry", "begin", "execute", "commit", "rollback", "close"])
@pytest.mark.parametrize("kind", [OSError, SQLAlchemyError])
async def test_store_failure_sanitization(
    method: str, stage: str, kind: type[Exception], caplog: pytest.LogCaptureFixture
) -> None:
    session = _FaultSession(stage, kind("sql/https://private.invalid/" + _CANARY))
    registry = OAuthClientRegistry(cast(Any, lambda: session))
    with pytest.raises(OAuthClientStoreUnavailable) as caught:
        if method == "register":
            await registry.register_client(_client(client_name=_CANARY))
        else:
            await registry.get_client(_CANARY)
    _safe(caught.value)
    assert session.closed == (stage != "entry")
    assert _CANARY not in caplog.text


@pytest.mark.parametrize("method", ["register", "get"])
async def test_cancellation_propagates_and_closes(method: str) -> None:
    session = _FaultSession("cancel", asyncio.CancelledError(_CANARY))
    registry = OAuthClientRegistry(cast(Any, lambda: session))
    with pytest.raises(asyncio.CancelledError):
        if method == "register":
            await registry.register_client(_client())
        else:
            await registry.get_client("synthetic")
    assert session.closed


async def test_detached_before_session_entry() -> None:
    client = _client(contacts=["original@example.test"])
    rows: list[OAuthClient] = []

    class MutatingSession(_FaultSession):
        async def __aenter__(self) -> MutatingSession:
            assert client.contacts is not None
            client.contacts.append(_CANARY)
            return self

        def add(self, row: OAuthClient) -> None:
            rows.append(row)

    session = MutatingSession("success", OSError())
    registry = OAuthClientRegistry(cast(Any, lambda: session))
    await registry.register_client(client)
    assert session.closed and rows[0].client_metadata["contacts"] == ["original@example.test"]


@pytest.mark.parametrize("stage", ["flush", "commit", "rollback", "close"])
async def test_real_transaction_failures_never_report_success(
    isolated_auth_engine: AsyncEngine, stage: str, caplog: pytest.LogCaptureFixture
) -> None:
    await upgrade_to_head_async(isolated_auth_engine)
    clean = async_sessionmaker(isolated_auth_engine)

    class FaultSession(AsyncSession):
        async def flush(self, *args: Any, **kwargs: Any) -> None:
            if stage in ("flush", "rollback"):
                raise OSError(_CANARY)
            await super().flush(*args, **kwargs)

        async def close(self) -> None:
            await super().close()
            if stage == "close":
                raise OSError(_CANARY)

    # Transaction commit uses the synchronous Session; events inject failure there.
    def fail(session: Any) -> None:
        raise OSError(_CANARY)

    factory = async_sessionmaker(isolated_auth_engine, class_=FaultSession)
    session = factory()
    event_name = "before_commit" if stage == "commit" else "after_rollback"
    if stage in ("commit", "rollback"):
        event.listen(session.sync_session, event_name, fail)
    registry = OAuthClientRegistry(cast(Any, lambda: session))
    try:
        # before_flush covers transaction-owned automatic flush as well.
        if stage in ("flush", "rollback"):
            event.listen(session.sync_session, "before_flush", lambda *args: fail(session))
        with pytest.raises(OAuthClientStoreUnavailable) as caught:
            await registry.register_client(_client())
        _safe(caught.value)
    finally:
        if stage in ("commit", "rollback"):
            event.remove(session.sync_session, event_name, fail)
    assert await _count(clean) == (1 if stage == "close" else 0)
    assert _CANARY not in caplog.text
    await OAuthClientRegistry(clean).register_client(_client(client_id="recovered"))


@pytest.mark.parametrize(
    ("state", "constraint", "expected"),
    [
        ("23505", "pk_ac_oauth_clients", True),
        ("23505", "other", False),
        ("23514", "pk_ac_oauth_clients", False),
    ],
)
def test_exact_postgres_duplicate_diagnostics(state: str, constraint: str, expected: bool) -> None:
    class Diagnostic(Exception):
        sqlstate = state
        constraint_name = constraint

    original = Exception(_CANARY)
    original.__cause__ = Diagnostic(_CANARY)
    assert _duplicate_client_id(IntegrityError("SQL", {_CANARY: _CANARY}, original)) is expected


def test_unrelated_sqlite_integrity_is_not_duplicate() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE other (id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO other VALUES ('x')")
        try:
            db.execute("INSERT INTO other VALUES ('x')")
        except sqlite3.IntegrityError as error:
            assert not _duplicate_client_id(IntegrityError("SQL", {}, error))


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({}, 201),
        ({"token_endpoint_auth_method": None}, 400),
        ({"token_endpoint_auth_method": "client_secret_post"}, 400),
        ({"scope": "other"}, 400),
        ({"redirect_uris": ["http://localhost.:1234/cb"]}, 400),
    ],
)
async def test_sdk_registration_handler_public_client(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]],
    changes: dict[str, Any],
    status: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry, factory = store

    class Adapter:
        async def register_client(self, client_info: OAuthClientInformationFull) -> None:
            await registry.register_client(client_info)

        async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
            return await registry.get_client(client_id)

    def no_dns(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("registry metadata must not resolve DNS")

    # DB connections already established by migrations; no callback/metadata HTTP calls allowed.
    monkeypatch.setattr(socket, "getaddrinfo", no_dns)
    import httpx

    monkeypatch.setattr(httpx.AsyncClient, "send", no_dns)
    monkeypatch.setattr(httpx.Client, "send", no_dns)
    handler = RegistrationHandler(
        cast(Any, Adapter()),
        ClientRegistrationOptions(enabled=True, valid_scopes=["collective"], default_scopes=None),
    )
    payload = _client(client_uri="https://metadata.invalid/never-fetch").model_dump(mode="json")
    for field in (
        "client_id",
        "client_secret",
        "client_secret_expires_at",
        "client_id_issued_at",
        "issuer",
    ):
        payload.pop(field)
    payload.update(changes)

    async def receive() -> Any:
        return {"type": "http.request", "body": json.dumps(payload).encode(), "more_body": False}

    response = await handler.handle(
        Request({"type": "http", "method": "POST", "path": "/synthetic"}, receive)
    )
    assert response.status_code == status
    body = json.loads(bytes(cast(Any, response).body))
    assert await _count(factory) == (1 if status == HTTP_201_CREATED else 0)
    if status == HTTP_201_CREATED:
        saved = await Adapter().get_client(body["client_id"])
        assert isinstance(saved, CollectiveClientInformation)
        assert saved is not None and saved.model_dump(mode="json", exclude_none=True) == body
        assert saved.client_secret is None and saved.client_secret_expires_at is None
    else:
        assert body["error"] in ("invalid_client_metadata", "invalid_redirect_uri")


async def test_missing_activity_fails_closed_and_blocks_admission(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]],
) -> None:
    from sqlalchemy import delete

    registry, factory = store
    await registry.register_client(_client())
    async with factory.begin() as db:
        await db.execute(delete(OAuthClientActivity))
    assert await registry.get_client("synthetic-client") is None
    assert await registry.get_retained_client_for_revocation("synthetic-client") is not None
    with pytest.raises(OAuthClientStoreUnavailable):
        await registry.register_client(_client(client_id="must-not-admit"))
    assert await _count(factory) == 1


async def test_exact_active_cap_last_slot_race(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]],
) -> None:
    registry, factory = store
    now = utcnow()
    metadata = client_to_row(_client()).client_metadata
    async with factory.begin() as db:
        await db.execute(
            insert(OAuthClient),
            [
                dict(client_id=f"full-{n}", client_metadata=metadata, created_at=now)
                for n in range(9999)
            ],
        )
        await db.execute(
            insert(OAuthClientActivity),
            [
                dict(
                    client_id=f"full-{n}", created_at=now, idle_expires_at=now + timedelta(days=30)
                )
                for n in range(9999)
            ],
        )
    result = await asyncio.gather(
        registry.register_client(_client(client_id="last-a")),
        registry.register_client(_client(client_id="last-b")),
        return_exceptions=True,
    )
    assert sum(item is None for item in result) == 1
    assert sum(isinstance(item, OAuthClientStoreUnavailable) for item in result) == 1
    assert await _count(factory) == 10000  # noqa: PLR2004 (production cap)


async def test_cleanup_excludes_held_before_limit_and_keeps_fk_graph(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]],
) -> None:
    from agents_collective.auth.sessions import _lock_admission
    from agents_collective.models import OAuthPendingAuthorization

    registry, factory = store
    now = utcnow()
    old = now - timedelta(days=31)
    metadata = client_to_row(_client()).client_metadata
    async with factory.begin() as db:
        await db.execute(
            insert(OAuthClient),
            [
                dict(client_id=f"idle-{n:03}", client_metadata=metadata, created_at=old)
                for n in range(130)
            ],
        )
        await db.execute(
            insert(OAuthClientActivity),
            [
                dict(
                    client_id=f"idle-{n:03}",
                    created_at=old,
                    idle_expires_at=old + timedelta(days=30),
                )
                for n in range(130)
            ],
        )
        await db.execute(
            insert(OAuthPendingAuthorization),
            [
                dict(
                    id=f"held-{n}",
                    handle_hash=f"{n:064x}",
                    client_id=f"idle-{n:03}",
                    redirect_uri="https://client.example/cb",
                    redirect_uri_provided_explicitly=False,
                    resource="https://fixture.example/mcp",
                    scope="collective",
                    code_challenge="A" * 43,
                    created_at=now,
                    expires_at=now + timedelta(seconds=300),
                )
                for n in range(60)
            ],
        )
    for expected in (50, 20, 0):
        async with factory.begin() as db:
            await _lock_admission(db)
            assert await registry.sweep_in_transaction(db, now) == expected
    assert await _count(factory) == 60  # noqa: PLR2004 (held fixture rows)
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(OAuthPendingAuthorization)) == 60  # noqa: PLR2004
        assert await db.scalar(select(func.count()).select_from(OAuthClientActivity)) == 60  # noqa: PLR2004


async def test_exact_retained_cap_preserves_held_idle_clients(
    store: tuple[OAuthClientRegistry, async_sessionmaker[AsyncSession]],
) -> None:
    from agents_collective.models import OAuthPendingAuthorization

    registry, factory = store
    now = utcnow()
    created = now - timedelta(days=31)
    metadata = client_to_row(_client()).client_metadata
    limit = 20000
    async with factory.begin() as db:
        await db.execute(
            insert(OAuthClient),
            [
                dict(client_id=f"retained-{n}", client_metadata=metadata, created_at=created)
                for n in range(limit)
            ],
        )
        await db.execute(
            insert(OAuthClientActivity),
            [
                dict(
                    client_id=f"retained-{n}",
                    created_at=created,
                    idle_expires_at=created + timedelta(days=30),
                )
                for n in range(limit)
            ],
        )
        await db.execute(
            insert(OAuthPendingAuthorization),
            [
                dict(
                    id=f"held-{n}",
                    handle_hash=f"{n:064x}",
                    client_id=f"retained-{n}",
                    redirect_uri="https://client.example/cb",
                    redirect_uri_provided_explicitly=False,
                    resource="https://fixture.example/mcp",
                    scope="collective",
                    code_challenge="A" * 43,
                    created_at=now,
                    expires_at=now + timedelta(seconds=300),
                )
                for n in range(limit)
            ],
        )
    results = await asyncio.gather(
        registry.register_client(_client(client_id="retained-a")),
        registry.register_client(_client(client_id="retained-b")),
        return_exceptions=True,
    )
    assert all(isinstance(result, OAuthClientStoreUnavailable) for result in results)
    assert await _count(factory) == limit

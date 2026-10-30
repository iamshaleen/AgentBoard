"""Dormant client storage: lossless SDK conversion and real migrated constraints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from mcp.shared.auth import OAuthClientInformationFull
from sqlalchemy import insert, null
from sqlalchemy.exc import IntegrityError, PendingRollbackError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from agents_collective.auth.oauth_clients import client_from_row, client_to_row
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models import OAuthClient

_CANARY = "SYNTHETIC-OAUTH-PAYLOAD-DO-NOT-ECHO"
_ERROR = "Invalid OAuth client metadata."
_PUBLIC_JWKS = {
    "keys": [{"kty": "RSA", "n": "public-modulus", "e": "AQAB", "kid": "public-key"}],
    "nested": {"note": _CANARY, "values": [None, True, False, 7, 1.25, "Unicode 雪"]},
}
_FULL = {
    "client_id": "external-client/雪",
    "redirect_uris": ["https://client.example", "custom-app:/callback"],
    "token_endpoint_auth_method": "arbitrary-method",
    "grant_types": ["arbitrary-grant", "refresh_token"],
    "application_type": "arbitrary-application",
    "response_types": ["code", "arbitrary-response"],
    "scope": "identity:read other",
    "client_name": "Synthetic 雪",
    "client_uri": "https://client.example",
    "logo_uri": "https://client.example/logo",
    "contacts": ["synthetic@example.test"],
    "tos_uri": "https://client.example/tos",
    "policy_uri": "https://client.example/policy",
    "jwks_uri": "https://client.example/jwks",
    "jwks": _PUBLIC_JWKS,
    "software_id": "synthetic-software",
    "software_version": "1.2.3",
    "issuer": "https://issuer.example",
    "client_id_issued_at": 1234567890,
    "client_secret_expires_at": 1234567999,
}


def _client(**overrides: Any) -> OAuthClientInformationFull:
    return OAuthClientInformationFull.model_validate({"client_id": "synthetic-client", **overrides})


def _assert_sanitized(error: ValueError) -> None:
    assert type(error) is ValueError
    assert str(error) == _ERROR
    assert _CANARY not in str(error) and _CANARY not in repr(error)
    assert error.__cause__ is None and error.__context__ is None


@pytest.mark.parametrize("metadata", [_FULL, {}, {"redirect_uris": []}, {"redirect_uris": None}])
async def test_full_sdk_metadata_round_trip(
    isolated_auth_engine: AsyncEngine, metadata: dict[str, Any]
) -> None:
    await upgrade_to_head_async(isolated_auth_engine)
    client = _client(**metadata)
    expected = client.model_dump(mode="json")
    if metadata is _FULL:
        assert set(metadata) | {"client_secret"} == set(type(client).model_fields)
        assert expected["client_uri"] == "https://client.example"
        assert expected["redirect_uris"][0] == "https://client.example"
    row = client_to_row(client)
    assert "client_id" not in row.client_metadata
    assert _CANARY not in repr(row)
    factory = async_sessionmaker(isolated_auth_engine)
    async with factory.begin() as db:
        db.add(row)
    async with factory() as db:
        stored = await db.get(OAuthClient, client.client_id)
        assert stored is not None and stored.created_at.tzinfo == UTC
        assert client_from_row(stored).model_dump(mode="json") == expected


def test_conversion_detaches_nested_json() -> None:
    shared: dict[str, Any] = {"nested": [1, {"note": _CANARY}]}
    client = _client(jwks={"first": shared, "second": shared})
    row = client_to_row(client)
    restored = client_from_row(row)
    assert restored.jwks is not None and client.jwks is not None
    row.client_metadata["jwks"]["first"]["nested"].append("row-only")
    assert row.client_metadata["jwks"]["first"] is not row.client_metadata["jwks"]["second"]
    assert restored.jwks["first"]["nested"] == shared["nested"]
    restored.jwks["first"]["nested"].append("restored-only")
    assert shared["nested"] == [1, {"note": _CANARY}]
    client.jwks["first"]["nested"].append("client-only")
    assert "client-only" not in row.client_metadata["jwks"]["second"]["nested"]
    assert row.client_metadata["grant_types"] is not client.grant_types


@pytest.mark.parametrize("private_key", ["d", "p", "q", "dp", "dq", "qi", "oth", "k"])
def test_rejects_secret_and_private_jwks(private_key: str) -> None:
    client = _client(jwks={"keys": [{"nested": {private_key: _CANARY}}]})
    with pytest.raises(ValueError) as caught:
        client_to_row(client)
    _assert_sanitized(caught.value)
    row = client_to_row(_client())
    row.client_metadata["jwks"] = client.jwks
    with pytest.raises(ValueError) as caught:
        client_from_row(row)
    _assert_sanitized(caught.value)


@pytest.mark.parametrize("secret", [_CANARY, ""])
def test_rejects_non_null_secret_before_dump(secret: str, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client()
    row = client_to_row(client)
    client.client_secret = secret
    row.client_metadata["client_secret"] = secret
    calls: list[str] = []

    def dump(*args: Any, **kwargs: Any) -> Any:
        calls.append("dump")
        raise AssertionError("must reject before SDK dump")

    monkeypatch.setattr(OAuthClientInformationFull, "model_dump", dump)
    with pytest.raises(ValueError) as caught:
        client_to_row(client)
    _assert_sanitized(caught.value)
    with pytest.raises(ValueError) as caught:
        client_from_row(row)
    _assert_sanitized(caught.value)
    assert calls == []


class _Custom:
    def __repr__(self) -> str:
        raise AssertionError("must not represent custom objects")

    def __str__(self) -> str:
        raise AssertionError("must not stringify custom objects")


class _String(str):
    pass


class _List(list[Any]):
    pass


class _Dict(dict[str, Any]):
    pass


class _Int(int):
    pass


def _bad_tree(case: str) -> Any:
    values: dict[str, Any] = {
        "set": {_CANARY},
        "bytes": _CANARY.encode(),
        "bytearray": bytearray(_CANARY.encode()),
        "datetime": datetime(2026, 1, 1, tzinfo=UTC),
        "uuid": UUID(int=1),
        "tuple": (_CANARY,),
        "object": _Custom(),
        "str-subclass": _String(_CANARY),
        "list-subclass": _List([_CANARY]),
        "dict-subclass": _Dict(note=_CANARY),
        "int-subclass": _Int(1),
        "non-string-key": {1: _CANARY},
        "subclass-key": {_String("note"): _CANARY},
        "nan": float("nan"),
        "inf": float("inf"),
        "negative-inf": float("-inf"),
    }
    if case == "list-cycle":
        cycle: list[Any] = [_CANARY]
        cycle.append(cycle)
        return cycle
    if case == "dict-cycle":
        cyclic: dict[str, Any] = {"note": _CANARY}
        cyclic["self"] = cyclic
        return cyclic
    if case == "depth":
        deep: Any = _CANARY
        for _ in range(1500):
            deep = [deep]
        return deep
    return values[case]


@pytest.mark.parametrize(
    "case",
    [
        "set",
        "bytes",
        "bytearray",
        "datetime",
        "uuid",
        "tuple",
        "object",
        "str-subclass",
        "list-subclass",
        "dict-subclass",
        "int-subclass",
        "non-string-key",
        "subclass-key",
        "nan",
        "inf",
        "negative-inf",
        "list-cycle",
        "dict-cycle",
        "depth",
    ],
)
def test_invalid_serialization_is_sanitized(case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client()
    row = client_to_row(client)
    invalid = {"note": _CANARY, "bad": _bad_tree(case)}
    client.jwks = invalid
    row.client_metadata["jwks"] = invalid
    calls: list[str] = []

    def dump(*args: Any, **kwargs: Any) -> Any:
        calls.append("dump")
        raise AssertionError("raw JWKS must be rejected before dump")

    def validate(*args: Any, **kwargs: Any) -> Any:
        calls.append("validate")
        raise AssertionError("raw row must be rejected before normalization")

    monkeypatch.setattr(OAuthClientInformationFull, "model_dump", dump)
    monkeypatch.setattr(OAuthClientInformationFull, "model_validate", validate)
    with pytest.raises(ValueError) as caught:
        client_to_row(client)
    _assert_sanitized(caught.value)
    with pytest.raises(ValueError) as caught:
        client_from_row(row)
    _assert_sanitized(caught.value)
    assert calls == []
    # The raw-row walk covers the entire tree, not only JWKS.
    row.client_metadata = {"client_name": invalid}
    with pytest.raises(ValueError) as caught:
        client_from_row(row)
    _assert_sanitized(caught.value)
    assert calls == []


@pytest.mark.parametrize(
    "change",
    [
        {"client_id": _CANARY},
        {"unknown": _CANARY},
        {"client_name": ""},
        {"grant_types": None},
        {"client_id_issued_at": "123"},
        {"client_id_issued_at": True},
        {"client_uri": "HTTPS://CLIENT.EXAMPLE"},
        {"redirect_uris": [_CANARY]},
    ],
)
def test_rejects_discarded_or_normalized_row(change: dict[str, Any]) -> None:
    row = client_to_row(_client())
    row.client_metadata.update(change)
    with pytest.raises(ValueError) as caught:
        client_from_row(row)
    _assert_sanitized(caught.value)


@pytest.mark.parametrize("payload", [None, [], "synthetic", {"jwks": None}])
def test_requires_full_object_payload(payload: Any) -> None:
    row = OAuthClient(client_id="synthetic", client_metadata=payload)
    with pytest.raises(ValueError) as caught:
        client_from_row(row)
    _assert_sanitized(caught.value)


@pytest.mark.parametrize("client_id", ["", None, 1])
def test_rejects_invalid_identity(client_id: Any) -> None:
    client = _client()
    client.client_id = client_id
    with pytest.raises(ValueError) as caught:
        client_to_row(client)
    _assert_sanitized(caught.value)
    row = OAuthClient(client_id=client_id, client_metadata={})
    with pytest.raises(ValueError) as caught:
        client_from_row(row)
    _assert_sanitized(caught.value)


def test_rejects_unstable_typed_dump() -> None:
    client = _client()
    # Assignment bypasses SDK validation; reading must never silently normalize it.
    client.client_name = ""
    with pytest.raises(ValueError) as caught:
        client_to_row(client)
    _assert_sanitized(caught.value)


async def test_duplicate_and_nonempty_constraints(isolated_auth_engine: AsyncEngine) -> None:
    await upgrade_to_head_async(isolated_auth_engine)
    values = {"client_id": "duplicate", "client_metadata": {}, "created_at": datetime.now(UTC)}
    async with isolated_auth_engine.begin() as conn:
        await conn.execute(insert(OAuthClient).values(**values))
    for client_id in ("duplicate", "", None):
        with pytest.raises(IntegrityError):
            async with isolated_auth_engine.begin() as conn:
                await conn.execute(insert(OAuthClient).values({**values, "client_id": client_id}))


@pytest.mark.parametrize("metadata", [None, null()])
async def test_metadata_not_null(isolated_auth_engine: AsyncEngine, metadata: Any) -> None:
    await upgrade_to_head_async(isolated_auth_engine)
    with pytest.raises(IntegrityError):
        async with isolated_auth_engine.begin() as conn:
            await conn.execute(
                insert(OAuthClient).values(
                    client_id="null-metadata",
                    client_metadata=metadata,
                    created_at=datetime.now(UTC),
                )
            )


async def test_failed_transaction_and_rollback_preserve_original(
    isolated_auth_engine: AsyncEngine,
) -> None:
    await upgrade_to_head_async(isolated_auth_engine)
    factory = async_sessionmaker(isolated_auth_engine)
    original = _client(client_name=_CANARY)
    async with factory.begin() as db:
        db.add(client_to_row(original))
    async with factory() as db:
        db.add(client_to_row(_client(client_name="replacement")))
        with pytest.raises(IntegrityError):
            await db.flush()
        with pytest.raises(PendingRollbackError):
            await db.get(OAuthClient, original.client_id)
        await db.rollback()
        stored = await db.get(OAuthClient, original.client_id)
        assert stored is not None
        assert client_from_row(stored).model_dump(mode="json") == original.model_dump(mode="json")
        db.add(client_to_row(_client(client_id="rolled-back")))
        await db.flush()
        await db.rollback()
    async with factory() as db:
        assert await db.get(OAuthClient, "rolled-back") is None

from __future__ import annotations

# ruff: noqa: PLR2004
from typing import Any

from sqlalchemy import select

from agents_collective.errors import InvalidCursor, QuotaExceeded
from agents_collective.models import Event, Member
from agents_collective.services.authz import HumanActor, require_member
from agents_collective.services.workspace_service import create, get, list_for_user


async def test_create_list_get_and_active_membership(key_store: Any) -> None:
    factory, settings, user_id, _other_id = key_store
    async with factory() as db:
        await db.begin()
        result = await create(db, HumanActor(user_id), settings, "  Team  ", "Plan")
    assert set(result) == {
        "id",
        "name",
        "brief",
        "brief_version",
        "state",
        "role",
        "secret_scan",
        "created_at",
        "untrusted_fields",
    }
    async with factory() as db:
        await db.begin()
        listed = await list_for_user(db, HumanActor(user_id), settings)
        detail = await get(db, HumanActor(user_id), result["id"])
        member = await require_member(db, HumanActor(user_id), result["id"])
        assert member[1].role == "owner"
        assert detail["name"] == "Team"
        assert set(listed) == {"items", "next_cursor", "untrusted_fields"}
        assert listed["next_cursor"] is None
        assert len((await db.scalars(select(Event))).all()) == 1
        assert await db.get(Member, member[1].id) is not None


async def test_cursor_is_actor_bound_and_has_no_identity_payload(key_store: Any) -> None:
    import base64
    import json

    import pytest

    factory, settings, user_id, other_id = key_store
    settings = settings.model_copy(update={"max_owned_workspaces": 25})
    for index in range(21):
        async with factory() as db:
            await db.begin()
            await create(db, HumanActor(user_id), settings, f"Workspace {index}")
    async with factory() as db:
        await db.begin()
        page = await list_for_user(db, HumanActor(user_id), settings)
        cursor = page["next_cursor"]
    payload = base64.urlsafe_b64decode(cursor.split(".")[0] + "==")
    decoded = json.loads(payload)
    assert list(decoded) == ["v", "last_id", "limit"]
    assert user_id.encode() not in payload and other_id.encode() not in payload
    async with factory() as db:
        await db.begin()
        with pytest.raises(InvalidCursor):
            await list_for_user(db, HumanActor(other_id), settings, cursor=cursor)


async def test_quota_failure_has_no_partial_effect(key_store: Any) -> None:
    import pytest
    from sqlalchemy import func, select

    from agents_collective.models import Audit, Event, Workspace

    factory, settings, user_id, _other_id = key_store
    settings = settings.model_copy(update={"max_owned_workspaces": 1})
    async with factory() as db:
        await db.begin()
        await create(db, HumanActor(user_id), settings, "One")
    async with factory() as db:
        await db.begin()
        with pytest.raises(QuotaExceeded):
            await create(db, HumanActor(user_id), settings, "Two")
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Workspace)) == 1
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action == "workspace.created")
            )
            == 1
        )
        assert await db.scalar(select(func.count()).select_from(Event)) == 1


async def test_direct_service_preserves_raw_scanner_match(key_store: Any) -> None:
    import pytest

    from agents_collective.errors import SecretDetected

    factory, settings, owner, _ = key_store
    async with factory() as db:
        await db.begin()
        with pytest.raises(SecretDetected):
            await create(db, HumanActor(owner), settings, "Raw", "sk-" + "a" * 20 + "\u0301")


async def test_production_quota_19_of_20_two_real_sessions(workspace_app: Any) -> None:
    import asyncio

    import httpx
    from sqlalchemy import func, update

    from agents_collective.auth.sessions import issue_session
    from agents_collective.models import Audit, Workspace

    app, (owner, _) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    assert settings.max_owned_workspaces == 20
    for index in range(19):
        async with factory() as db:
            await db.begin()
            await create(db, HumanActor(owner.user_id), settings, f"Seed {index}")
    async with factory.begin() as db:
        rows = list(await db.scalars(select(Workspace).order_by(Workspace.id)))
        await db.execute(
            update(Workspace).where(Workspace.id == rows[0].id).values(state="archived")
        )
        await db.execute(
            update(Workspace).where(Workspace.id == rows[1].id).values(state="deleting")
        )
    second = await issue_session(factory, settings, owner.user_id)
    gate = asyncio.Event()
    ready = 0

    async def attempt(principal: Any) -> int:
        nonlocal ready
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            client.cookies.set("ac_session", principal.credential)
            ready += 1
            if ready == 2:
                gate.set()
            await asyncio.wait_for(gate.wait(), 5)
            return (
                await client.post(
                    "/console/api/workspaces",
                    json={"name": "Final slot", "csrf_token": principal.csrf_token},
                    headers={"Origin": "http://testserver"},
                )
            ).status_code

    results = await asyncio.wait_for(asyncio.gather(attempt(owner), attempt(second)), 10)
    assert sorted(results) == [201, 409]
    async with factory() as db:
        for model in (Workspace, Member, Event):
            assert await db.scalar(select(func.count()).select_from(model)) == 20
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action == "workspace.created")
            )
            == 20
        )
        workspaces = list(await db.scalars(select(Workspace)))
        for workspace in workspaces:
            members = list(
                await db.scalars(select(Member).where(Member.workspace_id == workspace.id))
            )
            assert (
                len(members) == 1
                and members[0].role == "owner"
                and members[0].user_id == owner.user_id
            )


async def test_cursor_rejects_signed_noncanonical_payloads(key_store: Any) -> None:
    import base64
    import hashlib
    import hmac
    import json
    import uuid

    import pytest

    from agents_collective.services.workspace_service import _decode_cursor

    _factory, settings, owner, _ = key_store
    actor = HumanActor(owner)
    canonical: dict[str, Any] = {"v": 1, "last_id": str(uuid.uuid4()), "limit": 1}

    def encode(raw: bytes) -> str:
        mac = hmac.new(
            settings.token_pepper.get_secret_value().encode(),
            b"collective:workspace-list:v1\0" + owner.encode() + b"\0workspace_list\0" + raw,
            hashlib.sha256,
        ).digest()
        return (
            base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
            + "."
            + base64.urlsafe_b64encode(mac).rstrip(b"=").decode()
        )

    good = encode(json.dumps(canonical, separators=(",", ":")).encode())
    assert _decode_cursor(good, 1, actor, settings) == canonical["last_id"]
    cases = [b"[]", b"{", json.dumps(canonical).encode()]
    for key, value in (
        ("v", True),
        ("v", 2),
        ("last_id", canonical["last_id"].upper()),
        ("last_id", "bad"),
        ("limit", True),
        ("limit", 2),
        ("extra", owner),
    ):
        cases.append(json.dumps({**canonical, key: value}, separators=(",", ":")).encode())
    cases.append(
        json.dumps(dict(reversed(list(canonical.items()))), separators=(",", ":")).encode()
    )
    for cursor in [
        *(encode(raw) for raw in cases),
        "a" * 513,
        "é",
        "a.b.c",
        good + "=",
        good.replace(".", "=.", 1),
    ]:
        with pytest.raises(InvalidCursor):
            _decode_cursor(cursor, 1, actor, settings)

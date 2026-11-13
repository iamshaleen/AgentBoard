"""Explicit owned read grants exercised through real native routes and domain services."""

# ruff: noqa: F811, PLR2004, PLR0915
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.sessions import verify_console_session_in_transaction
from agents_collective.db import utcnow
from agents_collective.errors import ForbiddenRole, WorkspaceNotFound
from agents_collective.models import (
    Agent,
    AgentWorkspace,
    Audit,
    Event,
    Member,
    OAuthTokenFamily,
    User,
    Workspace,
)
from agents_collective.services import agent_service, member_service, workspace_service
from agents_collective.services.authz import AgentActor, HumanActor, require_agent_workspace
from tests_collective.test_oauth_consent import Harness
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401


@pytest_asyncio.fixture
async def agent_world(mounted_flow: Harness) -> Any:
    h = mounted_flow
    async with h.browser() as b:
        pair = await token_pair(h, b)
        async with h.factory.begin() as db:
            principal, _ = await verify_console_session_in_transaction(
                db, h.settings, b.cookies.get("ac_session")
            )
        access = await h.app.state.oauth_store.load_access(pair["access_token"])
        assert access is not None and access.claims
        actor = HumanActor(principal.user_id)
        async with h.factory() as db:
            wid = (await workspace_service.create(db, actor, h.settings, "Private workspace"))["id"]
        async with h.factory() as db:
            mid = await db.scalar(select(Member.id).where(Member.workspace_id == wid))
        headers = {"Origin": h.settings.public_base_url}

        async def post(path: str, **fields: Any) -> Any:
            return await b.post(
                path, json={"csrf_token": principal.csrf_token, **fields}, headers=headers
            )

        registered = await post(
            "/console/api/agents", family_id=access.claims["family_id"], name="My agent"
        )
        assert registered.status_code == 201, registered.text
        aid = registered.json()["id"]
        yield SimpleNamespace(
            h=h,
            b=b,
            post=post,
            pair=pair,
            principal=principal,
            actor=actor,
            aid=aid,
            wid=wid,
            mid=mid,
            family=access.claims["family_id"],
            agent=AgentActor(actor.user_id, aid, access.claims["family_id"]),
        )


async def grant(w: Any) -> Any:
    return await w.post(
        f"/console/api/workspaces/{w.wid}/agents/{w.aid}/grant",
        expected_member_id=w.mid,
        permission="workspace:read",
    )


async def counts(w: Any) -> tuple[int, ...]:
    async with w.h.factory() as db:
        return tuple(
            [
                (
                    await db.scalar(
                        select(func.count())
                        .select_from(m)
                        .where(
                            Audit.outcome.is_(None) | Audit.outcome.not_in(("no_change", "replay"))
                        )
                        if m is Audit
                        else select(func.count()).select_from(m)
                    )
                )
                or 0
                for m in (Agent, AgentWorkspace, Audit, Event)
            ]
        )


async def test_registration_grant_revoke_disable_and_privacy(agent_world: Any) -> None:
    w = agent_world
    before = await counts(w)
    repeat = await w.post("/console/api/agents", family_id=w.family, name="My agent")
    assert repeat.status_code == 200 and repeat.json()["changed"] is False
    assert await counts(w) == before
    async with w.h.factory() as db:
        with pytest.raises(WorkspaceNotFound):
            await agent_service.get_workspace(db, w.agent, w.wid, a2a_enabled=False)
    assert (await grant(w)).status_code == 200
    before = await counts(w)
    assert (await grant(w)).json()["changed"] is False
    assert await counts(w) == before
    async with w.h.factory() as db:
        result = await agent_service.get_workspace(db, w.agent, w.wid, a2a_enabled=False)
        assert result["effective_grants"] == ["workspace:read"]
        assert result["untrusted_fields"] == ["/name", "/brief"]
    page = await w.b.get("/console/agents")
    assert (
        page.status_code == 200
        and "Grant workspace read" in page.text
        and "cannot erase" in page.text
    )
    assert w.pair["access_token"] not in page.text
    assert (
        await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{w.aid}/revoke", expected_member_id=w.mid
        )
    ).status_code == 200
    async with w.h.factory() as db:
        with pytest.raises(WorkspaceNotFound):
            await agent_service.get_workspace(db, w.agent, w.wid, a2a_enabled=False)
    assert (await grant(w)).status_code == 200
    assert (await w.post(f"/console/api/agents/{w.aid}/disable")).json()["changed"] is True
    before = await counts(w)
    assert (await w.post(f"/console/api/agents/{w.aid}/disable")).json()["changed"] is False
    assert await counts(w) == before
    assert (await grant(w)).status_code == 404
    assert await w.h.app.state.oauth_store.load_access(w.pair["access_token"]) is not None
    async with w.h.browser() as other:
        locator = await w.h.bound(other)
        await w.h.login(other, locator, "second-owner-private")
        async with w.h.factory.begin() as db:
            p, _ = await verify_console_session_in_transaction(
                db, w.h.settings, other.cookies.get("ac_session")
            )
        assert (await other.get("/console/api/agents")).json()["items"] == []
        foreign = await other.post(
            f"/console/api/agents/{w.aid}/disable",
            json={"csrf_token": p.csrf_token},
            headers={"Origin": w.h.settings.public_base_url},
        )
        assert foreign.status_code == 404 and "My agent" not in foreign.text
        registered = await other.post(
            "/console/api/agents",
            json={"csrf_token": p.csrf_token, "family_id": w.family, "name": "Stolen"},
            headers={"Origin": w.h.settings.public_base_url},
        )
        assert registered.status_code == 404


async def test_workspace_read_agent_cannot_read_member_roster(agent_world: Any) -> None:
    w = agent_world
    assert (await grant(w)).status_code == 200
    async with w.h.factory() as db:
        with pytest.raises(ForbiddenRole):
            await member_service.list_active(db, cast(Any, w.agent), w.wid)
        with pytest.raises(ForbiddenRole):
            await require_agent_workspace(db, w.agent, w.wid, permission="member:read")
        assert (await agent_service.get_workspace(db, w.agent, w.wid, a2a_enabled=False))[
            "effective_grants"
        ] == ["workspace:read"]
        assert (await member_service.list_active(db, w.actor, w.wid))["self_member_id"] == w.mid


async def test_generation_rejoin_stale_forms_archive_and_deleting(agent_world: Any) -> None:
    w = agent_world
    assert (await grant(w)).status_code == 200
    new_mid = str(uuid4())
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(left_at=utcnow()))
        db.add(Member(id=new_mid, workspace_id=w.wid, user_id=w.actor.user_id, role="viewer"))
    async with w.h.factory() as db:
        with pytest.raises(WorkspaceNotFound):
            await agent_service.get_workspace(db, w.agent, w.wid, a2a_enabled=False)
    assert (await grant(w)).status_code == 404
    old_mid, w.mid = w.mid, new_mid
    assert (await grant(w)).status_code == 200
    before = await counts(w)
    assert (
        await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{w.aid}/revoke", expected_member_id=old_mid
        )
    ).status_code == 404
    # A refusal audit is permitted; domain grant/event state cannot change.
    assert (await counts(w))[:2] == before[:2] and (await counts(w))[3] == before[3]
    async with w.h.factory.begin() as db:
        await db.execute(update(Workspace).where(Workspace.id == w.wid).values(state="archived"))
    async with w.h.factory() as db:
        assert (await agent_service.get_workspace(db, w.agent, w.wid, a2a_enabled=False))[
            "state"
        ] == "archived"
    assert (await grant(w)).status_code == 404
    async with w.h.factory.begin() as db:
        await db.execute(update(Workspace).where(Workspace.id == w.wid).values(state="deleting"))
    async with w.h.factory() as db:
        with pytest.raises(WorkspaceNotFound):
            await agent_service.get_workspace(db, w.agent, w.wid, a2a_enabled=False)


async def test_control_and_revocation_budgets_remain_bounded(
    agent_world: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = agent_world
    clock = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: clock)
    assert (await grant(w)).status_code == 200
    path = f"/console/api/agents/{w.aid}/disable"
    assert (
        await w.b.post(path, json={}, headers={"Origin": w.h.settings.public_base_url})
    ).status_code == 403
    for _ in range(20):
        assert (await w.post(path)).status_code == 200
    denied = await w.post(path)
    assert denied.status_code == 429 and denied.headers["retry-after"]
    # The separate read budget remains usable; the earlier IP gate is also bounded.
    assert (await w.b.get("/console/agents")).status_code == 200
    results = [await w.b.get("/console/api/agents") for _ in range(65)]
    assert results[-1].status_code == 429 and results[-1].headers["retry-after"]
    clock += 61
    # Two reads per page exhaust read=120 exactly before auth=60 rejects page 61.
    for _ in range(60):
        assert (await w.b.get("/console/agents")).status_code == 200
    assert (await w.b.get("/console/api/agents")).status_code == 429
    w.b.cookies.clear()
    clock += 61
    assert (await w.post(path)).status_code == 401


@pytest.mark.parametrize("failure", ["flush", "event", "commit"])
async def test_atomic_event_failure_rolls_back_grant(
    agent_world: Any, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    w = agent_world
    before = await counts(w)
    original = AsyncSession.flush

    async def broken(db: Any, *args: Any, **kwargs: Any) -> None:
        if (failure == "event" and any(isinstance(row, Event) for row in db.new)) or (
            failure == "flush" and any(isinstance(row, AgentWorkspace) for row in db.new)
        ):
            raise RuntimeError("synthetic-event-failure")
        await original(db, *args, **kwargs)

    async def broken_commit(db: AsyncSession) -> None:
        raise RuntimeError("synthetic-commit-failure")

    monkeypatch.setattr(AsyncSession, "flush", broken)
    if failure == "commit":
        monkeypatch.setattr(AsyncSession, "commit", broken_commit)
    async with w.h.factory() as db:
        try:
            await agent_service.grant_workspace(
                db,
                w.actor,
                w.h.settings,
                w.h.app.state.oauth_store,
                w.wid,
                w.aid,
                w.mid,
                "workspace:read",
            )
        except RuntimeError:
            await db.rollback()
        else:
            pytest.fail("event failure did not occur")
    assert await counts(w) == before


async def test_concurrent_registration_and_disable_reads(agent_world: Any) -> None:
    w = agent_world

    fresh_pair = await token_pair(w.h, w.b)
    access = await w.h.app.state.oauth_store.load_access(fresh_pair["access_token"])
    assert access is not None and access.claims
    family_id = access.claims["family_id"]

    async def repeat() -> dict[str, Any]:
        async with w.h.factory.begin() as db:
            return await agent_service.register(
                db,
                w.actor,
                w.h.settings,
                w.h.app.state.oauth_store,
                family_id,
                "Concurrent new agent",
            )

    outcomes = await asyncio.wait_for(asyncio.gather(repeat(), repeat()), 10)
    assert len({r["id"] for r in outcomes}) == 1
    assert sum(r["changed"] for r in outcomes) == 1
    assert (await grant(w)).status_code == 200
    token = await w.h.app.state.oauth_store.load_access(w.pair["access_token"])
    ready, release = asyncio.Event(), asyncio.Event()

    async def disable_first() -> None:
        async with w.h.factory.begin() as db:
            await agent_service.disable(db, w.actor, w.h.settings, w.aid)
            ready.set()
            await release.wait()

    async def read_after() -> None:
        from agents_collective.auth.principal import principal_from_access_token

        await ready.wait()
        release.set()
        async with w.h.factory.begin() as db:
            with pytest.raises(WorkspaceNotFound):
                actor = await principal_from_access_token(db, w.h.app.state.oauth_store, token)
                await agent_service.get_workspace(db, actor, w.wid, a2a_enabled=False)

    await asyncio.wait_for(asyncio.gather(disable_first(), read_after()), 10)


@pytest.mark.parametrize(
    "fault", ["disabled", "unadmitted", "family", "pair", "consent", "client", "expiry", "cleanup"]
)
async def test_connection_revocation_and_snapshot_recheck(
    agent_world: Any, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from datetime import timedelta

    from sqlalchemy import delete

    from agents_collective.auth.principal import principal_from_access_token
    from agents_collective.errors import CollectiveError
    from agents_collective.models import OAuthClientActivity, OAuthConsent, OAuthTokenPair

    w = agent_world
    assert (await grant(w)).status_code == 200
    store = w.h.app.state.oauth_store
    snapshot = await store.load_access(w.pair["access_token"])
    assert snapshot is not None and snapshot.claims
    async with w.h.factory.begin() as db:
        if fault == "disabled":
            await db.execute(
                update(User).where(User.id == w.actor.user_id).values(disabled_at=utcnow())
            )
        elif fault == "unadmitted":
            monkeypatch.setattr(
                store,
                "settings",
                w.h.settings.model_copy(update={"allowed_principals": ["https://wrong.test/no"]}),
            )
        elif fault == "family":
            await db.execute(
                update(OAuthTokenFamily)
                .where(OAuthTokenFamily.id == w.family)
                .values(revoked_at=utcnow())
            )
        elif fault == "pair":
            await db.execute(
                update(OAuthTokenPair)
                .where(OAuthTokenPair.id == snapshot.claims["pair_id"])
                .values(revoked_at=utcnow())
            )
        elif fault == "consent":
            now = utcnow()
            family = await db.get(OAuthTokenFamily, w.family)
            assert family is not None
            await db.execute(
                update(OAuthConsent)
                .where(OAuthConsent.id == family.consent_id)
                .values(lifecycle="revoked", revoked_at=now, terminal_at=now)
            )
        elif fault == "client":
            await db.execute(
                update(OAuthClientActivity)
                .where(OAuthClientActivity.client_id == snapshot.client_id)
                .values(idle_expires_at=utcnow())
            )
        elif fault == "expiry":
            monkeypatch.setattr(
                __import__("agents_collective.auth.oauth_tokens", fromlist=["utcnow"]),
                "utcnow",
                lambda: utcnow() + timedelta(days=31),
            )
        else:
            await db.execute(delete(OAuthTokenFamily).where(OAuthTokenFamily.id == w.family))
    async with w.h.factory.begin() as db:
        with pytest.raises(CollectiveError):
            await principal_from_access_token(db, store, snapshot)
    if fault == "cleanup":
        async with w.h.factory() as db:
            row = await db.get(Agent, w.aid)
            assert row is not None and row.oauth_family_id is None
        page = await w.b.get("/console/agents")
        assert "Disconnected" in page.text and "Disable" in page.text
        disabled = await w.post(f"/console/api/agents/{w.aid}/disable")
        assert disabled.status_code == 200 and disabled.json()["changed"] is True


@pytest.mark.parametrize("cap", ["enabled", "retained", "grants"])
async def test_caps_and_invalid_inputs_preserve_state(
    agent_world: Any, cap: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = agent_world
    if cap == "grants":
        # Lower the service constant only to exercise its actual count/transaction boundary.
        monkeypatch.setattr(agent_service, "WORKSPACE_GRANT_CAP", 0)
        before = await counts(w)
        response = await grant(w)
    else:
        second = await token_pair(w.h, w.b)
        access = await w.h.app.state.oauth_store.load_access(second["access_token"])
        assert access is not None and access.claims
        if cap == "enabled":
            w.h.app.state.settings = w.h.settings.model_copy(update={"max_agents_per_user": 1})
        else:
            monkeypatch.setattr(agent_service, "_RETAINED_CAP", 1)
        before = await counts(w)
        response = await w.post(
            "/console/api/agents", family_id=access.claims["family_id"], name="Another agent"
        )
    assert response.status_code == 409, response.text
    after = await counts(w)
    assert after[:2] == before[:2] and after[3] == before[3]


@pytest.mark.parametrize("name", ["", "x" * 41, "sk-" + "a" * 24, "  "])
async def test_registration_name_validation_no_echo(agent_world: Any, name: str) -> None:
    w = agent_world
    response = await w.post("/console/api/agents", family_id=w.family, name=name)
    assert response.status_code == 422
    if len(name) > 10:
        assert name not in response.text


async def test_native_forms_strict_inputs_and_stale_grant_redaction(agent_world: Any) -> None:
    w = agent_world
    assert (await grant(w)).status_code == 200
    before = await counts(w)
    for fields in (
        {"name": "x", "family_id": w.family, "extra": "rejected"},
        {"name": "x", "family_id": w.family.upper()},
    ):
        response = await w.post("/console/api/agents", **fields)
        assert response.status_code in {409, 422}
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(left_at=utcnow()))
    response = await w.b.get("/console/api/agents")
    assert response.json()["items"][0]["grants"][0]["workspace_name"] is None
    revoked = await w.b.post(
        f"/console/api/workspaces/{w.wid}/agents/{w.aid}/revoke",
        data={"csrf_token": w.principal.csrf_token, "expected_member_id": w.mid},
        headers={"Origin": w.h.settings.public_base_url},
    )
    assert revoked.status_code == 303
    assert (await counts(w))[1] == 0 and (await counts(w))[3] == before[3] + 1


async def test_concurrent_cap_bound_registration_and_grants(agent_world: Any) -> None:
    from agents_collective.errors import QuotaExceeded

    w = agent_world
    families = []
    for _ in range(2):
        pair = await token_pair(w.h, w.b)
        access = await w.h.app.state.oauth_store.load_access(pair["access_token"])
        assert access is not None and access.claims
        families.append(access.claims["family_id"])
    async with w.h.factory.begin() as db:
        db.add_all(
            [
                Agent(
                    id=str(uuid4()),
                    user_id=w.actor.user_id,
                    name=f"Existing {i}",
                    oauth_family_id=None,
                    created_at=utcnow(),
                )
                for i in range(18)
            ]
        )
    start = asyncio.Event()

    async def register_one(index: int) -> bool:
        await start.wait()
        async with w.h.factory() as db:
            try:
                await agent_service.register(
                    db,
                    w.actor,
                    w.h.settings,
                    w.h.app.state.oauth_store,
                    families[index],
                    f"Racing {index}",
                )
                await db.commit()
                return True
            except QuotaExceeded:
                await db.rollback()
                return False

    tasks = [asyncio.create_task(register_one(i)) for i in range(2)]
    start.set()
    assert sum(await asyncio.wait_for(asyncio.gather(*tasks), 10)) == 1
    async with w.h.factory() as db:
        assert await db.scalar(select(func.count()).select_from(Agent)) == 20
    extras = [(str(uuid4()), str(uuid4())) for _ in range(10)]
    async with w.h.factory.begin() as db:
        for wid, _ in extras:
            db.add(Workspace(id=wid, name="Synthetic cap workspace", owner_user_id=w.actor.user_id))
        await db.flush()
        for wid, mid in extras:
            db.add(Member(id=mid, workspace_id=wid, user_id=w.actor.user_id, role="viewer"))
        await db.flush()
        for wid, mid in extras[:9]:
            db.add(
                AgentWorkspace(
                    agent_id=w.aid, workspace_id=wid, member_id=mid, permission="workspace:read"
                )
            )
    start = asyncio.Event()

    async def grant_one(wid: str, mid: str) -> bool:
        await start.wait()
        async with w.h.factory() as db:
            try:
                await agent_service.grant_workspace(
                    db,
                    w.actor,
                    w.h.settings,
                    w.h.app.state.oauth_store,
                    wid,
                    w.aid,
                    mid,
                    "workspace:read",
                )
                return True
            except QuotaExceeded:
                await db.rollback()
                return False

    tasks = [
        asyncio.create_task(grant_one(w.wid, w.mid)),
        asyncio.create_task(grant_one(*extras[-1])),
    ]
    start.set()
    assert sum(await asyncio.wait_for(asyncio.gather(*tasks), 10)) == 1
    async with w.h.factory() as db:
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AgentWorkspace)
                .where(AgentWorkspace.agent_id == w.aid)
            )
            == 10
        )


@pytest.mark.parametrize("read_tool", ["workspace_get", "workspace_list"])
@pytest.mark.parametrize(
    "mutation", ["grant_revoke", "member_revoke", "transfer", "oauth_revoke", "disable"]
)
async def test_concurrent_authority_changes_and_reads(
    agent_world: Any, mutation: str, read_tool: str
) -> None:
    from mcp.server.auth.middleware.auth_context import auth_context_var
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

    from agents_collective.api.operations import run_agent_operation
    from agents_collective.errors import CollectiveError
    from tests_collective.test_invites import _user

    w = agent_world
    peer = await _user(w.h.factory, w.h.settings)
    peer_mid = str(uuid4())
    async with w.h.factory.begin() as db:
        if mutation == "member_revoke":
            await db.execute(update(Member).where(Member.id == w.mid).values(role="viewer"))
            await db.execute(
                update(Workspace).where(Workspace.id == w.wid).values(owner_user_id=peer)
            )
        db.add(
            Member(
                id=peer_mid,
                workspace_id=w.wid,
                user_id=peer,
                role="owner" if mutation == "member_revoke" else "member",
            )
        )
    assert (await grant(w)).status_code == 200
    store = w.h.app.state.oauth_store
    snapshot = await store.load_access(w.pair["access_token"])
    assert snapshot is not None
    start = asyncio.Event()

    async def read_one() -> bool:
        await start.wait()
        marker = auth_context_var.set(AuthenticatedUser(snapshot))
        try:
            try:
                result = await run_agent_operation(
                    store,
                    w.h.app.state.workspace_limiter,
                    read_tool,
                    w.wid if read_tool == "workspace_get" else None,
                )
                if read_tool == "workspace_list":
                    assert all(
                        item["id"] == w.wid and item["effective_grants"] == ["workspace:read"]
                        for item in result["items"]
                    )
                    return bool(result["items"])
                assert result["effective_grants"] == ["workspace:read"]
                return True
            except CollectiveError:
                return False
        finally:
            auth_context_var.reset(marker)

    async def mutate() -> None:
        await start.wait()
        if mutation == "oauth_revoke":
            await store.revoke(w.pair["access_token"], snapshot.client_id)
            return
        async with w.h.factory.begin() as db:
            if mutation == "grant_revoke":
                await agent_service.revoke_workspace(db, w.actor, w.h.settings, w.wid, w.aid, w.mid)
            elif mutation == "disable":
                await agent_service.disable(db, w.actor, w.h.settings, w.aid)
            elif mutation == "member_revoke":
                await member_service.revoke(db, HumanActor(peer), w.wid, w.mid)
            else:
                await member_service.transfer_owner(
                    db, w.actor, w.h.settings, w.wid, peer_mid, True
                )

    tasks = [asyncio.create_task(read_one()), asyncio.create_task(mutate())]
    start.set()
    outcomes = await asyncio.wait_for(asyncio.gather(*tasks), 10)
    assert type(outcomes[0]) is bool
    assert await read_one() is (mutation == "transfer")


@pytest.mark.postgres
async def test_workspace_list_waits_for_membership_revocation(
    agent_world: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mcp.server.auth.middleware.auth_context import auth_context_var
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
    from sqlalchemy import event, text

    from agents_collective.api.operations import run_agent_operation
    from tests_collective.test_invites import _user

    w = agent_world
    engine = w.h.app.state.engine
    if engine.dialect.name != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    peer = await _user(w.h.factory, w.h.settings)
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(role="viewer"))
        await db.execute(update(Workspace).where(Workspace.id == w.wid).values(owner_user_id=peer))
        db.add(Member(id=str(uuid4()), workspace_id=w.wid, user_id=peer, role="owner"))
    assert (await grant(w)).status_code == 200

    store = w.h.app.state.oauth_store
    token = await store.load_access(w.pair["access_token"])
    assert token is not None
    staged = asyncio.Event()
    workspace_lock_started = asyncio.Event()
    release = asyncio.Event()
    writer_pid: int | None = None
    commit = member_service.commit_with_events

    async def pause_commit(db: AsyncSession, events: Any) -> None:
        nonlocal writer_pid
        await db.flush()
        writer_pid = await db.scalar(text("select pg_backend_pid()"))
        staged.set()
        await release.wait()
        await commit(db, events)

    async def revoke() -> None:
        async with w.h.factory() as db:
            result = await member_service.revoke(db, HumanActor(peer), w.wid, w.mid)
            assert result["changed"] is True

    async def list_workspaces() -> dict[str, Any]:
        marker = auth_context_var.set(AuthenticatedUser(token))
        try:
            return await run_agent_operation(
                store, w.h.app.state.workspace_limiter, "workspace_list", None
            )
        finally:
            auth_context_var.reset(marker)

    def observe(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        if (
            staged.is_set()
            and "from ac_workspaces" in statement.lower()
            and "for update" in statement.lower()
        ):
            workspace_lock_started.set()

    event.listen(engine.sync_engine, "before_cursor_execute", observe)
    monkeypatch.setattr(member_service, "commit_with_events", pause_commit)
    writer = asyncio.create_task(revoke())
    reader = None
    try:
        await asyncio.wait_for(staged.wait(), 5)
        assert writer_pid is not None
        reader = asyncio.create_task(list_workspaces())
        await asyncio.wait_for(workspace_lock_started.wait(), 5)
        async with engine.connect() as probe, asyncio.timeout(5):
            while True:
                await probe.execute(text("select pg_stat_clear_snapshot()"))
                blocked = await probe.scalar(
                    text(
                        "select exists (select 1 from pg_stat_activity "
                        "where :pid = any(pg_blocking_pids(pid)))"
                    ),
                    {"pid": writer_pid},
                )
                if blocked:
                    break
                await asyncio.sleep(0.01)
        assert not reader.done()
        release.set()
        await asyncio.wait_for(writer, 5)
        assert await asyncio.wait_for(reader, 5) == {"items": [], "untrusted_fields": []}
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", observe)
        tasks = [writer] if reader is None else [writer, reader]
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def test_grant_races_leave_rejoin_never_rebinds(agent_world: Any) -> None:
    w = agent_world
    async with w.h.factory.begin() as db:
        await db.execute(update(Member).where(Member.id == w.mid).values(role="viewer"))
    start = asyncio.Event()

    async def grant_one() -> None:
        from agents_collective.errors import CollectiveError

        await start.wait()
        async with w.h.factory() as db:
            try:
                await agent_service.grant_workspace(
                    db,
                    w.actor,
                    w.h.settings,
                    w.h.app.state.oauth_store,
                    w.wid,
                    w.aid,
                    w.mid,
                    "workspace:read",
                )
            except CollectiveError:
                await db.rollback()

    async def leave_one() -> None:
        await start.wait()
        async with w.h.factory() as db:
            await member_service.leave(db, w.actor, w.wid, w.mid)

    tasks = [asyncio.create_task(grant_one()), asyncio.create_task(leave_one())]
    start.set()
    await asyncio.wait_for(asyncio.gather(*tasks), 10)
    new_mid = str(uuid4())
    async with w.h.factory.begin() as db:
        db.add(Member(id=new_mid, workspace_id=w.wid, user_id=w.actor.user_id, role="viewer"))
    async with w.h.factory() as db:
        with pytest.raises(WorkspaceNotFound):
            await agent_service.get_workspace(db, w.agent, w.wid, a2a_enabled=False)
    old_mid, w.mid = w.mid, new_mid
    assert (await grant(w)).status_code == 200
    before = await counts(w)
    stale = await w.post(
        f"/console/api/workspaces/{w.wid}/agents/{w.aid}/grant",
        expected_member_id=old_mid,
        permission="workspace:read",
    )
    assert stale.status_code == 404
    assert (await counts(w))[:2] == before[:2] and (await counts(w))[3] == before[3]


async def test_owned_lists_keyset_pagination_and_page_cursors(agent_world: Any) -> None:
    w = agent_world
    second = await token_pair(w.h, w.b)
    token = await w.h.app.state.oauth_store.load_access(second["access_token"])
    assert token is not None and token.claims
    registered = await w.post(
        "/console/api/agents", family_id=token.claims["family_id"], name="Second agent"
    )
    assert registered.status_code == 201
    for path in ("/console/api/agents", "/console/api/agent-connections"):
        first = (await w.b.get(path, params={"limit": 1})).json()
        assert len(first["items"]) == 1 and first["next_cursor"] is not None
        second_page = (
            await w.b.get(path, params={"limit": 1, "cursor": first["next_cursor"]})
        ).json()
        assert len(second_page["items"]) == 1 and second_page["next_cursor"] is None
        assert first["items"][0]["id"] != second_page["items"][0]["id"]
    page = await w.b.get(
        "/console/agents", params={"limit": 1, "cursor": w.aid, "connections_cursor": w.family}
    )
    assert page.status_code == 200
    assert w.pair["access_token"] not in page.text and "csrf_token" in page.text
    for query in (
        "cursor=x&cursor=y",
        "unexpected=value",
        "connections_cursor=x&connections_cursor=y",
    ):
        assert (await w.b.get("/console/agents?" + query)).status_code == 422

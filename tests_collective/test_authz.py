# ruff: noqa: F811, PLR2004
from __future__ import annotations

from typing import Any

import pytest

from agents_collective.errors import WorkspaceNotFound
from agents_collective.services.authz import HumanActor
from agents_collective.services.workspace_service import create, get
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow  # noqa: F401


async def test_nonmember_get_is_opaque(key_store: Any) -> None:
    factory, settings, owner_id, other_id = key_store
    async with factory() as db:
        await db.begin()
        created = await create(db, HumanActor(owner_id), settings, "Private")
    async with factory() as db:
        await db.begin()
        with pytest.raises(WorkspaceNotFound):
            await get(db, HumanActor(other_id), created["id"])


async def test_all_role_thresholds_and_terminal_memberships(key_store: Any) -> None:
    from sqlalchemy import select

    from agents_collective.db import utcnow
    from agents_collective.errors import ForbiddenRole
    from agents_collective.models import Member
    from agents_collective.services.authz import ROLE_ORDER, require_member

    factory, settings, owner, peer = key_store
    async with factory() as db:
        await db.begin()
        workspace_id = (await create(db, HumanActor(owner), settings, "Roles"))["id"]
    async with factory.begin() as db:
        db.add(Member(id="threshold-peer", workspace_id=workspace_id, user_id=peer, role="viewer"))
    for role, level in ROLE_ORDER.items():
        async with factory.begin() as db:
            owner_member = await db.scalar(
                select(Member).where(Member.workspace_id == workspace_id, Member.user_id == owner)
            )
            assert owner_member is not None
            owner_member.role = "admin"
            await db.flush()
            member = await db.get(Member, "threshold-peer")
            assert member is not None
            member.role = role
        for required, minimum in ROLE_ORDER.items():
            async with factory() as db:
                await db.begin()
                if level < minimum:
                    with pytest.raises(ForbiddenRole):
                        await require_member(db, HumanActor(peer), workspace_id, min_role=required)
                else:
                    assert (
                        await require_member(db, HumanActor(peer), workspace_id, min_role=required)
                    )[1].role == role
    for terminal in ("left_at", "revoked_at"):
        async with factory.begin() as db:
            member = await db.get(Member, "threshold-peer")
            assert member is not None
            member.left_at = member.revoked_at = None
            setattr(member, terminal, utcnow())
        async with factory() as db:
            await db.begin()
            with pytest.raises(WorkspaceNotFound):
                await require_member(db, HumanActor(peer), workspace_id)


async def test_granted_agent_cannot_use_generic_human_checks(agent_world: Any) -> None:
    from types import SimpleNamespace
    from typing import cast

    from agents_collective.errors import ForbiddenRole
    from agents_collective.services.authz import require_member, visible_workspace_ids
    from tests_collective.test_agents import grant

    w = agent_world
    assert (await grant(w)).status_code == 200
    async with w.h.factory() as db:
        for actor in (w.agent, SimpleNamespace(user_id=w.actor.user_id)):
            for min_role in ("viewer", "owner"):
                with pytest.raises(ForbiddenRole):
                    await require_member(db, cast(Any, actor), w.wid, min_role=min_role)
            with pytest.raises(ForbiddenRole):
                visible_workspace_ids(cast(Any, actor))
        assert (await require_member(db, w.actor, w.wid))[1].id == w.mid
        assert w.wid in (await db.scalars(visible_workspace_ids(w.actor))).all()


async def test_task_consent_is_independent_and_ignores_cached_role(agent_world: Any) -> None:
    from sqlalchemy import select, update

    from agents_collective.models import Member
    from agents_collective.services.authz import require_agent_task, require_agent_workspace
    from tests_collective.test_task_grants import delegated_workspace
    from tests_collective.test_task_mcp import grant

    w = agent_world
    await delegated_workspace(w)
    assert (await grant(w, ["task:read", "task:write"])).status_code == 200
    async with w.h.factory() as db:
        cached = await db.scalar(select(Member).where(Member.id == w.mid))
        assert cached.role == "member"
        await db.execute(
            update(Member)
            .where(Member.id == w.mid)
            .values(role="viewer")
            .execution_options(synchronize_session=False)
        )
        assert cached.role == "member"
        with pytest.raises(WorkspaceNotFound):
            await require_agent_task(db, w.agent, w.wid, permission="task:write")
        assert (await require_agent_task(db, w.agent, w.wid, permission="task:read"))[
            1
        ].role == "viewer"
        with pytest.raises(WorkspaceNotFound):
            await require_agent_workspace(db, w.agent, w.wid, permission="workspace:read")

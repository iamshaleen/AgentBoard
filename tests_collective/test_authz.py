from __future__ import annotations

from typing import Any

import pytest

from agents_collective.errors import WorkspaceNotFound
from agents_collective.services.authz import HumanActor
from agents_collective.services.workspace_service import create, get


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

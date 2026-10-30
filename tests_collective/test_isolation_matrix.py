from __future__ import annotations

from typing import Any

import pytest

from agents_collective.errors import ForbiddenRole, WorkspaceNotFound
from agents_collective.models import Member, Workspace
from agents_collective.services.authz import HumanActor, require_member
from agents_collective.services.workspace_service import create, get


async def test_workspace_role_and_terminal_state_matrix(key_store: Any) -> None:
    factory, settings, owner_id, peer_id = key_store
    async with factory() as db:
        await db.begin()
        workspace = await create(db, HumanActor(owner_id), settings, "Matrix")
    async with factory.begin() as db:
        db.add(
            Member(id="matrix-viewer", workspace_id=workspace["id"], user_id=peer_id, role="viewer")
        )

    async with factory() as db:
        await db.begin()
        assert (await require_member(db, HumanActor(owner_id), workspace["id"], min_role="owner"))[
            1
        ].role == "owner"
        assert (await require_member(db, HumanActor(peer_id), workspace["id"]))[1].role == "viewer"
        with pytest.raises(ForbiddenRole):
            await require_member(db, HumanActor(peer_id), workspace["id"], min_role="member")

    async with factory.begin() as db:
        row = await db.get(Workspace, workspace["id"])
        row.state = "archived"
    async with factory() as db:
        await db.begin()
        assert (await get(db, HumanActor(owner_id), workspace["id"]))["state"] == "archived"
        with pytest.raises(WorkspaceNotFound):
            await require_member(db, HumanActor(owner_id), workspace["id"], for_write=True)

    async with factory.begin() as db:
        row = await db.get(Workspace, workspace["id"])
        row.state = "deleting"
    async with factory() as db:
        await db.begin()
        for user_id in (owner_id, peer_id, "not-a-member"):
            with pytest.raises(WorkspaceNotFound):
                await get(db, HumanActor(user_id), workspace["id"])

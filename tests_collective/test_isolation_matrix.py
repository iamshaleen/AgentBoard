from __future__ import annotations

# ruff: noqa: F811, PLR2004 (HTTP contract status codes)
from typing import Any, cast

import pytest

from agents_collective.db import utcnow
from agents_collective.errors import ForbiddenRole, WorkspaceNotFound
from agents_collective.models import Member, Workspace
from agents_collective.services.authz import HumanActor, require_member
from agents_collective.services.workspace_service import create, get
from tests_collective.test_agents import agent_world, grant  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow  # noqa: F401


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


async def test_mounted_invite_and_member_role_isolation(workspace_app: Any) -> None:  # noqa: PLR0915
    import uuid

    import httpx
    from sqlalchemy import select

    app, (owner, peer) = workspace_app
    async with app.state.sessionmaker() as db:
        await db.begin()
        workspace = await create(db, HumanActor(owner.user_id), app.state.settings, "Route matrix")
    wid = workspace["id"]
    peer_mid = str(uuid.uuid4())
    async with app.state.sessionmaker.begin() as db:
        db.add(Member(id=peer_mid, workspace_id=wid, user_id=peer.user_id, role="member"))
    async with app.state.sessionmaker() as db:
        owner_member = await db.scalar(
            select(Member.id).where(Member.workspace_id == wid, Member.user_id == owner.user_id)
        )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        invited = await client.post(
            f"/console/api/workspaces/{wid}/invites",
            data={"csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver", "Accept": "application/json"},
        )
        assert invited.status_code == 201
        invite_id = invited.json()["id"]
        assert (await client.get(f"/console/workspaces/{wid}/invites")).status_code == 200
        assert (await client.get(f"/console/api/workspaces/{wid}/members")).status_code == 200
        assert (
            await client.get("/console/api/workspaces/00000000-0000-0000-0000-000000000000/members")
        ).status_code == 404
        assert (
            await client.post(
                f"/console/api/workspaces/{wid}/members/me/note",
                data={"csrf_token": "invalid", "note": "x"},
                headers={"Origin": "http://testserver"},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/console/api/workspaces/{wid}/members/{peer_mid}/role",
                data={"csrf_token": owner.csrf_token, "role": "viewer"},
                headers={"Origin": "http://testserver", "Accept": "application/json"},
            )
        ).status_code == 200

        client.cookies.set("ac_session", peer.credential)
        assert (await client.get(f"/console/api/workspaces/{wid}/members")).status_code == 200
        assert (await client.get(f"/console/workspaces/{wid}/invites")).status_code == 403
        assert (
            await client.post(
                f"/console/api/workspaces/{wid}/members/me/note",
                data={"csrf_token": peer.csrf_token, "note": "peer note"},
                headers={"Origin": "http://testserver"},
            )
        ).status_code == 303
        native_members = await client.get(f"/console/workspaces/{wid}/members")
        assert native_members.headers["referrer-policy"] == "same-origin"
        assert "Save role" not in native_members.text
        json_note = await client.post(
            f"/console/api/workspaces/{wid}/members/me/note",
            data={"csrf_token": peer.csrf_token, "note": "peer note"},
            headers={"Origin": "http://testserver", "Accept": "application/json"},
        )
        assert json_note.status_code == 200
        assert json_note.json() == {"next_path": f"/console/workspaces/{wid}/members"}
        assert (
            await client.post(
                f"/console/api/workspaces/{wid}/members/{owner_member}/revoke",
                data={"csrf_token": peer.csrf_token},
                headers={"Origin": "http://testserver"},
            )
        ).status_code == 403
        async with app.state.sessionmaker.begin() as db:
            member = await db.get(Member, peer_mid)
            assert member is not None
            member.left_at = utcnow()
        assert (await client.get(f"/console/api/workspaces/{wid}/members")).status_code == 404
        async with app.state.sessionmaker.begin() as db:
            member = await db.get(Member, peer_mid)
            assert member is not None
            member.left_at = None
            member.role = "admin"
        assert (await client.get(f"/console/workspaces/{wid}/invites")).status_code == 200
        admin_members = await client.get(f"/console/workspaces/{wid}/members")
        assert "Save role" not in admin_members.text
        client.cookies.clear()
        assert (await client.get(f"/console/api/workspaces/{wid}/members")).status_code == 401

        client.cookies.set("ac_session", owner.credential)
        assert (
            await client.post(
                f"/console/api/workspaces/{wid}/invites/{invite_id}/revoke",
                data={"csrf_token": owner.csrf_token},
                headers={"Origin": "http://testserver"},
            )
        ).status_code == 303
        assert (await client.get(f"/console/workspaces/{wid}/invites")).status_code == 200
        assert (
            await client.post(
                f"/console/api/workspaces/{wid}/members/{peer_mid}/revoke",
                data={"csrf_token": owner.csrf_token},
                headers={"Origin": "http://testserver"},
            )
        ).status_code == 303
        client.cookies.set("ac_session", peer.credential)
        assert (await client.get(f"/console/api/workspaces/{wid}/members")).status_code == 404


# F4: policy cases use existing tenants, valid inputs and durable whole-domain snapshots.
async def _policy_world(app: Any, owner: Any, peer: Any) -> Any:
    import uuid
    from types import SimpleNamespace

    from sqlalchemy import select

    from agents_collective.models import User
    from tests_collective.test_invites import _invite, _user, _workspace

    factory, settings = app.state.sessionmaker, app.state.settings
    wid = await _workspace(factory, settings, owner.user_id)
    foreign_owner = await _user(factory, settings)
    foreign = await _workspace(factory, settings, foreign_owner)
    mids: dict[str, str] = {}
    async with factory() as db:
        mids["owner"] = (
            await db.scalars(select(Member.id).where(Member.workspace_id == wid))
        ).one()
        mids["foreign"] = (
            await db.scalars(select(Member.id).where(Member.workspace_id == foreign))
        ).one()
    users = {"owner": owner.user_id, "actor": peer.user_id, "foreign": foreign_owner}
    for role in ("admin", "member", "viewer"):
        users[role] = await _user(factory, settings)
    async with factory.begin() as db:
        for role in ("actor", "admin", "member", "viewer", "left", "revoked"):
            mid = str(uuid.uuid4())
            mids[role] = mid
            db.add(
                Member(
                    id=mid,
                    workspace_id=wid,
                    user_id=users.get(role, users["member"]),
                    role=role if role in {"admin", "member", "viewer"} else "member",
                    participation_note="Original note",
                    left_at=utcnow() if role == "left" else None,
                    revoked_at=utcnow() if role == "revoked" else None,
                )
            )
        for uid in users.values():
            user = await db.get(User, uid)
            assert user is not None
            user.email = uid + "@private.example.test"
    invite = await _invite(factory, settings, owner.user_id, wid, max_uses=10)
    foreign_invite = await _invite(factory, settings, foreign_owner, foreign)
    return SimpleNamespace(
        app=app,
        factory=factory,
        settings=settings,
        owner=owner,
        peer=peer,
        wid=wid,
        foreign=foreign,
        mids=mids,
        users=users,
        invite=invite,
        foreign_invite=foreign_invite,
    )


async def _policy_snapshot(world: Any) -> dict[str, list[dict[str, Any]]]:
    from sqlalchemy import Table, select

    from agents_collective.models import (
        Agent,
        AgentTaskGrant,
        AgentWorkspace,
        Audit,
        ConsoleSession,
        Event,
        Invite,
        InviteRedemption,
        JoinPending,
    )

    result = {}
    async with world.factory() as db:
        for model in (
            Workspace,
            Member,
            Agent,
            AgentWorkspace,
            AgentTaskGrant,
            Invite,
            InviteRedemption,
            Event,
            ConsoleSession,
            JoinPending,
            Audit,
        ):
            table = cast(Table, model.__table__)
            rows = (await db.execute(select(table).order_by(*table.primary_key.columns))).mappings()
            result[table.name] = [dict(row) for row in rows]
    return result


def _unchanged_policy(
    before: dict[str, Any],
    after: dict[str, Any],
    refusal: tuple[str, str, str | None] | None = None,
) -> None:
    for table in before:
        if table != "ac_audit":
            assert before[table] == after[table], table
    old = {row["id"]: row for row in before["ac_audit"]}
    new = {row["id"]: row for row in after["ac_audit"]}
    assert all(new.get(key) == row for key, row in old.items())
    added = [row for key, row in new.items() if key not in old]
    if refusal is None:
        for row in added:
            assert row["outcome"] in {"denied", "failed", "no_change", "replay"} or (
                row["outcome"] == "success"
                and row["action"]
                in {
                    "workspace.get",
                    "workspace.list",
                    "invite.list",
                    "member.list",
                    "join.staged",
                    "invite.selected",
                    "invite.previewed",
                    "join.cancelled",
                    "join.page",
                }
            )
            assert row["actor_agent"] is None and row["ip_net"] is None
            assert row["detail"] is None or set(row["detail"]) == {"reason"}
    else:
        operation, reason, actor = refusal
        assert len(added) == 1
        row = added[0]
        assert row["action"] == operation + ".refused"
        assert row["actor_user"] == actor
        assert row["detail"] == {"reason": reason}
        assert row["target"] is None and row["actor_agent"] is None and row["ip_net"] is None


async def _policy_actor(world: Any, role: str, state: str = "active") -> Any:
    principal = world.owner if role == "owner" else world.peer
    async with world.factory.begin() as db:
        if role != "owner":
            row = await db.get(Member, world.mids["actor"])
            assert row is not None
            row.role = role
            row.left_at = utcnow() if state == "left" else None
            row.revoked_at = utcnow() if state == "revoked" else None
        workspace = await db.get(Workspace, world.wid)
        assert workspace is not None
        workspace.state = state if state in {"archived", "deleting"} else "active"
    return principal


def _policy_request(
    world: Any,
    operation: str,
    actor: Any,
    *,
    state: str = "active",
    target: str = "member",
    new_role: str = "viewer",
    confirmation: str = "",
) -> tuple[str, dict[str, Any]]:
    foreign = state == "foreign"
    wid = world.foreign if foreign else world.wid
    mid = world.mids["foreign"] if foreign else world.mids[target]
    own = world.mids["owner"] if actor.user_id == world.owner.user_id else world.mids["actor"]
    invite = world.foreign_invite if foreign else world.invite
    paths: dict[str, tuple[str, dict[str, Any]]] = {
        "workspace_create": (
            "/console/api/workspaces",
            {"name": "New policy workspace", "brief": "Shared"},
        ),
        "invite_create": (
            f"/console/api/workspaces/{wid}/invites",
            {"role": "member", "max_uses": 3, "expiry_days": 7},
        ),
        "invite_revoke": (f"/console/api/workspaces/{wid}/invites/{invite['id']}/revoke", {}),
        "member_note": (
            f"/console/api/workspaces/{wid}/members/me/note",
            {"note": "Updated own note"},
        ),
        "member_set_role": (
            f"/console/api/workspaces/{wid}/members/{mid}/role",
            {"role": new_role},
        ),
        "member_revoke": (f"/console/api/workspaces/{wid}/members/{mid}/revoke", {}),
        "workspace_leave": (f"/console/api/workspaces/{wid}/leave", {"expected_member_id": own}),
        "workspace_transfer_owner": (
            f"/console/api/workspaces/{wid}/transfer-owner",
            {"member_id": mid, "confirmed": True},
        ),
        "invite_select": ("/join", {"code": invite["code"]}),
        "invite_redeem": (
            "/join/accept",
            {"confirmation": confirmation, "note": "Joined explicitly"},
        ),
        "join_cancel": ("/join/cancel", {}),
    }
    path, fields = paths[operation]
    return path, {"csrf_token": actor.csrf_token, **fields}


async def _policy_post(
    world: Any, client: Any, path: str, body: dict[str, Any], *, native: bool = False
) -> Any:
    from agents_collective.security.rate_limit import Limiter

    world.app.state.workspace_limiter = Limiter()
    headers = {"Origin": world.settings.public_base_url, "Accept": "application/json"}
    if native:
        fields = {key: "true" if value is True else str(value) for key, value in body.items()}
        # Native nonsecret mutations use ordinary 303; invite create still requires JSON Accept.
        if not path.endswith("/invites"):
            headers["Accept"] = "text/html"
        return await client.post(path, data=fields, headers=headers)
    return await client.post(path, json=body, headers=headers)


_READ_SURFACES = (
    "workspace_get_json",
    "workspace_get_html",
    "invite_list_html",
    "member_list_json",
    "member_list_html",
)
_READ_CASES = [
    (
        surface,
        role,
        state,
        403 if surface == "invite_list_html" and role in {"member", "viewer"} else 200,
    )
    for surface in _READ_SURFACES
    for state in ("active", "archived")
    for role in ("owner", "admin", "member", "viewer")
] + [
    (surface, "member" if state in {"left", "revoked"} else "owner", state, 404)
    for surface in _READ_SURFACES
    for state in ("left", "revoked", "foreign", "deleting")
]


@pytest.mark.parametrize("surface,role,state,expected", _READ_CASES)
async def test_mounted_policy_read_aliases(
    workspace_app: Any, surface: str, role: str, state: str, expected: int
) -> None:
    import httpx

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    actor = await _policy_actor(world, role, state)
    wid = world.foreign if state == "foreign" else world.wid
    paths = {
        "workspace_get_json": f"/console/api/workspaces/{wid}",
        "workspace_get_html": f"/console/workspaces/{wid}",
        "invite_list_html": f"/console/workspaces/{wid}/invites",
        "member_list_json": f"/console/api/workspaces/{wid}/members",
        "member_list_html": f"/console/workspaces/{wid}/members",
    }
    before = await _policy_snapshot(world)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", actor.credential)
        response = await client.get(paths[surface])
    assert response.status_code == expected
    operation = surface.rsplit("_", 1)[0]
    refusal = (
        None
        if expected == 200 or operation == "workspace_get"
        else (
            operation,
            "forbidden_role" if expected == 403 else "workspace_not_found",
            actor.user_id,
        )
    )
    _unchanged_policy(before, await _policy_snapshot(world), refusal)
    for private in (
        *world.users.values(),
        *(uid + "@private.example.test" for uid in world.users.values()),
        world.foreign,
        world.mids["foreign"],
        world.foreign_invite["id"],
        world.invite["code"],
        world.invite["link"],
    ):
        assert private not in response.text
    for invite in before["ac_invites"]:
        for key in ("token_hash", "code_hmac", "token_prefix"):
            assert invite[key] not in response.text
    if expected == 200 and surface == "member_list_json":
        payload = response.json()
        assert set(payload) == {"items", "self_member_id", "untrusted_fields"}
        assert payload["self_member_id"] == world.mids["owner" if role == "owner" else "actor"]
        assert payload["untrusted_fields"] == [
            f"/items/{i}/{key}"
            for i in range(len(payload["items"]))
            for key in ("label", "participation_note")
        ]
        assert {item["id"] for item in payload["items"]} == {
            mid for key, mid in world.mids.items() if key not in {"foreign", "left", "revoked"}
        }
        for item in payload["items"]:
            assert set(item) == {
                "id",
                "role",
                "label",
                "participation_note",
                "joined_at",
                "secret_scan",
                "untrusted_fields",
            }
            assert item["untrusted_fields"] == ["/label", "/participation_note"]
    elif expected == 200 and surface == "workspace_get_json":
        assert set(response.json()) == {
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
        assert response.json()["untrusted_fields"] == ["/name", "/brief"]
        assert response.json()["role"] == role


_MUTATION_ROLES = {
    "workspace_create": ("owner", "admin", "member", "viewer"),
    "invite_create": ("owner", "admin"),
    "invite_revoke": ("owner", "admin"),
    "member_note": ("owner", "admin", "member", "viewer"),
    "member_set_role": ("owner", "admin"),
    "member_revoke": ("owner", "admin"),
    "workspace_leave": ("admin", "member", "viewer"),
    "workspace_transfer_owner": ("owner",),
}
_MUTATION_CASES = (
    [
        (op, role, "active", "member", "viewer", 200 if role in allowed else 403, False)
        for op, allowed in _MUTATION_ROLES.items()
        for role in ("owner", "admin", "member", "viewer")
    ]
    + [
        (
            op,
            "member" if state in {"left", "revoked"} else "owner",
            state,
            "member",
            "viewer",
            200
            if op == "workspace_create" or (op == "workspace_leave" and state == "left")
            else 404,
            False,
        )
        for op in _MUTATION_ROLES
        for state in ("left", "revoked", "foreign", "archived", "deleting")
    ]
    + [
        (
            op,
            "owner" if op != "workspace_leave" else "member",
            "active",
            "member",
            "viewer",
            200,
            True,
        )
        for op in _MUTATION_ROLES
    ]
    + [
        (op, actor, "active", target, new_role, status, False)
        for op in ("member_set_role", "member_revoke")
        for actor, target, new_role, status in (
            ("owner", "admin", "member", 200),
            ("owner", "viewer", "admin", 200),
            ("admin", "viewer", "member", 200),
            ("admin", "admin", "member", 403),
            ("admin", "member", "admin", 403 if op == "member_set_role" else 200),
            ("owner", "owner", "member", 403),
            ("admin", "owner", "member", 403),
            ("admin", "actor", "member", 403),
            ("owner", "foreign", "member", 404),
            ("admin", "foreign", "member", 404),
            ("owner", "left", "member", 404),
            ("owner", "revoked", "member", 404 if op == "member_set_role" else 200),
        )
    ]
    + [
        ("workspace_transfer_owner", "owner", "active", target, "viewer", 200, False)
        for target in ("admin", "viewer")
    ]
)


@pytest.mark.parametrize("operation,role,state,target,new_role,expected,native", _MUTATION_CASES)
async def test_mounted_policy_mutations(  # noqa: PLR0915 (policy and durable state)
    workspace_app: Any,
    operation: str,
    role: str,
    state: str,
    target: str,
    new_role: str,
    expected: int,
    native: bool,
) -> None:
    import httpx

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    actor = await _policy_actor(world, role, state)
    path, body = _policy_request(
        world, operation, actor, state=state, target=target, new_role=new_role
    )
    before = await _policy_snapshot(world)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", actor.credential)
        response = await _policy_post(world, client, path, body, native=native)
        status = (
            (
                303
                if native and operation != "invite_create"
                else 201
                if operation in {"workspace_create", "invite_create"}
                else 200
            )
            if expected == 200
            else expected
        )
        assert response.status_code == status, (operation, role, state, target, response.text)
        after = await _policy_snapshot(world)
        if expected != 200:
            refusal = (
                None
                if operation == "workspace_create"
                else (
                    operation,
                    "forbidden_role" if expected == 403 else "workspace_not_found",
                    actor.user_id,
                )
            )
            _unchanged_policy(before, after, refusal)
            return
        no_op = (operation == "workspace_leave" and state == "left") or (
            operation == "member_revoke" and target == "revoked"
        )
        if no_op:
            _unchanged_policy(before, after)
            return
        event_kind = {
            "workspace_create": "workspace.created",
            "invite_create": "invite.created",
            "invite_revoke": "invite.revoked",
            "member_note": "member.note_changed",
            "member_set_role": "member.role_changed",
            "member_revoke": "member.revoked",
            "workspace_leave": "member.left",
            "workspace_transfer_owner": "workspace.owner_transferred",
        }[operation]
        assert len(after["ac_events"]) == len(before["ac_events"]) + 1
        assert len(after["ac_audit"]) == len(before["ac_audit"]) + 1
        assert after["ac_events"][-1]["kind"] == event_kind
        assert after["ac_console_sessions"] == before["ac_console_sessions"]
        own = world.mids["owner" if role == "owner" else "actor"]
        rows = {row["id"]: row for row in after["ac_members"]}
        if operation == "workspace_create":
            assert len(after["ac_workspaces"]) == len(before["ac_workspaces"]) + 1
            new_w = next(
                row for row in after["ac_workspaces"] if row["id"] not in {world.wid, world.foreign}
            )
            assert new_w["owner_user_id"] == actor.user_id
            assert (
                len(
                    [
                        row
                        for row in rows.values()
                        if row["workspace_id"] == new_w["id"] and row["role"] == "owner"
                    ]
                )
                == 1
            )
        elif operation == "invite_create":
            assert len(after["ac_invites"]) == len(before["ac_invites"]) + 1
            assert set(response.json()) == {
                "id",
                "role",
                "max_uses",
                "uses",
                "expires_at",
                "revoked_at",
                "created_at",
                "state",
                "link",
                "code",
            }
        elif operation == "invite_revoke":
            assert (
                next(row for row in after["ac_invites"] if row["id"] == world.invite["id"])[
                    "revoked_at"
                ]
                is not None
            )
        elif operation == "member_note":
            assert rows[own]["participation_note"] == body["note"]
            assert rows[world.mids["member"]]["participation_note"] == "Original note"
        elif operation == "member_set_role":
            assert rows[world.mids[target]]["role"] == new_role
        elif operation == "member_revoke":
            assert rows[world.mids[target]]["revoked_at"] is not None
        elif operation == "workspace_leave":
            assert rows[own]["left_at"] is not None
        else:
            assert (
                next(row for row in after["ac_workspaces"] if row["id"] == world.wid)[
                    "owner_user_id"
                ]
                == world.users[target]
            )
            assert rows[own]["role"] == "admin" and rows[world.mids[target]]["role"] == "owner"
            assert (
                len(
                    [
                        row
                        for row in rows.values()
                        if row["workspace_id"] == world.wid
                        and row["role"] == "owner"
                        and row["left_at"] is None
                        and row["revoked_at"] is None
                    ]
                )
                == 1
            )
        if operation in {"invite_revoke", "member_revoke", "workspace_leave"}:
            replay = await _policy_post(world, client, path, body, native=native)
            assert replay.status_code == status
            _unchanged_policy(after, await _policy_snapshot(world))


@pytest.mark.parametrize("wire", ["json", "html"])
@pytest.mark.parametrize(
    "role,state",
    [
        (role, state)
        for role in ("owner", "admin", "member", "viewer")
        for state in ("active", "archived")
    ]
    + [("member", state) for state in ("left", "revoked", "deleting")],
)
async def test_mounted_workspace_list_filters_existing_foreign_and_terminal_memberships(
    workspace_app: Any, wire: str, role: str, state: str
) -> None:
    import httpx

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    actor = await _policy_actor(world, role, state)
    before = await _policy_snapshot(world)
    path = "/console/api/workspaces" if wire == "json" else "/console/workspaces"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", actor.credential)
        response = await client.get(path)
    assert response.status_code == 200
    visible = state in {"active", "archived"}
    if wire == "json":
        page = response.json()
        assert set(page) == {"items", "next_cursor", "untrusted_fields"}
        assert [item["id"] for item in page["items"]] == ([world.wid] if visible else [])
        assert page["untrusted_fields"] == (["/items/0/name"] if visible else [])
        for item in page["items"]:
            assert set(item) == {"id", "name", "state", "role", "secret_scan", "created_at"}
            assert item["role"] == role
    else:
        assert (f"href='/console/workspaces/{world.wid}'" in response.text) == visible
    for private in (
        *world.users.values(),
        world.foreign,
        world.mids["foreign"],
        world.foreign_invite["id"],
    ):
        assert private not in response.text
    _unchanged_policy(before, await _policy_snapshot(world))


@pytest.mark.parametrize("actor_role", ["owner", "admin"])
async def test_mounted_invite_revoke_rejects_existing_foreign_invite(
    workspace_app: Any, actor_role: str
) -> None:
    import httpx

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    actor = await _policy_actor(world, actor_role)
    path = f"/console/api/workspaces/{world.wid}/invites/{world.foreign_invite['id']}/revoke"
    before = await _policy_snapshot(world)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", actor.credential)
        response = await _policy_post(world, client, path, {"csrf_token": actor.csrf_token})
    assert response.status_code == 404
    _unchanged_policy(
        before,
        await _policy_snapshot(world),
        ("invite_revoke", "workspace_not_found", actor.user_id),
    )


@pytest.mark.parametrize(
    "fault,status,reason",
    [
        ("self", 404, "workspace_not_found"),
        ("foreign", 404, "workspace_not_found"),
        ("left", 404, "workspace_not_found"),
        ("revoked", 404, "workspace_not_found"),
        ("disabled", 404, "workspace_not_found"),
        ("unadmitted", 404, "workspace_not_found"),
        ("quota", 409, "quota_exceeded"),
        ("unconfirmed", 422, "validation_failed"),
    ],
)
async def test_mounted_owner_transfer_target_eligibility_keeps_all_state(
    workspace_app: Any, fault: str, status: int, reason: str
) -> None:
    import httpx
    from sqlalchemy import select

    from agents_collective.models import Identity, User
    from tests_collective.test_invites import _workspace

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    target = (
        "owner"
        if fault == "self"
        else fault
        if fault in {"foreign", "left", "revoked"}
        else "member"
    )
    if fault == "quota":
        await _workspace(world.factory, world.settings, world.users["member"])
        world.settings = world.settings.model_copy(update={"max_owned_workspaces": 1})
        world.app.state.settings = world.settings
    elif fault in {"disabled", "unadmitted"}:
        async with world.factory.begin() as db:
            if fault == "disabled":
                user = await db.get(User, world.users["member"])
                assert user is not None
                user.disabled_at = utcnow()
            else:
                identity = (
                    await db.scalars(
                        select(Identity).where(Identity.user_id == world.users["member"])
                    )
                ).one()
                identity.provider = "other"
    path, body = _policy_request(world, "workspace_transfer_owner", world.owner, target=target)
    if fault == "unconfirmed":
        body["confirmed"] = False
    before = await _policy_snapshot(world)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", world.owner.credential)
        response = await _policy_post(world, client, path, body)
    assert response.status_code == status
    _unchanged_policy(
        before,
        await _policy_snapshot(world),
        ("workspace_transfer_owner", reason, world.owner.user_id),
    )


async def test_mounted_workspace_create_quota_and_note_self_scope(workspace_app: Any) -> None:
    import httpx

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    world.app.state.settings = world.settings.model_copy(update={"max_owned_workspaces": 1})
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", world.owner.credential)
        path, body = _policy_request(world, "workspace_create", world.owner)
        before = await _policy_snapshot(world)
        response = await _policy_post(world, client, path, body)
        assert response.status_code == 409
        _unchanged_policy(before, await _policy_snapshot(world))
        path, body = _policy_request(world, "member_note", world.owner)
        body["member_id"] = world.mids["member"]
        before = await _policy_snapshot(world)
        response = await _policy_post(world, client, path, body)
        assert response.status_code == 422
        _unchanged_policy(
            before,
            await _policy_snapshot(world),
            ("member_note", "validation_failed", world.owner.user_id),
        )


@pytest.mark.parametrize("target", ["foreign", "member", "revoked", "unknown"])
async def test_mounted_leave_never_substitutes_another_membership(
    workspace_app: Any, target: str
) -> None:
    import uuid

    import httpx

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    path, body = _policy_request(world, "workspace_leave", world.peer)
    body["expected_member_id"] = str(uuid.uuid4()) if target == "unknown" else world.mids[target]
    before = await _policy_snapshot(world)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", world.peer.credential)
        response = await _policy_post(world, client, path, body)
    assert response.status_code == 404
    _unchanged_policy(
        before,
        await _policy_snapshot(world),
        ("workspace_leave", "workspace_not_found", world.peer.user_id),
    )


@pytest.mark.parametrize("role", ["owner", "admin", "member", "viewer"])
@pytest.mark.parametrize("state", ["active", "archived", "deleting", "left", "revoked", "foreign"])
async def test_agent_grant_membership_policy_matrix(
    agent_world: Any, role: str, state: str
) -> None:
    from sqlalchemy import update

    w = agent_world
    async with w.h.factory.begin() as db:
        await db.execute(
            update(Member)
            .where(Member.id == w.mid)
            .values(
                role=role,
                left_at=utcnow() if state == "left" else None,
                revoked_at=utcnow() if state == "revoked" else None,
            )
        )
        if state in {"archived", "deleting"}:
            await db.execute(update(Workspace).where(Workspace.id == w.wid).values(state=state))
        if state == "foreign":
            from tests_collective.test_invites import _user, _workspace
    if state == "foreign":
        foreign_owner = await _user(w.h.factory, w.h.settings)
        w.wid = await _workspace(w.h.factory, w.h.settings, foreign_owner)
    result = await grant(w)
    assert result.status_code == (200 if state == "active" else 404), result.text

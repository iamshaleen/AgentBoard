"""Real storage boundaries for staged invitations; no HTTP hash-as-proof fixtures."""

from __future__ import annotations

# ruff: noqa: PLR2004 (contract values in assertions)
import asyncio
import json
import uuid
from collections.abc import Sequence
from typing import Any, cast

import pytest
from sqlalchemy import func, select, update

from agents_collective.auth.sessions import (
    issue_session,
    resolve_user,
    selection_from_session,
    stage_session_join,
    verify_console_session_in_transaction,
)
from agents_collective.errors import InviteInvalid, ValidationFailed
from agents_collective.models import Audit, Event, Invite, InviteRedemption, Member, Workspace
from agents_collective.services import invite_service as invites
from agents_collective.services import member_service as members
from agents_collective.services import workspace_service
from agents_collective.services.authz import HumanActor


async def _workspace(factory: Any, settings: Any, owner: str) -> str:
    async with factory() as db:
        return cast(
            str,
            (
                await workspace_service.create(
                    db, HumanActor(owner), settings, "Invited group", "Shared work"
                )
            )["id"],
        )


async def _invite(
    factory: Any, settings: Any, owner: str, wid: str, **kwargs: Any
) -> dict[str, Any]:
    async with factory() as db:
        return await invites.create(db, HumanActor(owner), settings, wid, **kwargs)


async def _selection(
    factory: Any, settings: Any, user: str, *, link: str | None = None, code: str | None = None
) -> Any:
    principal = await issue_session(factory, settings, user)
    async with factory.begin() as db:
        fresh, row = await verify_console_session_in_transaction(db, settings, principal.credential)
        await stage_session_join(db, settings, fresh, row, raw_link=link, raw_code=code)
        return selection_from_session(settings, fresh, row)


async def _preview(
    factory: Any, settings: Any, user: str, selected: Any
) -> tuple[dict[str, Any], str]:
    async with factory.begin() as db:
        return await invites.preview(db, HumanActor(user), settings, selected)


async def _redeem(
    factory: Any, settings: Any, user: str, selected: Any, tag: str, note: str = ""
) -> dict[str, Any]:
    async with factory() as db:
        result = await invites.redeem(db, HumanActor(user), settings, selected, tag, note)
        if db.in_transaction():
            await db.commit()
        return result


async def _user(factory: Any, settings: Any) -> str:
    user = await resolve_user(
        factory,
        settings,
        {
            "issuer": settings.supabase_url + "/auth/v1",
            "id": str(uuid.uuid4()),
            "email": None,
            "display_name": "Another human",
        },
    )
    return user.id


@pytest.mark.parametrize(
    "raw,normalized", [(" o1234-56789 ", "0123456789"), ("IL23456789", "1123456789")]
)
def test_code_normalization(raw: str, normalized: str) -> None:
    assert invites.normalize_code(raw) == normalized


@pytest.mark.parametrize(
    "raw",
    [
        "U123456789",
        "12345 67890",
        "1234-567890",
        "123456789",
        "12345678901",
        "é123456789",
        "x" * 65,
    ],
)
def test_invalid_codes(raw: str) -> None:
    with pytest.raises(InviteInvalid):
        invites.normalize_code(raw)


async def test_secrets_code_link_same_selection_and_projection(key_store: Any) -> None:
    from agents_collective.api.schemas import InviteCreateOut, InvitePage, InvitePreview

    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    made = await _invite(factory, settings, owner, wid)
    assert InviteCreateOut.model_validate(made)
    raw = made["link"].rsplit("/", 1)[1]
    async with factory() as db:
        canonical = await invites.resolve_raw_link(db, settings, raw)
        assert await invites.resolve_raw_code(db, settings, made["code"].lower()) == canonical
        row = await db.get(Invite, made["id"])
        assert row is not None
        assert raw not in str(row.__dict__) and made["code"] not in str(row.__dict__)
        for value in (canonical, row.code_hmac):
            with pytest.raises(InviteInvalid):
                await invites.resolve_raw_link(db, settings, value)
            with pytest.raises(InviteInvalid):
                await invites.resolve_raw_code(db, settings, value)
        page = await invites.list_for_workspace(db, HumanActor(owner), settings, wid)
        assert InvitePage.model_validate(page)
        assert "link" not in json.dumps(page) and "token" not in json.dumps(page)
    selected = await _selection(factory, settings, guest, code=made["code"])
    del raw, made
    preview, tag = await _preview(factory, settings, guest, selected)
    assert InvitePreview.model_validate(preview)
    assert selected._token_hash == canonical
    assert owner not in json.dumps(preview) and guest not in json.dumps(preview)
    assert canonical not in tag and canonical not in repr(selected)
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(InviteRedemption)) == 0
        assert await db.scalar(select(func.count()).select_from(Member)) == 1
    result = await _redeem(factory, settings, guest, selected, tag, "I will help")
    assert result["changed"] and not result["already_member"]


async def test_replay_history_and_exact_leave_does_not_leave_new_membership(key_store: Any) -> None:
    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    made = await _invite(factory, settings, owner, wid)
    selected = await _selection(factory, settings, guest, code=made["code"])
    _, tag = await _preview(factory, settings, guest, selected)
    first = await _redeem(factory, settings, guest, selected, tag, "original")
    async with factory() as db:
        await invites.revoke(db, HumanActor(owner), wid, made["id"])
    replay = await _redeem(factory, settings, guest, selected, tag, "replacement")
    assert replay == {**first, "changed": False, "already_member": True}
    async with factory() as db:
        await members.leave(db, HumanActor(guest), wid, first["member_id"])
    with pytest.raises(InviteInvalid):
        await _redeem(factory, settings, guest, selected, tag)
    new = await _invite(factory, settings, owner, wid)
    second_selection = await _selection(factory, settings, guest, code=new["code"])
    _, second_tag = await _preview(factory, settings, guest, second_selection)
    second = await _redeem(factory, settings, guest, second_selection, second_tag)
    assert first["member_id"] != second["member_id"]
    async with factory.begin() as db:
        old_post = await members.leave(db, HumanActor(guest), wid, first["member_id"])
        assert old_post == {"member_id": first["member_id"], "changed": False}
        current = await db.get(Member, second["member_id"])
        assert current is not None and current.left_at is None
        assert await db.scalar(select(func.count()).select_from(InviteRedemption)) == 2
        assert (
            await db.scalar(
                select(func.count()).select_from(Event).where(Event.kind == "member.left")
            )
            == 1
        )
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action == "member.left")
            )
            == 1
        )
    with pytest.raises(InviteInvalid):
        await _redeem(factory, settings, guest, selected, tag)


async def test_confirmation_is_bound_to_preview_and_member_note_scans_raw(key_store: Any) -> None:
    from agents_collective.errors import SecretDetected

    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    made = await _invite(factory, settings, owner, wid)
    selected = await _selection(factory, settings, guest, code=made["code"])
    _, tag = await _preview(factory, settings, guest, selected)
    with pytest.raises(SecretDetected):
        await _redeem(factory, settings, guest, selected, tag, "sk-" + "a" * 20 + "\u0301")
    async with factory.begin() as db:
        await db.execute(update(Workspace).where(Workspace.id == wid).values(brief_version=2))
    with pytest.raises(InviteInvalid):
        await _redeem(factory, settings, guest, selected, tag)
    async with factory() as db:
        assert (await db.get(Invite, made["id"])).uses == 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("role", "owner"),
        ("role", "admin"),
        ("max_uses", True),
        ("max_uses", 0),
        ("max_uses", 51),
        ("expiry_days", 31),
        ("expiry_days", False),
    ],
)
async def test_creation_rejects_invalid_domain_without_effect(
    key_store: Any, field: str, value: Any
) -> None:
    factory, settings, owner, _ = key_store
    wid = await _workspace(factory, settings, owner)
    with pytest.raises(ValidationFailed):
        await _invite(factory, settings, owner, wid, **{field: value})
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Invite)) == 0


@pytest.mark.parametrize("fault_model", [Member, InviteRedemption, Audit, Event])
async def test_accept_flush_fault_rolls_back_use_member_redemption_and_event(
    key_store: Any, fault_model: Any, monkeypatch: Any
) -> None:
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    made = await _invite(factory, settings, owner, wid)
    selected = await _selection(factory, settings, guest, code=made["code"])
    _, tag = await _preview(factory, settings, guest, selected)

    before = await _storage_snapshot(factory)

    def fail(session: Any, *_: Any) -> None:
        if any(isinstance(item, fault_model) for item in session.new):
            raise RuntimeError("synthetic flush fault")

    event.listen(Session, "before_flush", fail)
    try:
        with pytest.raises(RuntimeError, match="synthetic flush fault"):
            await _redeem(factory, settings, guest, selected, tag)
    finally:
        event.remove(Session, "before_flush", fail)
    assert await _storage_snapshot(factory) == before
    async with factory() as db:
        assert (await db.get(Invite, made["id"])).uses == 0
        assert await db.scalar(select(func.count()).select_from(Member)) == 1
        assert await db.scalar(select(func.count()).select_from(InviteRedemption)) == 0
        assert (
            await db.scalar(
                select(func.count()).select_from(Event).where(Event.kind == "member.joined")
            )
            == 0
        )


@pytest.mark.parametrize("one_use", [True, False])
@pytest.mark.parametrize("first_actor", [0, 1])
async def test_independent_connections_serialize_last_use_or_final_member_slot(
    key_store: Any, one_use: bool, first_actor: int
) -> None:
    factory, settings, owner, guest = key_store
    third = await _user(factory, settings)
    if not one_use:
        settings = settings.model_copy(update={"max_members_per_workspace": 2})
    wid = await _workspace(factory, settings, owner)
    first = await _invite(factory, settings, owner, wid)
    second = first if one_use else await _invite(factory, settings, owner, wid)
    a = await _selection(factory, settings, guest, code=first["code"])
    b = await _selection(factory, settings, third, code=second["code"])
    _, ta = await _preview(factory, settings, guest, a)
    _, tb = await _preview(factory, settings, third, b)
    before = await _storage_snapshot(factory)

    async def accept_a(db: Any) -> Any:
        return await invites.redeem(db, HumanActor(guest), settings, a, ta)

    async def accept_b(db: Any) -> Any:
        return await invites.redeem(db, HumanActor(third), settings, b, tb)

    work = (accept_a, accept_b)
    results, wait = await _ordered_storage_calls(factory, work[first_actor], work[1 - first_actor])
    assert wait in {"BEGIN IMMEDIATE", "ac_workspaces"}
    assert isinstance(results[0], dict) and isinstance(results[1], InviteInvalid)
    assert sum(isinstance(result, dict) for result in results) == 1
    assert sum(isinstance(result, InviteInvalid) for result in results) == 1
    async with factory() as db:
        assert await db.scalar(select(func.sum(Invite.uses))) == 1
        assert await db.scalar(select(func.count()).select_from(Member)) == 2
        assert await db.scalar(select(func.count()).select_from(InviteRedemption)) == 1
        winner = (guest, third)[first_actor]
        assert (await db.scalars(select(InviteRedemption.user_id))).one() == winner
    after = await _storage_snapshot(factory)
    assert len(after["ac_events"]) == len(before["ac_events"]) + 1
    assert after["ac_events"][-1]["kind"] == "member.joined"
    added = [
        row
        for row in after["ac_audit"]
        if row["id"] not in {old["id"] for old in before["ac_audit"]}
    ]
    assert len(added) == 1 and added[0]["action"] == "invite.accepted"
    assert added[0]["actor_user"] == winner
    if not one_use:
        counts = {row["id"]: row["uses"] for row in after["ac_invites"]}
        assert first["id"] != second["id"]
        assert counts[(first, second)[first_actor]["id"]] == 1
        assert counts[(first, second)[1 - first_actor]["id"]] == 0


async def test_existing_member_new_invite_no_use_or_redemption_and_terminal_replay(
    key_store: Any,
) -> None:
    from datetime import timedelta

    from agents_collective.db import utcnow

    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    first = await _invite(factory, settings, owner, wid)
    selection = await _selection(factory, settings, guest, code=first["code"])
    _, tag = await _preview(factory, settings, guest, selection)
    joined = await _redeem(factory, settings, guest, selection, tag, "keep")
    second = await _invite(factory, settings, owner, wid, role="viewer")
    other = await _selection(factory, settings, guest, code=second["code"])
    _, other_tag = await _preview(factory, settings, guest, other)
    result = await _redeem(factory, settings, guest, other, other_tag, "do not replace")
    assert result["member_id"] == joined["member_id"] and not result["changed"]
    async with factory.begin() as db:
        assert (await db.get(Invite, second["id"])).uses == 0
        row = await db.get(Invite, first["id"])
        row.expires_at = utcnow() - timedelta(seconds=1)
    # Completed own admission replays despite expiry/exhaustion; preview cannot.
    assert not (await _redeem(factory, settings, guest, selection, tag))["changed"]
    with pytest.raises(InviteInvalid):
        await _preview(factory, settings, guest, selection)
    async with factory() as db:
        assert (await db.get(Member, joined["member_id"])).participation_note == "keep"
        assert await db.scalar(select(func.count()).select_from(InviteRedemption)) == 1


async def test_prefix_collision_retries_in_savepoint_without_losing_transaction(
    key_store: Any, monkeypatch: Any
) -> None:
    from agents_collective.security.tokens import GeneratedToken, generate_token, hash_token

    factory, settings, owner, _ = key_store
    wid = await _workspace(factory, settings, owner)
    first = await _invite(factory, settings, owner, wid)
    async with factory() as db:
        row = await db.get(Invite, first["id"])
        prefix = row.token_prefix
    fresh = generate_token("aci", pepper=settings.token_pepper.get_secret_value())
    raw = "aci_" + prefix + "_" + fresh.full_key[-43:]
    collision = GeneratedToken(
        raw, prefix, hash_token(raw, pepper=settings.token_pepper.get_secret_value())
    )
    generated = iter([collision, fresh])
    monkeypatch.setattr(invites, "generate_token", lambda *args, **kwargs: next(generated))
    result = await _invite(factory, settings, owner, wid)
    assert result["id"] != first["id"]
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Invite)) == 2


async def test_invite_cursor_bound_to_actor_workspace_and_limit(key_store: Any) -> None:
    from agents_collective.errors import InvalidCursor

    factory, settings, owner, _ = key_store
    wid, other = (
        await _workspace(factory, settings, owner),
        await _workspace(factory, settings, owner),
    )
    for _ in range(2):
        await _invite(factory, settings, owner, wid)
    async with factory() as db:
        page = await invites.list_for_workspace(db, HumanActor(owner), settings, wid, limit=1)
        cursor = page["next_cursor"]
        assert cursor is not None
        next_page = await invites.list_for_workspace(
            db, HumanActor(owner), settings, wid, limit=1, cursor=cursor
        )
        assert next_page["items"][0]["id"] != page["items"][0]["id"]
        for workspace, limit in [(other, 1), (wid, 2)]:
            with pytest.raises(InvalidCursor):
                await invites.list_for_workspace(
                    db, HumanActor(owner), settings, workspace, limit=limit, cursor=cursor
                )


async def _storage_snapshot(factory: Any) -> dict[str, list[dict[str, Any]]]:
    """Detached full rows, always read in a fresh transaction."""
    async with factory() as db:
        return await _storage_rows(db)


async def _storage_rows(db: Any) -> dict[str, list[dict[str, Any]]]:
    from sqlalchemy import Table

    result = {}
    for model in (Workspace, Invite, Member, InviteRedemption, Audit, Event):
        table = cast(Table, model.__table__)
        rows = (await db.execute(select(table).order_by(*table.primary_key.columns))).mappings()
        result[table.name] = [dict(row) for row in rows]
    return result


async def _ordered_storage_calls(  # noqa: PLR0915 (lock observation, release and owned cleanup)
    factory: Any, first: Any, second: Any, *, before_release: Any = None
) -> tuple[Sequence[Any], str]:
    """Pause after the first real W lock; observe the second real DB wait before release."""
    from sqlalchemy import Table, event, text
    from sqlalchemy.sql import Select
    from sqlalchemy.util.concurrency import await_only

    engine = factory.kw["bind"]
    held, release, attempting = asyncio.Event(), asyncio.Event(), asyncio.Event()
    connections: dict[str, int] = {}
    pids: dict[str, int] = {}
    observed = {"wait": ""}

    def task_name() -> str:
        task = asyncio.current_task()
        return task.get_name() if task is not None else ""

    def locked_workspace(context: Any) -> bool:
        statement = getattr(context.compiled, "statement", None)
        return (
            isinstance(statement, Select)
            and statement._for_update_arg is not None
            and [cast(Table, table).name for table in statement.get_final_froms()]
            == ["ac_workspaces"]
        )

    def before_sql(
        conn: Any, _cursor: Any, statement: str, _params: Any, context: Any, _many: Any
    ) -> None:
        name = task_name()
        if name not in {"item17:first", "item17:second"}:
            return
        connections[name] = id(conn.connection.driver_connection)
        if name == "item17:second":
            if engine.dialect.name == "sqlite" and statement.strip().upper() == "BEGIN IMMEDIATE":
                observed["wait"] = "BEGIN IMMEDIATE"
                attempting.set()
            elif engine.dialect.name == "postgresql":
                compiled = getattr(context.compiled, "statement", None)
                if isinstance(compiled, Select) and compiled._for_update_arg is not None:
                    observed["wait"] = ",".join(
                        cast(Table, table).name for table in compiled.get_final_froms()
                    )
                    attempting.set()

    def after_sql(
        _conn: Any, _cursor: Any, _statement: Any, _params: Any, context: Any, _many: Any
    ) -> None:
        if task_name() == "item17:first" and not held.is_set() and locked_workspace(context):
            held.set()
            await_only(asyncio.wait_for(release.wait(), 10))

    async def call(name: str, work: Any) -> Any:
        async with factory() as db:
            await db.begin()
            await db.connection()
            if engine.dialect.name == "postgresql":
                pids[name] = int(await db.scalar(text("SELECT pg_backend_pid()")))
            result = await work(db)
            if db.in_transaction():
                await db.commit()
            return result

    event.listen(engine.sync_engine, "before_cursor_execute", before_sql)
    event.listen(engine.sync_engine, "after_cursor_execute", after_sql)
    a = b = None
    try:
        a = asyncio.create_task(call("first", first), name="item17:first")
        await asyncio.wait_for(held.wait(), 5)
        b = asyncio.create_task(call("second", second), name="item17:second")
        await asyncio.wait_for(attempting.wait(), 5)
        if engine.dialect.name == "postgresql":
            async with asyncio.timeout(5):
                async with factory() as observer:
                    while pids["first"] not in (
                        await observer.scalar(
                            text("SELECT pg_blocking_pids(:pid)"), {"pid": pids["second"]}
                        )
                    ):
                        pass
            assert pids["first"] != pids["second"]
        assert connections["item17:first"] != connections["item17:second"]
        assert not a.done() and not b.done()
        wait = observed["wait"]
        if before_release is not None:
            before_release()
        release.set()
        results = await asyncio.wait_for(asyncio.gather(a, b, return_exceptions=True), 10)
        return results, wait
    finally:
        release.set()
        for task in (a, b):
            if task is not None and not task.done():
                task.cancel()
        await asyncio.gather(*(task for task in (a, b) if task is not None), return_exceptions=True)
        event.remove(engine.sync_engine, "before_cursor_execute", before_sql)
        event.remove(engine.sync_engine, "after_cursor_execute", after_sql)


@pytest.mark.parametrize("first", ["revoke", "redeem"])
@pytest.mark.parametrize("replay", [False, True])
async def test_revoke_and_redeem_real_lock_orders(key_store: Any, first: str, replay: bool) -> None:
    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    made = await _invite(factory, settings, owner, wid)
    selected = await _selection(factory, settings, guest, code=made["code"])
    _, tag = await _preview(factory, settings, guest, selected)
    if replay:
        await _redeem(factory, settings, guest, selected, tag)
    before = await _storage_snapshot(factory)

    async def revoke(db: Any) -> Any:
        return await invites.revoke(db, HumanActor(owner), wid, made["id"])

    async def redeem(db: Any) -> Any:
        return await invites.redeem(db, HumanActor(guest), settings, selected, tag)

    work = {"revoke": revoke, "redeem": redeem}
    other = "redeem" if first == "revoke" else "revoke"
    results, wait = await _ordered_storage_calls(factory, work[first], work[other])
    assert wait in {"BEGIN IMMEDIATE", "ac_workspaces"}
    assert isinstance(results[0], dict)
    assert results[0]["changed"] == (first == "revoke" or not replay)
    if first == "revoke" and not replay:
        assert isinstance(results[1], InviteInvalid)
    else:
        assert isinstance(results[1], dict)
        assert results[1]["changed"] == (first == "redeem" or not replay)
    after = await _storage_snapshot(factory)
    admitted = first == "redeem" and not replay
    invite = next(row for row in after["ac_invites"] if row["id"] == made["id"])
    assert invite["revoked_at"] is not None and invite["uses"] == int(admitted or replay)
    assert len(after["ac_members"]) == len(before["ac_members"]) + admitted
    assert len(after["ac_invite_redemptions"]) == len(before["ac_invite_redemptions"]) + admitted
    assert [
        row["kind"]
        for row in after["ac_events"]
        if row["id"] not in {old["id"] for old in before["ac_events"]}
    ] == (["member.joined", "invite.revoked"] if admitted else ["invite.revoked"])
    new_audits = [
        row
        for row in after["ac_audit"]
        if row["id"] not in {old["id"] for old in before["ac_audit"]}
    ]
    assert sorted(row["action"] for row in new_audits) == sorted(
        ["invite.revoked", *(["invite.accepted"] if admitted else [])]
    )
    assert after["ac_workspaces"] == before["ac_workspaces"]


@pytest.mark.parametrize(
    "change,first",
    [
        ("expiry", "change"),
        ("archived", "change"),
        ("deleting", "change"),
        ("archived", "accept"),
        ("deleting", "accept"),
    ],
)
async def test_waiting_accept_rechecks_committed_workspace_and_fresh_expiry(
    key_store: Any, monkeypatch: pytest.MonkeyPatch, change: str, first: str
) -> None:
    from datetime import timedelta

    from agents_collective.db import utcnow

    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    made = await _invite(factory, settings, owner, wid)
    selected = await _selection(factory, settings, guest, code=made["code"])
    _, tag = await _preview(factory, settings, guest, selected)
    clock = [utcnow()]
    expiry = clock[0] + timedelta(seconds=30)
    assert selected._expires_at > expiry > clock[0]
    async with factory.begin() as db:
        (await db.get(Invite, made["id"])).expires_at = expiry
    monkeypatch.setattr(invites, "utcnow", lambda: clock[0])
    before = await _storage_snapshot(factory)

    async def holder(db: Any) -> None:
        workspace = await db.scalar(select(Workspace).where(Workspace.id == wid).with_for_update())
        assert workspace is not None
        if change != "expiry":
            workspace.state = change
        await db.commit()

    async def accept(db: Any) -> Any:
        return await invites.redeem(db, HumanActor(guest), settings, selected, tag)

    def advance() -> None:
        if change == "expiry":
            clock[0] = expiry

    work = {"change": holder, "accept": accept}
    other = "accept" if first == "change" else "change"
    results, wait = await _ordered_storage_calls(
        factory, work[first], work[other], before_release=advance
    )
    if first == "change":
        assert results[0] is None and isinstance(results[1], InviteInvalid)
    else:
        assert isinstance(results[0], dict) and results[0]["changed"]
        assert results[1] is None
    assert wait in {"BEGIN IMMEDIATE", "ac_workspaces"}
    after = await _storage_snapshot(factory)
    for table in ("ac_invites", "ac_members", "ac_invite_redemptions", "ac_audit", "ac_events"):
        if first == "change":
            assert after[table] == before[table], table
        elif table == "ac_invites":
            assert after[table] == [{**row, "uses": row["uses"] + 1} for row in before[table]]
        else:
            assert len(after[table]) == len(before[table]) + 1
            old = {row["id"]: row for row in before[table]}
            assert all(row == old[row["id"]] for row in after[table] if row["id"] in old)
    if first == "accept":
        assert after["ac_events"][-1]["kind"] == "member.joined"
        new_audits = [
            row
            for row in after["ac_audit"]
            if row["id"] not in {old["id"] for old in before["ac_audit"]}
        ]
        assert len(new_audits) == 1 and new_audits[0]["action"] == "invite.accepted"
    assert after["ac_workspaces"][0]["state"] == ("active" if change == "expiry" else change)


@pytest.mark.parametrize("fault", ["guard-zero", "guard-execute", "before-commit"])
async def test_guard_and_precommit_faults_rollback_all_flushed_rows(  # noqa: PLR0915
    key_store: Any, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from datetime import timedelta

    from sqlalchemy import Table, event
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql import Select, Update

    from agents_collective.db import utcnow

    factory, settings, owner, guest = key_store
    engine = factory.kw["bind"]
    wid = await _workspace(factory, settings, owner)
    made = await _invite(factory, settings, owner, wid)
    selected = await _selection(factory, settings, guest, code=made["code"])
    _, tag = await _preview(factory, settings, guest, selected)
    clock = [utcnow()]
    expiry = clock[0] + timedelta(seconds=30)
    assert selected._expires_at > expiry > clock[0]
    async with factory.begin() as db:
        (await db.get(Invite, made["id"])).expires_at = expiry
    monkeypatch.setattr(invites, "utcnow", lambda: clock[0])
    before = await _storage_snapshot(factory)
    observed = {"guard": 0, "commit": 0, "expiry_crossed": False}

    def after_sql(
        conn: Any, _cursor: Any, _sql: Any, _params: Any, context: Any, _many: Any
    ) -> None:
        statement = getattr(context.compiled, "statement", None)
        if (
            fault == "guard-zero"
            and isinstance(statement, Select)
            and [cast(Table, table).name for table in statement.get_final_froms()] == ["ac_members"]
        ):
            # The real active-member lookup follows the active-invite check, before guard time.
            clock[0] = expiry
            observed["expiry_crossed"] = True
        if isinstance(statement, Update) and cast(Table, statement.table).name == "ac_invites":
            observed["guard"] += 1
            if fault == "guard-execute":
                # Real UPDATE ran; fail its execution boundary before the caller gets its result.
                assert conn.scalar(select(Invite.uses).where(Invite.id == made["id"])) == 1
                raise RuntimeError("synthetic guard execution failure")

    def before_commit(session: Any) -> None:
        observed["commit"] += 1
        assert not session.new and not session.dirty
        assert session.scalar(select(Invite.uses).where(Invite.id == made["id"])) == 1
        assert (
            session.scalar(select(func.count()).select_from(Member))
            == len(before["ac_members"]) + 1
        )
        assert session.scalar(select(func.count()).select_from(InviteRedemption)) == 1
        assert (
            session.scalar(select(func.count()).select_from(Audit)) == len(before["ac_audit"]) + 1
        )
        assert (
            session.scalar(select(func.count()).select_from(Event)) == len(before["ac_events"]) + 1
        )
        assert (
            session.scalar(select(Event.kind).order_by(Event.id.desc()).limit(1)) == "member.joined"
        )
        raise RuntimeError("synthetic before COMMIT failure")

    # Keep the failed writer's physical connection leased, forcing the reader onto another one.
    async with engine.connect() as writer_connection:
        writer_id = id(writer_connection.sync_connection.connection.driver_connection)
        async with AsyncSession(bind=writer_connection) as db:
            event.listen(engine.sync_engine, "after_cursor_execute", after_sql)
            if fault == "before-commit":
                event.listen(db.sync_session, "before_commit", before_commit)
            try:
                if fault == "guard-zero":
                    with pytest.raises(InviteInvalid):
                        await invites.redeem(db, HumanActor(guest), settings, selected, tag)
                else:
                    with pytest.raises(RuntimeError, match="synthetic"):
                        await invites.redeem(db, HumanActor(guest), settings, selected, tag)
            finally:
                event.remove(engine.sync_engine, "after_cursor_execute", after_sql)
                if fault == "before-commit":
                    event.remove(db.sync_session, "before_commit", before_commit)
                await db.rollback()
        async with factory() as reader:
            connection = await reader.connection()
            assert id(connection.sync_connection.connection.driver_connection) != writer_id
            assert await _storage_rows(reader) == before
    assert observed["guard"] == 1
    assert observed["commit"] == int(fault == "before-commit")
    assert observed["expiry_crossed"] == (fault == "guard-zero")

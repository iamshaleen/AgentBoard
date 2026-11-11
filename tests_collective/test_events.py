from __future__ import annotations

# ruff: noqa: PLR2004
from typing import Any

import pytest
from sqlalchemy import func, select

from agents_collective.db import utcnow
from agents_collective.models import Audit, Event, Member, Workspace
from agents_collective.services.events import EventDraft, commit_with_events


async def test_event_commit_is_atomic_with_domain_and_audit(key_store: Any) -> None:
    factory, _settings, user_id, _ = key_store
    async with factory() as db:
        await db.begin()
        workspace = Workspace(id="event-workspace", name="Event", brief="", owner_user_id=user_id)
        member = Member(id="event-member", workspace_id=workspace.id, user_id=user_id, role="owner")
        db.add_all([workspace, member])
        await db.flush([workspace])
        db.add(
            Audit(
                id="event-audit",
                at=utcnow(),
                actor_user=user_id,
                action="workspace.created",
                target=workspace.id,
            )
        )

        import pytest
        from sqlalchemy.exc import StatementError

        with pytest.raises(StatementError):
            await commit_with_events(
                db,
                [
                    EventDraft(
                        workspace.id,
                        "workspace.created",
                        member.id,
                        None,
                        {"bad": object()},
                        "all",
                        utcnow(),
                    )
                ],
            )
        await db.rollback()
    async with factory() as db:
        for model, row_id in (
            (Workspace, workspace.id),
            (Member, member.id),
            (Audit, "event-audit"),
            (Event, None),
        ):
            statement = select(func.count()).select_from(model)
            if row_id is not None:
                statement = statement.where(model.id == row_id)
            count = await db.scalar(statement)
            assert count == 0, (model.__name__, count)


async def test_existing_serialization_fault_must_raise(key_store: Any) -> None:
    import pytest
    from sqlalchemy.exc import StatementError

    factory, _settings, _user, _ = key_store
    async with factory() as db:
        await db.begin()
        with pytest.raises(StatementError):
            await commit_with_events(
                db, [EventDraft("fault", "fault", None, None, {"bad": object()}, "all", utcnow())]
            )
        await db.rollback()


@pytest.mark.parametrize("stage", ["domain_flush", "event_insert", "commit"])
@pytest.mark.parametrize("form", [False, True])
async def test_route_faults_rollback_all_four_families(
    workspace_app: Any, monkeypatch: Any, caplog: Any, stage: str, form: bool
) -> None:
    import httpx
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.ext.asyncio import AsyncSession

    from agents_collective.logging import JsonFormatter

    app, (owner, _) = workspace_app

    async def counts() -> list[int]:
        async with app.state.sessionmaker() as db:
            return [
                int(await db.scalar(select(func.count()).select_from(model)) or 0)
                for model in (Workspace, Member, Audit, Event)
            ]

    before = await counts()
    fired = False
    sensitive = "synthetic-private-name-and-brief"
    formatted_faults: list[str] = []

    def fault(*args: Any) -> None:
        nonlocal fired
        statement = str(args[2]).lower() if len(args) > 2 else ""
        if (stage == "domain_flush" and statement.startswith("insert into ac_workspaces")) or (
            stage == "event_insert" and statement.startswith("insert into ac_events")
        ):
            fired = True
            error = OperationalError(
                "synthetic SQL " + sensitive,
                {"name": sensitive, "csrf_token": owner.csrf_token, "cookie": owner.credential},
                RuntimeError("synthetic DB fault"),
            )
            import logging

            record = logging.LogRecord(
                "agents_collective",
                logging.ERROR,
                "",
                0,
                "database error",
                (),
                (type(error), error, None),
            )
            formatted_faults.append(JsonFormatter().format(record))
            raise error

    async def commit(db: AsyncSession) -> None:
        nonlocal fired
        fired = True
        raise OperationalError(
            "synthetic SQL " + sensitive,
            {"name": sensitive},
            RuntimeError("synthetic commit fault"),
        )

    event.listen(app.state.engine.sync_engine, "after_cursor_execute", fault)
    try:
        with monkeypatch.context() as patch:
            if stage == "commit":
                patch.setattr(AsyncSession, "commit", commit)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://testserver",
            ) as client:
                client.cookies.set("ac_session", owner.credential)
                values = {"name": sensitive, "brief": sensitive, "csrf_token": owner.csrf_token}
                wire: dict[str, Any] = {"data": values} if form else {"json": values}
                response = await client.post(
                    "/console/api/workspaces",
                    **wire,
                    headers={"Origin": "http://testserver"},
                )
        assert fired and response.status_code == 503
        assert "location" not in response.headers
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-request-id"]
        assert await counts() == [before[0], before[1], before[2] + 1, before[3]]
        async with app.state.sessionmaker() as db:
            failed = await db.scalar(
                select(Audit).where(Audit.action == "workspace.created", Audit.outcome == "failed")
            )
            assert failed is not None and failed.detail is None and failed.target is None
        output = response.text + "".join(
            JsonFormatter().format(record) for record in caplog.records
        )
        for value in (sensitive, owner.credential, owner.csrf_token, "synthetic SQL"):
            assert value not in output
    finally:
        event.remove(app.state.engine.sync_engine, "after_cursor_execute", fault)

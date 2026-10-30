"""Production tail ordering, with backend selection that has zero skips on PG runs."""

from __future__ import annotations

# ruff: noqa: PLR2004
import asyncio
from typing import Any

import pytest
from sqlalchemy import select, text

from agents_collective.db import utcnow
from agents_collective.models import Event
from agents_collective.services.events import EventDraft, commit_with_events


@pytest.mark.parametrize("hold_tail", [False, True])
async def test_production_event_tail_committed_prefix(  # noqa: PLR0915 (explicit transaction/state scenarios)
    isolated_auth_engine: Any, hold_tail: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from agents_collective.migrations import upgrade_to_head_async

    engine = isolated_auth_engine
    await upgrade_to_head_async(engine)
    factory = async_sessionmaker(engine)
    entered, release, attempting = asyncio.Event(), asyncio.Event(), asyncio.Event()
    pg = engine.dialect.name == "postgresql"
    pids: dict[str, int] = {}

    async def writer(label: str) -> None:
        async with factory() as db:
            await db.begin()
            real_execute, real_flush = db.execute, db.flush
            if pg:
                pids[label] = int(await db.scalar(text("select pg_backend_pid()")))

            async def execute(statement: Any, *args: Any, **kwargs: Any) -> Any:
                if "pg_advisory_xact_lock" in str(statement):
                    if label == "A" and not hold_tail:
                        entered.set()
                        await asyncio.wait_for(release.wait(), 5)
                    if label == "B":
                        attempting.set()
                return await real_execute(statement, *args, **kwargs)

            flushes = 0

            async def flush(*args: Any, **kwargs: Any) -> None:
                nonlocal flushes
                flushes += 1
                # Second flush follows acquisition in the production helper.
                if label == "A" and hold_tail and flushes == 2:
                    entered.set()
                    await asyncio.wait_for(release.wait(), 5)
                if not pg and label == "A" and not hold_tail and flushes == 1:
                    entered.set()
                    await asyncio.wait_for(release.wait(), 5)
                if not pg and label == "B":
                    attempting.set()
                await real_flush(*args, **kwargs)

            monkeypatch.setattr(db, "execute", execute)
            monkeypatch.setattr(db, "flush", flush)
            await commit_with_events(
                db, [EventDraft("ordering", label, None, None, {}, "all", utcnow())]
            )

    async def poll(after: int = 0) -> list[tuple[int, str]]:
        async with factory() as db:
            return [
                (row.id, row.kind)
                for row in (
                    await db.scalars(select(Event).where(Event.id > after).order_by(Event.id))
                ).all()
            ]

    first = asyncio.create_task(writer("A"))
    second = None
    try:
        await asyncio.wait_for(entered.wait(), 5)
        second = asyncio.create_task(writer("B"))
        if hold_tail and pg:
            await asyncio.wait_for(attempting.wait(), 5)
            # Observe the actual server wait on A, not just an unscheduled task.
            async with engine.connect() as probe:
                async with asyncio.timeout(5):
                    while True:
                        blockers = await probe.scalar(
                            text("select pg_blocking_pids(:pid)"), {"pid": pids["B"]}
                        )
                        if pids["A"] in blockers:
                            break
                        await asyncio.sleep(0.01)
            assert not second.done()
            assert await poll() == []
            release.set()
            await asyncio.wait_for(asyncio.gather(first, second), 5)
            assert [kind for _, kind in await poll()] == ["A", "B"]
        elif hold_tail:
            # SQLite has no advisory tail; A is paused before its first insert.
            await asyncio.wait_for(second, 5)
            seen = await poll()
            assert [kind for _, kind in seen] == ["B"]
            release.set()
            await asyncio.wait_for(first, 5)
            assert [kind for _, kind in await poll(seen[-1][0])] == ["A"]
        else:
            await asyncio.wait_for(second, 5)
            seen = await poll()
            assert [kind for _, kind in seen] == ["B"]
            release.set()
            await asyncio.wait_for(first, 5)
            assert [kind for _, kind in await poll(seen[-1][0])] == ["A"]
        rows = await poll()
        assert len(rows) == 2 and rows[0][0] < rows[1][0]
    finally:
        release.set()
        tasks = [task for task in (first, second) if task is not None]
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

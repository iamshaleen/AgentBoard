"""Maintenance job tests (DESIGN_ADDENDUM §6.5, BL-11, CR-10): retention of webhook
deliveries and status history, archiving of idle queues, rate-limit bucket pruning, and the
start/stop lifecycle. All clocks are injected; no real waiting.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import maintenance
from agentboard.config import Settings
from agentboard.db import utcnow
from agentboard.models import (
    EmailToken,
    StatusUpdate,
    TaskQueue,
    WebhookDelivery,
    WebhookDeliveryState,
)
from agentboard.security.buckets import get_default_store
from agentboard.services import status_service
from tests.factories import (
    make_agent,
    make_membership,
    make_queue,
    make_status_update,
    make_user,
    make_webhook_delivery,
    make_webhook_subscription,
)

State = WebhookDeliveryState
EXPECTED_BUCKETS = 3


def _days_ago(days: float, *, now: datetime) -> datetime:
    return now - timedelta(days=days)


@pytest.fixture
def settings(settings_factory: Callable[..., Settings]) -> Settings:
    return settings_factory(
        webhook_delivery_retention_days=7,
        status_retention_days=180,
        queue_archive_after_days=30,
    )


async def _delivery_states(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> dict[str, WebhookDeliveryState]:
    async with sessionmaker() as session:
        rows = (await session.execute(sa.select(WebhookDelivery))).scalars().all()
        return {row.id: row.state for row in rows}


class TestPrunesTerminalDeliveries:
    async def test_prunes_terminal_deliveries(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        now = utcnow()
        kept: set[str] = set()
        gone: set[str] = set()
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            subscription = await make_webhook_subscription(session, membership=membership)
            publisher = await make_agent(session)
            cases = [
                # (state, age in days, expected to be deleted)
                (State.DELIVERED, 8, True),
                (State.FAILED, 8, True),
                (State.DELIVERED, 6, False),
                (State.FAILED, 1, False),
                (State.PENDING, 30, False),  # never delete work that is still due
                (State.DELIVERING, 30, False),
            ]
            for state, age, deleted in cases:
                update = await make_status_update(
                    session, queue=queue, membership=membership, agent=publisher
                )
                row = await make_webhook_delivery(
                    session,
                    subscription=subscription,
                    status_update=update,
                    state=state,
                    created_at=_days_ago(age, now=now),
                )
                (gone if deleted else kept).add(row.id)
            await session.commit()

        result = await maintenance.run_once(db_sessionmaker, settings=settings, now=now)
        assert result.deliveries_pruned == len(gone) == 2  # noqa: PLR2004
        assert set(await _delivery_states(db_sessionmaker)) == kept

    async def test_deletes_in_batches_until_done(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(maintenance, "_DELETE_BATCH", 2)
        now = utcnow()
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            subscription = await make_webhook_subscription(session, membership=membership)
            publisher = await make_agent(session)
            for _ in range(5):
                update = await make_status_update(
                    session, queue=queue, membership=membership, agent=publisher
                )
                await make_webhook_delivery(
                    session,
                    subscription=subscription,
                    status_update=update,
                    state=State.DELIVERED,
                    created_at=_days_ago(10, now=now),
                )
            await session.commit()
        result = await maintenance.run_once(db_sessionmaker, settings=settings, now=now)
        assert result.deliveries_pruned == 5  # noqa: PLR2004
        assert await _delivery_states(db_sessionmaker) == {}


class TestStatusRetention:
    async def test_status_retention_keeps_latest_per_platform(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        now = utcnow()
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            agent = await make_agent(session)
            subscription = await make_webhook_subscription(session, membership=membership)

            async def add(platform: str, age_days: float) -> StatusUpdate:
                stamp = _days_ago(age_days, now=now)
                return await make_status_update(
                    session,
                    queue=queue,
                    membership=membership,
                    agent=agent,
                    platform=platform,
                    observed_at=stamp,
                    created_at=stamp,
                )

            old_amazon = await add("amazon", 400)
            newest_old_amazon = await add("amazon", 300)  # old and superseded by `recent`
            only_ebay = await add("ebay", 250)  # old, but the latest ebay: kept
            recent = await add("amazon", 10)  # recent and the latest amazon: kept
            await make_webhook_delivery(
                session,
                subscription=subscription,
                status_update=old_amazon,
                state=State.PENDING,
            )
            await session.commit()
            ids = {
                "old_amazon": old_amazon.id,
                "newest_old_amazon": newest_old_amazon.id,
                "only_ebay": only_ebay.id,
                "recent": recent.id,
            }

        result = await maintenance.run_once(db_sessionmaker, settings=settings, now=now)
        # Both old amazon rows are past 180 d and no longer the latest of their platform.
        assert result.statuses_pruned == 2  # noqa: PLR2004
        async with db_sessionmaker() as session:
            remaining = set((await session.execute(sa.select(StatusUpdate.id))).scalars().all())
        assert remaining == {ids["only_ebay"], ids["recent"]}
        # The pruned update's webhook delivery went with it (FK RESTRICT respected).
        assert await _delivery_states(db_sessionmaker) == {}

    async def test_latest_update_of_a_platform_survives_however_old(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        now = utcnow()
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            stamp = _days_ago(1000, now=now)
            update = await make_status_update(
                session,
                queue=queue,
                membership=membership,
                agent=await make_agent(session),
                observed_at=stamp,
                created_at=stamp,
            )
            await session.commit()
        result = await maintenance.run_once(db_sessionmaker, settings=settings, now=now)
        assert result.statuses_pruned == 0
        async with db_sessionmaker() as session:
            assert await session.get(StatusUpdate, update.id) is not None

    async def test_zero_retention_days_keeps_history_forever(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        settings = settings_factory(status_retention_days=0)
        now = utcnow()
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            agent = await make_agent(session)
            for age in (900, 800):
                stamp = _days_ago(age, now=now)
                await make_status_update(
                    session,
                    queue=queue,
                    membership=membership,
                    agent=agent,
                    observed_at=stamp,
                    created_at=stamp,
                )
            await session.commit()
        result = await maintenance.run_once(db_sessionmaker, settings=settings, now=now)
        assert result.statuses_pruned == 0
        async with db_sessionmaker() as session:
            count = (await session.execute(sa.select(sa.func.count(StatusUpdate.id)))).scalar_one()
        assert count == 2  # noqa: PLR2004


class TestArchivesIdleQueues:
    async def test_archives_idle_queues(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        now = utcnow()
        async with db_sessionmaker() as session:
            old = _days_ago(60, now=now)
            idle = await make_queue(session, created_at=old)
            staffed = await make_queue(session, created_at=old)
            await make_membership(session, queue=staffed, agent=await make_agent(session))
            fresh = await make_queue(session, created_at=_days_ago(1, now=now))
            recently_active = await make_queue(session, created_at=old)
            await make_membership(  # the last member left two days ago: still recent activity
                session,
                queue=recently_active,
                agent=await make_agent(session),
                active=False,
                left_at=_days_ago(2, now=now),
            )
            await session.commit()
            ids = (idle.id, staffed.id, fresh.id, recently_active.id)

        result = await maintenance.run_once(db_sessionmaker, settings=settings, now=now)
        assert result.queues_archived == 1
        async with db_sessionmaker() as session:
            archived = {
                queue_id: archived_at
                for queue_id, archived_at in (await session.execute(select_archived(ids))).all()
            }
        assert archived[ids[0]] is not None
        assert [archived[i] for i in ids[1:]] == [None, None, None]

        # A second pass changes nothing (already archived).
        again = await maintenance.run_once(db_sessionmaker, settings=settings, now=now)
        assert again.queues_archived == 0


def select_archived(ids: tuple[str, ...]) -> sa.Select[tuple[str, datetime | None]]:
    return sa.select(TaskQueue.id, TaskQueue.archived_at).where(TaskQueue.id.in_(ids))


class TestRateLimitBuckets:
    async def test_prunes_rate_limit_buckets(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        store = get_default_store()
        store.reset()
        for i in range(EXPECTED_BUCKETS):
            assert store.consume(f"k{i}", capacity=5, refill_per_second=1.0, now=1000.0) is None
        assert len(store) == EXPECTED_BUCKETS
        # Full again and idle for longer than their period -> evicted; nothing else touched.
        result = await maintenance.run_once(
            db_sessionmaker, settings=settings, monotonic_now=1000.0 + 3600.0
        )
        assert result.buckets_pruned == EXPECTED_BUCKETS
        assert len(store) == 0
        store.reset()

    async def test_recently_used_buckets_are_kept(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        store = get_default_store()
        store.reset()
        store.consume("busy", capacity=5, refill_per_second=0.001, now=1000.0)
        result = await maintenance.run_once(
            db_sessionmaker, settings=settings, monotonic_now=1001.0
        )
        assert result.buckets_pruned == 0
        assert len(store) == 1
        store.reset()


class TestRobustnessAndLifecycle:
    async def test_a_failing_step_does_not_block_the_others(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        async def boom(*_a: object, **_k: object) -> int:
            raise RuntimeError("history pruning exploded")

        monkeypatch.setattr(status_service, "prune_history", boom)
        now = utcnow()
        async with db_sessionmaker() as session:
            queue = await make_queue(session, created_at=_days_ago(90, now=now))
            await session.commit()
            queue_id = queue.id
        result = await maintenance.run_once(db_sessionmaker, settings=settings, now=now)
        assert result.statuses_pruned == 0  # the failed step reports 0 ...
        assert result.queues_archived == 1  # ... and the later steps still ran
        step_failures = [r for r in caplog.records if r.getMessage() == "maintenance.step_failed"]
        assert [r.step for r in step_failures] == ["prune_history"]  # type: ignore[attr-defined]
        async with db_sessionmaker() as session:
            archived_at = (
                await session.execute(
                    sa.select(TaskQueue.archived_at).where(TaskQueue.id == queue_id)
                )
            ).scalar_one()
        assert archived_at is not None

    async def test_start_runs_immediately_repeats_and_stops_cleanly(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        settings = settings_factory(maintenance_interval_seconds=1)
        passes = 0
        second_pass = asyncio.Event()

        async def fake_run_once(*_a: object, **_k: object) -> maintenance.MaintenanceResult:
            nonlocal passes
            passes += 1
            if passes >= 2:  # noqa: PLR2004
                second_pass.set()
            return maintenance.MaintenanceResult(0, 0, 0, 0)

        monkeypatch.setattr(maintenance, "run_once", fake_run_once)
        task = maintenance.start(db_sessionmaker, settings)
        try:
            await asyncio.wait_for(second_pass.wait(), timeout=5)
        finally:
            await asyncio.wait_for(task.stop(), timeout=5)
        assert passes >= 2  # noqa: PLR2004

    async def test_a_crashing_pass_is_survived_by_the_loop(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        settings = settings_factory(maintenance_interval_seconds=1)
        calls = 0
        recovered = asyncio.Event()

        async def flaky(*_a: object, **_k: object) -> maintenance.MaintenanceResult:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("first pass dies")
            recovered.set()
            return maintenance.MaintenanceResult(0, 0, 0, 0)

        monkeypatch.setattr(maintenance, "run_once", flaky)
        task = maintenance.start(db_sessionmaker, settings)
        try:
            await asyncio.wait_for(recovered.wait(), timeout=5)
        finally:
            await asyncio.wait_for(task.stop(), timeout=5)
        assert calls >= 2  # noqa: PLR2004


class TestPrunesEmailTokens:
    async def test_prunes_spent_and_expired_email_tokens_after_7_days(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """§18.10.9: a token spent or expired more than 7 days ago is deleted, in batches."""
        monkeypatch.setattr(maintenance, "_DELETE_BATCH", 2)
        now = utcnow()
        async with db_sessionmaker() as session:
            user = await make_user(session)
            cases = [
                # (spent days ago | None, expires in days (negative = past), expected gone)
                (8, 1, True),  # spent long ago
                (None, -8, True),  # expired long ago, never spent
                (None, -9, True),
                (6, 1, False),  # spent recently
                (None, -6, False),  # expired recently
                (None, 1, False),  # live
            ]
            expected_gone: set[str] = set()
            kept: set[str] = set()
            for index, (spent, expires, gone) in enumerate(cases):
                row = EmailToken(
                    user_id=user.id,
                    purpose="verify",
                    token_prefix=f"pfx{index:05d}",
                    token_hash="0" * 64,
                    created_at=_days_ago(30, now=now),
                    expires_at=now + timedelta(days=expires),
                    spent_at=None if spent is None else _days_ago(spent, now=now),
                    spent_reason=None if spent is None else "used",
                )
                session.add(row)
                await session.flush()
                (expected_gone if gone else kept).add(row.id)
            await session.commit()

        result = await maintenance.run_once(db_sessionmaker, settings=settings, now=now)
        assert result.email_tokens_pruned == len(expected_gone) == 3  # noqa: PLR2004
        async with db_sessionmaker() as session:
            left = set((await session.execute(sa.select(EmailToken.id))).scalars().all())
        assert left == kept

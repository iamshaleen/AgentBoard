# ruff: noqa: PLR2004 - literal counts are the expected values in these assertions
"""`queue_service` governance and read paths: creator quota (BL-13), membership cap on create,
browse (LIKE escaping SEC-23 / CR-23, archived hidden, keyset pagination) and
`archive_idle_queues` (§6.5.3)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.config import Settings
from agentboard.errors import InvalidCursor, MembershipLimitReached, QueueQuotaExceeded
from agentboard.models import TaskQueue
from agentboard.services.membership_service import get_membership, join, leave
from agentboard.services.queue_service import archive_idle_queues, browse, create_or_get, search
from tests.factories import make_agent, make_membership, make_queue, make_status_update

NOW = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)


def _days_ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


def _gtin(n: int) -> str:
    """A check-digit-valid GTIN-14 for the integer `n` (0 <= n < 10**13)."""
    body = f"{n:013d}"
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(body))
    return body + str((10 - total % 10) % 10)


class TestQuotas:
    async def test_open_queue_quota_per_creator(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(max_open_queues_per_user=2)
        agent = await make_agent(db_session)
        for n in range(2):
            await create_or_get(
                db_session,
                task_type="price_watch",
                title=f"P{n}",
                identifiers={"gtin": _gtin(n + 1)},
                creator=agent,
                settings=settings,
                now=NOW,
                ai_model="test-model",
            )
        with pytest.raises(QueueQuotaExceeded) as caught:
            await create_or_get(
                db_session,
                task_type="price_watch",
                title="P3",
                identifiers={"gtin": _gtin(3)},
                creator=agent,
                settings=settings,
                now=NOW,
                ai_model="test-model",
            )
        assert caught.value.status_code == 409
        assert caught.value.details == {"limit": 2}
        assert (
            await search(db_session, task_type="price_watch", identifiers={"gtin": _gtin(3)})
            is None
        )
        # a duplicate create of an existing queue is not a *new* queue: no quota involved
        _, created, _, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="P0",
            identifiers={"gtin": _gtin(1)},
            creator=agent,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        assert created is False

    async def test_archived_queues_do_not_count_against_the_quota(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(max_open_queues_per_user=1)
        agent = await make_agent(db_session)
        await make_queue(
            db_session,
            created_by_user_id=agent.user_id,
            created_by_agent_id=agent.id,
            archived_at=_days_ago(1),
        )
        _, created, _, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="P",
            identifiers={"gtin": _gtin(9)},
            creator=agent,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        assert created is True

    async def test_create_at_the_membership_cap_creates_nothing(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(max_active_memberships_per_user=1)
        agent = await make_agent(db_session)
        await create_or_get(
            db_session,
            task_type="price_watch",
            title="P1",
            identifiers={"gtin": _gtin(1)},
            creator=agent,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        with pytest.raises(MembershipLimitReached):
            await create_or_get(
                db_session,
                task_type="price_watch",
                title="P2",
                identifiers={"gtin": _gtin(2)},
                creator=agent,
                settings=settings,
                now=NOW,
                ai_model="test-model",
            )
        assert (
            await search(db_session, task_type="price_watch", identifiers={"gtin": _gtin(2)})
            is None
        )


class TestBrowse:
    async def test_browse_q_escapes_like_wildcards(self, db_session: AsyncSession) -> None:
        await make_queue(db_session, title="100% cotton shirt", now=NOW)
        await make_queue(db_session, title="Plain shirt", now=NOW)
        await make_queue(db_session, title="snake_case gadget", now=NOW)
        await make_queue(db_session, title="snakeXcase gadget", now=NOW)
        assert [q.title for q in (await browse(db_session, q="%")).items] == ["100% cotton shirt"]
        assert [q.title for q in (await browse(db_session, q="_")).items] == ["snake_case gadget"]
        assert [q.title for q in (await browse(db_session, q="e_c")).items] == ["snake_case gadget"]
        assert len((await browse(db_session, q="SHIRT")).items) == 2  # case-insensitive
        assert (await browse(db_session, q="\\")).items == []

    async def test_browse_hides_archived(self, db_session: AsyncSession) -> None:
        live = await make_queue(db_session, now=NOW)
        archived = await make_queue(db_session, now=NOW, archived_at=_days_ago(1))
        assert [q.id for q in (await browse(db_session)).items] == [live.id]
        both = await browse(db_session, include_archived=True)
        assert {q.id for q in both.items} == {live.id, archived.id}

    async def test_keyset_pagination_walks_every_queue_once(self, db_session: AsyncSession) -> None:
        for n in range(5):
            await make_queue(db_session, now=NOW - timedelta(seconds=n))
        seen: list[str] = []
        cursor: str | None = None
        while True:
            page = await browse(db_session, limit=2, cursor=cursor)
            seen.extend(q.id for q in page.items)
            cursor = page.next_cursor
            if cursor is None:
                break
        assert len(seen) == len(set(seen)) == 5

    async def test_invalid_cursor_is_a_typed_error(self, db_session: AsyncSession) -> None:
        with pytest.raises(InvalidCursor):
            await browse(db_session, cursor="not-a-cursor!!")


class TestArchiveIdleQueues:
    async def test_archive_idle_queues(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(queue_archive_after_days=30)
        agent = await make_agent(db_session)

        idle = await make_queue(db_session, now=_days_ago(40))
        with_member = await make_queue(db_session, now=_days_ago(40))
        await make_membership(db_session, queue=with_member, agent=agent)
        recent = await make_queue(db_session, now=_days_ago(5))
        recent_status = await make_queue(db_session, now=_days_ago(40))
        publisher = await make_membership(
            db_session, queue=recent_status, agent=agent, active=False, left_at=_days_ago(39)
        )
        await make_status_update(
            db_session,
            queue=recent_status,
            membership=publisher,
            agent=agent,
            created_at=_days_ago(2),
        )
        recently_left = await make_queue(db_session, now=_days_ago(40))
        other = await make_agent(db_session)
        await make_membership(
            db_session, queue=recently_left, agent=other, active=False, left_at=_days_ago(3)
        )
        old_left = await make_queue(db_session, now=_days_ago(90))
        await make_membership(
            db_session, queue=old_left, agent=other, active=False, left_at=_days_ago(60)
        )
        await db_session.commit()

        assert await archive_idle_queues(db_session, now=NOW, settings=settings) == 2

        async def archived(queue: TaskQueue) -> bool:
            row = await db_session.get(TaskQueue, queue.id, populate_existing=True)
            assert row is not None
            return row.archived_at is not None

        assert await archived(idle) is True
        assert await archived(old_left) is True
        assert await archived(with_member) is False
        assert await archived(recent) is False
        assert await archived(recent_status) is False
        assert await archived(recently_left) is False
        # idempotent
        assert await archive_idle_queues(db_session, now=NOW, settings=settings) == 0

    async def test_archived_queue_is_still_found_by_exact_search(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(queue_archive_after_days=30)
        agent = await make_agent(db_session)
        queue, _, _, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="Old",
            identifiers={"gtin": _gtin(7)},
            creator=agent,
            settings=settings,
            now=_days_ago(60),
            ai_model="test-model",
        )
        member = await get_membership(db_session, queue_id=queue.id, user_id=agent.user_id)
        assert member is not None
        await leave(
            db_session,
            queue=queue,
            membership=member,
            settings=settings,
            now=_days_ago(59),
        )
        assert await archive_idle_queues(db_session, now=NOW, settings=settings) == 1
        found = await search(db_session, task_type="price_watch", identifiers={"gtin": _gtin(7)})
        assert found is not None
        assert found.archived_at is not None

    async def test_join_unarchives(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(queue_archive_after_days=30)
        old = await make_queue(db_session, now=_days_ago(90))
        await db_session.commit()
        await archive_idle_queues(db_session, now=NOW, settings=settings)
        assert (await browse(db_session)).items == []
        agent = await make_agent(db_session)
        await join(
            db_session, queue=old, agent=agent, settings=settings, now=NOW, ai_model="test-model"
        )
        listed = await browse(db_session)
        assert [q.id for q in listed.items] == [old.id]
        assert listed.items[0].archived_at is None

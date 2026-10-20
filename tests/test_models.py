"""Tests for `agentboard.models` / `agentboard.db` (ARCHITECTURE §4, DESIGN_ADDENDUM §8, §9).

Covers: `create_all` succeeds (all tables, incl. the circular `task_queues` <->
`memberships` FK); the critical unique constraints raise `IntegrityError`; every enum
column is **DB-enforced** with spec values (raw `text()` INSERTs, CR-1); `UTCDateTime`
round-trips the same instant for any offset and every timestamp column uses it
(CR-2/CR-12); `BigInteger` prices and enum CHECKs in Postgres DDL (CR-7); the T6 schema
additions (§9) and the `rotation_key` hook; plus the app-boot smoke checks that PLAN's WP-A
required-tests line calls out under this file.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from fastapi import status
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.schema import CreateTable

from agentboard.config import get_settings
from agentboard.db import UTCDateTime, to_aware_utc, utcnow
from agentboard.models import (
    Base,
    FlagReason,
    GoalType,
    IdentitySource,
    Membership,
    StatusFlag,
    StatusUpdate,
    TaskQueue,
    Verification,
    WebhookDelivery,
    WebhookEventType,
    WorkerState,
)
from agentboard.policy import rotation_key
from tests.api_harness import use_throwaway_db
from tests.factories import (
    make_agent,
    make_membership,
    make_queue,
    make_status_update,
    make_user,
    make_webhook_delivery,
    make_webhook_subscription,
)

# The dialect of a mock engine: compiles Postgres DDL without a server or a driver.
PG_DIALECT = sa.create_mock_engine("postgresql+asyncpg://", lambda *_a, **_k: None).dialect
MIN_DATETIME_COLUMNS = 23
MEMBER_COUNT = 12

EXPECTED_TABLES = {
    "users",
    "console_sessions",
    "agents",
    "task_queues",
    "memberships",
    "webhook_subscriptions",
    "status_updates",
    "status_flags",
    "webhook_deliveries",
}


class TestCreateAll:
    async def test_all_architecture_tables_exist(self, db_engine: AsyncEngine) -> None:
        assert set(Base.metadata.tables.keys()) >= EXPECTED_TABLES

        def _table_names(sync_conn: Connection) -> list[str]:
            return inspect(sync_conn).get_table_names()

        async with db_engine.connect() as conn:
            names = await conn.run_sync(_table_names)
        assert set(names) >= EXPECTED_TABLES

    async def test_circular_fk_between_queues_and_memberships_resolves(
        self, db_session: AsyncSession
    ) -> None:
        """`task_queues.current_assignee_id`/`last_assigned_membership_id` point at
        `memberships.id`, while `memberships.queue_id` points back — proves the
        `use_alter=True` FKs (queue.py) let `create_all` succeed AND that an
        assignment can actually be written and read back."""
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)

        queue.current_assignee_id = membership.id
        queue.last_assigned_membership_id = membership.id
        await db_session.commit()

        refreshed = await db_session.get(TaskQueue, queue.id)
        assert refreshed is not None
        assert refreshed.current_assignee_id == membership.id
        assert refreshed.last_assigned_membership_id == membership.id


class TestUniqueConstraints:
    async def test_duplicate_task_type_product_key_raises_integrity_error(
        self, db_session: AsyncSession
    ) -> None:
        """The critical FR-4 constraint: `UNIQUE(task_type, product_key)`."""
        await make_queue(db_session, task_type="price_watch", product_key="gtin:00000000000000")
        with pytest.raises(IntegrityError):
            await make_queue(db_session, task_type="price_watch", product_key="gtin:00000000000000")
        await db_session.rollback()

    async def test_different_task_type_same_product_key_is_allowed(
        self, db_session: AsyncSession
    ) -> None:
        await make_queue(db_session, task_type="price_watch", product_key="gtin:00000000000001")
        # Same product_key, different task_type: not a conflict.
        await make_queue(db_session, task_type="restock_watch", product_key="gtin:00000000000001")

    async def test_duplicate_queue_agent_membership_raises_integrity_error(
        self, db_session: AsyncSession
    ) -> None:
        """The second critical constraint: `UNIQUE(queue_id, user_id)`."""
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        await make_membership(db_session, queue=queue, agent=agent)
        with pytest.raises(IntegrityError):
            await make_membership(db_session, queue=queue, agent=agent)
        await db_session.rollback()

    async def test_two_agents_of_one_user_cannot_both_hold_a_membership(
        self, db_session: AsyncSession
    ) -> None:
        """D-2: the one-agent-per-user-per-queue rule is a DB constraint, not an app check."""
        first = await make_agent(db_session, name="laptop")
        second = await make_agent(db_session, user_id=first.user_id, name="phone")
        queue = await make_queue(db_session)
        await make_membership(db_session, queue=queue, agent=first)
        with pytest.raises(IntegrityError):
            await make_membership(db_session, queue=queue, agent=second)
        await db_session.rollback()

    async def test_agent_names_are_unique_per_user_only(self, db_session: AsyncSession) -> None:
        first = await make_agent(db_session, name="laptop")
        other_user_same_name = await make_agent(db_session, name="laptop")
        assert first.user_id != other_user_same_name.user_id
        with pytest.raises(IntegrityError):
            await make_agent(db_session, user_id=first.user_id, name="laptop")
        await db_session.rollback()

    async def test_email_is_unique(self, db_session: AsyncSession) -> None:
        await make_user(db_session, email="same@example.test")
        with pytest.raises(IntegrityError):
            await make_user(db_session, email="same@example.test")
        await db_session.rollback()

    async def test_key_prefix_and_hash_are_set_together(self, db_session: AsyncSession) -> None:
        with pytest.raises(IntegrityError, match="ck_users_key_prefix_hash_pair|CHECK"):
            await make_user(db_session, key_prefix="onlyprefix")
        await db_session.rollback()

    async def test_same_agent_can_join_different_queues(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue_a = await make_queue(db_session, product_key="gtin:00000000000002")
        queue_b = await make_queue(db_session, product_key="gtin:00000000000003")
        await make_membership(db_session, queue=queue_a, agent=agent)
        await make_membership(db_session, queue=queue_b, agent=agent)

    async def test_user_key_prefix_must_be_unique(self, db_session: AsyncSession) -> None:
        await make_user(db_session, key_prefix="dupe1234", key_hash="h1")
        with pytest.raises(IntegrityError):
            await make_user(db_session, key_prefix="dupe1234", key_hash="h2")
        await db_session.rollback()

    async def test_users_without_a_key_do_not_collide(self, db_session: AsyncSession) -> None:
        """NULL key prefixes are distinct (a key-only-less account is legal)."""
        await make_user(db_session)
        await make_user(db_session)

    async def test_webhook_subscription_membership_id_must_be_unique(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        await make_webhook_subscription(db_session, membership=membership)
        with pytest.raises(IntegrityError):
            await make_webhook_subscription(db_session, membership=membership)
        await db_session.rollback()

    async def test_status_flag_one_per_member_per_update(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        status_update = await make_status_update(
            db_session, queue=queue, membership=membership, agent=agent
        )
        db_session.add(
            StatusFlag(
                status_update_id=status_update.id,
                flagged_by_membership_id=membership.id,
                reason=FlagReason.WRONG_PRICE,
            )
        )
        await db_session.flush()
        db_session.add(
            StatusFlag(
                status_update_id=status_update.id,
                flagged_by_membership_id=membership.id,
                reason=FlagReason.SPAM,
            )
        )
        with pytest.raises(IntegrityError):
            await db_session.flush()
        await db_session.rollback()

    async def test_webhook_delivery_one_per_subscription_per_update(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        subscription = await make_webhook_subscription(db_session, membership=membership)
        status_update = await make_status_update(
            db_session, queue=queue, membership=membership, agent=agent
        )
        db_session.add(
            WebhookDelivery(
                subscription_id=subscription.id,
                status_update_id=status_update.id,
                event_type="status.published",
                max_attempts=6,
            )
        )
        await db_session.flush()
        db_session.add(
            WebhookDelivery(
                subscription_id=subscription.id,
                status_update_id=status_update.id,
                event_type="status.published",
                max_attempts=6,
            )
        )
        with pytest.raises(IntegrityError):
            await db_session.flush()
        await db_session.rollback()

    async def test_same_update_may_have_one_delivery_per_event_type(
        self, db_session: AsyncSession
    ) -> None:
        """`UNIQUE(subscription_id, status_update_id, event_type)` (§6.3, §9)."""
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        subscription = await make_webhook_subscription(db_session, membership=membership)
        update = await make_status_update(
            db_session, queue=queue, membership=membership, agent=agent
        )
        await make_webhook_delivery(
            db_session,
            subscription=subscription,
            status_update=update,
            event_type=WebhookEventType.STATUS_PUBLISHED,
        )
        await make_webhook_delivery(
            db_session,
            subscription=subscription,
            status_update=update,
            event_type=WebhookEventType.STATUS_DISPUTED,
        )
        with pytest.raises(IntegrityError):
            await make_webhook_delivery(
                db_session,
                subscription=subscription,
                status_update=update,
                event_type=WebhookEventType.STATUS_DISPUTED,
            )
        await db_session.rollback()

    async def test_status_update_idempotency_key_unique_per_queue_and_member(
        self, db_session: AsyncSession
    ) -> None:
        """`UNIQUE(queue_id, membership_id, idempotency_key)`; NULL keys never collide."""
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        for _ in range(2):  # unkeyed publishes are unaffected
            await make_status_update(db_session, queue=queue, membership=membership, agent=agent)
        await make_status_update(
            db_session, queue=queue, membership=membership, agent=agent, idempotency_key="k-1"
        )
        with pytest.raises(IntegrityError):
            await make_status_update(
                db_session, queue=queue, membership=membership, agent=agent, idempotency_key="k-1"
            )
        await db_session.rollback()


# Raw parameterised INSERTs (bound parameters only). Every enum column is a bind
# parameter so a test can swap in a bogus value; all other NOT NULL columns without a
# server default are supplied.
_RAW_INSERTS: dict[str, str] = {
    "task_queues": (
        "INSERT INTO task_queues (id, task_type, product_key, title, identity_source, "
        "identity_raw, check_interval_seconds, lease_seconds, worker_state, created_at) "
        "VALUES (:id, 'price_watch', :id, 't', :identity_source, '{}', 900, 300, "
        ":worker_state, '2026-01-01 00:00:00')"
    ),
    "memberships": (
        "INSERT INTO memberships (id, queue_id, user_id, agent_id, ai_model, joined_at, goal_type, "
        "rotation_key) VALUES (:id, :queue_id, :other_user_id, :other_agent_id, 'test-model', "
        "'2026-01-01 00:00:00', :goal_type, 'abcdef0123456789')"
    ),
    "status_flags": (
        "INSERT INTO status_flags (id, status_update_id, flagged_by_membership_id, reason, "
        "created_at) VALUES (:id, :status_update_id, :membership_id, :reason, "
        "'2026-01-01 00:00:00')"
    ),
    "webhook_deliveries": (
        "INSERT INTO webhook_deliveries (id, subscription_id, status_update_id, event_type, "
        "state, max_attempts, created_at) VALUES (:id, :subscription_id, :status_update_id, "
        ":event_type, :state, 6, '2026-01-01 00:00:00')"
    ),
    "status_updates": (
        "INSERT INTO status_updates (id, queue_id, membership_id, user_id, agent_id, platform, "
        "in_stock, observed_at, verification, created_at) VALUES (:id, :queue_id, "
        ":membership_id, :user_id, :agent_id, 'amazon', 1, '2026-01-01 00:00:00', "
        ":verification, '2026-01-01 00:00:00')"
    ),
}
_VALID_ENUM_VALUES: dict[str, dict[str, str]] = {
    "task_queues": {"identity_source": "gtin", "worker_state": "IDLE"},
    "memberships": {"goal_type": "price_at_or_below"},
    "status_flags": {"reason": "wrong_price"},
    "webhook_deliveries": {"event_type": "status.published", "state": "PENDING"},
    "status_updates": {"verification": "unverified"},
}
_ENUM_CASES = [
    ("task_queues", "identity_source"),
    ("task_queues", "worker_state"),
    ("memberships", "goal_type"),
    ("status_flags", "reason"),
    ("webhook_deliveries", "state"),
    ("webhook_deliveries", "event_type"),
    ("status_updates", "verification"),
]


@pytest.fixture
async def committed_parents(db_session: AsyncSession) -> dict[str, str]:
    """Committed parent rows so raw INSERTs into child tables satisfy their FKs."""
    agent = await make_agent(db_session)
    other_agent = await make_agent(db_session)  # owner of the raw-inserted membership
    queue = await make_queue(db_session)
    membership = await make_membership(db_session, queue=queue, agent=agent)
    update = await make_status_update(db_session, queue=queue, membership=membership, agent=agent)
    subscription = await make_webhook_subscription(db_session, membership=membership)
    await db_session.commit()
    return {
        "other_agent_id": other_agent.id,
        "other_user_id": other_agent.user_id,
        "agent_id": agent.id,
        "user_id": agent.user_id,
        "queue_id": queue.id,
        "membership_id": membership.id,
        "status_update_id": update.id,
        "subscription_id": subscription.id,
    }


def _raw_params(table: str, parents: dict[str, str], **enum_overrides: str) -> dict[str, str]:
    params = {"id": f"raw-{table}", **parents, **_VALID_ENUM_VALUES[table]}
    params.update(enum_overrides)
    # Only the bind names the statement uses may be passed.
    used = set(re.findall(r":(\w+)", _RAW_INSERTS[table]))
    return {k: v for k, v in params.items() if k in used}


class TestEnumChecks:
    """CR-1: every `enum:` column is rejected by the **database** (raw SQL, no ORM)."""

    @pytest.mark.parametrize(
        ("table", "column"), _ENUM_CASES, ids=[f"{t}.{c}" for t, c in _ENUM_CASES]
    )
    async def test_enum_check_rejects_raw_insert(
        self, db_engine: AsyncEngine, committed_parents: dict[str, str], table: str, column: str
    ) -> None:
        params = _raw_params(table, committed_parents, **{column: "BOGUS_VALUE"})
        async with db_engine.connect() as conn:
            with pytest.raises(IntegrityError, match="CHECK constraint failed"):
                await conn.execute(text(_RAW_INSERTS[table]), params)

    @pytest.mark.parametrize("table", sorted(_RAW_INSERTS))
    async def test_raw_insert_with_valid_spec_values_accepted(
        self, db_engine: AsyncEngine, committed_parents: dict[str, str], table: str
    ) -> None:
        """Control for the test above: the same statements succeed with spec values, so
        the rejection is caused by the enum CHECK and nothing else."""
        params = _raw_params(table, committed_parents)
        async with db_engine.begin() as conn:
            result = await conn.execute(text(_RAW_INSERTS[table]), params)
        assert result.rowcount == 1

    async def test_goal_type_server_default_roundtrip(self, db_engine: AsyncEngine) -> None:
        """A row created through the *server default* loads back as an enum member
        (pre-fix: `LookupError: 'watch_only' is not among the defined enum values`)."""
        async with db_engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO users (id, email, created_at) "
                    "VALUES ('u1', 'a@example.test', '2026-01-01 00:00:00')"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO agents (id, user_id, name, created_at) "
                    "VALUES ('a1', 'u1', 'a', '2026-01-01 00:00:00')"
                )
            )
            await conn.execute(
                text(_RAW_INSERTS["task_queues"]),
                {"id": "q1", **_VALID_ENUM_VALUES["task_queues"]},
            )
            await conn.execute(
                text(
                    "INSERT INTO memberships (id, queue_id, user_id, agent_id, ai_model, "
                    "joined_at, rotation_key) VALUES ('m1', 'q1', 'u1', 'a1', 'test-model', "
                    "'2026-01-01 00:00:00', 'abcdef0123456789')"
                )
            )
        async with async_sessionmaker(bind=db_engine)() as session:
            membership = await session.get(Membership, "m1")
            assert membership is not None
            assert membership.goal_type is GoalType.WATCH_ONLY
            assert membership.consecutive_misses == 0
            assert membership.publish_count == 0
            assert membership.quarantine_level == 0

    async def test_orm_stores_spec_values_not_member_names(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(
            db_session, identity_source=IdentitySource.BRAND_MPN, worker_state=WorkerState.ASSIGNED
        )
        await make_membership(
            db_session,
            queue=queue,
            agent=agent,
            goal_type=GoalType.PRICE_AT_OR_BELOW,
            target_price_minor=100,
            target_currency="USD",
        )
        await db_session.commit()
        source = (
            await db_session.execute(
                text("SELECT identity_source, worker_state FROM task_queues WHERE id = :i"),
                {"i": queue.id},
            )
        ).one()
        assert tuple(source) == ("brand_mpn", "ASSIGNED")
        goal = (
            await db_session.execute(
                text("SELECT goal_type FROM memberships WHERE queue_id = :i"), {"i": queue.id}
            )
        ).scalar_one()
        assert goal == "price_at_or_below"

    async def test_orm_rejects_bogus_enum_value(self, db_session: AsyncSession) -> None:
        """Client-side `validate_strings` still guards the ORM path."""
        queue = await make_queue(db_session)
        queue.worker_state = "NOT_A_STATE"  # type: ignore[assignment]  # deliberately invalid
        with pytest.raises((StatementError, IntegrityError)):
            await db_session.flush()
        await db_session.rollback()

    async def test_valid_enum_values_round_trip(self, db_session: AsyncSession) -> None:
        """Sanity check the CHECK constraints don't also reject *valid* members."""
        agent = await make_agent(db_session)
        queue = await make_queue(
            db_session, identity_source=IdentitySource.GTIN, worker_state=WorkerState.ASSIGNED
        )
        membership = await make_membership(
            db_session,
            queue=queue,
            agent=agent,
            goal_type=GoalType.PRICE_AT_OR_BELOW,
            target_price_minor=1,
            target_currency="USD",
        )
        update = await make_status_update(
            db_session,
            queue=queue,
            membership=membership,
            agent=agent,
            verification=Verification.CORROBORATED,
        )
        subscription = await make_webhook_subscription(db_session, membership=membership)
        delivery = await make_webhook_delivery(
            db_session,
            subscription=subscription,
            status_update=update,
            event_type=WebhookEventType.STATUS_DISPUTED,
        )
        await db_session.commit()

        refreshed = await db_session.get(TaskQueue, queue.id)
        assert refreshed is not None
        assert refreshed.worker_state is WorkerState.ASSIGNED
        refreshed_membership = await db_session.get(Membership, membership.id)
        assert refreshed_membership is not None
        assert refreshed_membership.goal_type is GoalType.PRICE_AT_OR_BELOW
        assert (
            await db_session.get(StatusUpdate, update.id)
        ).verification is Verification.CORROBORATED  # type: ignore[union-attr]
        assert (
            await db_session.get(WebhookDelivery, delivery.id)
        ).event_type is WebhookEventType.STATUS_DISPUTED  # type: ignore[union-attr]


class TestCheckConstraints:
    async def test_check_interval_out_of_range_rejected(self, db_session: AsyncSession) -> None:
        with pytest.raises(IntegrityError):
            await make_queue(db_session, check_interval_seconds=10, lease_seconds=5)
        await db_session.rollback()

    async def test_lease_greater_than_check_interval_rejected(
        self, db_session: AsyncSession
    ) -> None:
        with pytest.raises(IntegrityError):
            await make_queue(db_session, check_interval_seconds=60, lease_seconds=120)
        await db_session.rollback()

    async def test_status_update_price_without_currency_rejected(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        with pytest.raises(IntegrityError):
            await make_status_update(
                db_session,
                queue=queue,
                membership=membership,
                agent=agent,
                price_minor=1000,
                currency=None,
            )
        await db_session.rollback()


class TestQueueMembershipQueries:
    async def test_query_queue_with_members(self, db_session: AsyncSession) -> None:
        agent_a = await make_agent(db_session)
        agent_b = await make_agent(db_session)
        queue = await make_queue(db_session)
        await make_membership(db_session, queue=queue, agent=agent_a)
        await make_membership(db_session, queue=queue, agent=agent_b)
        await db_session.commit()

        rows = (
            (await db_session.execute(select(Membership).where(Membership.queue_id == queue.id)))
            .scalars()
            .all()
        )
        assert {m.agent_id for m in rows} == {agent_a.id, agent_b.id}


class TestQueueDefaults:
    async def test_next_check_due_at_defaults_to_created_at(self, db_session: AsyncSession) -> None:
        """S4: a new queue's `next_check_due_at` is set to `created_at` so the first
        check is due immediately."""
        queue = await make_queue(db_session)
        await db_session.commit()
        refreshed = await db_session.get(TaskQueue, queue.id)
        assert refreshed is not None
        assert refreshed.next_check_due_at == refreshed.created_at


class TestUTCDateTime:
    """CR-2 / CR-12 / BL-4 (storage): every instant survives storage on SQLite."""

    @pytest.mark.parametrize(
        "offset",
        [
            timezone(timedelta(hours=5, minutes=30)),
            timezone(timedelta(hours=23, minutes=30)),
            timezone(timedelta(hours=-8)),
        ],
        ids=["+05:30", "+23:30", "-08:00"],
    )
    async def test_utc_datetime_roundtrip_same_instant(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        db_session: AsyncSession,
        offset: timezone,
    ) -> None:
        instant = datetime(2026, 9, 29, 21, 35, 38, 123456, tzinfo=UTC)
        local = instant.astimezone(offset)
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        update = await make_status_update(
            db_session, queue=queue, membership=membership, agent=agent, observed_at=local
        )
        await db_session.commit()

        async with db_sessionmaker() as fresh:  # a new identity map: really re-read
            loaded = await fresh.get(StatusUpdate, update.id)
            assert loaded is not None
            assert loaded.observed_at == instant
            assert loaded.observed_at.utcoffset() == timedelta(0)
            stored = (
                await fresh.execute(
                    text("SELECT observed_at FROM status_updates WHERE id = :i"), {"i": update.id}
                )
            ).scalar_one()
        assert str(stored).startswith("2026-09-29 21:35:38")  # stored as UTC wall-clock

    async def test_comparison_bound_values_are_converted_too(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        instant = datetime(2026, 9, 29, 21, 35, tzinfo=UTC)
        await make_status_update(
            db_session, queue=queue, membership=membership, agent=agent, observed_at=instant
        )
        plus530 = timezone(timedelta(hours=5, minutes=30))
        later_local = (instant + timedelta(minutes=1)).astimezone(plus530)
        earlier_local = (instant - timedelta(minutes=1)).astimezone(plus530)
        found = await db_session.execute(
            select(StatusUpdate).where(
                StatusUpdate.observed_at <= later_local, StatusUpdate.observed_at > earlier_local
            )
        )
        assert len(found.scalars().all()) == 1

    async def test_naive_datetime_rejected_on_write(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        with pytest.raises(StatementError, match="naive datetime"):
            await make_status_update(
                db_session,
                queue=queue,
                membership=membership,
                agent=agent,
                observed_at=datetime(2026, 1, 1, 12, 0),  # deliberately naive
            )
        await db_session.rollback()

    async def test_reads_return_aware_utc_for_every_timestamp(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], db_session: AsyncSession
    ) -> None:
        """`/v1/me` returned a naive `joined_at` (CR-12): the type now guarantees aware."""
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        await db_session.commit()
        async with db_sessionmaker() as fresh:
            loaded = await fresh.get(Membership, membership.id)
            assert loaded is not None
            assert loaded.joined_at.tzinfo is not None
            assert loaded.joined_at.utcoffset() == timedelta(0)
            assert loaded.left_at is None

    def test_to_aware_utc_converts_not_relabels(self) -> None:
        plus530 = timezone(timedelta(hours=5, minutes=30))
        aware = datetime(2026, 9, 29, 3, 5, 38, tzinfo=plus530)
        converted = to_aware_utc(aware)
        assert converted == aware
        assert converted.utcoffset() == timedelta(0)
        assert (converted.day, converted.hour) == (28, 21)  # 03:05 +05:30 = 21:35 UTC, day before
        naive = datetime(2026, 9, 29, 3, 5, 38)  # deliberately naive
        assert to_aware_utc(naive) == naive.replace(tzinfo=UTC)

    def test_every_datetime_column_uses_utc_type(self) -> None:
        checked: list[str] = []
        for table in Base.metadata.tables.values():
            for column in table.columns:
                if isinstance(getattr(column.type, "impl", column.type), sa.DateTime):
                    checked.append(f"{table.name}.{column.name}")
                    assert isinstance(
                        column.type, UTCDateTime
                    ), f"{table.name}.{column.name} must use db.UTCDateTime"
        assert len(checked) >= MIN_DATETIME_COLUMNS  # the loop must not silently match nothing


class TestPostgresDDL:
    """CR-7: portability is asserted by compiling the DDL for Postgres (no live PG)."""

    @staticmethod
    def _ddl(table: str) -> str:
        return str(CreateTable(Base.metadata.tables[table]).compile(dialect=PG_DIALECT))

    def test_all_identifiers_fit_postgres_63_char_limit(self) -> None:
        """Constraint/index names longer than 63 characters fail on Postgres only."""
        dialect = PG_DIALECT
        for table in Base.metadata.sorted_tables:
            str(CreateTable(table).compile(dialect=dialect))
            for index in table.indexes:
                str(sa.schema.CreateIndex(index).compile(dialect=dialect))

    def test_postgres_ddl_bigint_and_enum_checks(self) -> None:
        assert "price_minor BIGINT" in self._ddl("status_updates")
        assert "target_price_minor BIGINT" in self._ddl("memberships")
        queues = self._ddl("task_queues")
        assert "deferred_round_status_id VARCHAR(36)" in queues  # §18.11.12
        assert "CHECK (identity_source IN ('gtin', 'brand_mpn', 'brand_model'))" in queues
        assert "CHECK (worker_state IN ('IDLE', 'ASSIGNED'))" in queues
        assert (
            "CHECK (goal_type IN ('price_at_or_below', 'any_promo', 'in_stock', 'watch_only'))"
            in self._ddl("memberships")
        )
        status_updates = self._ddl("status_updates")
        assert (
            "CHECK (verification IN ('unverified', 'corroborated', 'rejected', 'debated'))"
            in status_updates
        )
        assert (
            "CHECK (consensus_decided_by IN ('quorum', 'attestation', 'inheritance'))"
            in status_updates
        )
        validators = self._ddl("status_validators")  # §18.3.9
        assert "CHECK (vote IN ('agree', 'reject'))" in validators
        assert "FOREIGN KEY(status_update_id) REFERENCES status_updates (id) ON DELETE CASCADE" in (
            validators
        )
        assert "FOREIGN KEY(membership_id) REFERENCES memberships (id) ON DELETE RESTRICT" in (
            validators
        )
        assert "PRIMARY KEY (status_update_id, attempt, membership_id)" in validators
        assert "UNIQUE (status_update_id, attempt, user_id)" in validators
        assert "UNIQUE (status_update_id, attempt, position)" in validators
        assert "consensus_attempt SMALLINT" in status_updates
        deliveries = self._ddl("webhook_deliveries")
        assert (
            "CHECK (event_type IN ('status.published', 'status.disputed', 'goal_met'))"
            in deliveries
        )
        assert "CHECK (state IN ('PENDING', 'DELIVERING', 'DELIVERED', 'FAILED'))" in deliveries
        assert "CHECK (reason IN (" in self._ddl("status_flags")
        assert "TIMESTAMP WITH TIME ZONE" in self._ddl("status_updates")

    async def test_price_above_int32_roundtrip(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], db_session: AsyncSession
    ) -> None:
        """Values above 2**31-1 (up to the 10**11 cap) must store and load intact.

        (SQLite would accept these even with a 32-bit `Integer` column, so the failing-
        before-fix guard for CR-7 is the DDL test above; this proves the round trip.)
        """
        big = 99_999_999_999
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(
            db_session,
            queue=queue,
            agent=agent,
            goal_type=GoalType.PRICE_AT_OR_BELOW,
            target_price_minor=big,
            target_currency="JPY",
        )
        update = await make_status_update(
            db_session,
            queue=queue,
            membership=membership,
            agent=agent,
            price_minor=big,
            currency="JPY",
        )
        await db_session.commit()
        async with db_sessionmaker() as fresh:
            assert (await fresh.get(StatusUpdate, update.id)).price_minor == big  # type: ignore[union-attr]
            assert (await fresh.get(Membership, membership.id)).target_price_minor == big  # type: ignore[union-attr]

    async def test_price_over_cap_rejected(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        with pytest.raises(IntegrityError):
            await make_status_update(
                db_session,
                queue=queue,
                membership=membership,
                agent=agent,
                price_minor=100_000_000_001,
            )
        await db_session.rollback()


EXPECTED_NEW_COLUMNS: dict[str, set[str]] = {
    "users": {
        "email",
        "password_hash",
        "key_prefix",
        "key_hash",
        "key_enc",
        "key_created_at",
        "key_rotated_at",
        "key_revealed_at",
        "disabled",
        "disabled_at",
        "disabled_reason",
        "last_login_at",
    },
    "console_sessions": {
        "user_id",
        "token_prefix",
        "token_hash",
        "created_at",
        "expires_at",
        "last_used_at",
        "revoked_at",
    },
    "agents": {"user_id", "name", "disabled_at", "disabled_reason"},
    "task_queues": {
        "created_by_user_id",
        "created_by_agent_id",
        "assigned_at",
        "pending_verification_status_id",
        "archived_at",
    },
    "memberships": {
        "user_id",
        "rotation_key",
        "requested_interval_seconds",
        "publish_count",
        "quarantine_level",
        "quarantined_until",
    },
    "status_updates": {
        "user_id",
        "verification",
        "corroborated_by_status_id",
        "disputed_at",
        "fanned_out_at",
        "dispute_fanned_out_at",
        "idempotency_key",
        "request_hash",
    },
    "webhook_subscriptions": {"destination_host", "consecutive_failures", "disabled_reason"},
    "webhook_deliveries": {"last_attempt_at"},
}


class TestSchemaAdditions:
    """DESIGN_ADDENDUM §9: every new column/index exists (and F-1 `last_attempt_at`)."""

    async def test_new_columns_present(self, db_engine: AsyncEngine) -> None:
        def _columns(sync_conn: Connection) -> dict[str, set[str]]:
            insp = inspect(sync_conn)
            return {t: {c["name"] for c in insp.get_columns(t)} for t in EXPECTED_NEW_COLUMNS}

        async with db_engine.connect() as conn:
            columns = await conn.run_sync(_columns)
        for table, expected in EXPECTED_NEW_COLUMNS.items():
            assert expected <= columns[table], f"{table} is missing {expected - columns[table]}"

    async def test_new_indexes_present(self, db_engine: AsyncEngine) -> None:
        def _index_columns(sync_conn: Connection) -> dict[str, list[tuple[str, ...]]]:
            insp = inspect(sync_conn)
            return {
                t: [tuple(str(c) for c in ix["column_names"]) for ix in insp.get_indexes(t)]
                for t in (
                    "memberships",
                    "task_queues",
                    "status_updates",
                    "webhook_subscriptions",
                    "webhook_deliveries",
                )
            }

        async with db_engine.connect() as conn:
            found = await conn.run_sync(_index_columns)
        assert ("queue_id", "active", "rotation_key", "id") in found["memberships"]
        assert ("user_id", "active") in found["memberships"]
        assert ("worker_state", "next_check_due_at") in found["task_queues"]
        assert ("archived_at",) in found["task_queues"]
        assert ("created_by_agent_id",) in found["task_queues"]
        assert ("created_by_user_id",) in found["task_queues"]
        assert ("queue_id", "platform", "observed_at") in found["status_updates"]
        assert ("fanned_out_at",) in found["status_updates"]
        assert ("destination_host", "active") in found["webhook_subscriptions"]
        assert ("state", "next_retry_at") in found["webhook_deliveries"]

    async def test_delivery_has_last_attempt_at(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], db_session: AsyncSession
    ) -> None:
        """F-1: the per-attempt timestamp is a real, persisted, aware column."""
        agent = await make_agent(db_session)
        queue = await make_queue(db_session)
        membership = await make_membership(db_session, queue=queue, agent=agent)
        subscription = await make_webhook_subscription(db_session, membership=membership)
        update = await make_status_update(
            db_session, queue=queue, membership=membership, agent=agent
        )
        attempted = datetime(2026, 9, 29, 12, 0, 0, tzinfo=UTC)
        delivery = await make_webhook_delivery(
            db_session, subscription=subscription, status_update=update, last_attempt_at=attempted
        )
        await db_session.commit()
        async with db_sessionmaker() as fresh:
            loaded = await fresh.get(WebhookDelivery, delivery.id)
            assert loaded is not None
            assert loaded.last_attempt_at == attempted

    async def test_requested_interval_range_check(self, db_session: AsyncSession) -> None:
        queue = await make_queue(db_session)
        await make_membership(
            db_session,
            queue=queue,
            agent=await make_agent(db_session),
            requested_interval_seconds=30,
        )
        await make_membership(
            db_session,
            queue=queue,
            agent=await make_agent(db_session),
            requested_interval_seconds=86400,
        )
        await make_membership(db_session, queue=queue, agent=await make_agent(db_session))
        for bad in (29, 86401):
            with pytest.raises(IntegrityError):
                await make_membership(
                    db_session,
                    queue=queue,
                    agent=await make_agent(db_session),
                    requested_interval_seconds=bad,
                )
            await db_session.rollback()
            queue = await make_queue(db_session)


class TestRotationKeyHook:
    """§1.1/§9: `rotation_key` is set once at insert and never changes."""

    async def test_hook_derives_key_from_queue_and_membership_ids(
        self, db_session: AsyncSession
    ) -> None:
        queue = await make_queue(db_session)
        membership = await make_membership(
            db_session, queue=queue, agent=await make_agent(db_session)
        )
        assert re.fullmatch(r"[0-9a-f]{16}", membership.rotation_key)
        assert membership.rotation_key == rotation_key(queue.id, membership.id)

    async def test_explicit_rotation_key_is_kept(self, db_session: AsyncSession) -> None:
        queue = await make_queue(db_session)
        membership = await make_membership(
            db_session, queue=queue, agent=await make_agent(db_session), rotation_key="0" * 16
        )
        assert membership.rotation_key == "0" * 16

    async def test_key_is_immutable_across_leave_and_rejoin(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], db_session: AsyncSession
    ) -> None:
        queue = await make_queue(db_session)
        membership = await make_membership(
            db_session, queue=queue, agent=await make_agent(db_session)
        )
        original = membership.rotation_key
        membership.active = False
        membership.left_at = utcnow()
        await db_session.commit()
        membership.active = True
        membership.joined_at = utcnow()
        membership.left_at = None
        await db_session.commit()
        async with db_sessionmaker() as fresh:
            loaded = await fresh.get(Membership, membership.id)
            assert loaded is not None
            assert loaded.rotation_key == original

    async def test_members_of_one_queue_get_distinct_keys(self, db_session: AsyncSession) -> None:
        queue = await make_queue(db_session)
        keys = {
            (
                await make_membership(db_session, queue=queue, agent=await make_agent(db_session))
            ).rotation_key
            for _ in range(MEMBER_COUNT)
        }
        assert len(keys) == MEMBER_COUNT


def _create_app() -> Any:
    """Import lazily so an app-composition problem cannot break the model tests."""
    from agentboard.app import create_app

    return use_throwaway_db(create_app())  # `/healthz` probes the DB: never the default file


class TestAppBoots:
    """`create_app()` boots and `GET /healthz` -> 200 (WP-A acceptance criteria)."""

    async def test_healthz_ok(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Other tests in this process may have left background-loop failures behind.
        monkeypatch.setattr("agentboard.readiness.get_loop_status", dict)
        app = _create_app()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/healthz")
        assert response.status_code == status.HTTP_200_OK
        # T-130: readiness contract (no lifespan ran, so the schema was not checked).
        assert response.json() == {
            "status": "ok",
            "db": "ok",
            "schema": "unchecked",
            "loops": {},
            "rate_limit_flood": [],
            "mail_budget_low": [],
        }

    async def test_oversize_request_body_returns_413(self) -> None:
        app = _create_app()
        settings = get_settings()
        oversize = b"x" * (settings.max_request_body_bytes + 1)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/healthz",
                content=oversize,
                headers={"content-type": "application/octet-stream"},
            )
        assert response.status_code == status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
        body = response.json()
        assert body["error"]["code"] == "request_too_large"
        assert body["error"]["request_id"]

    async def test_request_id_header_echoed(self) -> None:
        app = _create_app()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/healthz", headers={"X-Request-Id": "req_fixed_123"})
        assert response.headers["x-request-id"] == "req_fixed_123"

    async def test_404_uses_error_envelope(self) -> None:
        app = _create_app()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/this-route-does-not-exist")
        assert response.status_code == status.HTTP_404_NOT_FOUND
        body = response.json()
        assert body["error"]["code"] == "not_found"
        assert body["error"]["request_id"]

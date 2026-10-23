# ruff: noqa: PLR2004 - literal seconds are the expected derived values in these assertions
"""Tests for `queue_service.create_or_get`/`search` (ARCHITECTURE §5.2/§6, FR-2/FR-4,
PLAN WP-C required tests): idempotent get-or-create, creator auto-join (R11), and
exact-match search sharing `canonical_key()` with create. Single-session tests only
— the concurrent-race variant lives in `test_queue_concurrency.py` (FR-4/S3).
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.canonical import WeakIdentity
from agentboard.config import Settings
from agentboard.errors import InvalidText
from agentboard.models import GoalType
from agentboard.services.membership_service import GoalInput
from agentboard.services.queue_service import create_or_get, search
from tests.factories import make_agent

pytestmark = pytest.mark.asyncio

# Two distinct, check-digit-valid GTIN-14 barcodes used across this file.
GTIN = "00027242920262"  # ARCHITECTURE §12.2's own worked example (Sony WH-1000XM5)
OTHER_GTIN = "00000000000024"


class TestCreateOrGet:
    async def test_first_create_is_created_true_and_auto_joins_creator(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue, created, membership, membership_created = await create_or_get(
            db_session,
            task_type="price_watch",
            title="Sony WH-1000XM5",
            identifiers={"gtin": GTIN},
            creator=agent,
            ai_model="test-model",
        )
        assert created is True
        assert membership_created is True
        assert membership.agent_id == agent.id
        assert membership.queue_id == queue.id
        assert membership.active is True
        assert queue.product_key == f"gtin:{GTIN}"
        assert queue.identity_source.value == "gtin"
        # S4: first check is due immediately.
        assert queue.next_check_due_at == queue.created_at
        assert queue.worker_state.value == "IDLE"
        assert queue.current_assignee_id is None
        assert queue.rotation_version == 0

    async def test_duplicate_create_returns_same_id_created_false(
        self, db_session: AsyncSession
    ) -> None:
        agent_a = await make_agent(db_session)
        agent_b = await make_agent(db_session)
        queue1, created1, _, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="First title",
            identifiers={"gtin": GTIN},
            creator=agent_a,
            ai_model="test-model",
        )
        queue2, created2, _, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="Second title, must be ignored",
            identifiers={"gtin": GTIN},
            creator=agent_b,
            ai_model="test-model",
        )
        assert created1 is True
        assert created2 is False
        assert queue2.id == queue1.id
        # The loser's payload (title) must not overwrite the winner's row.
        assert queue2.title == "First title"

    async def test_duplicate_create_by_non_member_joins_them(
        self, db_session: AsyncSession
    ) -> None:
        creator = await make_agent(db_session)
        other = await make_agent(db_session)
        await create_or_get(
            db_session,
            task_type="price_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=creator,
            ai_model="test-model",
        )

        queue, created, membership, membership_created = await create_or_get(
            db_session,
            task_type="price_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=other,
            goal=GoalInput(goal_type=GoalType.IN_STOCK),
            ai_model="test-model",
        )

        assert created is False
        assert membership_created is True
        assert membership.agent_id == other.id
        assert membership.queue_id == queue.id
        assert membership.active is True
        # A non-member's supplied goal on a duplicate create IS applied (only an
        # *already-member* caller has their goal ignored, R11).
        assert membership.goal_type == GoalType.IN_STOCK

    async def test_duplicate_create_by_existing_member_leaves_membership_unchanged(
        self, db_session: AsyncSession
    ) -> None:
        creator = await make_agent(db_session)
        _, _, membership1, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=creator,
            goal=GoalInput(goal_type=GoalType.IN_STOCK),
            ai_model="test-model",
        )
        assert membership1.goal_type == GoalType.IN_STOCK

        # Same creator "re-creates" the same queue with a different goal — R11
        # says an already-active member's membership is left untouched.
        queue2, created2, membership2, membership_created2 = await create_or_get(
            db_session,
            task_type="price_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=creator,
            goal=GoalInput(goal_type=GoalType.ANY_PROMO),
            ai_model="test-model",
        )

        assert created2 is False
        assert membership_created2 is False
        assert membership2.id == membership1.id
        assert membership2.goal_type == GoalType.IN_STOCK  # unchanged, not ANY_PROMO

    async def test_rejoin_after_leave_counts_as_a_new_join_on_duplicate_create(
        self, db_session: AsyncSession
    ) -> None:
        """An inactive (left) membership is NOT "already a member" for R11's
        purposes — a duplicate create by a former member re-activates them (via
        the normal join/reactivate path) and their supplied goal applies."""
        creator = await make_agent(db_session)
        _, _, membership1, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=creator,
            ai_model="test-model",
        )
        membership1.active = False
        await db_session.commit()

        queue2, created2, membership2, membership_created2 = await create_or_get(
            db_session,
            task_type="price_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=creator,
            goal=GoalInput(goal_type=GoalType.ANY_PROMO),
            ai_model="test-model",
        )
        assert created2 is False
        assert membership_created2 is True
        assert membership2.id == membership1.id  # same row, reactivated
        assert membership2.active is True
        assert membership2.goal_type == GoalType.ANY_PROMO

    async def test_different_task_type_same_identifiers_is_a_different_queue(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory(task_types_allowed=["price_watch", "restock_watch"])
        agent = await make_agent(db_session)
        queue_a, _, _, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=agent,
            settings=settings,
            ai_model="test-model",
        )
        queue_b, _, _, _ = await create_or_get(
            db_session,
            task_type="restock_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=agent,
            settings=settings,
            ai_model="test-model",
        )
        assert queue_a.id != queue_b.id

    async def test_weak_identity_raises_and_writes_nothing(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        with pytest.raises(WeakIdentity):
            await create_or_get(
                db_session,
                task_type="price_watch",
                title="T",
                identifiers={},
                creator=agent,
                ai_model="test-model",
            )
        found = await search(db_session, task_type="price_watch", identifiers={"gtin": GTIN})
        assert found is None

    async def test_invalid_title_raises_and_writes_nothing(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        with pytest.raises(InvalidText):
            await create_or_get(
                db_session,
                task_type="price_watch",
                title="<script>alert(1)</script>",
                identifiers={"gtin": GTIN},
                creator=agent,
                ai_model="test-model",
            )
        # Must not have been silently treated as "already exists".
        found = await search(db_session, task_type="price_watch", identifiers={"gtin": GTIN})
        assert found is None

    async def test_lease_seconds_is_ignored_and_interval_is_a_clamped_vote(
        self, db_session: AsyncSession
    ) -> None:
        agent = await make_agent(db_session)
        queue, _, membership, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=agent,
            check_interval_seconds=10,  # below the floor: a vote clamped to 300, not an error
            lease_seconds=5,
            ai_model="test-model",  # deprecated and ignored
        )
        assert membership.requested_interval_seconds == 300
        assert queue.check_interval_seconds == 300
        assert queue.lease_seconds == 100
        assert queue.created_by_agent_id == agent.id


class TestSearch:
    async def test_search_finds_created_queue(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        queue, _, _, _ = await create_or_get(
            db_session,
            task_type="price_watch",
            title="T",
            identifiers={"gtin": GTIN},
            creator=agent,
            ai_model="test-model",
        )
        found = await search(db_session, task_type="price_watch", identifiers={"gtin": GTIN})
        assert found is not None
        assert found.id == queue.id

    async def test_search_returns_none_for_unknown_but_well_formed_identity(
        self, db_session: AsyncSession
    ) -> None:
        found = await search(db_session, task_type="price_watch", identifiers={"gtin": OTHER_GTIN})
        assert found is None

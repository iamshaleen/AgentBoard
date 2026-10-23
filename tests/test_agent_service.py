# ruff: noqa: PLR2004 - literal counts are the expected values in these assertions
"""`agent_service`: memberships page / disable / deactivate / user disable
(DESIGN_ADDENDUM §1.7, §18.1.7; CR-13, SEC-8, BL-10)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.config import Settings
from agentboard.errors import InvalidCursor
from agentboard.models import (
    Agent,
    ConsoleSession,
    Membership,
    TaskQueue,
    User,
    WebhookSubscription,
    WorkerState,
)
from agentboard.rotation.state_machine import advance_rotation
from agentboard.services import account_service, agent_service
from agentboard.services.agent_service import AgentNotFound
from agentboard.services.membership_service import join
from tests.factories import (
    make_agent,
    make_console_session,
    make_queue,
    make_user,
    make_webhook_subscription,
)

NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _later(seconds: float) -> datetime:
    return NOW + timedelta(seconds=seconds)


class TestMembershipsPage:
    async def test_memberships_page_is_user_level_and_keyset_paginated(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        agent = await make_agent(db_session)
        for n in range(5):
            queue = await make_queue(db_session, now=NOW)
            await join(
                db_session,
                queue=queue,
                agent=agent,
                settings=settings,
                now=_later(n),
                ai_model="test-model",
            )
        user_id = agent.user_id
        first = await agent_service.memberships_page(
            db_session, user_id=user_id, limit=2, cursor=None
        )
        assert len(first.items) == 2
        assert first.next_cursor is not None
        seen = [m.id for m in first.items]
        cursor: str | None = first.next_cursor
        while cursor is not None:
            page = await agent_service.memberships_page(
                db_session, user_id=user_id, limit=2, cursor=cursor
            )
            seen.extend(m.id for m in page.items)
            cursor = page.next_cursor
        assert len(seen) == len(set(seen)) == 5
        newest_first = await agent_service.memberships_page(
            db_session, user_id=user_id, limit=100, cursor=None
        )
        joined = [m.joined_at for m in newest_first.items]
        assert joined == sorted(joined, reverse=True)
        assert newest_first.next_cursor is None

    async def test_every_agent_of_the_user_sees_the_same_memberships(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        """§18.1.5: reads are user-level; another user's memberships never show up."""
        settings = settings_factory()
        first = await make_agent(db_session)
        second = await make_agent(db_session, user_id=first.user_id)
        stranger = await make_agent(db_session)
        queue = await make_queue(db_session, now=NOW)
        await join(
            db_session, queue=queue, agent=first, settings=settings, now=NOW, ai_model="test-model"
        )
        await join(
            db_session,
            queue=await make_queue(db_session, now=NOW),
            agent=stranger,
            now=NOW,
            ai_model="test-model",
        )
        page = await agent_service.memberships_page(
            db_session, user_id=second.user_id, limit=10, cursor=None
        )
        assert [m.queue_id for m in page.items] == [queue.id]
        assert page.items[0].agent_id == first.id  # the holder, not the reader

    async def test_active_only_filter(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        agent = await make_agent(db_session)
        live = await make_queue(db_session, now=NOW)
        gone = await make_queue(db_session, now=NOW)
        await join(
            db_session, queue=live, agent=agent, settings=settings, now=NOW, ai_model="test-model"
        )
        member, _ = await join(
            db_session, queue=gone, agent=agent, settings=settings, now=NOW, ai_model="test-model"
        )
        member.active = False
        await db_session.commit()
        both = await agent_service.memberships_page(
            db_session, user_id=agent.user_id, limit=10, cursor=None
        )
        active = await agent_service.memberships_page(
            db_session, user_id=agent.user_id, limit=10, cursor=None, active_only=True
        )
        assert len(both.items) == 2
        assert [m.queue_id for m in active.items] == [live.id]

    async def test_memberships_page_rejects_a_bad_cursor(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        with pytest.raises(InvalidCursor):
            await agent_service.memberships_page(
                db_session, user_id=agent.user_id, limit=10, cursor="%%"
            )


class TestDisable:
    async def _world(
        self, session: AsyncSession, settings: Settings
    ) -> tuple[Agent, Agent, TaskQueue, TaskQueue, Membership, Membership]:
        victim = await make_agent(session)
        other = await make_agent(session)
        assigned_queue = await make_queue(session, now=NOW)
        idle_queue = await make_queue(session, now=NOW)
        v1, _ = await join(
            session,
            queue=assigned_queue,
            agent=victim,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        await join(
            session,
            queue=assigned_queue,
            agent=other,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        v2, _ = await join(
            session,
            queue=idle_queue,
            agent=victim,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        return victim, other, assigned_queue, idle_queue, v1, v2

    async def test_disable_vacates_rotation_and_deactivates_memberships_and_webhooks(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        victim, other, queue1, queue2, v1, v2 = await self._world(db_session, settings)
        # make the victim the current assignee of queue1
        await db_session.execute(
            sa.update(Membership).where(Membership.id == v1.id).values(rotation_key="a")
        )
        await db_session.execute(
            sa.update(Membership)
            .where(Membership.queue_id == queue1.id, Membership.user_id == other.user_id)
            .values(rotation_key="b")
        )
        await db_session.commit()
        await db_session.refresh(v1)
        queue1 = await advance_rotation(db_session, queue1, settings=settings, now=_later(1))
        await db_session.commit()
        assert queue1.current_assignee_id == v1.id
        subscription = await make_webhook_subscription(db_session, membership=v1)
        other_sub_member = (
            await db_session.execute(
                sa.select(Membership).where(
                    Membership.queue_id == queue1.id, Membership.user_id == other.user_id
                )
            )
        ).scalar_one()
        other_subscription = await make_webhook_subscription(
            db_session, membership=other_sub_member
        )
        await db_session.commit()

        result = await agent_service.set_disabled(
            db_session,
            agent_id=victim.id,
            disabled=True,
            reason="abuse",
            actor="operator",
            settings=settings,
        )
        assert result.disabled is True
        assert result.disabled_reason == "abuse"
        assert result.disabled_at is not None

        async def member_row(ident: str) -> Membership:
            row = await db_session.get(Membership, ident, populate_existing=True)
            assert row is not None
            return row

        async def queue_row(ident: str) -> TaskQueue:
            row = await db_session.get(TaskQueue, ident, populate_existing=True)
            assert row is not None
            return row

        async def sub_row(ident: str) -> WebhookSubscription:
            row = await db_session.get(WebhookSubscription, ident, populate_existing=True)
            assert row is not None
            return row

        for member_id in (v1.id, v2.id):
            member = await member_row(member_id)
            assert member.active is False
            assert member.left_at is not None
        assert (await member_row(v1.id)).consecutive_misses == 1  # disabled assignee = vacate
        live_queue = await queue_row(queue1.id)
        assert live_queue.current_assignee_id == other_sub_member.id  # reassigned at once
        assert live_queue.worker_state == WorkerState.ASSIGNED
        assert (await queue_row(queue2.id)).current_assignee_id is None
        assert (await sub_row(subscription.id)).active is False
        assert (await sub_row(other_subscription.id)).active is True

    async def test_disable_recomputes_queue_params(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        queue = await make_queue(db_session, now=NOW)
        a1, a2, a3 = [await make_agent(db_session) for _ in range(3)]
        for agent, vote in ((a1, 300), (a2, 1200), (a3, 3600)):
            await join(
                db_session,
                queue=queue,
                agent=agent,
                requested_interval_seconds=vote,
                settings=settings,
                now=NOW,
                ai_model="test-model",
            )
        await agent_service.set_disabled(
            db_session,
            agent_id=a1.id,
            disabled=True,
            reason="x",
            actor="operator",
            settings=settings,
        )
        fresh = await db_session.get(TaskQueue, queue.id, populate_existing=True)
        assert fresh is not None
        assert fresh.check_interval_seconds == 1200  # lower median of [1200, 3600]

    async def test_enable_clears_flags_but_memberships_stay_inactive(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        victim, _, _, _, v1, _ = await self._world(db_session, settings)
        await agent_service.set_disabled(
            db_session,
            agent_id=victim.id,
            disabled=True,
            reason="x",
            actor="operator",
            settings=settings,
        )
        enabled = await agent_service.set_disabled(
            db_session,
            agent_id=victim.id,
            disabled=False,
            reason="appeal",
            actor="operator",
            settings=settings,
        )
        assert enabled.disabled is False
        assert enabled.disabled_at is None
        assert enabled.disabled_reason is None
        member = await db_session.get(Membership, v1.id, populate_existing=True)
        assert member is not None
        assert member.active is False

    async def test_disable_is_idempotent_and_unknown_agent_is_typed(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        victim, *_ = await self._world(db_session, settings)
        for _ in range(2):
            result = await agent_service.set_disabled(
                db_session,
                agent_id=victim.id,
                disabled=True,
                reason="x",
                actor="operator",
                settings=settings,
            )
            assert result.disabled is True
        with pytest.raises(AgentNotFound) as caught:
            await agent_service.set_disabled(
                db_session, agent_id="nope", disabled=True, reason="x", actor="operator"
            )
        assert caught.value.status_code == 404
        assert caught.value.code == "agent_not_found"

    async def test_deactivate_self(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        victim, _, _, _, v1, _ = await self._world(db_session, settings)
        await agent_service.deactivate_self(db_session, agent=victim, settings=settings)
        fresh = await db_session.get(Agent, victim.id, populate_existing=True)
        assert fresh is not None
        assert fresh.disabled is True
        assert fresh.disabled_reason == "self_deactivated"
        member = await db_session.get(Membership, v1.id, populate_existing=True)
        assert member is not None
        assert member.active is False


class TestDisableOneAgentOfAUser:
    async def test_only_the_memberships_the_agent_holds_are_deactivated(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        """§18.1.7: the key still works for the user's other agents; disabling the holder of a
        membership removes just that membership."""
        settings = settings_factory()
        laptop = await make_agent(db_session, name="laptop")
        phone = await make_agent(db_session, user_id=laptop.user_id, name="phone")
        held_by_laptop = await make_queue(db_session, now=NOW)
        held_by_phone = await make_queue(db_session, now=NOW)
        m_laptop, _ = await join(
            db_session,
            queue=held_by_laptop,
            agent=laptop,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        m_phone, _ = await join(
            db_session,
            queue=held_by_phone,
            agent=phone,
            settings=settings,
            now=NOW,
            ai_model="test-model",
        )
        await agent_service.set_disabled(
            db_session,
            agent_id=laptop.id,
            disabled=True,
            reason="x",
            actor="operator",
            settings=settings,
        )
        gone = await db_session.get(Membership, m_laptop.id, populate_existing=True)
        kept = await db_session.get(Membership, m_phone.id, populate_existing=True)
        assert gone is not None
        assert kept is not None
        assert gone.active is False
        assert kept.active is True
        fresh_phone = await db_session.get(Agent, phone.id, populate_existing=True)
        assert fresh_phone is not None
        assert fresh_phone.disabled is False


class TestSetUserDisabled:
    async def _account(
        self, session: AsyncSession, settings: Settings
    ) -> tuple[User, Agent, Agent, Membership, ConsoleSession]:
        user = await make_user(session)
        one = await make_agent(session, user=user, name="default")
        two = await make_agent(session, user=user, name="laptop")
        queue = await make_queue(session, now=NOW)
        member, _ = await join(
            session, queue=queue, agent=one, settings=settings, now=NOW, ai_model="test-model"
        )
        console = await make_console_session(session, user=user)
        await session.commit()
        return user, one, two, member, console

    async def test_disable_flags_user_agents_and_sessions_then_enable_restores_agents(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        user, one, two, member, console = await self._account(db_session, settings)
        # an agent the user deactivated themselves must stay off after an operator enable
        await agent_service.deactivate_self(db_session, agent=two, settings=settings)
        await agent_service.set_user_disabled(
            db_session,
            user_id=user.id,
            disabled=True,
            reason="abuse",
            actor="operator",
            settings=settings,
        )
        fresh_user = await db_session.get(User, user.id, populate_existing=True)
        assert fresh_user is not None
        assert fresh_user.disabled is True
        assert fresh_user.disabled_reason == "abuse"
        agents = (
            (await db_session.execute(sa.select(Agent).where(Agent.user_id == user.id)))
            .scalars()
            .all()
        )
        assert all(a.disabled for a in agents)  # invariant: user disabled => every agent disabled
        row = await db_session.get(Membership, member.id, populate_existing=True)
        assert row is not None
        assert row.active is False
        revoked = await db_session.get(ConsoleSession, console.id, populate_existing=True)
        assert revoked is not None
        assert revoked.revoked_at is not None

        await agent_service.set_user_disabled(
            db_session,
            user_id=user.id,
            disabled=False,
            reason="appeal",
            actor="operator",
            settings=settings,
        )
        back = await db_session.get(User, user.id, populate_existing=True)
        assert back is not None
        assert back.disabled is False
        first = await db_session.get(Agent, one.id, populate_existing=True)
        second = await db_session.get(Agent, two.id, populate_existing=True)
        assert first is not None
        assert second is not None
        assert first.disabled is False  # disabled by the user switch: back
        assert second.disabled is True  # the user's own deactivation: stays
        assert second.disabled_reason == "self_deactivated"

    async def test_unknown_user_is_typed(self, db_session: AsyncSession) -> None:
        with pytest.raises(account_service.UserNotFound):
            await agent_service.set_user_disabled(
                db_session, user_id="nope", disabled=True, reason="x", actor="operator"
            )

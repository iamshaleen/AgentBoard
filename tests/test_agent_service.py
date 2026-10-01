# ruff: noqa: PLR2004 - literal counts are the expected values in these assertions
"""`agent_service`: register / rotate key / memberships page / disable / deactivate
(DESIGN_ADDENDUM §1.7, §7.4; CR-13, SEC-8, SEC-14, BL-10)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.config import Settings
from agentboard.errors import InvalidCursor, InvalidText, ReservedName
from agentboard.models import Agent, Membership, TaskQueue, WebhookSubscription, WorkerState
from agentboard.rotation.state_machine import advance_rotation
from agentboard.security import api_keys
from agentboard.services import agent_service
from agentboard.services.agent_service import AgentNotFound
from agentboard.services.membership_service import join
from tests.factories import make_agent, make_queue, make_webhook_subscription

NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _later(seconds: float) -> datetime:
    return NOW + timedelta(seconds=seconds)


def _key_matches(agent: Agent, key: str, settings: Settings) -> bool:
    prefix = api_keys.extract_key_prefix(key)
    return prefix == agent.key_prefix and api_keys.verify_api_key(
        key, stored_hash=agent.key_hash, pepper=settings.api_key_pepper
    )


class TestRegister:
    async def test_register_and_memberships_page(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        agent, key = await agent_service.register(
            db_session, display_name="  Price   Bot ", contact=None, settings=settings
        )
        assert agent.display_name == "Price Bot"  # whitespace collapsed by the text policy
        assert key.startswith("ab_")
        assert _key_matches(agent, key, settings)
        assert key not in {agent.key_hash, agent.key_prefix}  # only the hash is stored

        for n in range(5):
            queue = await make_queue(db_session, now=NOW)
            await join(db_session, queue=queue, agent=agent, settings=settings, now=_later(n))
        first = await agent_service.memberships_page(db_session, agent=agent, limit=2, cursor=None)
        assert len(first.items) == 2
        assert first.next_cursor is not None
        seen = [m.id for m in first.items]
        cursor: str | None = first.next_cursor
        while cursor is not None:
            page = await agent_service.memberships_page(
                db_session, agent=agent, limit=2, cursor=cursor
            )
            seen.extend(m.id for m in page.items)
            cursor = page.next_cursor
        assert len(seen) == len(set(seen)) == 5
        newest_first = await agent_service.memberships_page(
            db_session, agent=agent, limit=100, cursor=None
        )
        joined = [m.joined_at for m in newest_first.items]
        assert joined == sorted(joined, reverse=True)
        assert newest_first.next_cursor is None

    async def test_memberships_page_rejects_a_bad_cursor(self, db_session: AsyncSession) -> None:
        agent = await make_agent(db_session)
        with pytest.raises(InvalidCursor):
            await agent_service.memberships_page(db_session, agent=agent, limit=10, cursor="%%")

    async def test_text_policy_and_reserved_names(self, db_session: AsyncSession) -> None:
        with pytest.raises(InvalidText):
            await agent_service.register(db_session, display_name="bad\x00name", contact=None)
        with pytest.raises(ReservedName):
            await agent_service.register(db_session, display_name="SYSTEM: admin", contact=None)
        with pytest.raises(InvalidText):
            await agent_service.register(db_session, display_name="ok", contact="a\r\nb")
        count = (
            await db_session.execute(sa.select(sa.func.count()).select_from(Agent))
        ).scalar_one()
        assert count == 0

    async def test_register_retries_a_genuine_prefix_collision(
        self, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        taken = await make_agent(db_session, key_prefix="dupprefx")
        taken_prefix = taken.key_prefix
        await db_session.commit()
        real = api_keys.generate_api_key
        calls: list[str] = []

        def fake(*, pepper: str | None = None) -> api_keys.GeneratedApiKey:
            generated = real(pepper=pepper)
            if not calls:
                generated = api_keys.GeneratedApiKey(
                    full_key=generated.full_key,
                    key_prefix=taken_prefix,
                    key_hash=generated.key_hash,
                )
            calls.append(generated.key_prefix)
            return generated

        monkeypatch.setattr(agent_service, "generate_api_key", fake)
        agent, _ = await agent_service.register(db_session, display_name="Retry", contact=None)
        assert len(calls) == 2
        assert agent.key_prefix != taken_prefix

    async def test_register_non_prefix_integrity_error_not_retried(
        self, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """SEC-14: a DB CHECK failure is not a key collision - it must propagate at once
        (it used to be retried five times and surface as an opaque 500)."""
        real = api_keys.generate_api_key
        calls: list[int] = []

        def counting(*, pepper: str | None = None) -> api_keys.GeneratedApiKey:
            calls.append(1)
            return real(pepper=pepper)

        monkeypatch.setattr(agent_service, "generate_api_key", counting)
        monkeypatch.setattr(agent_service, "validate_display_name", lambda value, **_: value)
        with pytest.raises(sa.exc.IntegrityError):
            await agent_service.register(db_session, display_name="", contact=None)  # CHECK
        assert calls == [1]


class TestKeyRotation:
    async def test_rotate_key_invalidates_old_key_immediately(
        self, db_session: AsyncSession, settings_factory: Callable[..., Settings]
    ) -> None:
        settings = settings_factory()
        agent, old_key = await agent_service.register(
            db_session, display_name="Rotator", contact=None, settings=settings
        )
        assert agent.key_rotated_at is None
        rotated, new_key = await agent_service.rotate_key(
            db_session, agent=agent, settings=settings
        )
        assert rotated.id == agent.id
        assert new_key != old_key
        assert rotated.key_rotated_at is not None
        fresh = await db_session.get(Agent, agent.id, populate_existing=True)
        assert fresh is not None
        assert not _key_matches(fresh, old_key, settings)  # no grace window
        assert _key_matches(fresh, new_key, settings)
        by_old_prefix = await db_session.execute(
            sa.select(Agent).where(Agent.key_prefix == api_keys.extract_key_prefix(old_key))
        )
        assert by_old_prefix.scalar_one_or_none() is None


class TestDisable:
    async def _world(
        self, session: AsyncSession, settings: Settings
    ) -> tuple[Agent, Agent, TaskQueue, TaskQueue, Membership, Membership]:
        victim = await make_agent(session)
        other = await make_agent(session)
        assigned_queue = await make_queue(session, now=NOW)
        idle_queue = await make_queue(session, now=NOW)
        v1, _ = await join(session, queue=assigned_queue, agent=victim, settings=settings, now=NOW)
        await join(session, queue=assigned_queue, agent=other, settings=settings, now=NOW)
        v2, _ = await join(session, queue=idle_queue, agent=victim, settings=settings, now=NOW)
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
            .where(Membership.queue_id == queue1.id, Membership.agent_id == other.id)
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
                    Membership.queue_id == queue1.id, Membership.agent_id == other.id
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

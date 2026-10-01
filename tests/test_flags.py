"""Flags and disputes (DESIGN_ADDENDUM §3.5, BL-9 / SEC-20): no self-flag, no late-joiner
pile-on, a relative dispute threshold that two Sybils cannot reach in a real queue, the
24 h window, a sticky `disputed_at`, and no rotation cost for the publisher.

File-backed engine; every flag goes through its own session and results are re-read
through a fresh one (CR-11).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import policy
from agentboard.config import Settings
from agentboard.errors import (
    AlreadyFlagged,
    CannotFlagOwnUpdate,
    FlagNotAllowed,
    FlagWindowClosed,
    InvalidText,
    NotAMember,
    StatusNotFound,
)
from agentboard.models import Agent, FlagReason, Membership, StatusFlag, StatusUpdate
from agentboard.services import flag_service
from agentboard.services.flag_service import FlagResult
from tests.test_status_service import T0, World, make_world

PUBLISHED_AT = T0 + timedelta(seconds=10)  # `World.pub` publishes 10 s into the turn
FLAG_AT = PUBLISHED_AT + timedelta(minutes=5)
DAY = timedelta(days=1)


@pytest.fixture
def settings(settings_factory: Callable[..., Settings]) -> Settings:
    return settings_factory()


async def flag(
    world: World,
    flagger: str,
    update_id: str,
    *,
    now: datetime = FLAG_AT,
    note: str | None = None,
    reason: FlagReason = FlagReason.WRONG_PRICE,
) -> FlagResult:
    async with world.sm() as session:
        membership = await session.get(Membership, world.actors[flagger].membership_id)
        assert membership is not None
        return await flag_service.flag(
            session,
            status_update_id=update_id,
            membership=membership,
            reason=reason,
            note=note,
            settings=world.settings,
            now=now,
        )


async def published(world: World, name: str = "p") -> str:
    result = await world.pub(name, at=T0, price_minor=1)
    return result.status_update.id


async def persisted(world: World, update_id: str) -> tuple[int, datetime | None, int]:
    """`(flags_count, disputed_at, StatusFlag rows)` as a fresh session sees them."""
    async with world.sm() as session:
        row = await session.get(StatusUpdate, update_id)
        assert row is not None
        rows = (
            await session.execute(
                sa.select(sa.func.count())
                .select_from(StatusFlag)
                .where(StatusFlag.status_update_id == update_id)
            )
        ).scalar_one()
        return row.flags_count, row.disputed_at, rows


# --- who may flag --------------------------------------------------------------------------


class TestWhoMayFlag:
    async def test_publisher_cannot_flag_own_update(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """The reviewer's `live_status.py`: publisher self-flag `201`, then ONE Sybil flag
        disputed the update."""
        world = await make_world(file_sessionmaker, settings, ["p", "sybil", "honest"])
        update_id = await published(world)
        with pytest.raises(CannotFlagOwnUpdate) as exc:
            await flag(world, "p", update_id)
        assert exc.value.status_code == 403  # noqa: PLR2004 - documented status
        assert await persisted(world, update_id) == (0, None, 0)

    async def test_late_joiner_cannot_flag(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "old"])
        update_id = await published(world)
        created = (await world.update(update_id)).created_at
        await world.add_member("late", joined_at=created + timedelta(seconds=1))
        with pytest.raises(FlagNotAllowed) as exc:
            await flag(world, "late", update_id)
        assert exc.value.reason == "joined_after_update"
        assert (exc.value.code, exc.value.status_code) == ("flag_not_allowed", 403)
        # a member who re-joined after the update is a late joiner too (joined_at = rejoin)
        async with file_sessionmaker() as session:
            await session.execute(
                sa.update(Membership)
                .where(Membership.id == world.actors["old"].membership_id)
                .values(joined_at=created + timedelta(minutes=1))
            )
            await session.commit()
        with pytest.raises(FlagNotAllowed):
            await flag(world, "old", update_id)
        assert await persisted(world, update_id) == (0, None, 0)

    async def test_member_who_joined_at_publication_instant_may_flag(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p"])
        update_id = await published(world)
        created = (await world.update(update_id)).created_at
        await world.add_member("exact", joined_at=created)
        result = await flag(world, "exact", update_id)
        assert result.flags_count == 1

    async def test_non_members_and_unknown_updates(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "member"])
        elsewhere = await make_world(file_sessionmaker, settings, ["stranger"])
        update_id = await published(world)
        # a member of ANOTHER queue
        async with file_sessionmaker() as session:
            stranger = await session.get(Membership, elsewhere.actors["stranger"].membership_id)
            assert stranger is not None
            with pytest.raises(NotAMember):
                await flag_service.flag(
                    session,
                    status_update_id=update_id,
                    membership=stranger,
                    reason=FlagReason.SPAM,
                    settings=settings,
                    now=FLAG_AT,
                )
        # an ex-member
        async with file_sessionmaker() as session:
            await session.execute(
                sa.update(Membership)
                .where(Membership.id == world.actors["member"].membership_id)
                .values(active=False, left_at=T0 + timedelta(minutes=1))
            )
            await session.commit()
        with pytest.raises(NotAMember):
            await flag(world, "member", update_id)
        with pytest.raises(StatusNotFound):
            await flag(world, "p", "00000000-0000-0000-0000-000000000000")
        assert await persisted(world, update_id) == (0, None, 0)

    async def test_duplicate_flag_is_already_flagged(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "a", "b", "c"])
        update_id = await published(world)
        await flag(world, "a", update_id)
        with pytest.raises(AlreadyFlagged):
            await flag(world, "a", update_id)
        assert await persisted(world, update_id) == (1, None, 1)  # counted once

    async def test_flag_window_closed(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "a", "b"])
        update_id = await published(world)
        created = (await world.update(update_id)).created_at
        with pytest.raises(FlagWindowClosed):
            await flag(world, "a", update_id, now=created + DAY + timedelta(seconds=1))
        assert await persisted(world, update_id) == (0, None, 0)
        # the last instant of the window still counts
        result = await flag(world, "a", update_id, now=created + DAY)
        assert result.flags_count == 1

    async def test_note_is_validated_and_stored(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "a", "b"])
        update_id = await published(world)
        for bad, why in (
            ("hi\x00", "control_character"),
            ("<b>x</b>", "markup"),
            ("x" * 501, "too_long"),
        ):
            with pytest.raises(InvalidText) as exc:
                await flag(world, "a", update_id, note=bad)
            assert exc.value.reason == why
        assert await persisted(world, update_id) == (0, None, 0)
        await flag(world, "a", update_id, note="  price   was 20 ")
        async with file_sessionmaker() as session:
            note = (await session.execute(sa.select(StatusFlag.note))).scalar_one()
        assert note == "price was 20"


# --- disputes ------------------------------------------------------------------------------------


class TestDisputeThreshold:
    async def test_relative_threshold_large_queue_two_sybils_insufficient(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """BL-9 / SEC-20: with an absolute threshold of 2, two free accounts disputed every
        honest update. In a 60-member queue the quorum is now 15 flags."""
        world = await make_world(file_sessionmaker, settings, ["p", "sybil1", "sybil2"])
        for i in range(57):
            await world.add_member(f"m{i}")
        update_id = await published(world)  # E = 59 -> ceil(59 * 25 %) = 15
        expected = policy.dispute_threshold(59, settings)
        assert expected == 15  # noqa: PLR2004 - documented in the test name
        for name in ("sybil1", "sybil2"):
            result = await flag(world, name, update_id)
            assert (result.disputed, result.threshold) == (False, expected)
        assert (await persisted(world, update_id))[1] is None

    @pytest.mark.parametrize(
        ("others", "threshold"), [(1, 1), (2, 2), (4, 2), (8, 2), (12, 3), (40, 10)]
    )
    async def test_dispute_lands_exactly_at_the_threshold(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        others: int,
        threshold: int,
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p"])
        names = [f"m{i}" for i in range(others)]
        for name in names:
            await world.add_member(name)
        update_id = await published(world)
        assert policy.dispute_threshold(others, settings) == threshold
        for count, name in enumerate(names, start=1):
            result = await flag(world, name, update_id, now=FLAG_AT + timedelta(seconds=count))
            assert result.flags_count == count
            assert result.threshold == threshold
            assert result.disputed == (count >= threshold), count
            assert result.newly_disputed == (count == threshold)
            if count == threshold:
                break
        flags_count, disputed_at, rows = await persisted(world, update_id)
        assert (flags_count, rows) == (threshold, threshold)
        assert disputed_at is not None

    async def test_two_member_queue_threshold_one(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """Publisher + one other member: the only possible flagger is a quorum by itself."""
        world = await make_world(file_sessionmaker, settings, ["p", "other"])
        update_id = await published(world)
        result = await flag(world, "other", update_id)
        assert (result.flags_count, result.threshold, result.disputed) == (1, 1, True)
        assert result.status_update.disputed_at == FLAG_AT

    async def test_disabled_and_inactive_members_do_not_inflate_the_quorum(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "a", "ghost", "banned"])
        update_id = await published(world)
        async with file_sessionmaker() as session:
            await session.execute(
                sa.update(Membership)
                .where(Membership.id == world.actors["ghost"].membership_id)
                .values(active=False, left_at=T0 + timedelta(minutes=1))
            )
            await session.execute(
                sa.update(Agent)
                .where(Agent.id == world.actors["banned"].agent_id)
                .values(disabled=True)
            )
            await session.commit()
        result = await flag(world, "a", update_id)  # E = 1 (only `a`)
        assert (result.threshold, result.disputed) == (1, True)

    async def test_dead_members_do_not_make_a_dispute_unreachable(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """DR-8 (T-117): 3 live flaggers + 30 quarantined (dead) members. `E` counts only the
        live ones (3 -> threshold 2); counting everyone would need 9 flags, more than the 3 live
        members can ever cast."""
        world = await make_world(file_sessionmaker, settings, ["p", "a", "b", "c"])
        for i in range(30):
            await world.add_member(
                f"dead{i}", quarantine_level=2, quarantined_until=FLAG_AT + timedelta(hours=3)
            )
        update_id = await published(world)
        first = await flag(world, "a", update_id)
        assert (first.threshold, first.disputed) == (2, False)
        assert policy.dispute_threshold(33, settings) == 9  # noqa: PLR2004 - the old, unreachable one
        second = await flag(world, "b", update_id, now=FLAG_AT + timedelta(seconds=1))
        assert (second.flags_count, second.threshold, second.disputed) == (2, 2, True)

    async def test_a_quarantine_that_has_ended_counts_the_member_again(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "a"])
        for i in range(10):
            await world.add_member(
                f"back{i}", quarantine_level=1, quarantined_until=FLAG_AT - timedelta(seconds=1)
            )
        update_id = await published(world)
        result = await flag(world, "a", update_id)  # E = 11 (a + 10 released) -> ceil(2.75) = 3
        assert (result.threshold, result.disputed) == (
            policy.dispute_threshold(11, settings),
            False,
        )
        assert result.threshold == 3  # noqa: PLR2004

    async def test_members_who_joined_after_the_update_do_not_count(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "a", "b", "c"])
        update_id = await published(world)
        created = (await world.update(update_id)).created_at
        for i in range(20):
            await world.add_member(f"late{i}", joined_at=created + timedelta(seconds=1))
        result = await flag(world, "a", update_id)  # E = 3 live, not 23
        assert (result.threshold, result.disputed) == (2, False)

    async def test_a_quarantined_flagger_still_counts_itself(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """The flagging member is a real flagger even when it is quarantined itself, so `E` is
        never 0 for a queue with a flagger (threshold 1, not an unreachable or arbitrary one)."""
        world = await make_world(file_sessionmaker, settings, ["p"])
        await world.add_member(
            "q", quarantine_level=1, quarantined_until=FLAG_AT + timedelta(hours=1)
        )
        await world.add_member(
            "q2", quarantine_level=1, quarantined_until=FLAG_AT + timedelta(hours=1)
        )
        update_id = await published(world)
        result = await flag(world, "q", update_id)  # E = 1 (only the flagger): 1 flag disputes
        assert (result.threshold, result.disputed) == (1, True)

    async def test_disputed_at_sticky_and_set_once(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "a", "b", "c", "d"])
        update_id = await published(world)
        await flag(world, "a", update_id, now=FLAG_AT)
        crossing = await flag(world, "b", update_id, now=FLAG_AT + timedelta(minutes=1))
        assert crossing.newly_disputed is True
        first_at = (await persisted(world, update_id))[1]
        assert first_at == FLAG_AT + timedelta(minutes=1)

        later = await flag(world, "c", update_id, now=FLAG_AT + timedelta(minutes=9))
        assert (later.disputed, later.newly_disputed, later.flags_count) == (True, False, 3)
        assert (await persisted(world, update_id))[1] == first_at  # not moved

        # the electorate shrinks so the threshold would now be lower/higher: still disputed
        async with file_sessionmaker() as session:
            await session.execute(
                sa.update(Membership)
                .where(Membership.id != world.actors["p"].membership_id)
                .values(active=False, left_at=FLAG_AT + timedelta(hours=1))
            )
            await session.commit()
        assert (await persisted(world, update_id))[1] == first_at

    async def test_concurrent_flags_dispute_exactly_once(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "a", "b", "c", "d"])
        update_id = await published(world)  # E = 4 -> threshold 2

        async def one(name: str, i: int) -> FlagResult:
            return await flag(world, name, update_id, now=FLAG_AT + timedelta(seconds=i))

        results = await asyncio.gather(*(one(n, i) for i, n in enumerate("abcd")))
        assert sorted(r.flags_count for r in results) == [1, 2, 3, 4]
        assert sum(r.newly_disputed for r in results) == 1
        flags_count, disputed_at, rows = await persisted(world, update_id)
        assert (flags_count, rows) == (4, 4)
        assert disputed_at is not None

    async def test_result_reports_this_flags_own_count_not_a_later_racers(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """Deterministic pin for the count captured atomically inside the flag's SAVEPOINT:
        a second flag (which also crosses the threshold and disputes the update) lands
        right after the first flag's commit. The first caller must still be told its own
        `flags_count == 1`, not disputed, not newly disputed."""
        world = await make_world(file_sessionmaker, settings, ["p", "a", "b", "c", "d"])
        update_id = await published(world)  # E = 4 -> threshold 2
        racer: list[FlagResult] = []

        async with world.sm() as session:
            membership = await session.get(Membership, world.actors["a"].membership_id)
            assert membership is not None
            real_commit = session.commit

            async def commit_then_race() -> None:
                await real_commit()
                if not racer:
                    racer.append(
                        await flag(world, "b", update_id, now=FLAG_AT + timedelta(seconds=1))
                    )

            session.commit = commit_then_race  # type: ignore[method-assign]
            first = await flag_service.flag(
                session,
                status_update_id=update_id,
                membership=membership,
                reason=FlagReason.WRONG_PRICE,
                note=None,
                settings=world.settings,
                now=FLAG_AT,
            )

        assert (first.flags_count, first.disputed, first.newly_disputed) == (1, False, False)
        assert first.threshold == 2  # noqa: PLR2004 - E = 4 -> threshold 2
        assert (racer[0].flags_count, racer[0].disputed, racer[0].newly_disputed) == (
            2,
            True,
            True,
        )
        flags_count, disputed_at, rows = await persisted(world, update_id)
        assert (flags_count, rows) == (2, 2)
        assert disputed_at is not None

    async def test_disputes_do_not_cost_the_publisher_turns(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """§3.5: a flag quorum is Sybil-reachable, so it must not become a rotation
        penalty for the publisher."""
        world = await make_world(file_sessionmaker, settings, ["p", "a", "b"])
        update_id = await published(world)
        before_member = await world.membership("p")
        before_queue = await world.queue()
        await flag(world, "a", update_id)
        assert (await flag(world, "b", update_id)).disputed
        after_member = await world.membership("p")
        after_queue = await world.queue()
        assert (
            after_member.consecutive_misses,
            after_member.publish_count,
            after_member.quarantine_level,
            after_member.quarantined_until,
        ) == (
            before_member.consecutive_misses,
            before_member.publish_count,
            before_member.quarantine_level,
            before_member.quarantined_until,
        )
        assert after_queue.rotation_version == before_queue.rotation_version
        assert after_queue.next_check_due_at == before_queue.next_check_due_at


# --- events -----------------------------------------------------------------------


class TestFlagEvents:
    async def test_denied_and_accepted_flags_are_logged_without_secrets(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        world = await make_world(file_sessionmaker, settings, ["p", "a"])
        update_id = await published(world)
        with caplog.at_level(logging.INFO, logger="agentboard.services.flag"):
            with pytest.raises(CannotFlagOwnUpdate):
                await flag(world, "p", update_id)
            await flag(world, "a", update_id)  # E = 1 -> disputes
        by_message = {r.getMessage(): r for r in caplog.records}
        assert by_message["flag.rejected"].code == "cannot_flag_own_update"  # type: ignore[attr-defined]
        created = by_message["flag.created"]
        assert (created.flags_count, created.threshold) == (1, 1)  # type: ignore[attr-defined]
        assert created.queue_id == world.queue_id  # type: ignore[attr-defined]
        disputed = by_message["status.disputed"]
        assert disputed.status_update_id == update_id  # type: ignore[attr-defined]
        for record in caplog.records:
            assert "api_key" not in record.__dict__

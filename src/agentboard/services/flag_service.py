"""flag_service.py — flags and disputes on a published status update (DESIGN_ADDENDUM
§3.5, supersedes ARCH §9 "Flagging"). Transport-agnostic (CODING_STANDARDS §3).

Rules (all typed errors from `agentboard.errors`):

- the publisher's own **account** may not flag its update, whichever of its agents published or
  flags (`CannotFlagOwnUpdate`, D-1);
- the flagger must have been a member when the update was published — a member who
  (re)joined afterwards cannot pile on (`FlagNotAllowed(reason="joined_after_update")`);
- only within `FLAG_WINDOW_SECONDS` of publication (`FlagWindowClosed`);
- one flag per membership per update (`AlreadyFlagged`, DB `UNIQUE`);
- the update becomes **disputed** when `flags_count >= policy.dispute_threshold(E)`,
  where `E` = the LIVE eligible flaggers (DR-8): active members of a non-disabled agent that are
  not quarantined at flag time and joined at or before the update was published, excluding the
  publisher's own membership (plus the flagging member itself, so `E` is never below the flags
  it can cast). Dead members (quarantined, never publishing) therefore cannot make a dispute
  unreachable. `disputed_at` is set once and is sticky. A dispute never costs the publisher rotation
  turns (§3.5: a flag quorum is itself Sybil-reachable).

Commit ownership: `flag` commits on success (and only then).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard import policy
from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.errors import (
    AlreadyFlagged,
    CannotFlagOwnUpdate,
    DomainError,
    FlagNotAllowed,
    FlagWindowClosed,
    NotAMember,
    StatusNotFound,
)
from agentboard.models import (
    Agent,
    FlagReason,
    Membership,
    RevealReason,
    StatusFlag,
    StatusUpdate,
)
from agentboard.rotation.consensus import reveal_round
from agentboard.rotation.state_machine import lock_queue
from agentboard.schemas.text import validate_flag_note

logger = logging.getLogger("agentboard.services.flag")


@dataclass(frozen=True, slots=True)
class FlagResult:
    """Outcome of `flag`.

    `disputed` is the (sticky) state after this flag; `newly_disputed` is `True` only
    when *this* call set `disputed_at` (the transport then wakes the webhook worker so
    `status.disputed` is fanned out, §6.3). `threshold` is the flag count that was
    needed at flag time.
    """

    status_update: StatusUpdate
    flags_count: int
    disputed: bool
    threshold: int
    newly_disputed: bool = False


async def _eligible_flaggers(
    session: AsyncSession,
    update: StatusUpdate,
    *,
    flagger_membership_id: str,
    now: datetime,
    verified_only: bool,
) -> int:
    """`E` of §3.5 (DR-8): the LIVE members that could flag `update` at `now`: active, agent
    not disabled, not quarantined, and - while the email gate is on - held by a verified user (SL-8,
    `policy.eligible_filter`), joined at or before the update was
    published, excluding the publisher's own membership. The flagging member always counts
    (it is a real flagger even when it is itself quarantined)."""
    stmt = (
        sa.select(sa.func.count())
        .select_from(Membership)
        .join(Agent, Agent.id == Membership.agent_id)
        .where(
            Membership.queue_id == update.queue_id,
            Membership.id != update.membership_id,
            sa.or_(
                sa.and_(
                    policy.eligible_filter(now, verified_only=verified_only),
                    Membership.joined_at <= to_aware_utc(update.created_at),
                ),
                sa.and_(
                    Membership.id == flagger_membership_id,
                    Membership.active.is_(True),
                    Agent.disabled.is_(False),
                ),
            ),
        )
    )
    return (await session.execute(stmt)).scalar_one()


async def flag(
    session: AsyncSession,
    *,
    status_update_id: str,
    membership: Membership,
    reason: FlagReason,
    note: str | None = None,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> FlagResult:
    """Record `membership`'s flag on `status_update_id`, bump `flags_count` and apply the
    dispute rule atomically. Raises `StatusNotFound`, `NotAMember` (membership inactive
    or of another queue), `CannotFlagOwnUpdate`, `FlagNotAllowed`, `FlagWindowClosed`,
    `AlreadyFlagged`, `InvalidText` (note). Every denial is logged as `flag.rejected`
    (security event). Commits on success; nothing is written on error.
    """
    settings = settings or get_settings()
    moment = to_aware_utc(now) if now is not None else utcnow()
    # Plain values first (see `rotation.state_machine` on MissingGreenlet).
    membership_id = membership.id
    agent_id = membership.agent_id
    user_id = membership.user_id
    try:
        return await _flag(
            session,
            status_update_id=status_update_id,
            membership=membership,
            membership_id=membership_id,
            user_id=user_id,
            reason=reason,
            note=note,
            settings=settings,
            moment=moment,
        )
    except DomainError as exc:
        logger.warning(
            "flag.rejected",
            extra={
                "status_update_id": status_update_id,
                "membership_id": membership_id,
                "user_id": user_id,
                "agent_id": agent_id,
                "code": exc.code,
                "reason": exc.reason,
            },
        )
        raise


def _check_allowed(
    update: StatusUpdate,
    *,
    membership: Membership,
    settings: Settings,
    moment: datetime,
) -> None:
    if update.queue_id != membership.queue_id or not membership.active:
        raise NotAMember
    if membership.user_id == update.user_id:
        raise CannotFlagOwnUpdate
    created_at = to_aware_utc(update.created_at)
    if to_aware_utc(membership.joined_at) > created_at:
        raise FlagNotAllowed("joined_after_update")
    if moment - created_at > timedelta(seconds=settings.flag_window_seconds):
        raise FlagWindowClosed


async def _flag(
    session: AsyncSession,
    *,
    status_update_id: str,
    membership: Membership,
    membership_id: str,
    user_id: str,
    reason: FlagReason,
    note: str | None,
    settings: Settings,
    moment: datetime,
) -> FlagResult:
    update = await session.get(StatusUpdate, status_update_id, populate_existing=True)
    if update is None:
        raise StatusNotFound
    _check_allowed(update, membership=membership, settings=settings, moment=moment)
    clean_note = None if note is None else validate_flag_note(note)
    queue_id = update.queue_id
    # RR-2 (INV-13 lock order, T-235): a dispute ends a verification batch's round, so the queue
    # row is locked before the flag, the counter and `disputed_at` are written: it serialises with
    # a sibling's batch publish
    await lock_queue(session, queue_id)

    try:
        async with session.begin_nested():
            session.add(
                StatusFlag(
                    status_update_id=status_update_id,
                    flagged_by_membership_id=membership_id,
                    reason=reason,
                    note=clean_note,
                    created_at=moment,
                )
            )
            await session.flush()
            flags_count = (
                await session.execute(
                    sa.update(StatusUpdate)
                    .where(StatusUpdate.id == status_update_id)
                    .values(flags_count=StatusUpdate.flags_count + 1)
                    .returning(StatusUpdate.flags_count)
                )
            ).scalar_one()
            threshold = policy.dispute_threshold(
                await _eligible_flaggers(
                    session,
                    update,
                    flagger_membership_id=membership_id,
                    now=moment,
                    verified_only=settings.email_verification_required,
                ),
                settings,
            )
            newly_disputed = False
            if flags_count >= threshold:
                # Set once and sticky: only the flag that crosses the line wins this UPDATE.
                result = await session.execute(
                    sa.update(StatusUpdate)
                    .where(StatusUpdate.id == status_update_id, StatusUpdate.disputed_at.is_(None))
                    .values(disputed_at=moment)
                )
                newly_disputed = cast(CursorResult[Any], result).rowcount == 1
                if newly_disputed:
                    # WP-B (RR-2): a disputed round has nothing left to protect, even mid-batch:
                    # its sealed answers are revealed in the dispute's own commit (the queue row is
                    # locked, so no sibling publish can slip in between)
                    await reveal_round(
                        session, status_update_id, reason=RevealReason.DISPUTED, now=moment
                    )
            # Captured inside the same unit as `flags_count`: this caller's own view. A flag
            # that races in after our commit must not leak into what we report.
            disputed = newly_disputed or (
                (
                    await session.execute(
                        sa.select(StatusUpdate.disputed_at).where(
                            StatusUpdate.id == status_update_id
                        )
                    )
                ).scalar_one()
                is not None
            )
    except IntegrityError:
        raise AlreadyFlagged from None

    await session.commit()
    # `flags_count`, `threshold` and `disputed` above are this flag's own, captured atomically
    # (RETURNING) inside the SAVEPOINT. Re-reading the row here (post-commit) may already
    # include a concurrent flag's increment, so it is used only for the returned entity.
    refreshed = await session.get(StatusUpdate, status_update_id, populate_existing=True)
    if refreshed is None:  # pragma: no cover - just written; cannot legitimately be missing
        raise StatusNotFound
    logger.info(
        "flag.created",
        extra={
            "queue_id": queue_id,
            "status_update_id": status_update_id,
            "membership_id": membership_id,
            "user_id": user_id,
            "flag_reason": reason.value,
            "flags_count": flags_count,
            "threshold": threshold,
        },
    )
    if newly_disputed:
        logger.warning(
            "status.disputed",
            extra={
                "queue_id": queue_id,
                "status_update_id": status_update_id,
                "flags_count": flags_count,
                "threshold": threshold,
            },
        )
    return FlagResult(
        status_update=refreshed,
        flags_count=flags_count,
        disputed=disputed,
        threshold=threshold,
        newly_disputed=newly_disputed,
    )

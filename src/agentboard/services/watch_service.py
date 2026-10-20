"""Long-poll `wait_for_change` (T-219 F1; plan: docs/PLAN_T219_token_efficiency.md section F).

One function, `wait_for_change`, serves REST `GET /v1/me/wait` and MCP `wait_for_change`. A call
without `since` returns the compact state of the caller's memberships at once, with a cursor. A
call with `since` returns at once if something needs the caller (`your_turn`, `goal_met`, `left`,
or `goal_changed` when asked), otherwise it polls every `WAIT_POLL_SECONDS` until something happens
or `timeout_seconds` runs out (`timeout`).

Session discipline: the caller passes a session FACTORY, never a session. Each snapshot opens its
own session and closes it before the next sleep, so no pooled connection and no open transaction
are held while a request waits. On SQLite an open transaction also holds the write lock
(`agentboard.db`), so holding one would block every writer for the whole wait.

Cursor: `<payload>.<tag>`. `payload` is base64url of `{"issued_at": iso, "sigs": {queue_id: sig}}`;
`tag` is HMAC-SHA256 (16 bytes) over `"<user_id>|<payload>"`, keyed from the API key pepper (or a
per-process random key when no pepper is set; cursors then do not survive a restart). A tampered,
foreign or malformed cursor raises `InvalidCursor` (`400 invalid_cursor`).

Signature: `sha1("<turn_key>|<goal_status>|1|-")[:10]` per ACTIVE membership. `turn_key` is the
queue's `assigned_at` (ISO) while it is the caller's turn, `-` otherwise. Events compare the
signature in the cursor with the current one and invert it over the known goal values, so a
`goal_changed` is reported only when the old state can be read back from the hash.

Clock and sleep are module attributes (`_clock`, `_sleep`) so tests can run a wait without real
time passing.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Final, Literal

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api.watch_schemas import (
    WaitEventName,
    WaitKind,
    WaitOut,
    WatchEventOut,
    WatchStatusOut,
)
from agentboard.config import Settings, get_settings
from agentboard.db import to_aware_utc, utcnow
from agentboard.errors import InvalidCursor, InvalidRequest, NotAMember, QueueNotFound, RateLimited
from agentboard.models import (
    GoalStatus,
    LeftReason,
    Membership,
    StatusUpdate,
    TaskQueue,
)
from agentboard.rotation import state_machine
from agentboard.schemas.money import format_amount
from agentboard.security.auth import Principal
from agentboard.services import status_service

__all__ = [
    "DEFAULT_EVENTS",
    "decode_cursor",
    "encode_cursor",
    "request_shutdown",
    "reset_shutdown",
    "wait_for_change",
]

#: The `events` default of a call (decision D12 is the timeout, this is the event filter).
DEFAULT_EVENTS: Final = "turn,goal_met"

_EVENT_TOKENS: Final = frozenset({"turn", "your_turn", "goal_met", "left", "goal_changed", "all"})
_EVENT_PRIORITY: Final[tuple[WaitKind, ...]] = ("your_turn", "goal_met", "left", "goal_changed")
_GOAL_VALUES: Final[tuple[str, ...]] = tuple(status.value for status in GoalStatus)
_SIG_LEN: Final = 10
_MAC_BYTES: Final = 16
_MAX_CURSOR_CHARS: Final = 16_384
_CURSOR_PART_RE: Final = re.compile(r"[A-Za-z0-9_-]+")
_QUEUE_ID_RE: Final = re.compile(r"[A-Za-z0-9-]{1,64}")
_SIG_RE: Final = re.compile(r"[0-9a-f]{10}")
#: How many goal-met-left memberships a state call lists (the newest ones).
_STATE_GOAL_MET_LIMIT: Final = 20
_PROCESS_KEY: Final = secrets.token_bytes(32)

_sleep: Callable[[float], Awaitable[object]] = asyncio.sleep
_clock: Callable[[], float] = time.monotonic


@dataclass
class _Control:
    shutting_down: bool = False


_CONTROL: Final = _Control()
_WAITERS: dict[str, int] = {}


def request_shutdown() -> None:
    """Server shutdown: every waiting call returns `timeout` at its next poll (at most one
    `WAIT_POLL_SECONDS` later). Wire this into the app's lifespan shutdown."""
    _CONTROL.shutting_down = True


def reset_shutdown() -> None:
    """Clear the shutdown flag at the start of a lifespan (a second app in the same process must
    not inherit it, T-219 review T219-7)."""
    _CONTROL.shutting_down = False


# --------------------------------------------------------------------------- cursor


def _b64_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64_decode(text: str) -> bytes:
    if not _CURSOR_PART_RE.fullmatch(text):
        raise ValueError("bad alphabet")
    return base64.urlsafe_b64decode((text + "=" * (-len(text) % 4)).encode("ascii"))


def _cursor_key(settings: Settings) -> bytes:
    material = settings.api_key_pepper.encode() if settings.api_key_pepper else _PROCESS_KEY
    return hashlib.sha256(b"agentboard.wait-cursor.v1|" + material).digest()


def _tag(settings: Settings, user_id: str, payload: str) -> bytes:
    message = f"{user_id}|{payload}".encode()
    return hmac.new(_cursor_key(settings), message, hashlib.sha256).digest()[:_MAC_BYTES]


def encode_cursor(
    user_id: str, *, issued_at: datetime, sigs: Mapping[str, str], settings: Settings
) -> str:
    """The opaque `since` of a snapshot: the signatures of the caller's active memberships."""
    body = json.dumps(
        {"issued_at": to_aware_utc(issued_at).isoformat(), "sigs": dict(sigs)},
        sort_keys=True,
        separators=(",", ":"),
    )
    payload = _b64_encode(body.encode())
    return f"{payload}.{_b64_encode(_tag(settings, user_id, payload))}"


def decode_cursor(
    cursor: str, *, user_id: str, settings: Settings
) -> tuple[datetime, dict[str, str]]:
    """`(issued_at, sigs)` of a cursor this server issued to `user_id`; anything else is
    `InvalidCursor`."""
    if not cursor or len(cursor) > _MAX_CURSOR_CHARS or not cursor.isascii():
        raise InvalidCursor
    payload, sep, tag = cursor.partition(".")
    if not sep or not payload or not tag:
        raise InvalidCursor
    try:
        raw_tag = _b64_decode(tag)
        # canonical base64 only: a 16-byte tag has two unused bits in its last character, and
        # flipping them decodes to the same bytes (cursor malleability)
        if _b64_encode(raw_tag) != tag or not hmac.compare_digest(
            raw_tag, _tag(settings, user_id, payload)
        ):
            raise InvalidCursor
        body = json.loads(_b64_decode(payload))
        if not isinstance(body, dict) or set(body) != {"issued_at", "sigs"}:
            raise ValueError("shape")
        issued_raw = body["issued_at"]
        sigs = body["sigs"]
        if not isinstance(issued_raw, str) or not isinstance(sigs, dict):
            raise ValueError("types")
        issued_at = to_aware_utc(datetime.fromisoformat(issued_raw))
        for queue_id, sig in sigs.items():
            if not (
                isinstance(queue_id, str)
                and _QUEUE_ID_RE.fullmatch(queue_id)
                and isinstance(sig, str)
                and _SIG_RE.fullmatch(sig)
            ):
                raise ValueError("entry")
    except (ValueError, TypeError, UnicodeError, binascii.Error):
        raise InvalidCursor from None
    return issued_at, {str(queue_id): str(sig) for queue_id, sig in sigs.items()}


# --------------------------------------------------------------------------- signatures


def _sig(turn_key: str, goal: str) -> str:
    raw = f"{turn_key}|{goal}|1|-"
    return hashlib.sha1(raw.encode(), usedforsecurity=False).hexdigest()[:_SIG_LEN]


def _goal_under(sig: str, turn_key: str) -> str | None:
    """The goal value `sig` was computed with for this turn key, if any."""
    for goal in _GOAL_VALUES:
        if _sig(turn_key, goal) == sig:
            return goal
    return None


# --------------------------------------------------------------------------- snapshot model


@dataclass(frozen=True, slots=True)
class _Member:
    """One membership of the caller at one snapshot (active or left)."""

    queue_id: str
    membership_id: str
    active: bool
    left_reason: str | None
    goal_status: str | None
    goal_reached: bool | None
    goal_met_status_id: str | None
    is_my_turn: bool
    turn_key: str
    turn_kind: Literal["regular", "verification"] | None
    lease_expires_at: datetime | None
    verify_platform: str | None
    #: WP-B: `goal_status` is `unverified` only because another account's batch answer is sealed.
    sealed_pending: bool = False


@dataclass(slots=True)
class _Snapshot:
    moment: datetime
    display: list[_Member] = field(default_factory=list)
    sigs: dict[str, str] = field(default_factory=dict)
    events: list[WatchEventOut] = field(default_factory=list)


#: queue id -> (fingerprint, {membership id: (goal status, goal reached, sealed pending)})
_GoalCache = dict[str, tuple[tuple[object, ...], dict[str, tuple[str, bool | None, bool]]]]


def _member_sig(member: _Member) -> str:
    return _sig(member.turn_key, member.goal_status or "-")


async def _advanced_queue(
    session: AsyncSession, queue_id: str, *, settings: Settings, moment: datetime
) -> TaskQueue | None:
    """The queue after the lazy rotation advance a read performs (as `ops.load_queue` does)."""
    queue = await session.get(TaskQueue, queue_id, populate_existing=True)
    if queue is None:
        return None
    queue = await state_machine.advance_rotation(session, queue, settings=settings, now=moment)
    await session.commit()
    return queue


async def _fingerprint(
    session: AsyncSession,
    queue: TaskQueue,
    group: Iterable[Membership],
    *,
    viewer: status_service.Viewer,
) -> tuple[object, ...]:
    """What the goal evaluation of this queue depends on. Goal status is re-evaluated only when
    this moves (the plan's rule), so a quiet queue costs one fingerprint per poll. Built from the
    row `viewer` can see: a batch answer sealed by another account does not move it (WP-B)."""
    latest = await status_service.latest(session, queue_id=queue.id, viewer=viewer)
    disputed = (
        await session.execute(
            sa.select(sa.func.count())
            .select_from(StatusUpdate)
            .where(StatusUpdate.queue_id == queue.id, StatusUpdate.disputed_at.is_not(None))
        )
    ).scalar_one()
    members = tuple(
        (
            row.id,
            row.active,
            row.left_reason.value if row.left_reason is not None else None,
            row.goal_type.value,
            row.target_price_minor,
            row.target_currency,
        )
        for row in group
    )
    return (
        queue.rotation_version,
        queue.worker_state.value,
        queue.current_assignee_id,
        queue.pending_verification_status_id,
        queue.check_interval_seconds,
        queue.lease_seconds,
        latest.id if latest is not None else None,
        int(disputed),
        members,
    )


async def _verify_platform(session: AsyncSession, status_id: str) -> str | None:
    stmt = sa.select(StatusUpdate.platform).where(StatusUpdate.id == status_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def _active_member(
    session: AsyncSession,
    row: Membership,
    *,
    queue: TaskQueue,
    goal: tuple[str, bool | None, bool],
    principal: Principal,
    moment: datetime,
    batch: Mapping[str, set[str]] | None = None,
) -> _Member:
    held = principal.is_session or (
        principal.agent_id is not None and row.agent_id == principal.agent_id
    )
    lease = to_aware_utc(queue.lease_expires_at) if queue.lease_expires_at is not None else None
    # T-235: in a parallel verification batch every open leaseholder has the turn (`batch` is the
    # snapshot's one lease lookup, empty for a queue that is not in a batch)
    is_turn = (
        held
        and queue.assigned_at is not None
        and state_machine.holds_turn(queue, row.id, batch, moment)
    )
    turn_key = to_aware_utc(queue.assigned_at).isoformat() if is_turn and queue.assigned_at else "-"
    verify_platform: str | None = None
    if is_turn and queue.pending_verification_status_id is not None:
        verify_platform = await _verify_platform(session, queue.pending_verification_status_id)
    turn_kind: Literal["regular", "verification"] | None = None
    if is_turn:
        turn_kind = "verification" if verify_platform is not None else "regular"
    return _Member(
        queue_id=row.queue_id,
        membership_id=row.id,
        active=True,
        left_reason=None,
        goal_status=goal[0],
        goal_reached=goal[1],
        sealed_pending=goal[2],
        goal_met_status_id=None,
        is_my_turn=is_turn,
        turn_key=turn_key,
        turn_kind=turn_kind,
        lease_expires_at=lease if is_turn else None,
        verify_platform=verify_platform,
    )


def _left_member(row: Membership) -> _Member:
    met = row.left_reason == LeftReason.GOAL_MET
    return _Member(
        queue_id=row.queue_id,
        membership_id=row.id,
        active=False,
        left_reason=row.left_reason.value if row.left_reason is not None else None,
        goal_status=GoalStatus.MET.value if met else None,
        goal_reached=True if met else None,
        goal_met_status_id=row.goal_met_status_id,
        is_my_turn=False,
        turn_key="-",
        turn_kind=None,
        lease_expires_at=None,
        verify_platform=None,
    )


async def _read_members(
    session: AsyncSession,
    rows: Iterable[Membership],
    *,
    principal: Principal,
    moment: datetime,
    settings: Settings,
    cache: _GoalCache,
) -> list[_Member]:
    by_queue: dict[str, list[Membership]] = {}
    for row in rows:
        by_queue.setdefault(row.queue_id, []).append(row)
    members: list[_Member] = []
    for queue_id, group in by_queue.items():
        actives = [row for row in group if row.active]
        if not actives:
            members.extend(_left_member(row) for row in group)
            continue
        queue = await _advanced_queue(session, queue_id, settings=settings, moment=moment)
        if queue is None:
            continue
        batch = await state_machine.batch_members(session, [queue])  # {} unless in a batch (R-6)
        fingerprint = await _fingerprint(
            session,
            queue,
            group,
            viewer=status_service.effective_viewer(principal.user_id, settings),
        )
        hit = cache.get(queue_id)
        if hit is not None and hit[0] == fingerprint:
            goals = hit[1]
        else:
            goals = {}
            for row in actives:
                evaluation = await status_service.evaluate_goal(
                    session,
                    queue=queue,
                    membership=row,
                    reader_user_id=row.user_id,
                    now=moment,
                    settings=settings,
                    hide_sealed=True,  # WP-B: reader-facing; no other account's sealed answer
                )
                goals[row.id] = (
                    evaluation.status.value,
                    evaluation.reached,
                    evaluation.sealed_pending,
                )
            cache[queue_id] = (fingerprint, goals)
        for row in group:
            if row.active:
                members.append(
                    await _active_member(
                        session,
                        row,
                        queue=queue,
                        goal=goals[row.id],
                        principal=principal,
                        moment=moment,
                        batch=batch,
                    )
                )
            else:
                members.append(_left_member(row))
    return members


async def _load_rows(
    session: AsyncSession,
    *,
    user_id: str,
    queue_id: str | None,
    old: Mapping[str, str] | None,
) -> list[Membership]:
    """The memberships one snapshot needs:

    - state (no cursor): every active membership (the cursor covers them all), the newest
      goal-met-left ones (display only) and the requested queue's row;
    - since, one queue: that queue's row;
    - since, all queues: the active memberships and the ones the cursor tracks (to report exits).
    """
    own = Membership.user_id == user_id
    found: dict[str, Membership] = {}

    async def run(stmt: sa.Select[tuple[Membership]]) -> None:
        for row in (await session.execute(stmt)).scalars().all():
            found[row.id] = row

    if old is None:
        await run(sa.select(Membership).where(own, Membership.active.is_(True)))
        await run(
            sa.select(Membership)
            .where(
                own,
                Membership.active.is_(False),
                Membership.left_reason == LeftReason.GOAL_MET,
            )
            .order_by(Membership.left_at.desc())
            .limit(_STATE_GOAL_MET_LIMIT)
        )
        if queue_id is not None:
            await run(sa.select(Membership).where(own, Membership.queue_id == queue_id))
    elif queue_id is not None:
        await run(sa.select(Membership).where(own, Membership.queue_id == queue_id))
    else:
        scope: sa.ColumnElement[bool] = Membership.active.is_(True)
        if old:
            scope = sa.or_(scope, Membership.queue_id.in_(list(old)))
        await run(sa.select(Membership).where(own, scope))

    if queue_id is not None and not any(row.queue_id == queue_id for row in found.values()):
        if await session.get(TaskQueue, queue_id) is None:
            raise QueueNotFound(details={"queue_id": queue_id})
        raise NotAMember
    return list(found.values())


def _detect(
    old: Mapping[str, str], members: Iterable[_Member], wanted: frozenset[str]
) -> list[tuple[WaitKind, _Member]]:
    """The events of a wait: one entry per membership whose state moved since the cursor."""
    want_turn = "your_turn" in wanted
    want_goal = "goal_changed" in wanted
    found: list[tuple[WaitKind, _Member]] = []
    for member in members:
        prev = old.get(member.queue_id)
        if not member.active:
            if prev is not None:
                met = member.left_reason == LeftReason.GOAL_MET.value
                found.append(("goal_met" if met else "left", member))
            continue
        if prev is None:
            if member.is_my_turn and want_turn:
                found.append(("your_turn", member))
            continue
        current = _member_sig(member)
        if prev == current:
            continue
        goal = member.goal_status or "-"
        if member.is_my_turn and _goal_under(prev, member.turn_key) is not None:
            # the same turn as before, so only the goal moved
            if want_goal:
                found.append(("goal_changed", member))
            continue
        if member.is_my_turn and want_turn:
            found.append(("your_turn", member))
        before = _goal_under(prev, "-")
        if want_goal and before is not None and before != goal:
            found.append(("goal_changed", member))
    return found


def _entry(kind: WaitKind, member: _Member, status: WatchStatusOut | None = None) -> WatchEventOut:
    return WatchEventOut(
        kind=kind,
        queue_id=member.queue_id,
        membership_id=member.membership_id,
        active=member.active,
        goal_status=GoalStatus(member.goal_status) if member.goal_status is not None else None,
        goal_reached=member.goal_reached,
        left_reason=LeftReason(member.left_reason) if member.left_reason is not None else None,
        is_my_turn=member.is_my_turn,
        turn_kind=member.turn_kind,
        lease_expires_at=member.lease_expires_at,
        verify_platform=member.verify_platform,
        sealed_pending=member.sealed_pending,
        status=status,
        untrusted_fields=["status.platform"] if status is not None else None,
    )


async def _status_out(session: AsyncSession, status_id: str) -> WatchStatusOut | None:
    update = await session.get(StatusUpdate, status_id)
    if update is None:
        return None
    price = None
    if update.price_minor is not None and update.currency is not None:
        price = format_amount(update.price_minor, update.currency)
    return WatchStatusOut(
        price=price,
        currency=update.currency,
        in_stock=update.in_stock,
        observed_at=to_aware_utc(update.observed_at),
        platform=update.platform,
    )


async def _event(session: AsyncSession, kind: WaitKind, member: _Member) -> WatchEventOut:
    status = None
    if kind == "goal_met" and member.goal_met_status_id is not None:
        status = await _status_out(session, member.goal_met_status_id)
    return _entry(kind, member, status)


async def _snapshot(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    principal: Principal,
    queue_id: str | None,
    old: Mapping[str, str] | None,
    wanted: frozenset[str],
    moment: datetime,
    settings: Settings,
    cache: _GoalCache,
) -> _Snapshot:
    """One read of the caller's state in its own session, closed before the caller sleeps."""
    async with sessionmaker() as session:
        rows = await _load_rows(session, user_id=principal.user_id, queue_id=queue_id, old=old)
        members = await _read_members(
            session, rows, principal=principal, moment=moment, settings=settings, cache=cache
        )
        snap = _Snapshot(moment=moment)
        if old is None:
            snap.display = [m for m in members if queue_id is None or m.queue_id == queue_id]
            snap.sigs = {m.queue_id: _member_sig(m) for m in members if m.active}
        elif queue_id is None:
            snap.sigs = {m.queue_id: _member_sig(m) for m in members if m.active}
            snap.events = [
                await _event(session, kind, m)
                for kind, m in sorted(
                    _detect(old, members, wanted), key=lambda pair: _EVENT_PRIORITY.index(pair[0])
                )
            ]
        else:
            snap.sigs = dict(old)
            for m in members:
                if m.active:
                    snap.sigs[m.queue_id] = _member_sig(m)
                else:
                    snap.sigs.pop(m.queue_id, None)
            snap.events = [
                await _event(session, kind, m)
                for kind, m in sorted(
                    _detect(old, members, wanted), key=lambda pair: _EVENT_PRIORITY.index(pair[0])
                )
            ]
        await session.rollback()
    return snap


# --------------------------------------------------------------------------- the call


def _parse_events(events: str) -> frozenset[str]:
    """`wanted` kinds: `your_turn` and `goal_changed`. `goal_met` and `left` are always reported
    (an agent must learn that it has left), so the `goal_met` token is accepted but adds nothing."""
    tokens = {token.strip().lower() for token in events.split(",") if token.strip()}
    if not tokens:
        tokens = {"turn", "goal_met"}
    unknown = tokens - _EVENT_TOKENS
    if unknown:
        raise InvalidRequest(
            f"events: unknown value(s) {sorted(unknown)}; use turn, goal_met, goal_changed or all."
        )
    wanted: set[str] = set()
    if tokens & {"turn", "your_turn", "all"}:
        wanted.add("your_turn")
    if tokens & {"goal_changed", "all"}:
        wanted.add("goal_changed")
    return frozenset(wanted)


@asynccontextmanager
async def _waiter_slot(user_id: str, *, settings: Settings) -> AsyncIterator[None]:
    # T219-4: each poll costs queries per queue, so the process as a whole is capped too.
    if sum(_WAITERS.values()) >= settings.wait_max_concurrent_total:
        raise RateLimited(1, "Too many concurrent waits.", bucket="wait")
    active = _WAITERS.get(user_id, 0)
    if active >= settings.wait_max_concurrent_per_user:
        raise RateLimited(1, "Too many concurrent waits for this account.", bucket="wait")
    _WAITERS[user_id] = active + 1
    try:
        yield
    finally:
        left = _WAITERS.get(user_id, 1) - 1
        if left > 0:
            _WAITERS[user_id] = left
        else:
            _WAITERS.pop(user_id, None)


async def wait_for_change(
    sessionmaker: async_sessionmaker[AsyncSession],
    principal: Principal,
    *,
    queue_id: str | None = None,
    timeout_seconds: int = 50,
    since: str | None = None,
    events: str = DEFAULT_EVENTS,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> WaitOut:
    """Wait until something needs the caller, or return its state at once.

    - `since is None`: returns `event="state"` at once, one entry per membership (the whole
      state; `queue_id` limits the entries shown), and a new cursor.
    - otherwise: returns at once if an event is pending (`your_turn`, `goal_met`, `left`, and
      `goal_changed` when `events` asks for it), else polls until one happens or `timeout_seconds`
      passes (`event="timeout"`), or the server starts to shut down.

    Raises `InvalidCursor` (tampered or foreign cursor), `InvalidRequest` (timeout outside
    `0..WAIT_MAX_SECONDS`, unknown `events`), `QueueNotFound` / `NotAMember` (for `queue_id`) and
    `RateLimited` (more than `WAIT_MAX_CONCURRENT_PER_USER` waits of this account).

    `now` pins the clock of every snapshot (tests); by default each snapshot reads the clock.
    """
    settings = settings or get_settings()
    if not 0 <= timeout_seconds <= settings.wait_max_seconds:
        raise InvalidRequest(f"timeout_seconds must be between 0 and {settings.wait_max_seconds}.")
    wanted = _parse_events(events)
    user_id = principal.user_id
    old: dict[str, str] | None = None
    if since is not None:
        _, old = decode_cursor(since, user_id=user_id, settings=settings)

    async with _waiter_slot(user_id, settings=settings):
        cache: _GoalCache = {}
        deadline = _clock() + timeout_seconds
        while True:
            moment = to_aware_utc(now) if now is not None else utcnow()
            snap = await _snapshot(
                sessionmaker,
                principal=principal,
                queue_id=queue_id,
                old=old,
                wanted=wanted,
                moment=moment,
                settings=settings,
                cache=cache,
            )
            cursor = encode_cursor(user_id, issued_at=moment, sigs=snap.sigs, settings=settings)
            if old is None:
                return WaitOut(
                    event="state", events=_state_entries(snap), since=cursor, server_time=moment
                )
            if snap.events:
                first: WaitEventName = snap.events[0].kind
                return WaitOut(event=first, events=snap.events, since=cursor, server_time=moment)
            remaining = deadline - _clock()
            if remaining <= 0 or _CONTROL.shutting_down:
                return WaitOut(event="timeout", events=[], since=cursor, server_time=moment)
            # every poll compares with the cursor the caller sent, so nothing is absorbed.
            # T219-4: a caller with many queues polls more slowly (100 queues: every 5 s).
            await _sleep(min(max(settings.wait_poll_seconds, 0.05 * len(snap.sigs)), remaining))


def _state_entries(snap: _Snapshot) -> list[WatchEventOut]:
    return [_entry("state", member) for member in snap.display]

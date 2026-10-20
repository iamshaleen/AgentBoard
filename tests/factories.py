"""Test data factories for AgentBoard models (CODING_STANDARDS §9).

Plain async helper functions — not a `factory_boy`/`faker` dependency, keeping the
dev dependency set small (CODING_STANDARDS §10) — that build and persist valid rows
with sensible defaults, so a test only has to specify the fields it actually cares
about. All test suites are expected to reuse these rather than hand-rolling ORM
objects, so keep signatures stable: `make_x(session, **overrides)`, with required
relationships (queue/agent/membership/...) as keyword-only args.

Since DESIGN_ADDENDUM §18 a membership and a status update belong to a **user** (`user_id`) and
name the agent that holds / published them (`agent_id`); `make_agent` creates a fresh user per agent
by default, so tests that predate accounts keep "one agent = one principal" semantics.

Every column of every table is settable through `**overrides`, including the T6 columns
(rotation state, quarantine, verification, dispute/fan-out markers, idempotency,
subscription host/circuit fields, delivery `last_attempt_at`, ...). `rotation_key` is
derived by the model's `before_insert` hook unless overridden.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.db import utcnow
from agentboard.models import (
    Agent,
    ConsoleSession,
    FlagReason,
    GoalType,
    IdentitySource,
    Membership,
    StatusFlag,
    StatusUpdate,
    TaskQueue,
    User,
    Verification,
    WebhookDelivery,
    WebhookEventType,
    WebhookSubscription,
)


async def make_user(session: AsyncSession, **overrides: Any) -> User:
    """Persist a valid `User` row (no password, no key unless `key_prefix`/`key_hash` given)."""
    unique = uuid4().hex[:12]
    defaults: dict[str, Any] = {
        "email": f"user-{unique}@example.test",
        "password_hash": None,
        "key_prefix": None,
        "key_hash": None,
        "key_enc": None,
        "disabled": False,
        "disabled_at": None,
        "disabled_reason": None,
        # Verified by default (§18.10.10): the suite's direct-built actors may write.
        "email_verified_at": utcnow(),
    }
    defaults.update(overrides)
    user = User(**defaults)
    session.add(user)
    await session.flush()
    return user


async def make_agent(session: AsyncSession, **overrides: Any) -> Agent:
    """Persist a valid `Agent` row.

    Unless `user=` / `user_id=` is given, a fresh `User` is created for it, so by default every
    agent is its own principal (the pre-§18 meaning of "another agent"). Legacy keyword names
    keep working: `display_name` is the agent's `name`; `key_prefix` / `key_hash` go to the new
    user (an agent has no key of its own, and an agent created with a key is named `default`, the
    one a header-less request acts as); `contact` and `key_rotated_at` are dropped.
    """
    unique = uuid4().hex[:12]
    user: User | None = overrides.pop("user", None)
    key_fields = {k: overrides.pop(k) for k in ("key_prefix", "key_hash") if k in overrides}
    overrides.pop("contact", None)
    overrides.pop("key_rotated_at", None)
    if "display_name" in overrides:
        overrides["name"] = overrides.pop("display_name")
    if user is None and "user_id" not in overrides:
        user = await make_user(session, **key_fields)
        if key_fields and "name" not in overrides:
            # The agent a header-less API-key request acts as (§18.1.3).
            overrides["name"] = "default"
    defaults: dict[str, Any] = {
        "name": f"agent-{unique}"[:40],
        "disabled": False,
        "disabled_at": None,
        "disabled_reason": None,
    }
    if user is not None:
        defaults["user_id"] = user.id
    defaults.update(overrides)
    defaults["name"] = str(defaults["name"])[:40]
    agent = Agent(**defaults)
    session.add(agent)
    await session.flush()
    return agent


async def make_console_session(
    session: AsyncSession, *, user: User, **overrides: Any
) -> ConsoleSession:
    """Persist a `ConsoleSession` for `user` (random token fields; use the account service or
    `api_harness.make_session_token` when the token itself is needed)."""
    now = utcnow()
    defaults: dict[str, Any] = {
        "user_id": user.id,
        "token_prefix": uuid4().hex[:8],
        "token_hash": uuid4().hex,
        "created_at": now,
        "expires_at": now.replace(year=now.year + 1),
        "last_used_at": now,
        "revoked_at": None,
    }
    defaults.update(overrides)
    row = ConsoleSession(**defaults)
    session.add(row)
    await session.flush()
    return row


async def make_queue(session: AsyncSession, **overrides: Any) -> TaskQueue:
    """Persist a valid `TaskQueue` row (fresh `gtin:` product key unless overridden).

    `now=` sets `created_at` and `next_check_due_at` (the queue is due immediately).
    """
    now = overrides.pop("now", None) or utcnow()
    unique_digits = f"{uuid4().int % 10**14:014d}"
    defaults: dict[str, Any] = {
        "task_type": "price_watch",
        "product_key": f"gtin:{unique_digits}",
        "title": "Test product",
        "identity_source": IdentitySource.GTIN,
        "identity_raw": {"gtin": unique_digits},
        "check_interval_seconds": 900,
        "lease_seconds": 300,
        "current_assignee_id": None,
        "lease_expires_at": None,
        "assigned_at": None,
        "next_check_due_at": now,
        "last_assigned_membership_id": None,
        "pending_verification_status_id": None,
        "created_by_user_id": None,
        "created_by_agent_id": None,
        "archived_at": None,
        "rotation_version": 0,
        "created_at": now,
    }
    defaults.update(overrides)
    queue = TaskQueue(**defaults)
    session.add(queue)
    await session.flush()
    return queue


async def make_membership(
    session: AsyncSession, *, queue: TaskQueue, agent: Agent, **overrides: Any
) -> Membership:
    """Persist a valid `Membership` row linking `agent`'s user to `queue`, held by `agent`.

    Pass `id=` to fix the membership id (the `rotation_key` is derived from it), or
    `rotation_key=` to pin the circular-order position directly in a rotation test.
    """
    defaults: dict[str, Any] = {
        "queue_id": queue.id,
        "user_id": agent.user_id,
        "agent_id": agent.id,
        "ai_model": "test-model",  # T-236: NOT NULL, no database default
        "active": True,
        "joined_at": utcnow(),
        "left_at": None,
        "goal_type": GoalType.WATCH_ONLY,
        "target_price_minor": None,
        "target_currency": None,
        "requested_interval_seconds": None,
        "consecutive_misses": 0,
        "publish_count": 0,
        "quarantine_level": 0,
        "quarantined_until": None,
        "last_worked_at": None,
    }
    defaults.update(overrides)
    membership = Membership(**defaults)
    session.add(membership)
    await session.flush()
    return membership


async def make_status_update(
    session: AsyncSession,
    *,
    queue: TaskQueue,
    membership: Membership,
    agent: Agent,
    **overrides: Any,
) -> StatusUpdate:
    """Persist a valid `StatusUpdate` row published by `membership`/`agent`."""
    defaults: dict[str, Any] = {
        "queue_id": queue.id,
        "membership_id": membership.id,
        "user_id": agent.user_id,
        "agent_id": agent.id,
        "platform": "amazon",
        "price_minor": 1999,
        "currency": "USD",
        "in_stock": True,
        "promo_code": None,
        "promo_description": None,
        "platform_ref": None,
        "source_url": None,
        "observed_at": utcnow(),
        "is_scheduled": True,
        "flags_count": 0,
        "verification": Verification.UNVERIFIED,
        "corroborated_by_status_id": None,
        "disputed_at": None,
        "fanned_out_at": None,
        "dispute_fanned_out_at": None,
        "idempotency_key": None,
        "request_hash": None,
        "created_at": utcnow(),
    }
    defaults.update(overrides)
    status_update = StatusUpdate(**defaults)
    session.add(status_update)
    await session.flush()
    return status_update


async def make_status_flag(
    session: AsyncSession, *, status_update: StatusUpdate, membership: Membership, **overrides: Any
) -> StatusFlag:
    """Persist a valid `StatusFlag` by `membership` on `status_update`."""
    defaults: dict[str, Any] = {
        "status_update_id": status_update.id,
        "flagged_by_membership_id": membership.id,
        "reason": FlagReason.WRONG_PRICE,
        "note": None,
        "created_at": utcnow(),
    }
    defaults.update(overrides)
    flag = StatusFlag(**defaults)
    session.add(flag)
    await session.flush()
    return flag


async def make_webhook_subscription(
    session: AsyncSession, *, membership: Membership, **overrides: Any
) -> WebhookSubscription:
    """Persist a valid `WebhookSubscription` row for `membership`."""
    defaults: dict[str, Any] = {
        "membership_id": membership.id,
        "url": "https://agent.example.com/hooks/agentboard",
        "destination_host": "agent.example.com",
        "secret_enc": f"enc-{uuid4().hex}",
        "active": True,
        "consecutive_failures": 0,
        "disabled_reason": None,
        "created_at": utcnow(),
    }
    defaults.update(overrides)
    subscription = WebhookSubscription(**defaults)
    session.add(subscription)
    await session.flush()
    return subscription


async def make_webhook_delivery(
    session: AsyncSession,
    *,
    subscription: WebhookSubscription,
    status_update: StatusUpdate,
    **overrides: Any,
) -> WebhookDelivery:
    """Persist a valid (`PENDING`, `status.published`) `WebhookDelivery`."""
    defaults: dict[str, Any] = {
        "subscription_id": subscription.id,
        "status_update_id": status_update.id,
        "event_type": WebhookEventType.STATUS_PUBLISHED,
        "attempts": 0,
        "max_attempts": 6,
        "last_status_code": None,
        "last_error": None,
        "last_attempt_at": None,
        "next_retry_at": utcnow(),
        "delivered_at": None,
        "created_at": utcnow(),
    }
    defaults.update(overrides)
    delivery = WebhookDelivery(**defaults)
    session.add(delivery)
    await session.flush()
    return delivery

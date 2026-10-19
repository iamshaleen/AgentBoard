"""Webhook subscription, marker-driven fan-out, delivery worker and REST router tests
(ARCHITECTURE §12, §14; DESIGN_ADDENDUM §6; PLAN WP-E required tests; FIX_PLAN FX-6).

No real network: DNS is a fake resolver, HTTP is `httpx.MockTransport`. Genuine
concurrency (two workers racing to claim) uses a temp-file SQLite engine, the same
pattern as `tests/test_queue_concurrency.py`, because conftest's `StaticPool` `:memory:`
engine cannot host independent concurrent writers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from collections import Counter
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from agentboard.api.webhooks import router as webhooks_router
from agentboard.app import configure_edge
from agentboard.config import Settings, get_settings
from agentboard.db import get_session, to_aware_utc, utcnow
from agentboard.errors import WebhookHostLimitReached, WebhookLimitReached
from agentboard.models import (
    Agent,
    Base,
    GoalType,
    Membership,
    StatusUpdate,
    TaskQueue,
    Verification,
    WebhookDelivery,
    WebhookDeliveryState,
    WebhookEventType,
    WebhookSubscription,
)
from agentboard.security.api_keys import generate_api_key
from agentboard.security.rate_limit import get_default_store
from agentboard.webhooks import delivery_worker, sender, ssrf_guard
from agentboard.webhooks.delivery_worker import backoff_seconds, claim_due, run_worker_once
from agentboard.webhooks.signer import (
    SecretDecryptionError,
    SecretEncryptionNotConfigured,
    decrypt_secret,
    verify,
)
from agentboard.webhooks.ssrf_guard import InvalidWebhookUrl, UnsafeWebhookUrl
from tests.factories import (
    make_agent,
    make_membership,
    make_queue,
    make_status_flag,
    make_status_update,
    make_webhook_delivery,
)
from tests.mail_helpers import PROD_MAIL_SETTINGS, prod_mail_env

PEPPER = "p" * 40
PUBLIC_IP = "93.184.216.34"
HOOK_URL = "https://hooks.example.com/agentboard"
State = WebhookDeliveryState


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    def _boom(*_a: object, **_k: object) -> Any:
        raise AssertionError("real network access attempted in a test")

    monkeypatch.setattr(socket, "getaddrinfo", _boom)
    monkeypatch.setattr(socket.socket, "connect", _boom)


@pytest.fixture
def enc_key() -> str:
    return Fernet.generate_key().decode()


def prod_settings(enc_key: str, **overrides: Any) -> Settings:
    """Production-mode settings (fail-fast rules of DESIGN_ADDENDUM §7.5 satisfied); the
    encryption key setting is a list (MultiFernet)."""
    values: dict[str, Any] = {
        "env": "prod",
        "api_key_pepper": PEPPER,
        "allowed_hosts": "test",
        "webhook_secret_enc_key": [enc_key],
        "api_key_enc_key": [Fernet.generate_key().decode()],
        "webhook_max_attempts": 3,
        "webhook_timeout_seconds": 2,
        **{**PROD_MAIL_SETTINGS, "public_base_url": "https://test"},
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings(enc_key: str) -> Settings:
    return prod_settings(enc_key)


def log_dump(caplog: pytest.LogCaptureFixture) -> str:
    """Everything the logs carry: formatted lines **and** every structured `extra` field."""
    standard = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}
    parts = [caplog.text]
    for record in caplog.records:
        extras = {k: v for k, v in record.__dict__.items() if k not in standard}
        parts.append(f"{record.getMessage()} {extras!r}")
    return "\n".join(parts)


def resolver_for(*addresses: str) -> Callable[[str, int], Any]:
    async def resolve(_host: str, _port: int) -> Sequence[str]:
        return list(addresses)

    return resolve


public_resolver = resolver_for(PUBLIC_IP)


class Recorder:
    """`MockTransport` handler recording every request, with a swappable responder."""

    def __init__(self, respond: Callable[[httpx.Request], httpx.Response] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.respond = respond or (lambda _r: httpx.Response(200))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.respond(request)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests]


@dataclass
class Member:
    agent_id: str
    membership_id: str
    subscription_id: str
    secret: str


@dataclass
class World:
    queue_id: str
    members: list[Member]
    status_update_id: str
    now: datetime


async def build_world(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    *,
    members: int = 2,
    with_status_update: bool = True,
) -> World:
    """A queue with `members` active members, each with a registered webhook, and one
    published status update (created after every subscription, as in real life)."""
    now = utcnow()
    built: list[Member] = []
    async with sessionmaker() as session:
        queue = await make_queue(session)
        await session.commit()
        for _ in range(members):
            agent = await make_agent(session)
            membership = await make_membership(session, queue=queue, agent=agent)
            await session.commit()
            subscription, secret = await sender.set_webhook(
                session,
                membership=membership,
                url=HOOK_URL,
                settings=settings,
                resolver=public_resolver,
            )
            built.append(Member(agent.id, membership.id, subscription.id, secret))
        status_update_id = ""
        if with_status_update:
            publisher = await session.get(Membership, built[0].membership_id)
            assert publisher is not None
            publisher_agent = await make_agent(session)
            status_update = await make_status_update(
                session,
                queue=queue,
                membership=publisher,
                agent=publisher_agent,
                created_at=now + timedelta(seconds=1),
            )
            status_update_id = status_update.id
            await session.commit()
        return World(queue.id, built, status_update_id, now)


async def deliveries(
    sessionmaker: async_sessionmaker[AsyncSession], *, subscription_id: str | None = None
) -> list[WebhookDelivery]:
    async with sessionmaker() as session:
        stmt = sa.select(WebhookDelivery).order_by(WebhookDelivery.created_at, WebhookDelivery.id)
        if subscription_id is not None:
            stmt = stmt.where(WebhookDelivery.subscription_id == subscription_id)
        return list((await session.execute(stmt)).scalars().all())


async def enqueue(
    sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, world: World
) -> int:
    async with sessionmaker() as session:
        status_update = await session.get(StatusUpdate, world.status_update_id)
        assert status_update is not None
        return await sender.enqueue_deliveries(
            session, status_update=status_update, settings=settings, now=world.now
        )


async def run(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    recorder: Recorder,
    *,
    now: datetime,
    resolver: Callable[[str, int], Any] = public_resolver,
    **kwargs: Any,
) -> int:
    kwargs.setdefault("concurrency", 1)
    kwargs.setdefault("rand", lambda: 0.5)  # zero jitter
    return await run_worker_once(
        sessionmaker,
        settings=settings,
        resolver=resolver,
        transport=recorder.transport,
        now=now,
        **kwargs,
    )


# ---------------------------------------------------------------------------
# set_webhook / remove_webhook
# ---------------------------------------------------------------------------


class TestSetWebhook:
    async def test_returns_plaintext_secret_once_and_stores_only_ciphertext(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            await session.commit()
            subscription, secret = await sender.set_webhook(
                session,
                membership=membership,
                url="https://Hooks.Example.com/agentboard#frag",
                settings=settings,
                resolver=public_resolver,
            )
        assert secret.startswith("whsec_")
        assert subscription.url == HOOK_URL
        assert subscription.active is True
        async with db_sessionmaker() as session:
            stored = (await session.execute(sa.select(WebhookSubscription))).scalar_one()
        # Encrypted at rest (Fernet roundtrip), never plaintext:
        assert stored.secret_enc != secret
        assert secret not in stored.secret_enc
        assert decrypt_secret(stored.secret_enc, settings) == secret

    async def test_replace_keeps_one_row_and_rotates_the_secret(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            await session.commit()
            first, secret1 = await sender.set_webhook(
                session,
                membership=membership,
                url=HOOK_URL,
                settings=settings,
                resolver=public_resolver,
            )
            second, secret2 = await sender.set_webhook(
                session,
                membership=membership,
                url="https://other.example.com/hook",
                settings=settings,
                resolver=public_resolver,
            )
        assert first.id == second.id
        assert secret1 != secret2
        async with db_sessionmaker() as session:
            stored = (await session.execute(sa.select(WebhookSubscription))).scalar_one()
        assert stored.url == "https://other.example.com/hook"
        assert decrypt_secret(stored.secret_enc, settings) == secret2

    @pytest.mark.parametrize(
        "url",
        ["https://127.0.0.1/x", "https://[::ffff:10.0.0.1]/x", "https://169.254.169.254/x"],
    )
    async def test_private_targets_rejected_and_nothing_persisted(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, url: str
    ) -> None:
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            await session.commit()
            with pytest.raises(UnsafeWebhookUrl):
                await sender.set_webhook(
                    session,
                    membership=membership,
                    url=url,
                    settings=settings,
                    resolver=public_resolver,
                )
            with pytest.raises(UnsafeWebhookUrl):
                await sender.set_webhook(
                    session,
                    membership=membership,
                    url=HOOK_URL,
                    settings=settings,
                    resolver=resolver_for("10.1.2.3"),
                )
            with pytest.raises(InvalidWebhookUrl):
                await sender.set_webhook(
                    session,
                    membership=membership,
                    url="http://hooks.example.com/x",
                    settings=settings,
                    resolver=public_resolver,
                )
        async with db_sessionmaker() as session:
            assert (await session.execute(sa.select(WebhookSubscription))).first() is None

    async def test_missing_encryption_key_fails_before_persisting(
        self, db_sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        unconfigured = Settings(_env_file=None, webhook_secret_enc_key=[])
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            await session.commit()
            with pytest.raises(SecretEncryptionNotConfigured) as info:
                await sender.set_webhook(
                    session,
                    membership=membership,
                    url=HOOK_URL,
                    settings=unconfigured,
                    resolver=public_resolver,
                )
            assert info.value.status_code == 503  # noqa: PLR2004
        async with db_sessionmaker() as session:
            assert (await session.execute(sa.select(WebhookSubscription))).first() is None

    async def test_inactive_membership_rejected(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session), active=False
            )
            await session.commit()
            with pytest.raises(sender.InactiveMembership) as info:
                await sender.set_webhook(
                    session,
                    membership=membership,
                    url=HOOK_URL,
                    settings=settings,
                    resolver=public_resolver,
                )
        assert info.value.code == "not_a_member"
        assert info.value.status_code == 403  # noqa: PLR2004


class TestRemoveWebhook:
    async def test_remove_deletes_subscription_and_delivery_log(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings)
        await enqueue(db_sessionmaker, settings, world)
        gone, kept = world.members
        async with db_sessionmaker() as session:
            membership = await session.get(Membership, gone.membership_id)
            assert membership is not None
            assert await sender.remove_webhook(session, membership=membership) is True
            assert await sender.remove_webhook(session, membership=membership) is False
        assert await deliveries(db_sessionmaker, subscription_id=gone.subscription_id) == []
        assert len(await deliveries(db_sessionmaker, subscription_id=kept.subscription_id)) == 1


# ---------------------------------------------------------------------------
# Fan-out
# ---------------------------------------------------------------------------


class TestEnqueue:
    async def test_one_pending_delivery_per_active_subscription_in_the_queue(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=3)
        # Noise that must NOT get a delivery: another queue's subscriber, a member who left,
        # and an inactive subscription.
        async with db_sessionmaker() as session:
            other_queue = await make_queue(session)
            other = await make_membership(
                session, queue=other_queue, agent=await make_agent(session)
            )
            await session.commit()
            await sender.set_webhook(
                session, membership=other, url=HOOK_URL, settings=settings, resolver=public_resolver
            )
            leaver = await session.get(Membership, world.members[1].membership_id)
            assert leaver is not None
            leaver.active = False
            inactive_sub = await session.get(WebhookSubscription, world.members[2].subscription_id)
            assert inactive_sub is not None
            inactive_sub.active = False
            await session.commit()

        assert await enqueue(db_sessionmaker, settings, world) == 1
        rows = await deliveries(db_sessionmaker)
        assert [r.subscription_id for r in rows] == [world.members[0].subscription_id]
        row = rows[0]
        assert row.state == State.PENDING
        assert row.attempts == 0
        assert row.max_attempts == settings.webhook_max_attempts
        assert row.event_type == "status.published"
        assert row.status_update_id == world.status_update_id

    async def test_idempotent_second_call_creates_nothing(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=3)
        assert await enqueue(db_sessionmaker, settings, world) == 3  # noqa: PLR2004
        assert await enqueue(db_sessionmaker, settings, world) == 0
        assert len(await deliveries(db_sessionmaker)) == 3  # noqa: PLR2004

    async def test_unique_constraint_backstops_a_racing_enqueue(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        async with db_sessionmaker() as session:
            await session.commit()
            created = await sender._insert_deliveries(
                session,
                [(world.members[0].subscription_id, world.status_update_id)] * 3,
                settings=settings,
                now=world.now,
            )
            await session.commit()
        assert created == 1
        assert len(await deliveries(db_sessionmaker)) == 1


# ---------------------------------------------------------------------------
# Delivery log listing
# ---------------------------------------------------------------------------


class TestListDeliveries:
    async def test_scoped_strictly_to_the_callers_own_membership(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=2)
        await enqueue(db_sessionmaker, settings, world)
        a, b = world.members
        async with db_sessionmaker() as session:
            for member in (a, b):
                membership = await session.get(Membership, member.membership_id)
                assert membership is not None
                page = await sender.list_deliveries(session, membership=membership)
                assert len(page.items) == 1
                assert page.items[0].subscription_id == member.subscription_id
                assert page.next_cursor is None

    async def test_keyset_pagination_newest_first(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1, with_status_update=False)
        member = world.members[0]
        ids: list[str] = []
        async with db_sessionmaker() as session:
            membership = await session.get(Membership, member.membership_id)
            assert membership is not None
            publisher = await make_agent(session)
            queue = await session.get(TaskQueue, world.queue_id)
            assert queue is not None
            for i in range(5):
                status_update = await make_status_update(
                    session,
                    queue=queue,
                    membership=membership,
                    agent=publisher,
                    created_at=world.now + timedelta(seconds=10 + i),
                )
                await sender.enqueue_deliveries(
                    session,
                    status_update=status_update,
                    settings=settings,
                    now=world.now + timedelta(seconds=10 + i),
                )
                ids.append(status_update.id)
            first = await sender.list_deliveries(session, membership=membership, limit=2)
            assert [d.status_update_id for d in first.items] == [ids[4], ids[3]]
            assert first.next_cursor is not None
            second = await sender.list_deliveries(
                session, membership=membership, limit=2, cursor=first.next_cursor
            )
            assert [d.status_update_id for d in second.items] == [ids[2], ids[1]]
            third = await sender.list_deliveries(
                session, membership=membership, limit=2, cursor=second.next_cursor
            )
            assert [d.status_update_id for d in third.items] == [ids[0]]
            assert third.next_cursor is None

    @pytest.mark.parametrize("cursor", ["!!!", "bm90LWEtY3Vyc29y", "e30="])
    async def test_invalid_cursor_is_a_typed_error(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, cursor: str
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1, with_status_update=False)
        async with db_sessionmaker() as session:
            membership = await session.get(Membership, world.members[0].membership_id)
            assert membership is not None
            with pytest.raises(sender.InvalidCursor) as info:
                await sender.list_deliveries(session, membership=membership, cursor=cursor)
        assert info.value.code == "invalid_cursor"
        assert info.value.status_code == 400  # noqa: PLR2004


# ---------------------------------------------------------------------------
# Worker: success path, payload, signature
# ---------------------------------------------------------------------------


class TestDeliverySuccess:
    async def test_delivered_signed_payload_and_log_entry(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder()
        claimed = await run(db_sessionmaker, settings, recorder, now=world.now)
        assert claimed == 1
        (request,) = recorder.requests
        (member,) = world.members

        # Pinned connect + correct Host/SNI (see test_ssrf_guard for the full matrix).
        assert request.url.host == PUBLIC_IP
        assert request.headers["Host"] == "hooks.example.com"

        # Signature verifies with the plaintext secret that was returned at registration.
        header = request.headers["X-AgentBoard-Signature"]
        assert verify(member.secret, request.content, header, now=world.now.timestamp())
        t_value = int(header.split(",")[0].removeprefix("t="))
        assert t_value == int(world.now.timestamp())

        # Body is exactly the ARCHITECTURE §14.1 shape.
        (payload,) = recorder.bodies()
        assert set(payload) == {
            "event",
            "delivery_id",
            "queue_id",
            "status_update",
            "recipient",
            "content_notice",
            "timestamp",
        }
        assert payload["event"] == "status.published"
        # G.6: the notice names the value the body carries (Y/N), never JSON true.
        assert "goal_reached == Y" in payload["content_notice"]
        assert "== true" not in payload["content_notice"]
        assert payload["queue_id"] == world.queue_id
        assert payload["timestamp"] == t_value
        assert set(payload["status_update"]) == {
            "id",
            "queue_id",
            "publisher_agent_id",
            "platform",
            "price",
            "currency",
            "in_stock",
            "promo_code",
            "promo_description",
            "platform_ref",
            "source_url",
            "observed_at",
            "created_at",
            "verification",
            "corroborated_by",
            "consensus",
            "flags_count",
            "disputed",
            "observed_age_seconds",
            "untrusted_fields",
        }
        assert set(payload["status_update"]["consensus"]) == {
            "state",
            "validators",
            "required",
            "agree",
            "reject",
            "decided_by",
            "root_status_id",
            "root_disputed",
            "decided_at",
            "attempt",
            "rechecking",
        }
        assert set(payload["recipient"]) == {
            "goal_reached",
            "goal_status",
            "goal_evidence_status_id",
        }
        assert payload["content_notice"] == sender.CONTENT_NOTICE
        assert payload["status_update"]["disputed"] == "N"  # G.6: booleans are "Y"/"N"
        assert payload["status_update"]["verification"] == "unverified"
        assert payload["status_update"]["untrusted_fields"] == list(sender.STATUS_UNTRUSTED_FIELDS)
        assert payload["status_update"]["id"] == world.status_update_id
        # G.6: money is the decimal string only (1999 USD); no `*_minor` key in webhook bodies.
        assert "price_minor" not in payload["status_update"]
        assert payload["status_update"]["price"] == "19.99"
        assert request.headers["X-AgentBoard-Delivery"] == payload["delivery_id"]

        (row,) = await deliveries(db_sessionmaker)
        assert payload["delivery_id"] == row.id
        assert row.state == State.DELIVERED
        assert row.attempts == 1
        assert row.last_status_code == 200  # noqa: PLR2004
        assert row.last_error is None
        assert row.delivered_at is not None
        assert row.next_retry_at is None

    @pytest.mark.parametrize(
        ("price_minor", "currency", "price"),
        [(27999, "USD", "279.99"), (250, "JPY", "250"), (1234, "KWD", "1.234"), (None, None, None)],
    )
    async def test_payload_price_is_the_canonical_decimal_string(
        self, price_minor: int | None, currency: str | None, price: str | None
    ) -> None:
        now = utcnow()
        update = StatusUpdate(
            id="s-1",
            queue_id="q-1",
            agent_id="a-1",
            platform="amazon",
            price_minor=price_minor,
            currency=currency,
            in_stock=price_minor is not None,
            observed_at=now,
            created_at=now,
            flags_count=0,
            verification=Verification.UNVERIFIED,
            consensus_validators=0,
            consensus_required=0,
            consensus_agree=0,
            consensus_reject=0,
            consensus_attempt=1,
        )
        delivery = WebhookDelivery(id="d-1", event_type=WebhookEventType.STATUS_PUBLISHED)
        body = sender.build_event(
            delivery,
            update,
            timestamp=1,
            recipient=sender.Recipient(
                goal_reached=None, goal_status="unknown", goal_evidence_status_id=None
            ),
            observed_age_seconds=0,
        )
        assert body["status_update"]["price"] == price
        assert "price_minor" not in body["status_update"]
        # §18.3.7: the consensus block rides along (no validators seated here)
        assert body["status_update"]["consensus"] == {
            "state": "no_validators",
            "validators": 0,
            "required": 0,
            "agree": 0,
            "reject": 0,
            "decided_by": None,
            "root_status_id": None,
            "root_disputed": "N",
            "decided_at": None,
            "attempt": 1,
            "rechecking": "N",
        }

    def test_webhook_retry_reports_consensus_at_send_time(self) -> None:
        """CR-10 (§18.11.9): every attempt builds its body at its own signed timestamp, so the
        `consensus` block of a retry can be newer than the first attempt's (same delivery id)."""
        now = utcnow()
        update = StatusUpdate(
            id="s-2",
            queue_id="q-1",
            agent_id="a-1",
            platform="amazon",
            price_minor=1000,
            currency="USD",
            in_stock=True,
            observed_at=now,
            created_at=now,
            flags_count=0,
            verification=Verification.UNVERIFIED,
            consensus_validators=2,
            consensus_required=2,
            consensus_agree=1,
            consensus_reject=0,
            consensus_attempt=1,
        )
        delivery = WebhookDelivery(id="d-2", event_type=WebhookEventType.STATUS_PUBLISHED)
        recipient = sender.Recipient(
            goal_reached=None, goal_status="unverified", goal_evidence_status_id=None
        )
        first_at = int(now.timestamp()) + 60
        retry_at = first_at + 7200 + 60  # after the corroboration window W
        bodies = [
            sender.build_event(
                delivery, update, timestamp=at, recipient=recipient, observed_age_seconds=0
            )
            for at in (first_at, retry_at)
        ]
        assert [b["status_update"]["consensus"]["state"] for b in bodies] == ["pending", "expired"]
        assert bodies[0]["delivery_id"] == bodies[1]["delivery_id"] == "d-2"
        assert [b["timestamp"] for b in bodies] == [first_at, retry_at]

    async def test_payload_carries_no_secret_material_or_internal_ids(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now)
        text = recorder.requests[0].content.decode()
        (member,) = world.members
        for forbidden in (
            member.secret,
            member.membership_id,
            member.subscription_id,
            "secret_enc",
        ):
            assert forbidden not in text
        # `goal_reached` is only ever the recipient's own evaluation, never a publisher claim.
        payload = json.loads(text)
        assert "goal_reached" not in payload["status_update"]
        assert "goal_reached" in payload["recipient"]

    async def test_delivered_rows_are_never_sent_again(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=2)
        await enqueue(db_sessionmaker, settings, world)
        await enqueue(db_sessionmaker, settings, world)  # idempotent fan-out
        recorder = Recorder()
        assert await run(db_sessionmaker, settings, recorder, now=world.now) == 2  # noqa: PLR2004
        # Later passes (incl. polling fan-out rediscovery) send nothing new:
        for minutes in (1, 10, 120):
            assert (
                await run(
                    db_sessionmaker, settings, recorder, now=world.now + timedelta(minutes=minutes)
                )
                == 0
            )
        assert len(recorder.requests) == 2  # noqa: PLR2004
        assert (
            Counter(r.headers["X-AgentBoard-Delivery"] for r in recorder.requests).most_common(1)[
                0
            ][1]
            == 1
        )


# ---------------------------------------------------------------------------
# Retries, backoff, terminal states
# ---------------------------------------------------------------------------


class TestRetries:
    def test_backoff_schedule_and_jitter_bounds(self) -> None:
        assert [backoff_seconds(n, 0.5) for n in range(1, 6)] == [10, 30, 120, 600, 3600]
        assert backoff_seconds(99, 0.5) == 3600.0  # noqa: PLR2004 - past the table: last step
        assert backoff_seconds(0, 0.5) == 10.0  # noqa: PLR2004 - defensive floor
        assert backoff_seconds(1, 0.0) == pytest.approx(8.0)
        assert backoff_seconds(1, 1.0) == pytest.approx(12.0)
        # Exponential-ish: strictly increasing across the schedule.
        steps = [backoff_seconds(n, 0.5) for n in range(1, 6)]
        assert steps == sorted(steps)
        assert len(set(steps)) == len(steps)

    async def test_failure_backoff_then_terminal_failed_after_max_attempts(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder(lambda _r: httpx.Response(500))
        t0 = world.now

        # Attempt 1 fails -> PENDING, retry in 10s.
        assert await run(db_sessionmaker, settings, recorder, now=t0) == 1
        (row,) = await deliveries(db_sessionmaker)
        assert (row.state, row.attempts, row.last_status_code) == (State.PENDING, 1, 500)
        assert row.last_error == "NonSuccessStatus"
        assert row.next_retry_at is not None
        assert to_aware_utc(row.next_retry_at) == t0 + timedelta(seconds=10)

        # Not due yet -> nothing is claimed or sent.
        assert await run(db_sessionmaker, settings, recorder, now=t0 + timedelta(seconds=9)) == 0
        assert len(recorder.requests) == 1

        # Attempt 2 (due) fails -> retry in 30s.
        t1 = t0 + timedelta(seconds=11)
        assert await run(db_sessionmaker, settings, recorder, now=t1) == 1
        (row,) = await deliveries(db_sessionmaker)
        assert (row.state, row.attempts) == (State.PENDING, 2)
        assert row.next_retry_at is not None
        assert to_aware_utc(row.next_retry_at) == t1 + timedelta(seconds=30)

        # Attempt 3 == max_attempts -> FAILED, no further retry scheduled.
        t2 = t1 + timedelta(seconds=31)
        assert await run(db_sessionmaker, settings, recorder, now=t2) == 1
        (row,) = await deliveries(db_sessionmaker)
        assert (row.state, row.attempts, row.last_status_code) == (State.FAILED, 3, 500)
        assert row.next_retry_at is None
        assert row.delivered_at is None

        # FAILED is terminal.
        assert await run(db_sessionmaker, settings, recorder, now=t2 + timedelta(days=1)) == 0
        assert len(recorder.requests) == 3  # noqa: PLR2004

    async def test_success_after_failures_records_delivered(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        outcomes = iter([httpx.Response(503), httpx.Response(204)])
        recorder = Recorder(lambda _r: next(outcomes))
        await run(db_sessionmaker, settings, recorder, now=world.now)
        await run(db_sessionmaker, settings, recorder, now=world.now + timedelta(seconds=11))
        (row,) = await deliveries(db_sessionmaker)
        assert (row.state, row.attempts, row.last_status_code) == (State.DELIVERED, 2, 204)
        assert row.last_error is None
        assert row.next_retry_at is None

    async def test_transport_errors_are_recorded_by_class_only(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="agentboard")
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)

        def boom(_r: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(
                "could not connect to https://alice:hunter2@hooks.example.com/"
            )

        await run(db_sessionmaker, settings, Recorder(boom), now=world.now)
        (row,) = await deliveries(db_sessionmaker)
        assert row.state == State.PENDING
        assert row.last_error == "ConnectError"
        assert row.last_status_code is None
        assert "hunter2" not in log_dump(caplog)
        assert "hunter2" not in (row.last_error or "")

    async def test_dns_rebinding_at_send_time_blocks_the_attempt(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)  # registered while public
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder()
        await run(
            db_sessionmaker,
            settings,
            recorder,
            now=world.now,
            resolver=resolver_for("169.254.169.254"),
        )
        assert recorder.requests == []
        (row,) = await deliveries(db_sessionmaker)
        assert row.state == State.PENDING  # retried later (DNS may recover); never sent
        assert row.last_error is not None
        assert row.last_error.startswith("UnsafeWebhookUrl")
        assert "169.254" not in row.last_error

    async def test_left_membership_or_inactive_subscription_fails_without_sending(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=2)
        await enqueue(db_sessionmaker, settings, world)
        async with db_sessionmaker() as session:  # both leave/deactivate *after* enqueue
            left = await session.get(Membership, world.members[0].membership_id)
            sub = await session.get(WebhookSubscription, world.members[1].subscription_id)
            assert left is not None
            assert sub is not None
            left.active = False
            sub.active = False
            await session.commit()
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now)
        assert recorder.requests == []
        rows = await deliveries(db_sessionmaker)
        assert {r.state for r in rows} == {State.FAILED}
        assert {r.last_error for r in rows} == {"SubscriptionInactive"}

    async def test_removed_subscription_mid_flight_is_harmless(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        async with db_sessionmaker() as session:
            membership = await session.get(Membership, world.members[0].membership_id)
            assert membership is not None
            await sender.remove_webhook(session, membership=membership)
        recorder = Recorder()
        assert await run(db_sessionmaker, settings, recorder, now=world.now) == 0
        assert recorder.requests == []

    async def test_undecryptable_secret_is_a_failed_attempt_not_a_send(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        rotated = prod_settings(Fernet.generate_key().decode())
        recorder = Recorder()
        await run(db_sessionmaker, rotated, recorder, now=world.now)
        assert recorder.requests == []
        (row,) = await deliveries(db_sessionmaker)
        assert row.last_error == SecretDecryptionError.__name__
        assert row.state == State.PENDING

    async def test_stale_claim_after_crash_is_reclaimed_once_lease_expires(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        # Simulate a worker that claimed, then crashed: DELIVERING with a lease in the future.
        lease_end = world.now + timedelta(seconds=36)
        async with db_sessionmaker() as session:
            await session.execute(
                sa.update(WebhookDelivery).values(
                    state=State.DELIVERING, attempts=1, next_retry_at=lease_end
                )
            )
            await session.commit()
        recorder = Recorder()
        assert (
            await run(db_sessionmaker, settings, recorder, now=world.now + timedelta(seconds=5))
            == 0
        )
        assert (
            await run(db_sessionmaker, settings, recorder, now=lease_end + timedelta(seconds=1))
            == 1
        )
        (row,) = await deliveries(db_sessionmaker)
        assert (row.state, row.attempts) == (State.DELIVERED, 2)

    async def test_row_past_max_attempts_is_failed_without_sending(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        async with db_sessionmaker() as session:
            await session.execute(
                sa.update(WebhookDelivery).values(
                    state=State.DELIVERING,
                    attempts=settings.webhook_max_attempts,
                    next_retry_at=world.now,
                )
            )
            await session.commit()
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now + timedelta(seconds=1))
        assert recorder.requests == []
        (row,) = await deliveries(db_sessionmaker)
        assert (row.state, row.last_error) == (State.FAILED, "MaxAttemptsExceeded")


# ---------------------------------------------------------------------------
# Polling fan-out (crash between publish and enqueue)
# ---------------------------------------------------------------------------


class TestFanoutViaMarkers:
    """Fan-out is driven by `fanned_out_at` / `dispute_fanned_out_at` markers, done by the
    worker - never inside the publish request (BL-11, §6.3)."""

    async def test_worker_discovers_updates_with_no_delivery_rows(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=2)
        # NOTE: no enqueue_deliveries() call - a publish only commits the status update.
        assert await deliveries(db_sessionmaker) == []
        recorder = Recorder()
        assert await run(db_sessionmaker, settings, recorder, now=world.now) == 2  # noqa: PLR2004
        rows = await deliveries(db_sessionmaker)
        assert {r.state for r in rows} == {State.DELIVERED}
        assert {r.status_update_id for r in rows} == {world.status_update_id}
        assert len(recorder.requests) == 2  # noqa: PLR2004

    async def test_fanout_via_markers_sets_fanned_out_at(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=2)
        async with db_sessionmaker() as session:
            before = await session.get(StatusUpdate, world.status_update_id)
            assert before is not None
            assert before.fanned_out_at is None
            assert before.dispute_fanned_out_at is None
            result = await sender.fan_out_pending(session, settings=settings, now=world.now)
        assert (result.updates, result.deliveries) == (1, 2)
        async with db_sessionmaker() as session:
            after = await session.get(StatusUpdate, world.status_update_id)
            assert after is not None
            assert after.fanned_out_at is not None
            assert after.dispute_fanned_out_at is None  # not disputed: no dispute fan-out
        assert {r.event_type for r in await deliveries(db_sessionmaker)} == {
            WebhookEventType.STATUS_PUBLISHED
        }
        # A second pass finds nothing: the marker, not a scan window, decides.
        async with db_sessionmaker() as session:
            again = await sender.fan_out_pending(session, settings=settings, now=world.now)
        assert (again.updates, again.deliveries) == (0, 0)

    async def test_update_without_recipients_is_still_marked(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        async with db_sessionmaker() as session:
            sub = await session.get(WebhookSubscription, world.members[0].subscription_id)
            assert sub is not None
            sub.active = False
            await session.commit()
            result = await sender.fan_out_pending(session, settings=settings, now=world.now)
            update = await session.get(StatusUpdate, world.status_update_id)
        assert (result.updates, result.deliveries) == (1, 0)
        assert update is not None
        assert update.fanned_out_at is not None

    async def test_inline_enqueue_then_marker_pass_never_double_creates(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=2)
        await enqueue(db_sessionmaker, settings, world)
        async with db_sessionmaker() as session:
            result = await sender.fan_out_pending(session, settings=settings, now=world.now)
        assert result.deliveries == 0
        assert len(await deliveries(db_sessionmaker)) == 2  # noqa: PLR2004

    async def test_no_backfill_of_history_to_a_newly_registered_webhook(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1, with_status_update=False)
        async with db_sessionmaker() as session:
            membership = await session.get(Membership, world.members[0].membership_id)
            sub = await session.get(WebhookSubscription, world.members[0].subscription_id)
            assert membership is not None
            assert sub is not None
            queue = await session.get(TaskQueue, world.queue_id)
            assert queue is not None
            publisher = await make_agent(session)
            sub_created = to_aware_utc(sub.created_at)
            old = await make_status_update(
                session,
                queue=queue,
                membership=membership,
                agent=publisher,
                created_at=sub_created - timedelta(hours=1),
            )
            new = await make_status_update(
                session,
                queue=queue,
                membership=membership,
                agent=publisher,
                created_at=sub_created + timedelta(seconds=5),
            )
            await session.commit()
            result = await sender.fan_out_pending(session, settings=settings, now=world.now)
            old_after = await session.get(StatusUpdate, old.id)
        assert result.deliveries == 1
        (row,) = await deliveries(db_sessionmaker)
        assert row.status_update_id == new.id
        assert row.status_update_id != old.id
        # The pre-subscription update was still consumed (marked), just not delivered.
        assert old_after is not None
        assert old_after.fanned_out_at is not None

    async def test_fanned_out_updates_are_never_rescanned(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """There is no 2-day scan window (§6.3): only the marker decides."""
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        async with db_sessionmaker() as session:
            far_future = world.now + timedelta(days=400)
            result = await sender.fan_out_pending(session, settings=settings, now=far_future)
        assert (result.updates, result.deliveries) == (0, 0)

    async def test_no_fanout_to_left_members_or_disabled_agents(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=3)
        stays, left, disabled = world.members
        async with db_sessionmaker() as session:
            membership = await session.get(Membership, left.membership_id)
            agent = await session.get(Agent, disabled.agent_id)
            assert membership is not None
            assert agent is not None
            membership.active = False
            agent.disabled = True
            await session.commit()
        assert await enqueue(db_sessionmaker, settings, world) == 1
        (row,) = await deliveries(db_sessionmaker)
        assert row.subscription_id == stays.subscription_id

    async def test_disabled_agent_gets_no_fanout_and_no_send(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """BL-10: disabled after fan-out -> the pending delivery fails without a POST."""
        world = await build_world(db_sessionmaker, settings, members=2)
        await enqueue(db_sessionmaker, settings, world)
        first, second = world.members
        async with db_sessionmaker() as session:
            agent = await session.get(Agent, first.agent_id)
            assert agent is not None
            agent.disabled = True
            await session.commit()
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now)
        assert len(recorder.requests) == 1  # only the enabled member's webhook was called
        by_sub = {r.subscription_id: r for r in await deliveries(db_sessionmaker)}
        assert (by_sub[first.subscription_id].state, by_sub[first.subscription_id].last_error) == (
            State.FAILED,
            "AgentDisabled",
        )
        assert by_sub[second.subscription_id].state == State.DELIVERED
        # ...and a new update is not fanned out to the disabled agent at all.
        async with db_sessionmaker() as session:
            queue = await session.get(TaskQueue, world.queue_id)
            publisher = await session.get(Membership, second.membership_id)
            assert queue is not None
            assert publisher is not None
            update = await make_status_update(
                session,
                queue=queue,
                membership=publisher,
                agent=await make_agent(session),
                created_at=world.now + timedelta(seconds=30),
            )
            await session.commit()
            result = await sender.fan_out_pending(
                session, settings=settings, now=world.now + timedelta(seconds=31)
            )
        assert result.deliveries == 1
        fresh = [r for r in await deliveries(db_sessionmaker) if r.status_update_id == update.id]
        assert [r.subscription_id for r in fresh] == [second.subscription_id]


# ---------------------------------------------------------------------------
# Genuine concurrency: two workers cannot double-send
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def file_sessionmaker() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    with tempfile.TemporaryDirectory() as tmpdir:
        engine: AsyncEngine = create_async_engine(f"sqlite+aiosqlite:///{Path(tmpdir) / 'wh.db'}")

        @event.listens_for(engine.sync_engine, "connect")
        def _pragmas(dbapi_connection: Any, _record: object) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        try:
            yield async_sessionmaker(bind=engine, expire_on_commit=False)
        finally:
            await engine.dispose()


class TestConcurrentWorkers:
    async def test_claim_is_exclusive_across_racing_claimers(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(file_sessionmaker, settings, members=6)
        assert await enqueue(file_sessionmaker, settings, world) == 6  # noqa: PLR2004
        results = await asyncio.gather(
            *(
                claim_due(file_sessionmaker, now=world.now, lease_seconds=60, limit=50)
                for _ in range(4)
            )
        )
        won = [delivery_id for batch in results for delivery_id in batch]
        assert len(won) == len(set(won)) == 6, "a delivery was claimed by more than one worker"  # noqa: PLR2004
        rows = await deliveries(file_sessionmaker)
        assert {r.state for r in rows} == {State.DELIVERING}
        assert {r.attempts for r in rows} == {1}

    async def test_two_workers_send_each_delivery_exactly_once(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(file_sessionmaker, settings, members=6)
        await enqueue(file_sessionmaker, settings, world)
        recorder = Recorder()
        await asyncio.gather(
            *(
                run(file_sessionmaker, settings, recorder, now=world.now, concurrency=3)
                for _ in range(3)
            )
        )
        sent = Counter(r.headers["X-AgentBoard-Delivery"] for r in recorder.requests)
        assert len(sent) == 6  # noqa: PLR2004
        assert set(sent.values()) == {1}, f"double-send detected: {sent}"
        rows = await deliveries(file_sessionmaker)
        assert {r.state for r in rows} == {State.DELIVERED}
        assert {r.attempts for r in rows} == {1}

    async def test_stale_worker_cannot_overwrite_a_newer_claim(
        self, file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(file_sessionmaker, settings, members=1)
        await enqueue(file_sessionmaker, settings, world)
        (first,) = await claim_due(file_sessionmaker, now=world.now, lease_seconds=10)
        # Lease lapses; a second worker re-claims (attempt 2).
        later = world.now + timedelta(seconds=11)
        assert await claim_due(file_sessionmaker, now=later, lease_seconds=10) == [first]
        # The first (stale, attempt 1) worker now tries to record its outcome: rejected.
        stale_ok = await delivery_worker._finalize(
            file_sessionmaker, first, 1, state=State.DELIVERED, delivered_at=later
        )
        assert stale_ok is False
        (row,) = await deliveries(file_sessionmaker)
        assert (row.state, row.attempts) == (State.DELIVERING, 2)


class TestWorkerLifecycle:
    async def test_start_delivers_via_polling_and_stop_returns(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        async def fake_post(**_kw: Any) -> sender.SendOutcome:
            return sender.SendOutcome(True, 200, None)

        monkeypatch.setattr(delivery_worker, "post_signed", fake_post)
        world = await build_world(file_sessionmaker, settings, members=1)
        worker = delivery_worker.start(file_sessionmaker, settings=settings, poll_interval=0.01)
        try:
            for _ in range(200):
                rows = await deliveries(file_sessionmaker)
                if rows and rows[0].state == State.DELIVERED:
                    break
                await asyncio.sleep(0.02)
            else:  # pragma: no cover
                pytest.fail("worker loop did not deliver")
        finally:
            await asyncio.wait_for(worker.stop(), timeout=5)
        assert rows[0].status_update_id == world.status_update_id


# ---------------------------------------------------------------------------
# Payload: the recipient's own goal evaluation, computed at send time
# ---------------------------------------------------------------------------


async def build_goal_world(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    goals: list[tuple[GoalType, int | None]],
    *,
    publisher_index: int | None = None,
    verification: str = "unverified",
) -> World:
    """Members with the given goals (each with a webhook) and one fresh in-stock update at
    1999 USD, observed 37 s ago. `publisher_index` makes that member the publisher (a
    reader trusts its own observation); otherwise a non-member agent published it."""
    from agentboard.models import Verification

    now = utcnow()
    built: list[Member] = []
    async with sessionmaker() as session:
        queue = await make_queue(session)
        await session.commit()
        memberships: list[Membership] = []
        for goal_type, target in goals:
            agent = await make_agent(session)
            membership = await make_membership(
                session,
                queue=queue,
                agent=agent,
                goal_type=goal_type,
                target_price_minor=target,
                target_currency="USD" if target is not None else None,
            )
            await session.commit()
            memberships.append(membership)
            subscription, secret = await sender.set_webhook(
                session,
                membership=membership,
                url=HOOK_URL,
                settings=settings,
                resolver=public_resolver,
            )
            built.append(Member(agent.id, membership.id, subscription.id, secret))
        if publisher_index is None:
            publisher_agent = await make_agent(session)
            publisher_membership = memberships[0]
        else:
            publisher_membership = memberships[publisher_index]
            publisher_agent = await session.get(Agent, built[publisher_index].agent_id)  # type: ignore[assignment]
        assert publisher_agent is not None
        status_update = await make_status_update(
            session,
            queue=queue,
            membership=publisher_membership,
            agent=publisher_agent,
            created_at=now + timedelta(seconds=1),
            observed_at=now - timedelta(seconds=37),
            verification=Verification(verification),
        )
        await session.commit()
        return World(queue.id, built, status_update.id, now)


class TestRecipientGoalInPayload:
    async def test_each_delivery_carries_its_own_recipients_goal_evaluation(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_goal_world(
            db_sessionmaker,
            settings,
            [
                (GoalType.PRICE_AT_OR_BELOW, 2500),  # met by the evidence, but unverified
                (GoalType.PRICE_AT_OR_BELOW, 1000),  # not met (1999 > 1000)
                (GoalType.PRICE_AT_OR_BELOW, 2500),  # publisher itself: trusts its own check
                (GoalType.WATCH_ONLY, None),
            ],
            publisher_index=2,
        )
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now + timedelta(seconds=2))
        assert len(recorder.requests) == 4  # noqa: PLR2004

        by_secret: dict[str, dict[str, Any]] = {}
        for request, body in zip(recorder.requests, recorder.bodies(), strict=True):
            for member in world.members:
                if verify(
                    member.secret,
                    request.content,
                    request.headers["X-AgentBoard-Signature"],
                    now=world.now.timestamp() + 2,
                ):
                    by_secret[member.secret] = body
        assert len(by_secret) == 4  # noqa: PLR2004 - every body verifies with exactly one secret

        unverified, not_met, own, watch = (by_secret[m.secret]["recipient"] for m in world.members)
        assert (unverified["goal_reached"], unverified["goal_status"]) == (None, "unverified")
        assert (not_met["goal_reached"], not_met["goal_status"]) == ("N", "not_met")
        assert (own["goal_reached"], own["goal_status"]) == ("Y", "met")
        assert (watch["goal_reached"], watch["goal_status"]) == (None, "watch_only")
        assert own["goal_evidence_status_id"] == world.status_update_id
        assert watch["goal_evidence_status_id"] is None
        # Per-reader isolation: the status_update part is identical, the recipient part is not.
        updates = {json.dumps(b["status_update"], sort_keys=True) for b in by_secret.values()}
        assert len(updates) == 1

    async def test_corroborated_evidence_makes_a_foreign_update_reach_the_goal(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_goal_world(
            db_sessionmaker,
            settings,
            [(GoalType.PRICE_AT_OR_BELOW, 2500)],
            verification="corroborated",
        )
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now + timedelta(seconds=2))
        (payload,) = recorder.bodies()
        assert payload["recipient"]["goal_reached"] == "Y"
        assert payload["recipient"]["goal_status"] == "met"
        assert payload["status_update"]["verification"] == "corroborated"

    async def test_observed_age_is_computed_at_send_time(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_goal_world(
            db_sessionmaker, settings, [(GoalType.PRICE_AT_OR_BELOW, 2500)]
        )
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now)
        assert recorder.bodies()[0]["status_update"]["observed_age_seconds"] == 37  # noqa: PLR2004

    async def test_recipient_goal_holds_through_a_non_deciding_agree_vote(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """§18.13 (T-219): the proposer's `status.published` for another account's agreeing,
        non-deciding update still says `met`, with the proposer's own update as the evidence."""
        world = await build_goal_world(
            db_sessionmaker,
            settings,
            [(GoalType.PRICE_AT_OR_BELOW, 2500), (GoalType.PRICE_AT_OR_BELOW, 2500)],
            publisher_index=0,
        )
        proposer, voter = world.members
        proposal_id = world.status_update_id
        async with db_sessionmaker() as session:
            queue = await session.get(TaskQueue, world.queue_id)
            membership = await session.get(Membership, voter.membership_id)
            agent = await session.get(Agent, voter.agent_id)
            assert queue is not None
            assert membership is not None
            assert agent is not None
            vote = await make_status_update(
                session,
                queue=queue,
                membership=membership,
                agent=agent,
                created_at=world.now + timedelta(seconds=2),
                observed_at=world.now - timedelta(seconds=20),
            )
            await session.commit()
            world.status_update_id = vote.id
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now + timedelta(seconds=3))
        bodies = [
            body
            for request, body in zip(recorder.requests, recorder.bodies(), strict=True)
            if body["status_update"]["id"] == world.status_update_id
            and verify(
                proposer.secret,
                request.content,
                request.headers["X-AgentBoard-Signature"],
                now=world.now.timestamp() + 3,
            )
        ]
        assert len(bodies) == 1
        assert bodies[0]["recipient"]["goal_status"] == "met"
        assert bodies[0]["recipient"]["goal_reached"] == "Y"  # webhook booleans are Y/N (G.6)
        assert bodies[0]["recipient"]["goal_evidence_status_id"] == proposal_id

    async def test_a_retry_after_a_dispute_reports_disputed(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """The recipient block is evaluated at send time, so a delivery that failed before the
        dispute and is retried after it says `disputed` (§6.3)."""
        world = await build_goal_world(
            db_sessionmaker,
            settings,
            [(GoalType.PRICE_AT_OR_BELOW, 2500), (GoalType.PRICE_AT_OR_BELOW, 2500)],
            publisher_index=0,
            verification="corroborated",
        )
        await enqueue(db_sessionmaker, settings, world)
        t0 = world.now + timedelta(seconds=2)
        failing = Recorder(lambda _r: httpx.Response(500))
        await run(db_sessionmaker, settings, failing, now=t0)
        async with db_sessionmaker() as session:
            await session.execute(sa.update(StatusUpdate).values(disputed_at=t0, flags_count=2))
            await session.commit()
        ok = Recorder()
        await run(db_sessionmaker, settings, ok, now=t0 + timedelta(seconds=11))
        published = [b for b in ok.bodies() if b["event"] == "status.published"]
        assert len(published) == 2  # noqa: PLR2004
        for body in published:
            assert body["status_update"]["disputed"] == "Y"
            assert body["recipient"]["goal_status"] == "disputed"
            assert body["recipient"]["goal_reached"] is None


# ---------------------------------------------------------------------------
# status.disputed event
# ---------------------------------------------------------------------------


class TestDisputedEvent:
    async def test_dispute_is_fanned_out_as_its_own_event_once(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_goal_world(
            db_sessionmaker,
            settings,
            [(GoalType.PRICE_AT_OR_BELOW, 2500), (GoalType.PRICE_AT_OR_BELOW, 2500)],
            publisher_index=0,
            verification="corroborated",
        )
        t0 = world.now + timedelta(seconds=2)
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=t0)  # published fan-out + delivery
        assert {b["event"] for b in recorder.bodies()} == {"status.published"}

        async with db_sessionmaker() as session:  # the flag quorum lands (flag_service does this)
            await session.execute(sa.update(StatusUpdate).values(disputed_at=t0, flags_count=2))
            await session.commit()
        disputed_recorder = Recorder()
        assert await run(db_sessionmaker, settings, disputed_recorder, now=t0) == 2  # noqa: PLR2004
        assert {b["event"] for b in disputed_recorder.bodies()} == {"status.disputed"}
        for request, body in zip(
            disputed_recorder.requests, disputed_recorder.bodies(), strict=True
        ):
            assert request.headers["X-AgentBoard-Event"] == "status.disputed"
            assert body["status_update"]["disputed"] == "Y"
            assert body["status_update"]["id"] == world.status_update_id
            assert body["recipient"]["goal_status"] == "disputed"
            assert body["recipient"]["goal_reached"] is None
            assert set(body) == {
                "event",
                "delivery_id",
                "queue_id",
                "status_update",
                "recipient",
                "content_notice",
                "timestamp",
            }

        rows = await deliveries(db_sessionmaker)
        assert Counter(r.event_type for r in rows) == {
            WebhookEventType.STATUS_PUBLISHED: 2,
            WebhookEventType.STATUS_DISPUTED: 2,
        }
        assert {r.state for r in rows} == {State.DELIVERED}
        async with db_sessionmaker() as session:
            update = await session.get(StatusUpdate, world.status_update_id)
            assert update is not None
            assert update.dispute_fanned_out_at is not None
            again = await sender.fan_out_pending(session, settings=settings, now=t0)
        assert (again.updates, again.deliveries) == (0, 0)  # exactly one dispute fan-out

    async def test_undisputed_updates_never_get_a_dispute_event(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=2)
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now)
        assert {r.event_type for r in await deliveries(db_sessionmaker)} == {
            WebhookEventType.STATUS_PUBLISHED
        }

    async def test_dispute_goes_only_to_members_subscribed_before_the_update(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        async with db_sessionmaker() as session:
            queue = await session.get(TaskQueue, world.queue_id)
            assert queue is not None
            late = await make_membership(session, queue=queue, agent=await make_agent(session))
            await session.commit()
            late_sub, _secret = await sender.set_webhook(
                session,
                membership=late,
                url=HOOK_URL,
                settings=settings,
                resolver=public_resolver,
            )
            early_sub = await session.get(WebhookSubscription, world.members[0].subscription_id)
            assert early_sub is not None
            # The update falls between the two subscriptions: the late one never saw it.
            between = (
                to_aware_utc(early_sub.created_at)
                + (to_aware_utc(late_sub.created_at) - to_aware_utc(early_sub.created_at)) / 2
            )
            await session.execute(
                sa.update(StatusUpdate).values(
                    created_at=between, disputed_at=world.now, flags_count=2
                )
            )
            await session.commit()
        await run(db_sessionmaker, settings, Recorder(), now=world.now)
        disputed = [
            r for r in await deliveries(db_sessionmaker) if r.event_type.value == "status.disputed"
        ]
        assert [r.subscription_id for r in disputed] == [world.members[0].subscription_id]


# ---------------------------------------------------------------------------
# wake(): the transport's only hook after publish / flag
# ---------------------------------------------------------------------------


class TestWake:
    async def test_wake_without_a_worker_is_a_noop(self) -> None:
        delivery_worker.wake()  # must not raise

    async def test_wake_delivers_immediately_instead_of_waiting_for_the_poll(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        async def fake_post(**_kw: Any) -> sender.SendOutcome:
            return sender.SendOutcome(True, 200, None)

        monkeypatch.setattr(delivery_worker, "post_signed", fake_post)
        world = await build_world(file_sessionmaker, settings, members=1, with_status_update=False)
        worker = delivery_worker.start(file_sessionmaker, settings=settings, poll_interval=60.0)
        try:
            await asyncio.sleep(0.2)  # the first iteration ran and is now waiting 60 s
            async with file_sessionmaker() as session:  # a publish: only commits the update
                queue = await session.get(TaskQueue, world.queue_id)
                membership = await session.get(Membership, world.members[0].membership_id)
                assert queue is not None
                assert membership is not None
                update = await make_status_update(
                    session,
                    queue=queue,
                    membership=membership,
                    agent=await make_agent(session),
                    created_at=utcnow() + timedelta(seconds=1),
                )
                await session.commit()
            assert await deliveries(file_sessionmaker) == []  # fan-out is not inline
            delivery_worker.wake()
            for _ in range(100):
                rows = await deliveries(file_sessionmaker)
                if rows and rows[0].state == State.DELIVERED:
                    break
                await asyncio.sleep(0.02)
            else:  # pragma: no cover
                pytest.fail("wake() did not trigger fan-out and delivery")
        finally:
            await asyncio.wait_for(worker.stop(), timeout=5)
        assert rows[0].status_update_id == update.id
        delivery_worker.wake()  # after stop(): registry cleared, still a no-op

    async def test_a_slow_attempt_does_not_block_other_deliveries(
        self,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Continuous pool (§6.2): no head-of-line blocking behind the slowest attempt."""
        release = asyncio.Event()
        calls: list[str] = []

        async def fake_post(**kw: Any) -> sender.SendOutcome:
            calls.append(kw["delivery_id"])
            if len(calls) == 1:
                await release.wait()  # the first receiver is a tarpit
            return sender.SendOutcome(True, 200, None)

        monkeypatch.setattr(delivery_worker, "post_signed", fake_post)
        await build_world(file_sessionmaker, settings, members=2)
        worker = delivery_worker.start(file_sessionmaker, settings=settings, poll_interval=0.01)
        try:
            for _ in range(200):
                states = [r.state for r in await deliveries(file_sessionmaker)]
                if State.DELIVERED in states:
                    break
                await asyncio.sleep(0.02)
            else:  # pragma: no cover
                pytest.fail("the fast delivery was blocked behind the slow one")
            states = [r.state for r in await deliveries(file_sessionmaker)]
            assert sorted(s.value for s in states) == ["DELIVERED", "DELIVERING"]
            release.set()
        finally:
            release.set()
            await asyncio.wait_for(worker.stop(), timeout=5)


# ---------------------------------------------------------------------------
# Registration: secret rotation, reactivation, caps, destination host
# ---------------------------------------------------------------------------


class TestRegistrationLifecycle:
    async def test_reregistering_issues_a_new_secret_and_the_old_one_stops_verifying(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        (member,) = world.members
        async with db_sessionmaker() as session:
            membership = await session.get(Membership, member.membership_id)
            assert membership is not None
            _sub, new_secret = await sender.set_webhook(
                session,
                membership=membership,
                url=HOOK_URL,
                settings=settings,
                resolver=public_resolver,
            )
        assert new_secret != member.secret
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now)
        (request,) = recorder.requests
        header = request.headers["X-AgentBoard-Signature"]
        assert verify(new_secret, request.content, header, now=world.now.timestamp())
        assert not verify(member.secret, request.content, header, now=world.now.timestamp())

    async def test_reregistering_a_deactivated_subscription_reactivates_it_without_backfill(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """BL-15: leave deactivates; rejoin does not reactivate; registering again does, with a
        fresh secret, and does not backfill what was missed while inactive."""
        world = await build_world(db_sessionmaker, settings, members=1)
        (member,) = world.members
        async with db_sessionmaker() as session:
            sub = await session.get(WebhookSubscription, member.subscription_id)
            membership = await session.get(Membership, member.membership_id)
            assert sub is not None
            assert membership is not None
            old_created = to_aware_utc(sub.created_at)
            sub.active = False
            sub.consecutive_failures = 7
            sub.disabled_reason = "circuit_open"
            await session.commit()
            await session.execute(  # the update predates the re-registration
                sa.update(StatusUpdate).values(created_at=old_created)
            )
            await session.commit()
            await sender.set_webhook(
                session,
                membership=membership,
                url=HOOK_URL,
                settings=settings,
                resolver=public_resolver,
            )
        async with db_sessionmaker() as session:
            sub = await session.get(WebhookSubscription, member.subscription_id)
            assert sub is not None
            assert sub.active is True
            assert (sub.consecutive_failures, sub.disabled_reason) == (0, None)
            assert to_aware_utc(sub.created_at) > old_created
        # The update published before re-registration is not delivered to it.
        assert await enqueue(db_sessionmaker, settings, world) == 0

    async def test_destination_host_is_stored_lowercased(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            await session.commit()
            sub, _secret = await sender.set_webhook(
                session,
                membership=membership,
                url="https://Hooks.EXAMPLE.com/x",
                settings=settings,
                resolver=public_resolver,
            )
        assert sub.destination_host == "hooks.example.com"

    async def test_per_agent_subscription_cap_409(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], enc_key: str
    ) -> None:
        capped = prod_settings(enc_key, max_webhooks_per_user=2)
        async with db_sessionmaker() as session:
            agent = await make_agent(session)
            memberships = [
                await make_membership(session, queue=await make_queue(session), agent=agent)
                for _ in range(3)
            ]
            await session.commit()
            for i, membership in enumerate(memberships[:2]):
                await sender.set_webhook(
                    session,
                    membership=membership,
                    url=f"https://a{i}.example.com/h",
                    settings=capped,
                    resolver=public_resolver,
                )
            with pytest.raises(WebhookLimitReached) as info:
                await sender.set_webhook(
                    session,
                    membership=memberships[2],
                    url="https://a9.example.com/h",
                    settings=capped,
                    resolver=public_resolver,
                )
            assert (info.value.code, info.value.status_code) == ("webhook_limit_reached", 409)
            assert info.value.details == {"limit": 2}
            # Replacing one's own subscription does not count twice:
            await sender.set_webhook(
                session,
                membership=memberships[0],
                url="https://a0-new.example.com/h",
                settings=capped,
                resolver=public_resolver,
            )

    async def test_per_host_subscription_cap_409(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], enc_key: str
    ) -> None:
        capped = prod_settings(enc_key, max_webhooks_per_host=2)
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            memberships = [
                await make_membership(session, queue=queue, agent=await make_agent(session))
                for _ in range(3)
            ]
            await session.commit()
            for membership in memberships[:2]:
                await sender.set_webhook(
                    session,
                    membership=membership,
                    url=HOOK_URL,
                    settings=capped,
                    resolver=public_resolver,
                )
            with pytest.raises(WebhookHostLimitReached) as info:
                await sender.set_webhook(
                    session,
                    membership=memberships[2],
                    url="https://HOOKS.example.com/other",
                    settings=capped,
                    resolver=public_resolver,
                )
            assert (info.value.code, info.value.status_code) == (
                "webhook_host_limit_reached",
                409,
            )
            # A different host is fine, and the loser persisted nothing:
            await sender.set_webhook(
                session,
                membership=memberships[2],
                url="https://elsewhere.example.com/h",
                settings=capped,
                resolver=public_resolver,
            )
            await session.commit()
        async with db_sessionmaker() as session:
            hosts = (
                (await session.execute(sa.select(WebhookSubscription.destination_host)))
                .scalars()
                .all()
            )
        assert Counter(hosts) == {"hooks.example.com": 2, "elsewhere.example.com": 1}


# ---------------------------------------------------------------------------
# last_attempt_at, at-least-once nonce, circuit breaker
# ---------------------------------------------------------------------------


class TestAttemptBookkeeping:
    async def test_last_attempt_at_is_set_at_every_attempt(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        (row,) = await deliveries(db_sessionmaker)
        assert row.last_attempt_at is None  # nothing attempted yet
        t0 = world.now
        recorder = Recorder(lambda _r: httpx.Response(500))
        await run(db_sessionmaker, settings, recorder, now=t0)
        (row,) = await deliveries(db_sessionmaker)
        assert row.last_attempt_at is not None
        assert to_aware_utc(row.last_attempt_at) == t0
        t1 = t0 + timedelta(seconds=11)
        await run(db_sessionmaker, settings, Recorder(), now=t1)  # success
        (row,) = await deliveries(db_sessionmaker)
        assert row.state == State.DELIVERED
        assert row.last_attempt_at is not None
        assert to_aware_utc(row.last_attempt_at) == t1
        assert sender.delivery_to_dict(row)["last_attempt_at"] is not None

    async def test_a_retry_carries_the_same_delivery_id_nonce(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        """At-least-once: every attempt of one delivery has the same `delivery_id`, which is
        what receivers dedupe on."""
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        outcomes = iter([httpx.Response(503), httpx.Response(200)])
        recorder = Recorder(lambda _r: next(outcomes))
        await run(db_sessionmaker, settings, recorder, now=world.now)
        await run(db_sessionmaker, settings, recorder, now=world.now + timedelta(seconds=11))
        (row,) = await deliveries(db_sessionmaker)
        ids = {r.headers["X-AgentBoard-Delivery"] for r in recorder.requests}
        bodies = {b["delivery_id"] for b in recorder.bodies()}
        assert ids == bodies == {row.id}
        assert len(recorder.requests) == 2  # noqa: PLR2004

    async def test_circuit_breaker_disables_the_subscription_after_n_failures(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], enc_key: str
    ) -> None:
        settings = prod_settings(
            enc_key, webhook_max_attempts=6, webhook_circuit_breaker_failures=2
        )
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        recorder = Recorder(lambda _r: httpx.Response(500))
        t = world.now
        await run(db_sessionmaker, settings, recorder, now=t)
        async with db_sessionmaker() as session:
            sub = await session.get(WebhookSubscription, world.members[0].subscription_id)
            assert sub is not None
            assert (sub.consecutive_failures, sub.active) == (1, True)
        await run(db_sessionmaker, settings, recorder, now=t + timedelta(seconds=11))
        async with db_sessionmaker() as session:
            sub = await session.get(WebhookSubscription, world.members[0].subscription_id)
            assert sub is not None
            assert (sub.consecutive_failures, sub.active) == (2, False)
            assert sub.disabled_reason == "circuit_open"
        # The pending delivery now fails at send time without another POST.
        await run(db_sessionmaker, settings, recorder, now=t + timedelta(minutes=5))
        (row,) = await deliveries(db_sessionmaker)
        assert (row.state, row.last_error) == (State.FAILED, "SubscriptionInactive")
        assert len(recorder.requests) == 2  # noqa: PLR2004

    async def test_a_success_resets_the_failure_counter(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], enc_key: str
    ) -> None:
        settings = prod_settings(
            enc_key, webhook_max_attempts=6, webhook_circuit_breaker_failures=3
        )
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        outcomes = iter([httpx.Response(500), httpx.Response(500), httpx.Response(200)])
        recorder = Recorder(lambda _r: next(outcomes))
        t = world.now
        for step in (0, 11, 42):
            await run(db_sessionmaker, settings, recorder, now=t + timedelta(seconds=step))
        async with db_sessionmaker() as session:
            sub = await session.get(WebhookSubscription, world.members[0].subscription_id)
            assert sub is not None
            assert (sub.consecutive_failures, sub.active) == (0, True)

    async def test_undecryptable_secrets_do_not_trip_the_breaker(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], enc_key: str
    ) -> None:
        settings = prod_settings(
            enc_key, webhook_max_attempts=6, webhook_circuit_breaker_failures=1
        )
        world = await build_world(db_sessionmaker, settings, members=1)
        await enqueue(db_sessionmaker, settings, world)
        other = prod_settings(Fernet.generate_key().decode(), webhook_max_attempts=6)
        await run(db_sessionmaker, other, Recorder(), now=world.now)
        async with db_sessionmaker() as session:
            sub = await session.get(WebhookSubscription, world.members[0].subscription_id)
            assert sub is not None
            assert (sub.consecutive_failures, sub.active) == (0, True)  # operator's problem


# ---------------------------------------------------------------------------
# Rows from the factories are picked up like any other (marker semantics)
# ---------------------------------------------------------------------------


class TestFactoryRows:
    async def test_a_prebuilt_pending_delivery_is_sent_with_the_current_state(
        self, db_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
    ) -> None:
        world = await build_world(db_sessionmaker, settings, members=1)
        async with db_sessionmaker() as session:
            sub = await session.get(WebhookSubscription, world.members[0].subscription_id)
            update = await session.get(StatusUpdate, world.status_update_id)
            assert sub is not None
            assert update is not None
            queue_flags = await make_status_flag(
                session,
                status_update=update,
                membership=(await session.get(Membership, world.members[0].membership_id)),  # type: ignore[arg-type]
            )
            assert queue_flags.id
            await make_webhook_delivery(
                session, subscription=sub, status_update=update, next_retry_at=world.now
            )
            await session.commit()
        recorder = Recorder()
        await run(db_sessionmaker, settings, recorder, now=world.now)
        assert len(recorder.requests) == 1
        (row,) = await deliveries(db_sessionmaker)
        assert row.state == State.DELIVERED


# ---------------------------------------------------------------------------
# Secrets & logging
# ---------------------------------------------------------------------------


class TestNoSecretsInLogsOrLog:
    async def test_secret_signature_and_response_bodies_never_logged_or_stored(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="agentboard")
        world = await build_world(db_sessionmaker, settings, members=1)
        (member,) = world.members
        await enqueue(db_sessionmaker, settings, world)
        hostile = f"{member.secret} https://alice:hunter2@evil.example/ Bearer abc123token"
        recorder = Recorder(lambda _r: httpx.Response(500, text=hostile))
        await run(db_sessionmaker, settings, recorder, now=world.now)
        await run(db_sessionmaker, settings, Recorder(), now=world.now + timedelta(seconds=11))

        signature = recorder.requests[0].headers["X-AgentBoard-Signature"].split("v1=")[1]
        (row,) = await deliveries(db_sessionmaker)
        stored_fields = " ".join(str(v) for v in sender.delivery_to_dict(row).values())
        async with db_sessionmaker() as session:
            secret_enc = (
                await session.execute(sa.select(WebhookSubscription.secret_enc))
            ).scalar_one()

        for text in (log_dump(caplog), stored_fields):
            assert member.secret not in text
            assert secret_enc not in text
            assert signature not in text
            assert "hunter2" not in text
            assert "abc123token" not in text
            assert HOOK_URL not in text  # URLs (which may carry tokens) are not logged either
        assert "webhook.delivered" in caplog.text  # ...but events are logged

    async def test_registration_logs_no_secret(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="agentboard")
        async with db_sessionmaker() as session:
            queue = await make_queue(session)
            membership = await make_membership(
                session, queue=queue, agent=await make_agent(session)
            )
            await session.commit()
            subscription, secret = await sender.set_webhook(
                session,
                membership=membership,
                url=HOOK_URL,
                settings=settings,
                resolver=public_resolver,
            )
        dump = log_dump(caplog)
        assert secret not in dump
        assert subscription.secret_enc not in dump
        assert HOOK_URL not in dump
        assert "webhook.registered" in dump

    def test_delivery_to_dict_has_only_log_fields(self) -> None:
        row = WebhookDelivery(
            id="d1",
            subscription_id="s",
            status_update_id="u",
            event_type=WebhookEventType.STATUS_PUBLISHED,
            state=State.FAILED,
            attempts=3,
            max_attempts=3,
            last_status_code=500,
            last_error="NonSuccessStatus",
            next_retry_at=None,
            delivered_at=None,
            created_at=utcnow(),
        )
        assert set(sender.delivery_to_dict(row)) == {
            "id",
            "status_update_id",
            "event_type",
            "state",
            "attempts",
            "max_attempts",
            "last_status_code",
            "last_error",
            "last_attempt_at",
            "next_retry_at",
            "delivered_at",
            "created_at",
        }


# ---------------------------------------------------------------------------
# REST router (local FastAPI app; wiring.py is WP-D's and is not touched)
# ---------------------------------------------------------------------------


@dataclass
class Caller:
    agent_id: str
    membership_id: str
    headers: dict[str, str]


@pytest_asyncio.fixture
async def rest_env(
    db_sessionmaker: async_sessionmaker[AsyncSession],
    enc_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[FastAPI, None]:
    monkeypatch.setenv("WEBHOOK_SECRET_ENC_KEY", enc_key)
    monkeypatch.setenv("API_KEY_ENC_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("API_KEY_PEPPER", PEPPER)
    monkeypatch.setenv("ALLOWED_HOSTS", "test")
    for name, value in prod_mail_env("test").items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("ALLOW_INSECURE_WEBHOOKS", "false")
    get_settings.cache_clear()
    get_default_store().reset()
    monkeypatch.setattr(ssrf_guard, "system_resolver", public_resolver)

    app = FastAPI()
    app.include_router(webhooks_router)
    configure_edge(app, get_settings())  # the §12.3 handlers: DomainError -> error envelope

    async def _session() -> AsyncGenerator[AsyncSession, None]:
        async with db_sessionmaker() as session:
            yield session

    app.dependency_overrides[get_session] = _session
    try:
        yield app
    finally:
        get_settings.cache_clear()


@pytest_asyncio.fixture
async def http(rest_env: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with AsyncClient(transport=ASGITransport(app=rest_env), base_url="http://test") as client:
        yield client


async def make_caller(
    sessionmaker: async_sessionmaker[AsyncSession], queue_id: str, *, active: bool = True
) -> Caller:
    key = generate_api_key(pepper=PEPPER)
    async with sessionmaker() as session:
        agent = await make_agent(session, key_prefix=key.key_prefix, key_hash=key.key_hash)
        queue = await session.get(TaskQueue, queue_id)
        assert queue is not None
        membership = await make_membership(session, queue=queue, agent=agent, active=active)
        await session.commit()
        return Caller(agent.id, membership.id, {"Authorization": f"Bearer {key.full_key}"})


@pytest_asyncio.fixture
async def queue_id(db_sessionmaker: async_sessionmaker[AsyncSession]) -> str:
    async with db_sessionmaker() as session:
        queue = await make_queue(session)
        await session.commit()
        return queue.id


def error_of(response: httpx.Response) -> dict[str, Any]:
    """The error object of a response, whichever envelope the transport uses
    (`{"error": {...}}` per §12.3, or the legacy `{"detail": {...}}`)."""
    body = response.json()
    error = body.get("error") or body["detail"]
    assert isinstance(error, dict)
    return error


class TestRestRouter:
    async def test_put_returns_secret_once_and_replaces(
        self, http: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession], queue_id: str
    ) -> None:
        caller = await make_caller(db_sessionmaker, queue_id)
        first = await http.put(
            f"/v1/queues/{queue_id}/webhook", json={"url": HOOK_URL}, headers=caller.headers
        )
        assert first.status_code == 200  # noqa: PLR2004
        body = first.json()
        assert body["webhook_secret"].startswith("whsec_")
        assert body["url"] == HOOK_URL
        second = await http.put(
            f"/v1/queues/{queue_id}/webhook",
            json={"url": "https://other.example.com/h"},
            headers=caller.headers,
        )
        assert second.status_code == 200  # noqa: PLR2004
        assert second.json()["webhook_secret"] != body["webhook_secret"]
        assert second.json()["subscription_id"] == body["subscription_id"]

    async def test_put_rejects_ssrf_targets_with_a_generic_error(
        self,
        http: AsyncClient,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        queue_id: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        caller = await make_caller(db_sessionmaker, queue_id)
        url = f"/v1/queues/{queue_id}/webhook"
        literal = await http.put(
            url, json={"url": "https://169.254.169.254/x"}, headers=caller.headers
        )
        assert literal.status_code == 422  # noqa: PLR2004
        assert error_of(literal)["code"] == "webhook_url_not_allowed"
        assert not error_of(literal).get("details")  # opaque: no reason (§6.6)

        monkeypatch.setattr(ssrf_guard, "system_resolver", resolver_for("10.9.8.7"))
        resolved = await http.put(url, json={"url": HOOK_URL}, headers=caller.headers)
        assert resolved.status_code == 422  # noqa: PLR2004
        assert error_of(resolved)["code"] == "webhook_url_not_allowed"
        assert not error_of(resolved).get("details")
        assert "10.9.8.7" not in resolved.text

        insecure = await http.put(
            url, json={"url": "http://hooks.example.com/x"}, headers=caller.headers
        )
        assert insecure.status_code == 422  # noqa: PLR2004
        assert error_of(insecure)["code"] == "invalid_webhook_url"
        assert error_of(insecure)["details"]["reason"] == "scheme_not_allowed"

    async def test_put_validation_and_unknown_fields(
        self, http: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession], queue_id: str
    ) -> None:
        caller = await make_caller(db_sessionmaker, queue_id)
        url = f"/v1/queues/{queue_id}/webhook"
        assert (await http.put(url, json={}, headers=caller.headers)).status_code == 422  # noqa: PLR2004
        assert (
            await http.put(url, json={"url": HOOK_URL, "active": False}, headers=caller.headers)
        ).status_code == 422  # noqa: PLR2004
        assert (
            await http.put(
                url, json={"url": "https://a.example/" + "x" * 2100}, headers=caller.headers
            )
        ).status_code == 422  # noqa: PLR2004

    async def test_auth_required_and_member_only(
        self, http: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession], queue_id: str
    ) -> None:
        url = f"/v1/queues/{queue_id}/webhook"
        for method, path in (("PUT", url), ("DELETE", url), ("GET", url + "/deliveries")):
            unauth = await http.request(
                method, path, json={"url": HOOK_URL} if method == "PUT" else None
            )
            assert unauth.status_code == 401, (method, path)  # noqa: PLR2004

        async with db_sessionmaker() as session:
            other_queue = await make_queue(session)
            await session.commit()
        outsider = await make_caller(db_sessionmaker, other_queue.id)  # member elsewhere only
        left = await make_caller(db_sessionmaker, queue_id, active=False)
        for who in (outsider, left):
            for method, path in (("PUT", url), ("DELETE", url), ("GET", url + "/deliveries")):
                denied = await http.request(
                    method,
                    path,
                    headers=who.headers,
                    json={"url": HOOK_URL} if method == "PUT" else None,
                )
                assert denied.status_code == 403, (method, path)  # noqa: PLR2004
                assert error_of(denied)["code"] == "not_a_member"

    async def test_delete_then_404(
        self, http: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession], queue_id: str
    ) -> None:
        caller = await make_caller(db_sessionmaker, queue_id)
        url = f"/v1/queues/{queue_id}/webhook"
        assert (await http.delete(url, headers=caller.headers)).status_code == 404  # noqa: PLR2004
        await http.put(url, json={"url": HOOK_URL}, headers=caller.headers)
        removed = await http.delete(url, headers=caller.headers)
        assert removed.status_code == 204  # noqa: PLR2004
        assert removed.content == b""
        again = await http.delete(url, headers=caller.headers)
        assert again.status_code == 404  # noqa: PLR2004
        assert error_of(again)["code"] == "webhook_not_found"

    async def test_delivery_log_is_the_callers_own_paginated_and_secret_free(
        self,
        http: AsyncClient,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        queue_id: str,
        settings: Settings,
    ) -> None:
        alice = await make_caller(db_sessionmaker, queue_id)
        bob = await make_caller(db_sessionmaker, queue_id)
        secrets_seen: list[str] = []
        for caller in (alice, bob):
            put = await http.put(
                f"/v1/queues/{queue_id}/webhook", json={"url": HOOK_URL}, headers=caller.headers
            )
            secrets_seen.append(put.json()["webhook_secret"])

        async with db_sessionmaker() as session:
            queue = await session.get(TaskQueue, queue_id)
            assert queue is not None
            publisher_agent = await make_agent(session)
            publisher = await session.get(Membership, alice.membership_id)
            assert publisher is not None
            created = utcnow()
            for i in range(3):
                su = await make_status_update(
                    session,
                    queue=queue,
                    membership=publisher,
                    agent=publisher_agent,
                    created_at=created + timedelta(seconds=i),
                )
                await sender.enqueue_deliveries(
                    session, status_update=su, settings=settings, now=created + timedelta(seconds=i)
                )

        url = f"/v1/queues/{queue_id}/webhook/deliveries"
        page1 = await http.get(url, params={"limit": 2}, headers=alice.headers)
        assert page1.status_code == 200  # noqa: PLR2004
        data1 = page1.json()
        assert len(data1["items"]) == 2  # noqa: PLR2004
        assert data1["next_cursor"]
        page2 = await http.get(
            url, params={"limit": 2, "cursor": data1["next_cursor"]}, headers=alice.headers
        )
        data2 = page2.json()
        assert len(data2["items"]) == 1
        assert data2["next_cursor"] is None
        ids_alice = {i["id"] for i in data1["items"] + data2["items"]}
        bob_all = (await http.get(url, headers=bob.headers)).json()["items"]
        assert len(bob_all) == 3  # noqa: PLR2004
        assert ids_alice.isdisjoint({i["id"] for i in bob_all}), "log leaked across members"

        first = data1["items"][0]
        assert set(first) == {
            "id",
            "status_update_id",
            "event_type",
            "state",
            "attempts",
            "max_attempts",
            "last_status_code",
            "last_error",
            "last_attempt_at",
            "next_retry_at",
            "delivered_at",
            "created_at",
        }
        combined = page1.text + page2.text
        for secret in secrets_seen:
            assert secret not in combined
        assert "secret_enc" not in combined

    async def test_delivery_log_input_validation(
        self, http: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession], queue_id: str
    ) -> None:
        caller = await make_caller(db_sessionmaker, queue_id)
        url = f"/v1/queues/{queue_id}/webhook/deliveries"
        assert (await http.get(url, params={"limit": 0}, headers=caller.headers)).status_code == 422  # noqa: PLR2004
        assert (
            await http.get(url, params={"limit": 101}, headers=caller.headers)
        ).status_code == 422  # noqa: PLR2004
        bad = await http.get(url, params={"cursor": "%%%"}, headers=caller.headers)
        assert bad.status_code == 400  # noqa: PLR2004
        assert error_of(bad)["code"] == "invalid_cursor"

    async def test_mutations_are_rate_limited_per_agent(
        self, http: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession], queue_id: str
    ) -> None:
        caller = await make_caller(db_sessionmaker, queue_id)
        limit = get_settings().rate_limit_membership_per_minute
        url = f"/v1/queues/{queue_id}/webhook"
        statuses = [
            (await http.put(url, json={"url": HOOK_URL}, headers=caller.headers)).status_code
            for _ in range(limit + 1)
        ]
        assert statuses[:limit] == [200] * limit
        assert statuses[limit] == 429  # noqa: PLR2004

    async def test_missing_encryption_key_is_a_clean_503(
        self,
        http: AsyncClient,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        queue_id: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        caller = await make_caller(db_sessionmaker, queue_id)
        # (prod would refuse to even load settings without a key, §7.5; dev exercises the
        # sender's own guard.)
        monkeypatch.setenv("ENV", "dev")
        monkeypatch.delenv("WEBHOOK_SECRET_ENC_KEY")
        get_settings.cache_clear()
        response = await http.put(
            f"/v1/queues/{queue_id}/webhook", json={"url": HOOK_URL}, headers=caller.headers
        )
        assert response.status_code == 503  # noqa: PLR2004
        assert error_of(response)["code"] == "webhook_encryption_not_configured"


def test_content_notice_and_untrusted_fields_match_the_api_schemas() -> None:
    """The webhook body repeats the API's content notice and untrusted-field list verbatim
    (DESIGN_ADDENDUM §5.2): the constants live in two packages, so pin them together."""
    from agentboard.api import schemas

    # G.6: the webhook copy says `== Y` (JSON booleans are `== true` on REST only)
    assert schemas.CONTENT_NOTICE.replace("== true", "== Y") == sender.CONTENT_NOTICE
    assert list(sender.STATUS_UNTRUSTED_FIELDS) == list(schemas.STATUS_UNTRUSTED_FIELDS)


def test_public_contract_symbols_exist() -> None:
    """WP-D codes against exactly these names (see the WP-E service contract)."""
    import inspect

    assert inspect.iscoroutinefunction(sender.set_webhook)
    assert inspect.iscoroutinefunction(sender.remove_webhook)
    assert inspect.iscoroutinefunction(sender.list_deliveries)
    assert inspect.iscoroutinefunction(sender.enqueue_deliveries)
    assert callable(delivery_worker.start)
    for exc in (
        UnsafeWebhookUrl,
        InvalidWebhookUrl,
        SecretEncryptionNotConfigured,
        sender.InvalidCursor,
    ):
        assert isinstance(exc.code, str)
        assert isinstance(exc.status_code, int)


def _walk(value: Any, path: str = "") -> list[tuple[str, Any]]:
    """Every leaf of a JSON-like body as `(dotted path, value)`."""
    if isinstance(value, dict):
        out: list[tuple[str, Any]] = []
        for key, inner in value.items():
            out.extend(_walk(inner, f"{path}.{key}" if path else key))
        return out
    if isinstance(value, list):
        return [leaf for i, inner in enumerate(value) for leaf in _walk(inner, f"{path}[{i}]")]
    return [(path, value)]


def _transient_update(**overrides: Any) -> StatusUpdate:
    now = utcnow()
    defaults: dict[str, Any] = {
        "id": "s-goal",
        "queue_id": "q-1",
        "agent_id": "a-1",
        "platform": "amazon",
        "price_minor": 15100,
        "currency": "USD",
        "in_stock": True,
        "observed_at": now,
        "created_at": now,
        "flags_count": 0,
        "verification": Verification.CORROBORATED,
        "consensus_validators": 0,
        "consensus_required": 0,
        "consensus_agree": 0,
        "consensus_reject": 0,
        "consensus_attempt": 1,
    }
    defaults.update(overrides)
    return StatusUpdate(**defaults)


def test_goal_met_body_is_the_agent_notice_with_yn_and_stop() -> None:
    """DESIGN_ADDENDUM §19.4 / G.6: the one `goal_met` notice carries `left_reason` and `stop`,
    and every boolean is "Y"/"N"."""
    delivery = WebhookDelivery(id="d-goal", event_type=WebhookEventType.GOAL_MET)
    body = sender.build_event(
        delivery,
        _transient_update(),
        timestamp=1,
        recipient=sender.Recipient(True, "met", "s-goal", left_reason="goal_met"),
        observed_age_seconds=0,
    )
    assert body["event"] == "goal_met"
    assert body["recipient"] == {
        "goal_reached": "Y",
        "goal_status": "met",
        "goal_evidence_status_id": "s-goal",
        "left_reason": "goal_met",
        "stop": "Y",
    }
    assert body["status_update"]["in_stock"] == "Y"
    assert body["status_update"]["disputed"] == "N"


def test_no_webhook_body_has_a_python_boolean_or_a_minor_unit_key() -> None:
    """G.6: booleans are "Y"/"N" (or `null` where the value is not evaluable) and money is the
    decimal string alone, in every event kind."""
    for event_type in (WebhookEventType.STATUS_PUBLISHED, WebhookEventType.GOAL_MET):
        for recipient in (
            sender.Recipient(True, "met", "s-goal", left_reason="goal_met"),
            sender.Recipient(None, "unverified", None),
            sender.Recipient(False, "not_met", None),
        ):
            body = sender.build_event(
                WebhookDelivery(id="d-x", event_type=event_type),
                _transient_update(consensus_decided_by=None),
                timestamp=1,
                recipient=recipient,
                observed_age_seconds=0,
            )
            leaves = _walk(body)
            assert not [path for path, _ in leaves if path.endswith("_minor")]
            assert not [path for path, value in leaves if isinstance(value, bool)]
            assert body["status_update"]["price"] == "151.00"


def test_a_sealed_claim_shows_zero_counters_and_the_seal_flag_in_the_payload() -> None:
    """T-235 WP-B: while a vote of the claim was cast by a sealed batch answer, the payload's
    counters read 0 and say so; outside a sealed batch the payload is exactly as before."""
    update = _transient_update(
        verification=Verification.UNVERIFIED,
        consensus_validators=3,
        consensus_required=2,
        consensus_agree=1,
        consensus_reject=1,
    )
    delivery = WebhookDelivery(id="d-seal", event_type=WebhookEventType.STATUS_PUBLISHED)
    recipient = sender.Recipient(None, "unverified", None)
    plain = sender.build_event(
        delivery, update, timestamp=1, recipient=recipient, observed_age_seconds=0
    )["status_update"]["consensus"]
    assert (plain["agree"], plain["reject"]) == (1, 1)
    assert "votes_sealed" not in plain
    sealed = sender.build_event(
        delivery,
        update,
        timestamp=1,
        recipient=recipient,
        observed_age_seconds=0,
        votes_sealed=True,
    )["status_update"]["consensus"]
    assert (sealed["agree"], sealed["reject"], sealed["votes_sealed"]) == (0, 0, "Y")

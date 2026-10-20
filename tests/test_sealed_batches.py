# ruff: noqa: PLR2004 - literal counts and prices are the expected values in these assertions
"""Sealed batch answers (T-235 WP-B, DESIGN_ADDENDUM §20, plan section 11).

In a parallel verification batch each validator's answer (its published row and its vote) is sealed
from every account but its publisher's until the whole batch has published, the batch ends, or the
round is decided, closed or disputed. The claim itself stays visible as `unverified`.

Two kinds of world. The HTTP world runs the real app in-process (REST, MCP, the `/api` pages); the
service world uses the injected clock of `tests.test_consensus.batch_world`, which lets the
content-independence test (S-5) run the same world twice and compare bytes.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import sqlite3
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api import operations as ops
from agentboard.config import Settings
from agentboard.db import build_engine, init_models
from agentboard.mcp_server import agent_view
from agentboard.models import (
    Agent,
    Base,
    ConsensusState,
    FlagReason,
    GoalStatus,
    Membership,
    RevealReason,
    SealedUpdate,
    StatusUpdate,
    TaskQueue,
    Verification,
    WebhookDelivery,
    WebhookEventType,
)
from agentboard.rotation import consensus as consensus_rules
from agentboard.rotation import state_machine
from agentboard.rotation.recovery import RecoveryResult, recover_after_downtime, write_heartbeat
from agentboard.schema_check import find_drift
from agentboard.services import (
    agent_service,
    flag_service,
    membership_service,
    status_service,
    watch_service,
)
from agentboard.services.watch_service import wait_for_change
from agentboard.web.routes import render_page
from agentboard.webhooks import sender
from tests.api_harness import (
    Actor,
    build_app,
    force_due,
    make_actor,
    make_client,
    principal_for_agent,
    publish_body,
    rest_create_queue,
    running_mcp,
)
from tests.factories import make_agent, make_status_update, make_webhook_subscription
from tests.test_consensus import (
    advance,
    batch_world,
    due_at,
    leases,
    price_goal,
    set_membership,
    vote_payload,
)
from tests.test_mcp_tools import Mcp
from tests.test_status_service import LEASE, T0, make_world

pytestmark = pytest.mark.parallel_rounds  # F1 FV-6: both T-235 flags on, whatever the env

MARKER_REF = "SEALED-REF-9f2c"
MARKER_PROMO = "SEALEDPROMO9F2C"


async def sealed_rows(sm: async_sessionmaker[AsyncSession]) -> list[tuple[str, str | None]]:
    """`(status_update_id, reveal_reason)` of every row in `sealed_updates`, oldest first."""
    async with sm() as session:
        rows = (
            await session.execute(
                sa.text(
                    "SELECT status_update_id, reveal_reason, revealed_at FROM sealed_updates "
                    "ORDER BY batch_started_at, status_update_id"
                )
            )
        ).all()
    return [(row[0], row[1] if row[2] is not None else None) for row in rows]


# ---------------------------------------------------------------------------- the HTTP world


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncGenerator[FastAPI, None]:
    application = build_app(db_sessionmaker)
    async with running_mcp(application):
        yield application


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


@dataclass
class HttpBatch:
    """alice's claim `T`, two leaseholders (`a`, `b`), the validator that was not asked (`c`) and
    `eve`, an account that is not a member. `a` has published (its row is sealed)."""

    client: AsyncClient
    mcp: Mcp
    sessions: async_sessionmaker[AsyncSession]
    queue_id: str
    claim_id: str
    sealed_id: str
    alice: Actor
    a: Actor
    b: Actor
    c: Actor
    eve: Actor

    async def get(self, path: str, actor: Actor) -> httpx.Response:
        return await self.client.get(path, headers=actor.headers)


async def _is_my_turn(client: AsyncClient, actor: Actor, queue_id: str) -> bool:
    me = (await client.get("/v1/me", headers=actor.headers)).json()
    (entry,) = (m for m in me["memberships"] if m["queue_id"] == queue_id)
    return bool(entry["worker"] and entry["worker"]["is_my_turn"])


async def http_batch(
    client: AsyncClient, sessions: async_sessionmaker[AsyncSession], *, a_publishes: bool = True
) -> HttpBatch:
    alice = await make_actor(sessions, "alice")
    others = {n: await make_actor(sessions, n) for n in ("bob", "carol", "dave")}
    eve = await make_actor(sessions, "eve")
    queue_id = str((await rest_create_queue(client, alice)).json()["id"])
    for actor in others.values():
        joined = await client.post(
            f"/v1/queues/{queue_id}/join",
            json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
            headers=actor.headers,
        )
        assert joined.status_code == HTTPStatus.CREATED, joined.text
    published = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers
    )
    assert published.status_code == HTTPStatus.CREATED, published.text
    claim_id = published.json()["status_update"]["id"]
    await force_due(sessions, queue_id)
    assert (await client.get(f"/v1/queues/{queue_id}", headers=alice.headers)).is_success
    holders = [a for a in others.values() if await _is_my_turn(client, a, queue_id)]
    assert len(holders) == 2
    spare = next(a for a in others.values() if a not in holders)
    sealed_id = ""
    if a_publishes:
        sealed = await client.post(
            f"/v1/queues/{queue_id}/status",
            json=publish_body(platform_ref=MARKER_REF, promo_description=MARKER_PROMO),
            headers=holders[0].headers,
        )
        assert sealed.status_code == HTTPStatus.CREATED, sealed.text
        sealed_id = sealed.json()["status_update"]["id"]
    return HttpBatch(
        client=client,
        mcp=Mcp(client),
        sessions=sessions,
        queue_id=queue_id,
        claim_id=claim_id,
        sealed_id=sealed_id,
        alice=alice,
        a=holders[0],
        b=holders[1],
        c=spare,
        eve=eve,
    )


async def _face_bodies(world: HttpBatch, reader: Actor) -> dict[str, str]:
    """Every face that can show a status row, as text, for `reader`."""
    q = world.queue_id
    faces: dict[str, str] = {}
    for name, path in {
        "rest_latest": f"/v1/queues/{q}/status/latest",
        "rest_history": f"/v1/queues/{q}/status",
        "rest_detail": f"/v1/queues/{q}",
        "html_page": f"/api/queues/{q}",
        "html_json": f"/api/queues/{q}?format=json",
    }.items():
        response = await world.get(path, reader)
        assert response.status_code == HTTPStatus.OK, (name, response.text)
        faces[name] = response.text
    for tool in ("get_latest_status", "get_status_history", "get_queue"):
        result = await world.mcp.call(tool, {"queue_id": q}, reader)
        assert not result.is_error, (tool, result)
        faces[f"mcp_{tool}"] = json.dumps(result.data, sort_keys=True)
    return faces


def _leaks(text: str, world: HttpBatch) -> list[str]:
    return [
        needle
        for needle in (MARKER_REF, MARKER_PROMO, world.sealed_id)
        if needle and needle in text
    ]


async def test_s1_a_sealed_row_is_hidden_on_every_face_from_everyone_but_its_publisher(
    client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    world = await http_batch(client, db_sessionmaker)
    for reader in (world.b, world.c, world.alice, world.eve):
        for face, text in (await _face_bodies(world, reader)).items():
            assert _leaks(text, world) == [], (reader.user_id, face)
            if face in {"rest_latest", "rest_history", "html_json"}:
                assert world.claim_id in text, (face, "the claim stays visible")
    # the publisher sees its own row on latest, history and detail
    mine = await _face_bodies(world, world.a)
    for face in ("rest_latest", "rest_history", "rest_detail"):
        assert world.sealed_id in mine[face], face


async def test_s1_the_claim_reads_zero_votes_while_a_vote_is_sealed(
    client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    world = await http_batch(client, db_sessionmaker)
    for reader in (world.b, world.c, world.alice, world.eve):
        latest = (await world.get(f"/v1/queues/{world.queue_id}/status/latest", reader)).json()
        consensus = latest["status_update"]["consensus"]
        assert latest["status_update"]["id"] == world.claim_id
        assert (consensus["agree"], consensus["reject"]) == (0, 0)
        assert consensus["votes_sealed"] is True
        round_ = (await world.get(f"/v1/queues/{world.queue_id}", reader)).json()["consensus_round"]
        assert (round_["agree"], round_["reject"], round_["votes_sealed"]) == (0, 0, True)
        assert round_["votes"] == []
        assert {e["agent_id"] for e in round_["current_evaluators"]} == {
            world.a.agent_id,
            world.b.agent_id,
        }


async def test_s2_the_last_publish_reveals_every_row_in_its_own_commit(
    client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    world = await http_batch(client, db_sessionmaker)
    second = await client.post(
        f"/v1/queues/{world.queue_id}/status",
        json=publish_body(platform_ref="B-REF"),
        headers=world.b.headers,
    )
    assert second.status_code == HTTPStatus.CREATED, second.text
    history = (await world.get(f"/v1/queues/{world.queue_id}/status", world.eve)).json()["items"]
    ids = {item["id"] for item in history}
    assert {world.claim_id, world.sealed_id, second.json()["status_update"]["id"]} <= ids
    claim = next(i for i in history if i["id"] == world.claim_id)
    assert claim["verification"] == "corroborated"
    assert claim["consensus"]["agree"] == 2
    assert claim["consensus"]["votes_sealed"] is False
    rows = await sealed_rows(db_sessionmaker)
    assert len(rows) == 2
    assert all(reason is not None for _, reason in rows)
    # the deciding publish also ended every member's watch: the exit names a revealed row
    async with db_sessionmaker() as session:
        exits = (
            await session.execute(
                sa.select(Membership.goal_met_status_id).where(
                    Membership.queue_id == world.queue_id,
                    Membership.goal_met_status_id.is_not(None),
                )
            )
        ).scalars()
        evidence = set(exits)
    revealed = {sid for sid, reason in rows if reason is not None}
    assert evidence
    assert evidence <= {world.claim_id, *revealed, second.json()["status_update"]["id"]}


async def _flag(client: AsyncClient, actor: Actor, status_id: str) -> httpx.Response:
    return await client.post(
        f"/v1/status/{status_id}/flag", json={"reason": "wrong_price"}, headers=actor.headers
    )


async def test_s6_a_sealed_row_is_not_found_before_membership_is_asked(
    client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """RR-4: another member and a non-member both get 404 for a sealed row (never 403, which would
    confirm it exists); the claim stays flaggable; after the reveal the row is flaggable too."""
    world = await http_batch(client, db_sessionmaker)
    for outsider in (world.b, world.alice, world.eve):
        response = await _flag(client, outsider, world.sealed_id)
        assert response.status_code == HTTPStatus.NOT_FOUND, (outsider.user_id, response.text)
        assert response.json()["error"]["code"] == "status_not_found"
    unknown = await _flag(client, world.eve, "00000000-0000-0000-0000-000000000000")
    assert unknown.status_code == HTTPStatus.NOT_FOUND
    sealed = (await _flag(client, world.eve, world.sealed_id)).json()["error"]
    assert (sealed["code"], sealed["message"]) == (
        unknown.json()["error"]["code"],
        unknown.json()["error"]["message"],
    )  # a sealed row is indistinguishable from one that does not exist
    # the claim itself stays flaggable throughout; a non-member is a 403 there
    assert (await _flag(client, world.eve, world.claim_id)).status_code == HTTPStatus.FORBIDDEN
    assert (await _flag(client, world.b, world.claim_id)).status_code == HTTPStatus.CREATED
    # the last publish reveals the batch: the row is an ordinary one now
    done = await client.post(
        f"/v1/queues/{world.queue_id}/status", json=publish_body(), headers=world.c.headers
    )
    assert done.status_code in {HTTPStatus.CREATED, HTTPStatus.CONFLICT}, done.text
    done = await client.post(
        f"/v1/queues/{world.queue_id}/status", json=publish_body(), headers=world.b.headers
    )
    assert done.status_code == HTTPStatus.CREATED, done.text
    # after the reveal the row is visible, so a non-member's flag is the usual 403 now
    assert (await _flag(client, world.eve, world.sealed_id)).status_code == HTTPStatus.FORBIDDEN


# ------------------------------------------------------------------- the service world (S-2, S-5)


def _seed_uuids(monkeypatch: pytest.MonkeyPatch, seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 - deterministic test ids, not security

    def fake_uuid4() -> uuid.UUID:
        return uuid.UUID(int=rng.getrandbits(128), version=4)

    for module in ("agent", "queue", "membership", "status_update", "user"):
        monkeypatch.setattr(f"agentboard.models.{module}.uuid4", fake_uuid4)


FIXED = T0 + timedelta(minutes=3)


async def _viewer_principal(sm: async_sessionmaker[AsyncSession], agent_id: str) -> Any:
    async with sm() as session:
        return await principal_for_agent(session, agent_id)


#: the product key, creation dates and registration dates in the rendered page (factory noise)
_HTML_NOISE = re.compile(
    r"gtin:\d+|data-created-at=\"[^\"]*\"|\d{4}-\d\d-\d\dT[\d:]+\.\d+Z"
    r'|\d{4}-\d\d-\d\dT[\d:]+Z(?=" data-members)'
)
_NOISE = re.compile(r'"(registered_at|product_key|created_at)":\s*"[^"]*"')


async def _bodies(
    sm: async_sessionmaker[AsyncSession], settings: Settings, queue_id: str, agent_id: str
) -> dict[str, str]:
    """What one reader sees on every face that carries rows, goal fields, cursors and etags."""
    principal = await _viewer_principal(sm, agent_id)
    out: dict[str, str] = {}
    async with sm() as session:
        queue = await session.get(TaskQueue, queue_id)
        assert queue is not None
        latest = await ops.get_latest_status(session, principal, queue)
        out["latest"] = latest.model_dump_json()
        view = agent_view.latest_status(latest.model_dump(mode="json"))
        out["mcp_latest"] = json.dumps(view, sort_keys=True)
        out["mcp_since"] = json.dumps(
            agent_view.latest_status(latest.model_dump(mode="json"), since=view["etag"]),
            sort_keys=True,
        )
        detail = await ops.get_queue(
            session, queue, viewer=principal.user_id, now=FIXED, settings=settings
        )
        out["detail"] = detail.model_dump_json()
        out["mcp_detail"] = json.dumps(
            agent_view.generic(detail.model_dump(mode="json")), sort_keys=True
        )
        history = await ops.get_status_history(session, queue, viewer=principal.user_id, limit=50)
        out["history"] = history.model_dump_json()
        first = await ops.get_status_history(session, queue, viewer=principal.user_id, limit=1)
        out["history_page_1"] = first.model_dump_json()
        if first.next_cursor is not None:
            second = await ops.get_status_history(
                session, queue, viewer=principal.user_id, limit=1, cursor=first.next_cursor
            )
            out["history_page_2"] = second.model_dump_json()
        out["html"] = render_page(
            "queue.html",
            viewer_agent_id=agent_id,
            queue=detail,
            latest=latest,
            history=history,
            is_member=True,
            own_goal=None,
            is_assignee=False,
            json_href="/x",
        )
    waited = await wait_for_change(sm, principal, settings=settings, now=FIXED)
    out["wait_state"] = waited.model_dump_json()
    ticks = iter(range(1, 100))

    async def no_sleep(_seconds: float) -> None:
        return None

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(watch_service, "_sleep", no_sleep)
        patch.setattr(watch_service, "_clock", lambda: float(next(ticks)))
        later = await wait_for_change(
            sm, principal, since=waited.since, timeout_seconds=2, settings=settings, now=FIXED
        )
    out["wait_events"] = later.model_dump_json()
    # agent registration times and the product key come from the factories' real clock and random
    # generator: they are not part of any answer
    clean = {face: _NOISE.sub(r'"\1":"-"', v) for face, v in out.items()}
    clean["html"] = _HTML_NOISE.sub("-", clean["html"])
    return clean


async def _webhook_faces(
    sm: async_sessionmaker[AsyncSession], settings: Settings, world: Any, spare: str
) -> dict[str, str]:
    """Fan-out rows (what is announced, and when) and the payload of every visible claim."""
    async with sm() as session:
        await sender.fan_out_pending(session, settings=settings, now=FIXED)
        deliveries = (
            await session.execute(
                sa.text(
                    "SELECT status_update_id, event_type, state, next_retry_at FROM "
                    "webhook_deliveries ORDER BY status_update_id, event_type"
                )
            )
        ).all()
        out = {"deliveries": json.dumps([[str(c) for c in row] for row in deliveries])}
        member = await session.get(Membership, world.actors[spare].membership_id)
        queue = await session.get(TaskQueue, world.queue_id)
        assert member is not None
        assert queue is not None
        rows = (
            (
                await session.execute(
                    sa.select(StatusUpdate)
                    .where(
                        StatusUpdate.queue_id == world.queue_id,
                        sa.not_(
                            sa.exists().where(
                                SealedUpdate.status_update_id == StatusUpdate.id,
                                SealedUpdate.revealed_at.is_(None),
                            )
                        ),
                    )
                    .order_by(StatusUpdate.id)
                )
            )
            .scalars()
            .all()
        )
        sealed = await status_service.sealed_vote_claim_ids(session, rows, now=FIXED)
        goal = await status_service.evaluate_goal(
            session,
            queue=queue,
            membership=member,
            reader_user_id=member.user_id,
            now=FIXED,
            settings=settings,
            hide_sealed=True,
        )
        for row in rows:
            body = sender.build_event(
                WebhookDelivery(id="d", event_type=WebhookEventType.STATUS_PUBLISHED),
                row,
                timestamp=1,
                recipient=sender.Recipient(
                    goal.reached, goal.status.value, goal.evidence_status_id
                ),
                observed_age_seconds=0,
                votes_sealed=row.id in sealed,
                settings=settings,
            )
            out[f"payload_{row.id}"] = json.dumps(body, sort_keys=True)
    return out


async def _two_worlds(
    kind: str,
    in_stock_reader: Callable[[bool], dict[str, Any]],
    settings_factory: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> dict[bool, dict[str, dict[str, str]]]:
    """Run one scenario twice (the sealed answer agrees / disagrees) and read it as the sibling, a
    second account and a member seated on the sealed row's own snapshot, before the reveal and
    after it. `kind` is `plain` (S-5) or `x_z` (S-18: an older claim one vote from a decision and a
    debated claim in the deferred slot)."""
    settings = settings_factory(goal_met_auto_leave=True)
    monkeypatch.setattr(status_service, "utcnow", lambda: FIXED)
    monkeypatch.setattr(ops, "utcnow", lambda: FIXED)
    seen: dict[bool, dict[str, dict[str, str]]] = {}
    for agrees in (True, False):
        _seed_uuids(monkeypatch, 5)
        engine = build_engine(
            settings_factory(database_url=f"sqlite+aiosqlite:///{tmp_path / f'{kind}{agrees}.db'}")
        )
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            sm = async_sessionmaker(engine, expire_on_commit=False)
            if kind == "plain":
                world, _claim, order = await batch_world(sm, settings)
                due = await due_at(world)
                await advance(world, due)
                publisher, sibling, spare = order[0], order[1], order[2]
            else:
                xw = await x_world(sm, settings)
                world, due, publisher, spare = xw.world, xw.due, xw.a, xw.spare
                sibling = next(h for h in xw.holders if h not in {publisher, "u0"})
                voter = next(
                    n for n in ("u2", "u3", "u4", "u5") if n not in {publisher, spare, sibling}
                )
                await _cast(world, xw.x_id, voter)  # X is one vote from a decision
                async with sm() as session:  # and a debated claim waits in the deferred slot
                    queue = await session.get(TaskQueue, world.queue_id)
                    member = await session.get(Membership, world.actors["u0"].membership_id)
                    agent = await session.get(Agent, world.actors["u0"].agent_id)
                    assert queue is not None
                    assert member is not None
                    assert agent is not None
                    z = await make_status_update(
                        session,
                        queue=queue,
                        membership=member,
                        agent=agent,
                        platform="amazon",
                        observed_at=T0 + timedelta(seconds=30),
                        created_at=T0 + timedelta(seconds=30),
                        verification=Verification.DEBATED,
                        consensus_validators=2,
                        consensus_required=2,
                        consensus_agree=1,
                        consensus_reject=1,
                        consensus_attempt=1,
                    )
                    queue.deferred_round_status_id = z.id
                    await session.commit()
            async with sm() as session:
                outsider = await make_agent(session)
                membership = await session.get(Membership, world.actors[spare].membership_id)
                assert membership is not None
                await make_webhook_subscription(
                    session, membership=membership, created_at=T0 - timedelta(hours=1)
                )
                await session.commit()
            await world.publish_raw(
                publisher,
                now=due + timedelta(seconds=10),
                payload=vote_payload(due, **in_stock_reader(agrees)),
            )
            readers = {
                "sibling": world.actors[sibling].agent_id,
                "outsider": outsider.id,
                "seated": world.actors[spare].agent_id,
            }
            faces = {
                name: await _bodies(sm, settings, world.queue_id, agent_id)
                for name, agent_id in readers.items()
            }
            faces["webhooks"] = {
                "all": json.dumps(await _webhook_faces(sm, settings, world, spare))
            }
            # the reveal: when it happens and why must not depend on the answer either
            await advance(world, due + timedelta(seconds=LEASE + 1))
            faces["reveal"] = {"rows": json.dumps(await sealed_rows(sm), default=str)}
            seen[agrees] = faces
        finally:
            await engine.dispose()
    return seen


def _assert_worlds_equal(seen: dict[bool, dict[str, dict[str, str]]]) -> None:
    for reader, bodies in seen[True].items():
        for face, body in bodies.items():
            assert body == seen[False][reader][face], (reader, face)


async def test_s5_the_faces_are_identical_whatever_the_sealed_answer_says(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings_factory: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    """Content independence (RR-5 d): run the same world twice, once with the sealed validator
    saying "in stock" and once "out of stock". For the sibling, a non-member and a member seated on
    the sealed row's own snapshot, every face (REST, MCP with `since`, `/api` HTML, history pages,
    the wait state and events, webhook payloads and fan-out rows, the reveal) carries byte-identical
    bodies: the answer leaks nowhere."""
    seen = await _two_worlds(
        "plain",
        lambda agrees: {} if agrees else {"in_stock": False, "price_minor": None, "currency": None},
        settings_factory,
        monkeypatch,
        tmp_path,
    )
    _assert_worlds_equal(seen)


async def test_s18_an_older_claim_and_a_debated_slot_do_not_show_the_sealed_answer(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings_factory: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    """F1r2-1 / FV-4: X is one vote from a decision and a debated Z waits in the slot. Whether the
    sealed validator agrees or rejects, nothing changes for anyone (X is not decided, Z is not
    closed, nothing is revealed early) until T's batch reveals."""
    seen = await _two_worlds(
        "x_z",
        lambda agrees: {} if agrees else {"price_minor": 30000},
        settings_factory,
        monkeypatch,
        tmp_path,
    )
    _assert_worlds_equal(seen)


async def test_s2_webhooks_for_the_batch_rows_wait_for_the_reveal(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings_factory: Callable[..., Settings],
) -> None:
    settings = settings_factory(goal_met_auto_leave=False)
    world, claim, order = await batch_world(file_sessionmaker, settings)
    async with file_sessionmaker() as session:
        membership = await session.get(Membership, world.actors[order[2]].membership_id)
        assert membership is not None
        await make_webhook_subscription(
            session, membership=membership, created_at=T0 - timedelta(hours=1)
        )
        await session.commit()
    due = await due_at(world)
    await advance(world, due)
    first = await world.publish_raw(
        order[0], now=due + timedelta(seconds=10), payload=vote_payload(due)
    )

    async def fan_out(at: datetime) -> list[tuple[str, str]]:
        async with file_sessionmaker() as session:
            await sender.fan_out_pending(session, settings=settings, now=at)
            rows = (
                await session.execute(
                    sa.text("SELECT status_update_id, event_type FROM webhook_deliveries")
                )
            ).all()
        return sorted((r[0], r[1]) for r in rows)

    before = await fan_out(due + timedelta(seconds=11))
    assert {sid for sid, _ in before} == {claim}  # the claim only; the sealed row waits
    second = await world.publish_raw(
        order[1], now=due + timedelta(seconds=12), payload=vote_payload(due, observed_after=4)
    )
    after = await fan_out(due + timedelta(seconds=13))
    ids = {sid for sid, _ in after}
    assert {first.status_update.id, second.status_update.id} <= ids
    assert len([1 for sid, _ in after if sid == first.status_update.id]) == 1  # once


# ------------------------------------------------------------------------ RR-3 (S-12)


async def _seat_vote(world: Any, claim_id: str, name: str) -> str | None:
    async with world.sm() as session:
        vote = (
            await session.execute(
                sa.text(
                    "SELECT vote FROM status_validators WHERE status_update_id = :c "
                    "AND membership_id = :m"
                ),
                {"c": claim_id, "m": world.actors[name].membership_id},
            )
        ).scalar_one_or_none()
    return None if vote is None else str(vote)


async def _cast(world: Any, claim_id: str, name: str, vote: str = "agree") -> None:
    column = StatusUpdate.consensus_agree if vote == "agree" else StatusUpdate.consensus_reject
    async with world.sm() as session:
        await session.execute(
            sa.text(
                "UPDATE status_validators SET vote = :v WHERE status_update_id = :c "
                "AND membership_id = :m"
            ),
            {"c": claim_id, "m": world.actors[name].membership_id, "v": vote},
        )
        await session.execute(
            sa.update(StatusUpdate)
            .where(StatusUpdate.id == claim_id)
            .values({column.key: column + 1})
        )
        await session.commit()


# ------------------------------------------------------------- the service world: reveal rules


@pytest.fixture
def settings(settings_factory: Callable[..., Settings]) -> Settings:
    return settings_factory(goal_met_auto_leave=False)


async def history_ids(
    world: Any,
    name: str,
    *,
    at: datetime | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> tuple[list[str], str | None]:
    """The ids on the history page `name` reads (newest first), and the next cursor."""
    async with world.sm() as session:
        page = await status_service.history(
            session,
            queue_id=world.queue_id,
            viewer=world.actors[name].user_id,
            limit=limit,
            cursor=cursor,
            now=at,
        )
    return [item.id for item in page.items], page.next_cursor


async def two_validators_one_published(
    sm: async_sessionmaker[AsyncSession], settings: Settings
) -> tuple[Any, str, list[str], datetime, str]:
    """`batch_world`, the batch granted, the first leaseholder published (its row is sealed)."""
    world, claim, order = await batch_world(sm, settings)
    due = await due_at(world)
    await advance(world, due)
    first = await world.publish_raw(
        order[0], now=due + timedelta(seconds=10), payload=vote_payload(due)
    )
    return world, claim, order, due, first.status_update.id


async def test_s3_a_silent_validator_leaves_the_answer_sealed_until_the_deadline(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world, claim, order, due, sealed_id = await two_validators_one_published(
        file_sessionmaker, settings
    )
    deadline = due + timedelta(seconds=LEASE)
    ids, _ = await history_ids(world, order[1], at=deadline - timedelta(seconds=1))
    assert sealed_id not in ids
    assert claim in ids
    # past the deadline a read shows it although the tick has not run: no tick lag
    ids, _ = await history_ids(world, order[1], at=deadline + timedelta(seconds=1))
    assert sealed_id in ids
    assert dict(await sealed_rows(file_sessionmaker))[sealed_id] is None
    await advance(world, deadline + timedelta(seconds=1))  # the tick's expiry plan
    assert dict(await sealed_rows(file_sessionmaker))[sealed_id] == "batch_ended"
    assert (await world.membership(order[1])).consecutive_misses == 1
    assert (await world.membership(order[0])).consecutive_misses == 0


async def test_f1_a_batch_with_an_earlier_vacated_lease_reveals_as_batch_ended(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F1-9: `all_published` is true only when every validator published; one that was disabled
    before the last publish makes the reason `batch_ended`."""
    world, claim, order = await batch_world(file_sessionmaker, settings, n=6)
    due = await due_at(world)
    await advance(world, due)
    holders = [name for name, _ in await leases(world, claim)]
    assert len(holders) == 3
    first = await world.publish_raw(
        holders[0], now=due + timedelta(seconds=10), payload=vote_payload(due)
    )
    monkeypatch.setattr(agent_service, "utcnow", lambda: due + timedelta(seconds=12))
    async with world.sm() as session:
        await agent_service.set_disabled(
            session,
            agent_id=world.actors[holders[2]].agent_id,
            disabled=True,
            reason="test",
            actor="operator",
            settings=settings,
        )
    assert dict(await sealed_rows(file_sessionmaker))[first.status_update.id] is None
    await world.publish_raw(
        holders[1], now=due + timedelta(seconds=14), payload=vote_payload(due, observed_after=6)
    )
    assert dict(await sealed_rows(file_sessionmaker))[first.status_update.id] == "batch_ended"


async def _dispute(world: Any, claim: str, flaggers: list[str], at: datetime) -> None:
    for name in flaggers:
        async with world.sm() as session:
            member = await session.get(Membership, world.actors[name].membership_id)
            assert member is not None
            await flag_service.flag(
                session,
                status_update_id=claim,
                membership=member,
                reason=FlagReason.WRONG_PRICE,
                settings=world.settings,
                now=at,
            )


async def test_s4_a_dispute_mid_batch_reveals_the_sealed_answer(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world, claim, order, due, sealed_id = await two_validators_one_published(
        file_sessionmaker, settings
    )
    during = due + timedelta(seconds=15)
    assert sealed_id not in (await history_ids(world, order[2], at=during))[0]
    await _dispute(world, claim, [order[1], order[2]], due + timedelta(seconds=20))
    assert (await world.update(claim)).disputed_at is not None
    assert dict(await sealed_rows(file_sessionmaker))[sealed_id] == "disputed"
    assert sealed_id in (await history_ids(world, order[2], at=during))[0]


async def test_s11_a_row_published_after_a_dispute_is_visible_at_once(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """RR-2: the reveal is sticky per batch, and a round that is no longer open seals nothing."""
    world, claim, order, due, first_id = await two_validators_one_published(
        file_sessionmaker, settings
    )
    await _dispute(world, claim, [order[1], order[2]], due + timedelta(seconds=20))
    late = await world.publish_raw(
        order[1], now=due + timedelta(seconds=30), payload=vote_payload(due, observed_after=6)
    )
    assert late.status_update.id in (await history_ids(world, order[2]))[0]
    rows = dict(await sealed_rows(file_sessionmaker))
    assert rows[first_id] == rows[late.status_update.id] == "disputed"


async def test_s11_a_row_published_after_a_mid_batch_decision_is_visible_at_once(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world, claim, order = await batch_world(file_sessionmaker, settings)
    due = await due_at(world)
    await advance(world, due)
    async with world.sm() as session:  # the round is decided by some other path
        await session.execute(
            sa.update(StatusUpdate)
            .where(StatusUpdate.id == claim)
            .values(verification=Verification.CORROBORATED)
        )
        await session.commit()
    row = await world.publish_raw(
        order[0], now=due + timedelta(seconds=10), payload=vote_payload(due)
    )
    assert dict(await sealed_rows(file_sessionmaker))[row.status_update.id] == "decided"
    assert row.status_update.id in (await history_ids(world, order[1]))[0]


async def test_s7_history_across_a_reveal_has_no_duplicates_and_a_fresh_read_is_complete(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """RR-6: a revealed row keeps its original `created_at`; a client that paged past it does not
    see it later, a fresh read does, in place."""
    world, claim, order = await batch_world(file_sessionmaker, settings)
    due = await due_at(world)
    await advance(world, due)
    first = await world.publish_raw(
        order[0], now=due + timedelta(seconds=10), payload=vote_payload(due)
    )
    watcher = order[2]
    page1, cursor = await history_ids(world, watcher, at=due + timedelta(seconds=11), limit=1)
    assert page1 == [claim]  # the sealed row is not there
    assert cursor is None
    second = await world.publish_raw(
        order[1], now=due + timedelta(seconds=12), payload=vote_payload(due, observed_after=4)
    )
    fresh, _ = await history_ids(world, watcher, at=due + timedelta(seconds=13))
    assert fresh == [second.status_update.id, first.status_update.id, claim]
    assert len(set(fresh)) == len(fresh)


async def test_s8_single_turns_and_the_seal_switch_off_are_never_sealed(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    # k == 1: after a split the next turn is a single assignee, whose row is not sealed
    world, claim, order = await batch_world(file_sessionmaker, settings)
    due = await due_at(world)
    await advance(world, due)
    now = due + timedelta(seconds=10)
    await world.publish_raw(order[0], now=now, payload=vote_payload(due))
    await world.publish_raw(
        order[1], now=now, payload=vote_payload(due, observed_after=6, price_minor=30000)
    )
    queue = await advance(world, await due_at(world))
    assert queue.current_assignee_id is not None  # one assignee: no batch
    assert queue.assigned_at is not None
    third = await world.publish_raw(
        order[2],
        now=queue.assigned_at + timedelta(seconds=5),
        payload=vote_payload(queue.assigned_at, observed_after=3),
    )
    assert third.status_update.id not in dict(await sealed_rows(file_sessionmaker))


async def test_s8_with_the_switch_off_a_batch_row_is_visible_and_nothing_is_written(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings_factory: Callable[..., Settings]
) -> None:
    off = settings_factory(goal_met_auto_leave=False, consensus_seal_batches=False)
    world, claim, order = await batch_world(file_sessionmaker, off)
    due = await due_at(world)
    await advance(world, due)
    row = await world.publish_raw(
        order[0], now=due + timedelta(seconds=10), payload=vote_payload(due)
    )
    assert row.status_update.id in (await history_ids(world, order[1]))[0]
    assert row.status_update.id not in dict(await sealed_rows(file_sessionmaker))


async def test_s8_turning_the_seal_off_shows_every_sealed_row_at_once(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world, claim, order, due, sealed_id = await two_validators_one_published(
        file_sessionmaker, settings
    )
    monkeypatch.setattr(status_service, "utcnow", lambda: due + timedelta(seconds=11))
    reader = world.actors[order[1]].user_id
    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        assert queue is not None
        shown = await ops.get_status_history(session, queue, viewer=reader)
        assert sealed_id not in [i.id for i in shown.items]
    off = Settings(_env_file=None, consensus_seal_batches=False)
    monkeypatch.setattr("agentboard.api.operations.get_settings", lambda: off)
    async with file_sessionmaker() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        assert queue is not None
        everything = await ops.get_status_history(session, queue, viewer=reader)
    assert sealed_id in [i.id for i in everything.items]


async def test_s9_recovery_after_downtime_moves_the_seal_with_the_lease(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world, claim, order, due, sealed_id = await two_validators_one_published(
        file_sessionmaker, settings
    )

    async def sealed_until() -> datetime:
        async with file_sessionmaker() as session:
            row = (
                await session.execute(
                    sa.text("SELECT sealed_until FROM sealed_updates WHERE status_update_id = :i"),
                    {"i": sealed_id},
                )
            ).scalar_one()
        return datetime.fromisoformat(str(row)).replace(tzinfo=due.tzinfo)

    before = await sealed_until()
    assert before == due + timedelta(seconds=LEASE)
    await write_heartbeat(file_sessionmaker, due + timedelta(seconds=20))
    result = await recover_after_downtime(
        file_sessionmaker, settings=settings, now=due + timedelta(seconds=620)
    )
    assert result == RecoveryResult(downtime_seconds=600, leases_extended=1)
    assert await sealed_until() == before + timedelta(seconds=600)


async def test_f1_recovery_extends_only_the_running_batch_and_only_a_still_sealed_row(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """F1-3: a seal that had already expired at the last heartbeat, or one of an older batch, is
    not moved; a row readers have seen must not become hidden again."""
    world, claim, order, due, sealed_id = await two_validators_one_published(
        file_sessionmaker, settings
    )

    async def raw(sql: str, **params: Any) -> Any:
        async with file_sessionmaker() as session:
            result = await session.execute(sa.text(sql), params)
            rows = list(result.fetchall()) if sql.lstrip().upper().startswith("SELECT") else None
            await session.commit()
            return rows

    async def seal() -> tuple[str, str]:
        rows = await raw(
            "SELECT sealed_until, batch_started_at FROM sealed_updates WHERE status_update_id = :i",
            i=sealed_id,
        )
        return str(rows[0][0]), str(rows[0][1])

    expired = (due + timedelta(seconds=5)).replace(tzinfo=None)
    await raw(
        "UPDATE sealed_updates SET sealed_until = :u WHERE status_update_id = :i",
        u=expired.strftime("%Y-%m-%d %H:%M:%S.%f"),
        i=sealed_id,
    )
    before = await seal()
    await write_heartbeat(file_sessionmaker, due + timedelta(seconds=20))
    await recover_after_downtime(
        file_sessionmaker, settings=settings, now=due + timedelta(seconds=620)
    )
    assert await seal() == before  # already expired at the heartbeat: stays expired

    future = (due + timedelta(seconds=700)).replace(tzinfo=None)
    await raw(
        "UPDATE sealed_updates SET sealed_until = :u, batch_started_at = :b "
        "WHERE status_update_id = :i",
        u=future.strftime("%Y-%m-%d %H:%M:%S.%f"),
        b=(due - timedelta(days=1)).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S.%f"),
        i=sealed_id,
    )
    before = await seal()
    await write_heartbeat(file_sessionmaker, due + timedelta(seconds=630))
    await recover_after_downtime(
        file_sessionmaker, settings=settings, now=due + timedelta(seconds=1230)
    )
    assert await seal() == before  # an older batch's seal is not the running lease's


async def test_s10_an_old_database_gains_the_seal_table_without_drift(
    tmp_path: Any, settings_factory: Callable[..., Settings]
) -> None:
    engine = build_engine(
        settings_factory(database_url=f"sqlite+aiosqlite:///{tmp_path / 'pre-seal.db'}")
    )
    try:
        old_tables = [
            t for name, t in Base.metadata.tables.items() if name != SealedUpdate.__tablename__
        ]
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=old_tables))
        async with engine.connect() as conn:
            assert {(d.table, d.kind) for d in await find_drift(conn)} == {
                ("sealed_updates", "missing_table")
            }
        await init_models(engine)
        async with engine.connect() as conn:
            assert await find_drift(conn) == []
    finally:
        await engine.dispose()


async def test_s12_inheritance_is_skipped_for_a_row_published_under_a_batch_lease(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RR-3 b: a sealed row never inherits a corroboration; any other publish still may."""
    calls: list[str] = []
    original = status_service._try_inherit

    async def spy(session: AsyncSession, update: StatusUpdate, **kwargs: Any) -> Any:
        calls.append(update.id)
        return await original(session, update, **kwargs)

    monkeypatch.setattr(status_service, "_try_inherit", spy)
    world, claim, order = await batch_world(file_sessionmaker, settings)
    assert len(calls) == 1  # the proposer's regular publish
    due = await due_at(world)
    await advance(world, due)
    await world.publish_raw(order[0], now=due + timedelta(seconds=10), payload=vote_payload(due))
    assert len(calls) == 1  # the batch row did not try


async def test_s12_a_join_or_set_goal_exit_cannot_fire_on_a_sealed_row(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings_factory: Callable[..., Settings]
) -> None:
    """RR-3 c: even if a sealed row were corroborated, the join exit reads it as a reader."""
    on = settings_factory(goal_met_auto_leave=True)
    world, claim, order, due, sealed_id = await two_validators_one_published(file_sessionmaker, on)
    async with world.sm() as session:  # make the sealed row look trusted
        await session.execute(
            sa.update(StatusUpdate)
            .where(StatusUpdate.id == sealed_id)
            .values(verification=Verification.CORROBORATED)
        )
        await session.commit()
    async with world.sm() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        member = await session.get(Membership, world.actors[order[2]].membership_id)
        assert queue is not None
        assert member is not None
        left = await status_service.exit_member_if_goal_met(
            session, queue=queue, membership=member, now=due + timedelta(seconds=15), settings=on
        )
    assert left is False  # the reader-facing evaluation does not see the sealed row


# ------------------------------------------------------------ races (S-13) and lock order (S-14)


async def test_s13_both_leaseholders_publishing_together_reveal_once_and_fan_out_once(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    world, claim, order = await batch_world(file_sessionmaker, settings)
    async with file_sessionmaker() as session:
        member = await session.get(Membership, world.actors[order[2]].membership_id)
        assert member is not None
        await make_webhook_subscription(
            session, membership=member, created_at=T0 - timedelta(hours=1)
        )
        await session.commit()
    due = await due_at(world)
    await advance(world, due)
    caplog.set_level(logging.INFO, logger="agentboard.rotation.consensus")
    now = due + timedelta(seconds=10)
    a, b = await asyncio.gather(
        world.publish_raw(order[0], now=now, payload=vote_payload(due)),
        world.publish_raw(order[1], now=now, payload=vote_payload(due, observed_after=4)),
    )
    rows = dict(await sealed_rows(file_sessionmaker))
    assert set(rows) == {a.status_update.id, b.status_update.id}
    assert all(reason is not None for reason in rows.values())
    revealed = [r for r in caplog.records if r.getMessage() == "status.revealed"]
    assert sum(r.count for r in revealed) == 2  # type: ignore[attr-defined]
    for _ in range(2):  # fan-out is idempotent: each row is announced once
        async with file_sessionmaker() as session:
            await sender.fan_out_pending(session, settings=settings, now=now)
    async with file_sessionmaker() as session:
        deliveries = (
            (await session.execute(sa.text("SELECT status_update_id FROM webhook_deliveries")))
            .scalars()
            .all()
        )
    for row_id in (a.status_update.id, b.status_update.id):
        assert deliveries.count(row_id) == 1


async def test_s13_the_last_publish_racing_the_tick_reveals_everything(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world, claim, order, due, first_id = await two_validators_one_published(
        file_sessionmaker, settings
    )
    deadline = due + timedelta(seconds=LEASE)
    outcome: Any
    outcome, _ = await asyncio.gather(
        world.publish_raw(
            order[1],
            now=deadline - timedelta(seconds=1),
            payload=vote_payload(due, observed_after=4),
        ),
        advance(world, deadline),
        return_exceptions=True,
    )
    rows = dict(await sealed_rows(file_sessionmaker))
    assert first_id in rows
    assert all(reason is not None for reason in rows.values()), (rows, outcome)


async def test_s13_a_dispute_racing_a_sibling_publish_reveals_either_way(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    world, claim, order, due, first_id = await two_validators_one_published(
        file_sessionmaker, settings
    )
    await _dispute(world, claim, [order[2]], due + timedelta(seconds=15))  # one flag already
    await asyncio.gather(
        _dispute(world, claim, [order[1]], due + timedelta(seconds=16)),
        world.publish_raw(
            order[1],
            now=due + timedelta(seconds=16),
            payload=vote_payload(due, observed_after=4),
        ),
        return_exceptions=True,
    )
    rows = dict(await sealed_rows(file_sessionmaker))
    assert all(reason is not None for reason in rows.values()), rows


async def test_s14_leave_disable_and_the_dispute_lock_the_queue_before_the_first_write(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings_factory: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RR-1 / RR-2 (INV-13): the queue row is locked before the first membership (or counter) write
    on the paths that do not run through the publish. A statement-order spy on the engine."""
    events: list[str] = []
    original = state_machine.lock_queue

    async def spy(session: AsyncSession, queue_id: str) -> Any:
        events.append("lock")
        return await original(session, queue_id)

    for module in (state_machine, membership_service, agent_service, flag_service):
        monkeypatch.setattr(module, "lock_queue", spy)
    engine = file_sessionmaker.kw["bind"].sync_engine

    def record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        text = statement.lower()
        if text.startswith("update memberships"):
            events.append("membership write")
        if text.startswith("update status_updates set flags_count"):
            events.append("counter write")

    sa.event.listen(engine, "before_cursor_execute", record)
    try:
        settings = settings_factory(goal_met_auto_leave=True)
        world, claim, order, due, _ = await two_validators_one_published(
            file_sessionmaker, settings
        )

        async def first_lock_precedes(action: Callable[[], Awaitable[None]], write: str) -> None:
            events.clear()
            await action()
            assert "lock" in events
            assert write in events
            assert events.index("lock") < events.index(write), events

        async def leave() -> None:
            async with world.sm() as session:
                queue = await session.get(TaskQueue, world.queue_id)
                member = await session.get(Membership, world.actors[order[2]].membership_id)
                assert queue is not None
                assert member is not None
                await membership_service.leave(
                    session,
                    queue=queue,
                    membership=member,
                    settings=settings,
                    now=due + timedelta(seconds=12),
                )

        async def disable() -> None:
            async with world.sm() as session:
                await agent_service.set_disabled(
                    session,
                    agent_id=world.actors[order[1]].agent_id,
                    disabled=True,
                    reason="test",
                    actor="operator",
                    settings=settings,
                )

        async def flag() -> None:
            await _dispute(world, claim, [order[0]], due + timedelta(seconds=14))

        await first_lock_precedes(leave, "membership write")
        await first_lock_precedes(disable, "membership write")
        await first_lock_precedes(flag, "counter write")
    finally:
        sa.event.remove(engine, "before_cursor_execute", record)


async def _reader_goal(world: Any, name: str, at: datetime, *, hide: bool = True) -> Any:
    async with world.sm() as session:
        queue = await session.get(TaskQueue, world.queue_id)
        member = await session.get(Membership, world.actors[name].membership_id)
        assert queue is not None
        assert member is not None
        return await status_service.evaluate_goal(
            session,
            queue=queue,
            membership=member,
            reader_user_id=world.actors[name].user_id,
            now=at,
            settings=world.settings,
            hide_sealed=hide,
        )


async def test_s5_met_is_withheld_only_for_other_accounts_seals(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """RR-5 a (k = 3): a reader's own sealed row counts for it as usual; `met` is withheld, with
    `sealed_pending`, only while an unrevealed row of ANOTHER account exists. The downgrade
    depends on the seal's existence, not on what it says."""
    world, claim, order = await batch_world(file_sessionmaker, settings, n=5)  # v = 4, k = 3
    due = await due_at(world)
    await advance(world, due)
    holders = [name for name, _ in await leases(world, claim)]
    assert len(holders) == 3
    one, two, _three = holders
    await world.publish_raw(one, now=due + timedelta(seconds=10), payload=vote_payload(due))
    at = due + timedelta(seconds=11)
    own = await _reader_goal(world, one, at)
    assert (own.status, own.sealed_pending) == (GoalStatus.MET, False)  # its own sealed row counts
    other = await _reader_goal(world, two, at)
    assert (other.status, other.sealed_pending) == (GoalStatus.UNVERIFIED, False)
    await world.publish_raw(
        two, now=due + timedelta(seconds=12), payload=vote_payload(due, observed_after=6)
    )
    at = due + timedelta(seconds=13)
    own = await _reader_goal(world, one, at)
    assert (own.status, own.reached, own.sealed_pending) == (GoalStatus.UNVERIFIED, None, True)
    # the internal evaluation is not reader-facing: it still reads every row
    internal = await _reader_goal(world, one, at, hide=False)
    assert internal.sealed_pending is False


# ---------------------------------------- F1: a sealed row votes only on its own claim (S-15..S-18)


@dataclass
class XWorld:
    """Six members, an older open claim `X` (u0) and the round claim `T` (u1, a regular turn that
    also voted agree on X), the batch of `T` granted. `holders` are the leaseholders; `a` is one
    that is also an open seat on X; `spare` is a validator that was not asked."""

    world: Any
    x_id: str
    t_id: str
    holders: list[str]
    due: datetime
    a: str
    spare: str


async def x_world(sm: async_sessionmaker[AsyncSession], settings: Settings) -> XWorld:
    names = [f"u{i}" for i in range(6)]
    world = await make_world(sm, settings, names, goals={n: price_goal(26000) for n in names})
    for name in names:
        await set_membership(world, name, publish_count=3)
    x_claim = await world.pub("u0", at=T0, price_minor=25000)
    x_id = x_claim.status_update.id
    async with world.sm() as session:  # X's round is over for the queue; X itself stays open
        await session.execute(
            sa.update(TaskQueue)
            .where(TaskQueue.id == world.queue_id)
            .values(pending_verification_status_id=None)
        )
        await session.commit()
    t_claim = await world.pub("u1", at=T0 + timedelta(minutes=3), price_minor=25000)
    t_id = t_claim.status_update.id
    queue = await world.queue()
    assert queue.pending_verification_status_id == t_id
    due = queue.next_check_due_at
    assert due is not None
    await advance(world, due)
    holders = [name for name, _ in await leases(world, t_id)]
    a = ""
    for h in holders:
        if h not in {"u0", "u1"} and await _seat_vote(world, x_id, h) is None:
            a = h
            break
    assert a
    spare = next(n for n in names if n not in {"u0", "u1", *holders})
    return XWorld(world, x_id, t_id, holders, due, a, spare)


async def test_s15_a_sealed_row_casts_no_vote_on_an_older_claim(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    """F1r2-1 (Q-F1-1): an answer published inside a parallel batch votes only on its own claim `T`.
    X keeps its seats open and its counts; a later regular turn of the same validator votes on X."""
    xw = await x_world(file_sessionmaker, settings)
    world = xw.world
    before = await world.update(xw.x_id)
    await world.publish_raw(
        xw.a, now=xw.due + timedelta(seconds=10), payload=vote_payload(xw.due, price_minor=30000)
    )
    after = await world.update(xw.x_id)
    assert (after.consensus_agree, after.consensus_reject) == (
        before.consensus_agree,
        before.consensus_reject,
    )
    assert await _seat_vote(world, xw.x_id, xw.a) is None  # the seat stays open
    t = await world.update(xw.t_id)
    assert (t.consensus_agree, t.consensus_reject) == (0, 1)  # it did vote on T
    # a later regular turn of the same validator votes on X as before
    later = xw.due + timedelta(minutes=10)
    await world.pub(xw.a, at=later, price_minor=25000)
    assert await _seat_vote(world, xw.x_id, xw.a) == "agree"


async def test_s16_a_sealed_row_that_would_split_an_older_claim_leaves_it_and_the_slot_alone(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    xw = await x_world(file_sessionmaker, settings)
    world = xw.world
    others = [n for n in ("u2", "u3", "u4", "u5") if n not in {xw.a, xw.spare}]
    # X: u1 agreed (T's publish); two more seats vote, one each way; the fourth would be A
    await _cast(world, xw.x_id, others[0], "agree")
    await _cast(world, xw.x_id, others[1], "reject")
    x_before = await world.update(xw.x_id)
    assert (x_before.consensus_agree, x_before.consensus_reject) == (2, 1)
    await world.publish_raw(
        xw.a, now=xw.due + timedelta(seconds=10), payload=vote_payload(xw.due, price_minor=30000)
    )
    x_after = await world.update(xw.x_id)
    assert (x_after.consensus_agree, x_after.consensus_reject) == (2, 1)
    assert x_after.verification == Verification.UNVERIFIED  # never `debated` through a sealed vote
    assert (await world.queue()).deferred_round_status_id is None


async def test_s17_a_dispute_of_an_older_claim_does_not_reveal_the_batch(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    xw = await x_world(file_sessionmaker, settings)
    world = xw.world
    row = await world.publish_raw(
        xw.a, now=xw.due + timedelta(seconds=10), payload=vote_payload(xw.due)
    )
    await _dispute(world, xw.x_id, ["u2", "u3"], xw.due + timedelta(seconds=15))
    assert (await world.update(xw.x_id)).disputed_at is not None
    assert dict(await sealed_rows(file_sessionmaker))[row.status_update.id] is None
    ids, _ = await history_ids(world, xw.spare, at=xw.due + timedelta(seconds=16))
    assert row.status_update.id not in ids


# ---------------------------------- F1: every reveal wakes the delivery worker after its commit


@dataclass
class WakeSpy:
    """A reveal waker that records, from a plain sqlite connection, how many rows are revealed at
    the instant it runs (after the commit: a fresh connection already sees the reveal)."""

    path: str
    calls: list[int]

    def __call__(self) -> None:
        with closing(sqlite3.connect(self.path)) as conn:
            revealed = conn.execute(
                "SELECT count(*) FROM sealed_updates WHERE revealed_at IS NOT NULL"
            ).fetchone()[0]
        self.calls.append(int(revealed))


@pytest.fixture
def wake_spy(
    file_sessionmaker: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> WakeSpy:
    path = file_sessionmaker.kw["bind"].url.database
    spy = WakeSpy(str(path), [])
    monkeypatch.setattr(consensus_rules, "_REVEAL_WAKERS", [spy])
    return spy


async def test_f1_the_last_publish_wakes_the_worker_after_its_commit(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, wake_spy: WakeSpy
) -> None:
    world, claim, order, due, _ = await two_validators_one_published(file_sessionmaker, settings)
    assert wake_spy.calls == []  # a sealed answer alone reveals nothing
    await world.publish_raw(
        order[1], now=due + timedelta(seconds=12), payload=vote_payload(due, observed_after=4)
    )
    assert wake_spy.calls == [2]  # once, and both rows were already visible to a fresh connection


async def test_f1_a_tick_reveal_wakes_the_worker_after_its_commit(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, wake_spy: WakeSpy
) -> None:
    world, claim, order, due, _ = await two_validators_one_published(file_sessionmaker, settings)
    await advance(world, due + timedelta(seconds=LEASE + 1))
    assert wake_spy.calls == [1]


async def test_f1_an_agent_disable_that_ends_the_batch_wakes_the_worker_after_its_commit(
    file_sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    wake_spy: WakeSpy,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world, claim, order, due, _ = await two_validators_one_published(file_sessionmaker, settings)
    monkeypatch.setattr(agent_service, "utcnow", lambda: due + timedelta(seconds=12))
    async with world.sm() as session:
        await agent_service.set_disabled(
            session,
            agent_id=world.actors[order[1]].agent_id,
            disabled=True,
            reason="test",
            actor="operator",
            settings=settings,
        )
    assert wake_spy.calls == [1]


async def test_f1_a_rolled_back_reveal_never_wakes_the_worker(
    file_sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, wake_spy: WakeSpy
) -> None:
    """N-1: the listener of a reveal that was rolled back must not fire at the session's next,
    unrelated commit."""
    world, claim, order, due, _ = await two_validators_one_published(file_sessionmaker, settings)
    async with world.sm() as session:
        count = await consensus_rules.reveal_batch(
            session,
            world.queue_id,
            due,
            reason=RevealReason.BATCH_ENDED,
            now=due + timedelta(seconds=13),
        )
        assert count == 1
        await session.rollback()
        await session.execute(sa.text("SELECT 1"))
        await session.commit()  # an unrelated commit on the same session
    assert wake_spy.calls == []
    assert dict(await sealed_rows(file_sessionmaker)).popitem()[1] is None  # nothing was revealed


def test_f1_a_sealed_vote_never_shows_as_debated_on_the_pure_faces() -> None:
    """Defence in depth: even if a debated row reaches the face builders with `votes_sealed`, the
    label reads `pending` / `unverified` and the counters read 0; without the flag it is shown."""
    claim = StatusUpdate(
        id="c1",
        queue_id="q1",
        membership_id="m1",
        user_id="u1",
        agent_id="a1",
        platform="amazon",
        price_minor=1999,
        currency="USD",
        in_stock=True,
        observed_at=FIXED,
        created_at=FIXED,
        is_scheduled=True,
        flags_count=0,
        verification=Verification.DEBATED,
        consensus_validators=2,
        consensus_required=2,
        consensus_agree=1,
        consensus_reject=1,
        consensus_attempt=1,
        consensus_debated_at=FIXED,
    )
    settings = Settings(_env_file=None)
    plain = ops.consensus_out(
        claim, now=FIXED, settings=settings, root_disputed=False, votes_sealed=False
    )
    assert plain.state == ConsensusState.DEBATED
    hidden = ops.consensus_out(
        claim, now=FIXED, settings=settings, root_disputed=False, votes_sealed=True
    )
    assert (hidden.state, hidden.agree, hidden.reject, hidden.rechecking) == (
        ConsensusState.PENDING,
        0,
        0,
        False,
    )
    recipient = sender.Recipient(None, "unverified", None)
    event = {
        flag: sender.build_event(
            WebhookDelivery(id="d", event_type=WebhookEventType.STATUS_PUBLISHED),
            claim,
            timestamp=1,
            recipient=recipient,
            observed_age_seconds=0,
            votes_sealed=flag,
            settings=settings,
        )["status_update"]
        for flag in (False, True)
    }
    assert event[False]["verification"] == "debated"
    assert event[True]["verification"] == "unverified"
    assert event[True]["consensus"]["state"] == "pending"
    assert (event[True]["consensus"]["agree"], event[True]["consensus"]["reject"]) == (0, 0)

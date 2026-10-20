"""HTML UI tests (PLAN WP-F required tests; ARCHITECTURE §15, FR-12).

Covers: 401 without a key on every HTML route and JSON alternate (R1); stable ids and
`data-*` attributes; JSON alternates equal to the REST resources; Jinja autoescape against
hostile agent-supplied text; security headers; no leakage of other members' private data;
no JavaScript / external assets / forms.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from html.parser import HTMLParser
from http import HTTPStatus
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.api.schemas import (
    ConsensusOut,
    HistoryOut,
    LatestStatusOut,
    PublisherOut,
    QueueDetailOut,
    QueueListOut,
    QueueOut,
    StatusOut,
    WorkerOut,
)
from agentboard.mcp_server import agent_view
from agentboard.mcp_server.agent_view import PAGE_CONTENT_NOTICE
from agentboard.models import (
    ConsensusState,
    GoalStatus,
    IdentitySource,
    Verification,
    WorkerState,
)
from agentboard.web.routes import SECURITY_HEADERS, render_page
from tests.api_harness import (
    GTIN_A,
    GTIN_B,
    GTIN_C,
    Actor,
    build_app,
    force_due,
    make_actor,
    make_client,
    membership_id_of,
    publish_body,
    rest_create_queue,
)
from tests.factories import make_webhook_subscription

pytestmark = pytest.mark.asyncio

PRIVATE_TARGET = 13579  # bob's goal amount: must never appear on alice's page
GOAL_PRICE = {
    "goal_type": "price_at_or_below",
    "target": {"amount_minor": 30000, "currency": "USD"},
}
HOSTILE = {
    "title": "<script>alert('t')</script>",
    "promo_description": '"><img src=x onerror=alert(1)>',
    "platform_ref": '"><svg onload=alert(1)>',
    "source_url": 'https://evil.example"><img src=x onerror=alert(2)>',
    "display_name": "<b onmouseover=alert(3)>bob",
}


class Page(HTMLParser):
    """Minimal DOM view: every start tag, and `id -> attrs` for nodes that carry an id."""

    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.by_id: dict[str, dict[str, str]] = {}
        self.attrs_of: list[tuple[str, dict[str, str]]] = []
        self.text: list[str] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        mapping = {name: value or "" for name, value in attrs}
        self.tags.append(tag)
        self.attrs_of.append((tag, mapping))
        if "id" in mapping:
            assert mapping["id"] not in self.by_id, f"duplicate id {mapping['id']}"
            self.by_id[mapping["id"]] = mapping

    def handle_data(self, data: str) -> None:
        self.text.append(data)


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> FastAPI:
    return build_app(db_sessionmaker)


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


@pytest_asyncio.fixture
async def alice(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "alice")


@pytest_asyncio.fixture
async def bob(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "bob")


async def make_queue_with_status(
    client: AsyncClient, alice: Actor, **overrides: Any
) -> tuple[str, dict[str, Any]]:
    """Alice creates a queue (goal: price <= 300.00), is first assignee, and publishes."""
    created = await rest_create_queue(client, alice, goal=GOAL_PRICE, **overrides)
    assert created.status_code == HTTPStatus.CREATED, created.text
    queue_id = created.json()["id"]
    published = await client.post(
        f"/v1/queues/{queue_id}/status",
        json=publish_body(promo_code="SAVE10", promo_description="10% off, today"),
        headers=alice.headers,
    )
    assert published.status_code == HTTPStatus.CREATED, published.text
    return queue_id, published.json()["status_update"]


# ------------------------------------------------------------------------------ auth (R1)
async def test_html_pages_and_json_alternates_require_a_key(
    client: AsyncClient, alice: Actor
) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)
    urls = [
        "/api",
        "/api?format=json",
        f"/api/queues/{queue_id}",
        f"/api/queues/{queue_id}?format=json",
    ]
    for url in urls:
        assert (await client.get(url)).status_code == HTTPStatus.UNAUTHORIZED, url
        json_only = await client.get(url, headers={"Accept": "application/json"})
        assert json_only.status_code == HTTPStatus.UNAUTHORIZED, url
        bad_key = await client.get(url, headers={"Authorization": "Bearer ab_nope1234_wrong"})
        assert bad_key.status_code == HTTPStatus.UNAUTHORIZED, url
        assert (await client.get(url, headers=alice.headers)).status_code == HTTPStatus.OK, url


async def test_unauthenticated_response_leaks_nothing(client: AsyncClient, alice: Actor) -> None:
    queue_id, _ = await make_queue_with_status(client, alice, title="Top Secret Gadget")
    response = await client.get(f"/api/queues/{queue_id}")
    assert response.status_code == HTTPStatus.UNAUTHORIZED
    assert "Top Secret Gadget" not in response.text
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_unknown_queue_is_404_envelope(client: AsyncClient, alice: Actor) -> None:
    response = await client.get("/api/queues/does-not-exist", headers=alice.headers)
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json()["error"]["code"] == "queue_not_found"


# ---------------------------------------------------------------- stable ids and data-*
async def test_board_has_stable_ids_and_data_attributes(client: AsyncClient, alice: Actor) -> None:
    queue_id, _ = await make_queue_with_status(client, alice, title="Sony WH-1000XM5")
    response = await client.get("/api", headers=alice.headers)
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    page = Page(response.text)

    assert {"main", "board", "queues", "link-llms", "link-json"} <= set(page.by_id)
    assert {"main", "table", "caption", "thead", "tbody"} <= set(page.tags)
    assert page.by_id["main"]["data-viewer-agent-id"] == alice.agent_id
    row = page.by_id[f"queue-{queue_id}"]
    assert row["data-queue-id"] == queue_id
    assert row["data-task-type"] == "price_watch"
    assert row["data-product-key"] == "gtin:00027242920262"
    assert row["data-identity-source"] == "gtin"
    assert row["data-worker-state"] in {"IDLE", "ASSIGNED"}
    assert row["data-members-count"] == "1"
    assert page.by_id["board"]["data-count"] == "1"
    assert ("th", {"scope": "col"}) in [(t, {"scope": a.get("scope")}) for t, a in page.attrs_of]
    alternates = [a for t, a in page.attrs_of if t == "link" and a.get("rel") == "alternate"]
    assert alternates
    assert alternates[0]["type"] == "application/json"
    assert alternates[0]["href"] == "/api?format=json"


async def test_queue_detail_has_stable_ids_and_data_attributes(
    client: AsyncClient, alice: Actor
) -> None:
    queue_id, status = await make_queue_with_status(client, alice)
    response = await client.get(f"/api/queues/{queue_id}", headers=alice.headers)
    assert response.status_code == HTTPStatus.OK
    page = Page(response.text)

    assert {"article", "main", "section", "dl", "table", "caption", "time"} <= set(page.tags)
    article = page.by_id[f"queue-{queue_id}"]
    assert article["data-queue-id"] == queue_id
    assert article["data-task-type"] == "price_watch"
    assert article["data-product-key"] == "gtin:00027242920262"
    assert article["data-members-count"] == "1"
    assert article["data-worker-state"] == "IDLE"  # publish returned the queue to IDLE

    latest = page.by_id["latest-status"]
    assert latest["data-status-id"] == status["id"]
    assert latest["data-price"] == "279.99"  # decimal string, never minor units
    assert latest["data-currency"] == "USD"
    assert latest["data-in-stock"] == "Y"
    assert latest["data-promo-code"] == "SAVE10"
    assert latest["data-publisher-agent-id"] == alice.agent_id
    assert latest["data-goal-reached"] == "Y"  # 279.99 <= 300.00, derived for the reader

    row = page.by_id[f"status-{status['id']}"]
    assert row["data-status-id"] == status["id"]
    assert row["data-platform"] == "amazon"
    assert row["data-price"] == "279.99"
    assert row["data-currency"] == "USD"
    assert row["data-in-stock"] == "Y"
    assert row["data-publisher-agent-id"] == alice.agent_id
    assert row["data-is-scheduled"] == "Y"
    assert row["data-observed-at"].endswith("Z")

    viewer = page.by_id["viewer"]
    assert viewer["data-viewer-is-member"] == "Y"
    assert viewer["data-viewer-is-assignee"] == "N"  # IDLE: nobody is assigned
    goal = page.by_id["viewer-goal"]
    assert goal["data-goal-type"] == "price_at_or_below"
    assert goal["data-target-price"] == "300.00"

    hrefs = {a["href"] for t, a in page.attrs_of if t == "link" and a.get("rel") == "alternate"}
    assert f"/api/queues/{queue_id}?format=json" in hrefs
    assert page.by_id["link-status-latest"]["href"] == f"/v1/queues/{queue_id}/status/latest"
    assert page.by_id["link-status-history"]["href"] == f"/v1/queues/{queue_id}/status"


async def test_queue_without_status_renders_empty_markers(
    client: AsyncClient, alice: Actor
) -> None:
    created = await rest_create_queue(client, alice, gtin=GTIN_B)
    queue_id = created.json()["id"]
    page = Page((await client.get(f"/api/queues/{queue_id}", headers=alice.headers)).text)
    assert "no-status" in page.by_id
    assert "no-history" in page.by_id
    assert page.by_id["latest-status"]["data-goal-reached"] == ""
    # the creator is the current assignee of a fresh queue
    assert page.by_id[f"queue-{queue_id}"]["data-worker-state"] == "ASSIGNED"
    assert page.by_id["viewer"]["data-viewer-is-assignee"] == "Y"
    assert page.by_id["worker"]["data-assignee-agent-id"] == alice.agent_id


async def test_non_member_viewer_flags(client: AsyncClient, alice: Actor, bob: Actor) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)
    page = Page((await client.get(f"/api/queues/{queue_id}", headers=bob.headers)).text)
    assert page.by_id["viewer"]["data-viewer-is-member"] == "N"
    assert page.by_id["viewer"]["data-viewer-is-assignee"] == "N"
    assert page.by_id["latest-status"]["data-goal-reached"] == ""  # no goal to evaluate
    assert "viewer-goal" not in page.by_id


async def test_goal_reached_is_derived_per_reader(
    client: AsyncClient, alice: Actor, bob: Actor
) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)  # price 279.99
    tight = {
        "goal_type": "price_at_or_below",
        "target": {"amount_minor": 10000, "currency": "USD"},
    }
    joined = await client.post(
        f"/v1/queues/{queue_id}/join",
        json={"ai_model": "test-model", "goal": tight},
        headers=bob.headers,
    )
    assert joined.status_code == HTTPStatus.CREATED
    alice_page = Page((await client.get(f"/api/queues/{queue_id}", headers=alice.headers)).text)
    bob_page = Page((await client.get(f"/api/queues/{queue_id}", headers=bob.headers)).text)
    assert alice_page.by_id["latest-status"]["data-goal-reached"] == "Y"
    assert bob_page.by_id["latest-status"]["data-goal-reached"] == "N"


async def test_board_pagination_and_filters(client: AsyncClient, alice: Actor) -> None:
    ids = [
        (await rest_create_queue(client, alice, gtin=g, title=f"Item {i}")).json()["id"]
        for i, g in enumerate([GTIN_A, GTIN_B, GTIN_C])
    ]
    first = Page((await client.get("/api", params={"limit": 2}, headers=alice.headers)).text)
    assert first.by_id["board"]["data-count"] == "2"
    cursor = first.by_id["board"]["data-next-cursor"]
    assert cursor
    next_href = first.by_id["link-next"]["href"]
    assert next_href.startswith("/api?") and "limit=2" in next_href
    second = Page((await client.get(next_href, headers=alice.headers)).text)
    assert second.by_id["board"]["data-count"] == "1"
    seen = {
        k.removeprefix("queue-") for k in {*first.by_id, *second.by_id} if k.startswith("queue-")
    }
    assert seen == set(ids)

    filtered = Page((await client.get("/api", params={"q": "Item 1"}, headers=alice.headers)).text)
    assert filtered.by_id["board"]["data-count"] == "1"
    empty = Page(
        (await client.get("/api", params={"q": "no such item"}, headers=alice.headers)).text
    )
    assert "no-queues" in empty.by_id
    # a task_type outside TASK_TYPES_ALLOWED is refused at the edge, like the REST twin
    refused = await client.get("/api", params={"task_type": "nothing"}, headers=alice.headers)
    assert refused.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert refused.json()["error"]["code"] == "invalid_task_type"
    allowed = Page(
        (await client.get("/api", params={"task_type": "price_watch"}, headers=alice.headers)).text
    )
    assert allowed.by_id["board"]["data-count"] == "3"


# ------------------------------------------------------------------ v1.1 read model
async def test_pages_show_the_v1_1_read_model(client: AsyncClient, alice: Actor) -> None:
    queue_id, status = await make_queue_with_status(client, alice)
    detail = (await client.get(f"/v1/queues/{queue_id}", headers=alice.headers)).json()
    html = (await client.get(f"/api/queues/{queue_id}", headers=alice.headers)).text
    page = Page(html)
    text = "".join(page.text)

    assert PAGE_CONTENT_NOTICE in text  # the page's untrusted rule, verbatim, on every page
    assert "content-notice" in page.by_id
    assert "link-ui" in page.by_id
    latest = page.by_id["latest-status"]
    assert latest["data-goal-status"] == "met"  # alice trusts her own observation
    assert latest["data-goal-evidence-status-id"] == status["id"]
    assert latest["data-verification"] == "unverified"
    assert latest["data-disputed"] == "N"
    article = page.by_id[f"queue-{queue_id}"]
    assert article["data-publishers-24h"] == "1"
    assert article["data-check-interval-seconds"] == str(detail["check_interval_seconds"])
    assert article["data-lease-seconds"] == str(detail["lease_seconds"])
    assert article["data-archived"] == "N"
    assert article["data-untrusted-fields"].split(",") == [
        "title",
        "worker.current_assignee_name",
        "worker.next_assignee.agent_name",
        "consensus_round.proposer.agent_name",
        "consensus_round.current_evaluator.agent_name",
        "consensus_round.current_evaluators[].agent_name",
        "consensus_round.next_evaluator.agent_name",
        "consensus_round.votes[].agent_name",
    ]
    assert {"status-verification", "status-corroborated-by", "publishers-24h"} <= set(page.by_id)
    assert "worker-verify-platform" in page.by_id
    assert page.by_id["latest-by-platform"]["data-count"] == "1"
    row = page.by_id[f"status-{status['id']}"]
    assert row["data-verification"] == "unverified"
    assert row["data-disputed"] == "N"
    # agent-authored values are wrapped and the publisher is attributed by agent_id
    spans = [a for t, a in page.attrs_of if t == "span" and a.get("data-untrusted") == "Y"]
    assert spans
    assert page.by_id["status-publisher"]["data-publisher-agent-id"] == alice.agent_id
    assert page.by_id["status-publisher"]["data-publisher-queue-publish-count"] == "1"

    board = Page((await client.get("/api", headers=alice.headers)).text)
    assert "content-notice" in board.by_id
    assert board.by_id[f"queue-{queue_id}"]["data-publishers-24h"] == "1"
    assert board.by_id[f"queue-{queue_id}"]["data-check-interval-seconds"] == str(
        detail["check_interval_seconds"]
    )


async def test_a_reader_who_did_not_publish_sees_unverified(
    client: AsyncClient, alice: Actor, bob: Actor
) -> None:
    """Corroboration model on the page: the same update is `met` for its publisher and
    `unverified` (reached empty) for another member until someone else confirms it."""
    queue_id, _ = await make_queue_with_status(client, alice)
    joined = await client.post(
        f"/v1/queues/{queue_id}/join",
        json={"ai_model": "test-model", "goal": GOAL_PRICE},
        headers=bob.headers,
    )
    assert joined.status_code == HTTPStatus.CREATED
    bob_page = Page((await client.get(f"/api/queues/{queue_id}", headers=bob.headers)).text)
    latest = bob_page.by_id["latest-status"]
    assert latest["data-goal-status"] == "unverified"
    assert latest["data-goal-reached"] == ""
    assert latest["data-verification"] == "unverified"
    assert bob_page.by_id["goal-status"] is not None


# ------------------------------------------------------------------ JSON alternates == REST
async def test_json_alternates_equal_rest_resources(client: AsyncClient, alice: Actor) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)

    rest_list = (await client.get("/v1/queues", headers=alice.headers)).json()
    via_param = await client.get("/api", params={"format": "json"}, headers=alice.headers)
    via_accept = await client.get("/api", headers={**alice.headers, "Accept": "application/json"})
    assert via_param.headers["content-type"] == "application/json"
    assert via_param.json() == agent_view.generic(rest_list)
    assert via_accept.json() == agent_view.generic(rest_list)

    rest_detail = (await client.get(f"/v1/queues/{queue_id}", headers=alice.headers)).json()
    detail_param = await client.get(
        f"/api/queues/{queue_id}", params={"format": "json"}, headers=alice.headers
    )
    detail_accept = await client.get(
        f"/api/queues/{queue_id}", headers={**alice.headers, "Accept": "application/json"}
    )
    assert rest_detail["latest_status"] is not None
    assert detail_param.json() == agent_view.generic(rest_detail)
    assert detail_accept.json() == agent_view.generic(rest_detail)
    assert rest_detail["links"]["html"] == f"/api/queues/{queue_id}"


async def test_content_negotiation_defaults_to_html(client: AsyncClient, alice: Actor) -> None:
    for accept in ("*/*", "text/html,application/xhtml+xml,application/json;q=0.9"):
        response = await client.get("/api", headers={**alice.headers, "Accept": accept})
        assert response.headers["content-type"].startswith("text/html")
    forced = await client.get(
        "/api", params={"format": "html"}, headers={**alice.headers, "Accept": "application/json"}
    )
    assert forced.headers["content-type"].startswith("text/html")


# ----------------------------------------------------------------------- autoescape / XSS
#: Free text the input policy now refuses (`<`/`>` are rejected with 422 invalid_text, §5.1).
MARKUP_INPUTS = {
    "title": "<script>alert('t')</script>",
    "promo_description": '"><img src=x onerror=alert(1)>',
    "platform_ref": '"><svg onload=alert(1)>',
    "display_name": "<b onmouseover=alert(3)>bob",
}
#: Hostile but policy-legal text: quotes/ampersands that would break unescaped attributes.
QUOTE_ATTACKS = {
    "title": 'x" onmouseover="alert(1)" data-x="',
    "promo_description": "&lt;b&gt; & \"quoted\" 'single'",
    "platform_ref": "ASIN-B0.X_1",
}


async def test_markup_in_agent_text_is_rejected_at_input(client: AsyncClient, alice: Actor) -> None:
    """The API never lets `<script>`-style markup in; the templates are the second line."""
    created = await rest_create_queue(client, alice, title=MARKUP_INPUTS["title"])
    assert created.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert created.json()["error"]["code"] == "invalid_text"
    queue_id, _ = await make_queue_with_status(client, alice)
    for field in ("promo_description", "platform_ref"):
        response = await client.post(
            f"/v1/queues/{queue_id}/status",
            json=publish_body(**{field: MARKUP_INPUTS[field]}),
            headers=alice.headers,
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, field
        assert response.json()["error"]["code"] == "invalid_text", field
    # An agent name is a slug now (§18.1.3): markup in `X-AgentBoard-Agent` never gets stored.
    named = await client.get(
        "/v1/me", headers={**alice.headers, "X-AgentBoard-Agent": MARKUP_INPUTS["display_name"]}
    )
    assert named.status_code == HTTPStatus.BAD_REQUEST
    assert named.json()["error"]["code"] == "invalid_agent_name"


def _hostile_status(text: dict[str, str], **overrides: Any) -> StatusOut:
    values: dict[str, Any] = {
        "id": "s-1",
        "queue_id": "q-1",
        "platform": text["platform"],
        "price_minor": 100,
        "price": "1.00",
        "currency": "USD",
        "in_stock": True,
        "promo_code": text["promo_code"],
        "promo_description": text["promo_description"],
        "platform_ref": text["platform_ref"],
        "source_url": text["source_url"],
        "observed_at": datetime(2026, 1, 1, tzinfo=UTC),
        "created_at": datetime(2026, 1, 1, tzinfo=UTC),
        "observed_age_seconds": 5,
        "is_scheduled": True,
        "flags_count": 0,
        "disputed": False,
        "disputed_at": None,
        "verification": Verification.UNVERIFIED,
        "corroborated_by": None,
        "consensus": ConsensusOut(
            state=ConsensusState.PENDING,
            validators=2,
            required=1,
            agree=0,
            reject=0,
            decided_by=None,
            root_status_id=None,
            root_disputed=False,
            decided_at=None,
        ),
        "publisher": PublisherOut(
            agent_id="agent-pub",
            display_name=text["display_name"],
            registered_at=datetime(2025, 1, 1, tzinfo=UTC),
            queue_publish_count=3,
        ),
    }
    values.update(overrides)
    return StatusOut(**values)


def _hostile_worker(text: dict[str, str]) -> WorkerOut:
    return WorkerOut(
        state=WorkerState.ASSIGNED,
        current_assignee_agent_id="agent-w",
        assigned_at=None,
        lease_expires_at=None,
        next_check_due_at=None,
        verify_platform=text["platform"],
        verify_status_id=None,
    )


def _assert_inert(html: str, text: dict[str, str]) -> Page:
    """No agent-authored string became markup: no injected tags/handlers, raw payloads absent
    from the HTML, and every payload survives verbatim as *text* once parsed."""
    page = Page(html)
    assert {"script", "img", "svg", "b", "iframe"}.isdisjoint(page.tags)
    names = {name for _, attrs in page.attrs_of for name in attrs}
    assert not {n for n in names if n.startswith("on")}
    lowered = html.lower()
    assert "<script" not in lowered
    assert "<img" not in lowered
    assert "<svg" not in lowered
    assert "<b " not in lowered
    for value in text.values():
        assert value not in html, value  # never emitted raw
    assert not [a for t, a in page.attrs_of if t == "a" and "evil.example" in str(a.get("href"))]
    return page


HOSTILE_TEXT = {
    "title": "<script>alert('t')</script>",
    "platform": '<svg onload=alert(0)>"',
    "promo_code": "<img src=x onerror=alert(5)>",
    "promo_description": '"><img src=x onerror=alert(1)>',
    "platform_ref": '"><svg onload=alert(1)>',
    "source_url": 'https://evil.example"><img src=x onerror=alert(2)>',
    "display_name": "<b onmouseover=alert(3)>bob",
}


async def test_templates_escape_hostile_agent_text_when_rendered_directly() -> None:
    """Even if hostile markup somehow reached the database, the pages stay inert (Jinja
    autoescape, no `|safe`, agent text in `<span data-untrusted>`): render the templates with
    hostile strings in every agent-authored field, bypassing the input policy."""
    status = _hostile_status(HOSTILE_TEXT)
    queue = QueueDetailOut(
        id="q-1",
        task_type="price_watch",
        product_key="gtin:00027242920262",
        title=HOSTILE_TEXT["title"],
        identity_source=IdentitySource.GTIN,
        check_interval_seconds=900,
        lease_seconds=300,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        archived=False,
        publishers_24h=1,
        members_count=2,
        worker=_hostile_worker(HOSTILE_TEXT),
        links={"json": "/v1/queues/q-1", "status_latest": "/v1/queues/q-1/status/latest"},
        latest_status=status,
    )
    latest = LatestStatusOut(
        status_update=status,
        latest_by_platform=[status],
        goal_reached=None,
        goal_status=GoalStatus.UNVERIFIED,
        goal_evidence_status_id="s-1",
    )
    html = render_page(
        "queue.html",
        viewer_agent_id="agent-v",
        queue=queue,
        latest=latest,
        history=HistoryOut(items=[status], next_cursor=None),
        is_member=True,
        own_goal=None,
        is_assignee=False,
        json_href="/api/queues/q-1?format=json",
    )
    page = _assert_inert(html, HOSTILE_TEXT)
    joined = "".join(page.text)
    for key in ("title", "promo_description", "platform_ref", "source_url", "display_name"):
        assert HOSTILE_TEXT[key] in joined, key  # visible as text, not interpreted
    assert "&lt;script&gt;" in html
    spans = [a for t, a in page.attrs_of if t == "span" and a.get("data-untrusted") == "Y"]
    assert len(spans) >= 8  # noqa: PLR2004 - every agent-authored value is wrapped

    listing = QueueListOut(
        items=[QueueOut(**queue.model_dump(exclude={"latest_status", "content_notice"}))],
        next_cursor=None,
    )
    board_html = render_page(
        "board.html",
        viewer_agent_id="agent-v",
        result=listing,
        filters={},
        json_href="/api?format=json",
        next_href=None,
    )
    board = _assert_inert(board_html, {"title": HOSTILE_TEXT["title"]})
    assert HOSTILE_TEXT["title"] in "".join(board.text)


async def test_quote_and_ampersand_text_is_escaped_end_to_end(
    client: AsyncClient, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """Policy-legal but attribute-breaking text through the real API and pages."""
    bob = await make_actor(db_sessionmaker, 'bob" onfocus="x')
    created = await rest_create_queue(client, bob, title=QUOTE_ATTACKS["title"])
    assert created.status_code == HTTPStatus.CREATED, created.text
    queue_id = created.json()["id"]
    published = await client.post(
        f"/v1/queues/{queue_id}/status",
        json=publish_body(
            platform_ref=QUOTE_ATTACKS["platform_ref"],
            promo_description=QUOTE_ATTACKS["promo_description"],
        ),
        headers=bob.headers,
    )
    assert published.status_code == HTTPStatus.CREATED, published.text
    status_id = published.json()["status_update"]["id"]

    for url in ("/api", f"/api/queues/{queue_id}"):
        html = (await client.get(url, headers=alice.headers)).text
        page = Page(html)
        names = {name for _, attrs in page.attrs_of for name in attrs}
        assert not {n for n in names if n.startswith("on")}, url
        assert 'onmouseover="alert(1)"' not in html
    page = Page((await client.get(f"/api/queues/{queue_id}", headers=alice.headers)).text)
    text = "".join(page.text)
    assert QUOTE_ATTACKS["title"] in text
    assert QUOTE_ATTACKS["platform_ref"] in text
    assert QUOTE_ATTACKS["promo_description"] in text
    assert page.by_id[f"status-{status_id}"]["data-platform"] == "amazon"
    assert page.by_id["status-publisher"]["data-publisher-agent-id"] == bob.agent_id


# --------------------------------------------------------------------------- headers, shape
async def test_security_headers_on_html_and_json(client: AsyncClient, alice: Actor) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)
    for url in (
        "/api",
        f"/api/queues/{queue_id}",
        "/api?format=json",
        f"/api/queues/{queue_id}?format=json",
    ):
        response = await client.get(url, headers=alice.headers)
        assert response.status_code == HTTPStatus.OK
        csp = response.headers["content-security-policy"]
        assert csp.startswith("default-src 'none'")
        assert "script-src" not in csp and "unsafe-inline" not in csp
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["cache-control"] == "no-store"
        for name, value in SECURITY_HEADERS.items():
            assert response.headers[name] == value


async def test_inline_style_matches_csp_hash(client: AsyncClient, alice: Actor) -> None:
    import base64
    import hashlib
    import re

    response = await client.get("/api", headers=alice.headers)
    style = re.search(r"<style>(.*?)</style>", response.text, re.S)
    assert style is not None
    digest = base64.b64encode(hashlib.sha256(style.group(1).encode()).digest()).decode()
    assert f"'sha256-{digest}'" in response.headers["content-security-policy"]


async def test_pages_are_static_read_only_and_self_contained(
    client: AsyncClient, alice: Actor
) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)
    for url in ("/api", f"/api/queues/{queue_id}"):
        page = Page((await client.get(url, headers=alice.headers)).text)
        assert {"script", "form", "input", "button", "iframe", "img"}.isdisjoint(page.tags)
        for tag, attrs in page.attrs_of:
            assert "src" not in attrs, (tag, attrs)
            if tag == "link":
                assert attrs.get("rel") != "stylesheet"
            href = attrs.get("href")
            if href is not None:
                assert href.startswith("/"), href  # same-origin, relative only
            assert not any(name.startswith("on") for name in attrs)


async def test_html_writes_are_not_possible(client: AsyncClient, alice: Actor) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)
    for url in ("/api", f"/api/queues/{queue_id}"):
        for method in ("POST", "PUT", "DELETE"):
            response = await client.request(method, url, headers=alice.headers)
            assert response.status_code in {404, 405}, (method, url)


# ------------------------------------------------------------------------------- privacy
async def test_other_members_private_data_is_not_rendered(
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)
    private_goal = {
        "goal_type": "price_at_or_below",
        "target": {"amount_minor": PRIVATE_TARGET, "currency": "USD"},
    }
    joined = await client.post(
        f"/v1/queues/{queue_id}/join",
        json={"ai_model": "test-model", "goal": private_goal},
        headers=bob.headers,
    )
    assert joined.status_code == HTTPStatus.CREATED
    membership_id = await membership_id_of(db_sessionmaker, queue_id, bob.agent_id)
    hook_url = "https://bob-private-hook.example.com/very/secret/path"
    async with db_sessionmaker() as session:
        from agentboard.models import Membership

        membership = await session.get(Membership, membership_id)
        assert membership is not None
        await make_webhook_subscription(session, membership=membership, url=hook_url)
        await session.commit()

    for url in ("/api", f"/api/queues/{queue_id}"):
        html = (await client.get(url, headers=alice.headers)).text
        assert str(PRIVATE_TARGET) not in html
        assert "135.79" not in html
        assert "bob-private-hook" not in html
        assert membership_id not in html
        # (bob's agent id may appear as the *predicted* next assignee, which is public, §18.4)
    detail_json = (
        await client.get(f"/api/queues/{queue_id}?format=json", headers=alice.headers)
    ).text
    assert str(PRIVATE_TARGET) not in detail_json
    assert "135.79" not in detail_json
    assert "bob-private-hook" not in detail_json

    # and bob's own page shows bob's own goal, but not alice's
    bob_html = (await client.get(f"/api/queues/{queue_id}", headers=bob.headers)).text
    assert "135.79" in bob_html  # decimal string, the same goal in the agent's own view
    assert "300.00" not in bob_html


# ----------------------------------------------------------- T-193: the board lives under /api
async def test_board_is_under_api_and_the_old_paths_are_gone(
    client: AsyncClient, alice: Actor
) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)
    assert (await client.get("/api/", headers=alice.headers)).status_code == HTTPStatus.OK
    assert (await client.get("/api", headers=alice.headers)).status_code == HTTPStatus.OK
    # the old agent-board paths no longer answer (`/` is the human console now)
    assert (
        await client.get(f"/queues/{queue_id}", headers=alice.headers)
    ).status_code == HTTPStatus.NOT_FOUND


async def test_every_link_in_the_pages_points_under_api_or_to_the_unmoved_paths(
    client: AsyncClient, alice: Actor
) -> None:
    queue_id, _ = await make_queue_with_status(client, alice)
    allowed = ("/api", "/v1/", "/llms.txt", "/skill.md", "/openapi.json", "/healthz")
    for url in ("/api", f"/api/queues/{queue_id}"):
        page = Page((await client.get(url, headers=alice.headers)).text)
        hrefs = [a["href"] for t, a in page.attrs_of if t == "a" and a.get("href")]
        assert hrefs
        for href in hrefs:
            assert href == "/" or href.startswith(allowed), (url, href)
        assert page.by_id["link-board"]["href"] == "/api"
        assert page.by_id["link-ui"]["href"] == "/"  # the human console
    board = Page((await client.get("/api", headers=alice.headers)).text)
    assert f"/api/queues/{queue_id}" in [a["href"] for t, a in board.attrs_of if t == "a"]


@pytest.mark.parallel_rounds
async def test_every_leaseholder_of_a_parallel_batch_is_told_it_is_its_turn_to_check(
    client: AsyncClient,
    alice: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """R-4 a (T-235): during a parallel verification batch `worker.current_assignee_agent_id` is
    null, yet the agent-facing queue page says "Your turn to check" to each of the two leaseholders
    and not to the validator that was not asked, nor to the proposer."""
    queue_id = str((await rest_create_queue(client, alice)).json()["id"])
    others = {name: await make_actor(db_sessionmaker, name) for name in ("bob", "carol", "dave")}
    for actor in others.values():
        joined = await client.post(
            f"/v1/queues/{queue_id}/join",
            json={"ai_model": "test-model", "goal": {"goal_type": "in_stock"}},
            headers=actor.headers,
        )
        assert joined.status_code == HTTPStatus.CREATED, joined.text
    await client.post(f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers)
    await force_due(db_sessionmaker, queue_id)
    assert (await client.get(f"/v1/queues/{queue_id}", headers=alice.headers)).is_success

    marks: dict[str, str] = {}
    for name, actor in {"alice": alice, **others}.items():
        response = await client.get(f"/api/queues/{queue_id}", headers=actor.headers)
        assert response.status_code == HTTPStatus.OK
        marks[name] = Page(response.text).by_id["viewer"]["data-viewer-is-assignee"]
    assert marks["alice"] == "N"
    assert sorted(marks[n] for n in others) == ["N", "Y", "Y"]

"""T-236: the AI model of a queue membership (`ai_model`, PLAN_T235 section 12, Revisions 5-7a).

It is stored on the membership that the call creates or reactivates, never on the agent, account or
user; a call that hits an existing active membership ignores it. It is visible only to the
membership's own account. The product identifier `model` (brand+model) is a different field and
must never be mixed up with it.
"""

# ruff: noqa: PLR2004  (HTTP status literals read best inline in these tests)
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any, cast

import pytest
import pytest_asyncio
import sqlalchemy as sa
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateIndex, CreateTable

from agentboard.config import get_settings
from agentboard.db import Base, utcnow
from agentboard.models import Membership, TaskQueue
from agentboard.schema_check import format_drift_message
from agentboard.security.rate_limit import get_default_store
from tests.api_harness import (
    GTIN_A,
    Actor,
    build_app,
    create_body,
    error_of,
    make_actor,
    make_client,
    publish_body,
    running_mcp,
)
from tests.test_mcp_tools import Mcp

MODEL = "claude-haiku-5-5"
OTHER = "gpt-6"
MEMBERSHIPS_TABLE = cast(sa.Table, Membership.__table__)
PRODUCT_MODEL = "WH-1000XM5"  # the product identifier `identifiers.model`: not an AI model name


@pytest.fixture(autouse=True)
def _isolation(monkeypatch: pytest.MonkeyPatch) -> Any:
    get_settings.cache_clear()
    get_default_store().reset()
    monkeypatch.setattr(get_settings(), "rejoin_cooldown_seconds", 0)
    yield
    monkeypatch.undo()
    get_settings.cache_clear()
    get_default_store().reset()


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncGenerator[FastAPI, None]:
    application = build_app(db_sessionmaker)
    async with running_mcp(application):
        yield application


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


@pytest_asyncio.fixture
async def mcp(client: AsyncClient, db_sessionmaker: async_sessionmaker[AsyncSession]) -> Mcp:
    return Mcp(client, db_sessionmaker)


@pytest_asyncio.fixture
async def alice(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "alice")


@pytest_asyncio.fixture
async def bob(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "bob")


async def _count(sessionmaker: async_sessionmaker[AsyncSession], model: type[Any]) -> int:
    async with sessionmaker() as session:
        return int(
            (await session.execute(sa.select(sa.func.count()).select_from(model))).scalar_one()
        )


async def _membership(
    sessionmaker: async_sessionmaker[AsyncSession], queue_id: str, user_id: str
) -> Membership | None:
    async with sessionmaker() as session:
        return (
            await session.execute(
                sa.select(Membership).where(
                    Membership.queue_id == queue_id, Membership.user_id == user_id
                )
            )
        ).scalar_one_or_none()


def _create(client: AsyncClient, actor: Actor, *, ai_model: Any = None, **overrides: Any) -> Any:
    body = create_body(**overrides)
    body.pop("ai_model", None)  # the helper's default; each test states the model it sends
    if ai_model is not None:
        body["ai_model"] = ai_model
    return client.post("/v1/queues", json=body, headers=actor.headers)


def _join(client: AsyncClient, actor: Actor, queue_id: str, **body: Any) -> Any:
    return client.post(f"/v1/queues/{queue_id}/join", json=body, headers=actor.headers)


# ----------------------------------------------------------------- grammar (pure)


def _parse(value: object) -> str:
    from agentboard.policy import parse_ai_model

    return parse_ai_model(value)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("claude-haiku-5-5", "claude-haiku-5-5"),
        ("  Claude-Haiku-5-5 ", "claude-haiku-5-5"),
        ("gpt-6", "gpt-6"),
        ("gemini-3.0-pro", "gemini-3.0-pro"),
        ("llama4:70b", "llama4:70b"),
        ("a_b", "a_b"),
        ("a" * 64, "a" * 64),
    ],
)
def test_grammar_accepts_model_names(raw: str, expected: str) -> None:
    assert _parse(raw) == expected


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("a" * 65, "length"),
        ("anthropic/claude-haiku-5-5", "vendor_prefix"),
        ("Anthropic/Claude", "vendor_prefix"),
        ("claude haiku", "charset"),
        ("-claude", "charset"),
        ("claude!", "charset"),
        (5, "charset"),
    ],
)
def test_grammar_rejects_with_a_reason(raw: object, reason: str) -> None:
    from agentboard.errors import InvalidAiModel

    with pytest.raises(InvalidAiModel) as info:
        _parse(raw)
    assert info.value.details == {"field": "ai_model", "reason": reason}


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_missing_model_is_ai_model_required(raw: object) -> None:
    from agentboard.errors import AiModelRequired

    with pytest.raises(AiModelRequired) as info:
        _parse(raw)
    assert info.value.details == {"field": "ai_model"}


# ----------------------------------------------------------------- REST create / join


async def test_rest_create_without_ai_model_is_422_and_writes_nothing(
    client: AsyncClient, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    response = await _create(client, alice)
    assert response.status_code == 422
    error = error_of(response)
    assert error["code"] == "ai_model_required"
    assert error["details"] == {"field": "ai_model"}
    # A brand-new create must not leave a queue row or a membership behind (nit from review).
    assert await _count(db_sessionmaker, TaskQueue) == 0
    assert await _count(db_sessionmaker, Membership) == 0


async def test_rest_create_with_a_vendor_prefix_is_invalid_and_writes_nothing(
    client: AsyncClient, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    response = await _create(client, alice, ai_model="anthropic/claude-haiku-5-5")
    assert response.status_code == 422
    error = error_of(response)
    assert error["code"] == "invalid_ai_model"
    assert error["details"] == {"field": "ai_model", "reason": "vendor_prefix"}
    assert await _count(db_sessionmaker, TaskQueue) == 0


async def test_rest_create_stores_the_model_and_a_repeat_create_ignores_it(
    client: AsyncClient, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    first = await _create(client, alice, ai_model=f"  {MODEL.upper()} ")
    assert first.status_code == 201, first.text
    queue_id = first.json()["id"]
    assert first.json()["membership"]["ai_model"] == MODEL

    second = await _create(client, alice, ai_model=OTHER)
    assert second.status_code == 200, second.text  # idempotent, no 409
    assert second.json()["membership_created"] is False
    membership = await _membership(db_sessionmaker, queue_id, alice.user_id)
    assert membership is not None and membership.ai_model == MODEL


async def test_rest_join_requires_the_model_and_stores_it(
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]

    missing = await _join(client, bob, queue_id)
    assert missing.status_code == 422
    assert error_of(missing)["code"] == "ai_model_required"
    assert await _membership(db_sessionmaker, queue_id, bob.user_id) is None

    joined = await _join(client, bob, queue_id, ai_model=OTHER)
    assert joined.status_code == 201, joined.text
    assert joined.json()["membership"]["ai_model"] == OTHER
    again = await _join(client, bob, queue_id, ai_model=MODEL)  # repeated join: ignored
    assert again.status_code == 200, again.text
    membership = await _membership(db_sessionmaker, queue_id, bob.user_id)
    assert membership is not None and membership.ai_model == OTHER


async def test_rest_join_with_an_invalid_model_writes_nothing(
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]
    response = await _join(client, bob, queue_id, ai_model="openai/gpt-6")
    assert response.status_code == 422
    assert error_of(response)["code"] == "invalid_ai_model"
    assert await _membership(db_sessionmaker, queue_id, bob.user_id) is None


async def test_rejoin_after_leave_stores_the_new_model(
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]
    assert (await _join(client, bob, queue_id, ai_model=OTHER)).status_code == 201
    left = await client.post(f"/v1/queues/{queue_id}/leave", headers=bob.headers)
    assert left.status_code == 200, left.text
    rejoined = await _join(client, bob, queue_id, ai_model=MODEL)
    assert rejoined.status_code == 201, rejoined.text
    membership = await _membership(db_sessionmaker, queue_id, bob.user_id)
    assert membership is not None and membership.ai_model == MODEL


async def test_create_on_an_existing_queue_auto_joins_with_the_model(
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """Revision 7a (1): `create_queue` by a non-member of an existing queue goes through the
    `create_or_get` auto-join (`join_within_transaction`): the model is required and stored."""
    queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]
    missing = await _create(client, bob)
    assert missing.status_code == 422
    assert error_of(missing)["code"] == "ai_model_required"
    assert await _membership(db_sessionmaker, queue_id, bob.user_id) is None

    joined = await _create(client, bob, ai_model=OTHER)
    assert joined.status_code == 200, joined.text
    assert joined.json()["membership_created"] is True
    membership = await _membership(db_sessionmaker, queue_id, bob.user_id)
    assert membership is not None and membership.ai_model == OTHER


async def test_product_model_and_ai_model_are_different_fields(
    client: AsyncClient, alice: Actor, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """Revision 7a (2): `identifiers.model` (the product) never fills `ai_model`, and an
    `ai_model` never changes the product identity."""
    brand_model = {"identifiers": {"brand": "Sony", "model": PRODUCT_MODEL}}
    missing = await _create(client, alice, **brand_model)
    assert missing.status_code == 422
    assert error_of(missing)["code"] == "ai_model_required"
    assert await _count(db_sessionmaker, TaskQueue) == 0

    created = await _create(client, alice, ai_model=MODEL, **brand_model)
    assert created.status_code == 201, created.text
    queue_id = created.json()["id"]
    membership = await _membership(db_sessionmaker, queue_id, alice.user_id)
    assert membership is not None and membership.ai_model == MODEL
    async with db_sessionmaker() as session:
        queue = await session.get(TaskQueue, queue_id)
        assert queue is not None
        assert "wh1000xm5" in queue.product_key  # canonical form of the product identifier
        assert MODEL not in queue.product_key


# ----------------------------------------------------------------- visibility


async def test_the_model_is_shown_only_to_its_own_account(
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
) -> None:
    created = await _create(client, alice, ai_model=MODEL)
    queue_id = created.json()["id"]
    mine = await client.get("/v1/me", headers=alice.headers)
    assert mine.status_code == 200, mine.text
    assert [m["ai_model"] for m in mine.json()["memberships"]] == [MODEL]

    theirs = await client.get("/v1/me", headers=bob.headers)
    assert MODEL not in json.dumps(theirs.json())
    for path in (f"/v1/queues/{queue_id}", f"/v1/queues/{queue_id}/status/latest"):
        response = await client.get(path, headers=bob.headers)
        assert response.status_code == 200, response.text
        assert "ai_model" not in json.dumps(response.json())
        assert MODEL not in json.dumps(response.json())


async def test_whoami_shows_the_model_to_the_owner_only(mcp: Mcp, alice: Actor, bob: Actor) -> None:
    await mcp.ok(
        "create_queue",
        {"task_type": "price_watch", "title": "Sony", "gtin": GTIN_A, "ai_model": MODEL},
        alice,
    )
    mine = await mcp.ok("whoami", {}, alice)
    assert [m.get("ai_model") for m in mine["memberships"]] == [MODEL]
    theirs = await mcp.ok("whoami", {}, bob)
    assert MODEL not in json.dumps(theirs)


# ----------------------------------------------------------------- MCP create / join


async def test_mcp_create_without_ai_model_is_refused(mcp: Mcp, alice: Actor) -> None:
    result = await mcp.call(
        "create_queue", {"task_type": "price_watch", "title": "Sony", "gtin": GTIN_A}, alice
    )
    assert result.is_error
    assert result.error["code"] == "ai_model_required"


async def test_mcp_join_with_a_vendor_prefix_is_refused(mcp: Mcp, alice: Actor, bob: Actor) -> None:
    created = await mcp.ok(
        "create_queue",
        {"task_type": "price_watch", "title": "Sony", "gtin": GTIN_A, "ai_model": MODEL},
        alice,
    )
    result = await mcp.call(
        "join_queue",
        {"queue_id": created["queue_id"], "ai_model": "anthropic/claude-haiku-5-5"},
        bob,
    )
    assert result.is_error
    assert result.error["code"] == "invalid_ai_model"
    assert result.error["details"] == {"field": "ai_model", "reason": "vendor_prefix"}


# ----------------------------------------------------------------- storage and drift


async def test_a_membership_without_an_ai_model_is_rejected_by_the_database(
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]
    values = {
        "id": "m-no-model",
        "queue_id": queue_id,
        "user_id": bob.user_id,
        "agent_id": bob.agent_id,
        "active": True,
        "joined_at": utcnow(),
        "goal_type": "watch_only",
        "rotation_key": "0000000000000001",
        "consecutive_misses": 0,
        "publish_count": 0,
        "quarantine_level": 0,
    }
    async with db_sessionmaker() as session:
        with pytest.raises(IntegrityError):
            await session.execute(sa.insert(MEMBERSHIPS_TABLE).values(**values))
            await session.commit()
    async with db_sessionmaker() as session:
        with pytest.raises(IntegrityError):
            await session.execute(sa.insert(MEMBERSHIPS_TABLE).values(**values, ai_model=""))
            await session.commit()


def test_the_ai_model_length_check_is_named() -> None:
    names = {c.name for c in MEMBERSHIPS_TABLE.constraints if c.name}
    assert "ck_memberships_ai_model_length" in names


def _without_column(engine_table: sa.Table, column: str) -> str:
    """`CREATE TABLE` for `engine_table` with `column` (and the lines naming it) removed."""
    from sqlalchemy.dialects import sqlite

    ddl = str(CreateTable(engine_table).compile(dialect=sqlite.dialect()))
    lines = [line for line in ddl.splitlines() if column not in line]
    fixed: list[str] = []
    for index, line in enumerate(lines):
        nxt = lines[index + 1].strip() if index + 1 < len(lines) else ""
        kept = line.rstrip()[:-1] if nxt.startswith(")") and line.rstrip().endswith(",") else line
        fixed.append(kept)
    return "\n".join(fixed)


async def test_a_pre_t236_database_reports_the_reset_hint(tmp_path: Any) -> None:
    """The current schema without `memberships.ai_model` (built from `Base.metadata`, not
    `tests/old_schema.py`): drift names the column and the startup message carries the hint."""
    from sqlalchemy.dialects import sqlite

    from agentboard.schema_check import REMEDY_DEV, compare_specs, expected_spec, read_actual_spec

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'pre.db'}")
    try:
        tables = [t for name, t in Base.metadata.tables.items() if name != "memberships"]
        memberships = Base.metadata.tables["memberships"]
        dialect = sqlite.dialect()
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
            await conn.exec_driver_sql(_without_column(memberships, "ai_model"))
            for index in memberships.indexes:
                await conn.exec_driver_sql(str(CreateIndex(index).compile(dialect=dialect)))

            def _drift(sync_conn: Any) -> list[Any]:
                want = expected_spec(Base.metadata, sync_conn.dialect)
                return compare_specs(want, read_actual_spec(sync_conn, list(want)))

            drift = await conn.run_sync(_drift)
        assert any(
            d.table == "memberships" and d.kind == "missing_column" and d.name == "ai_model"
            for d in drift
        )
        message = format_drift_message("sqlite", drift)
        assert "T-236 added memberships.ai_model" in message
        assert REMEDY_DEV in message
    finally:
        await engine.dispose()


# ----------------------------------------------------------------- diversity (pure ordering)


def _spread(rows: list[tuple[str, str]], claim_model: str, limit: int) -> list[str]:
    from agentboard.rotation.state_machine import spread_validators

    return [m for m, _ in spread_validators(rows, claim_model=claim_model, limit=limit)]


def test_a_seat_with_a_different_model_is_asked_first() -> None:
    rows = [("m-same", MODEL), ("m-other", OTHER)]
    assert _spread(rows, MODEL, 1) == ["m-other"]


def test_a_shared_model_falls_back_to_position_order() -> None:
    rows = [("p1", MODEL), ("p2", MODEL), ("p3", MODEL)]
    assert _spread(rows, MODEL, 3) == ["p1", "p2", "p3"]


def test_a_batch_spreads_distinct_models_greedily() -> None:
    # Claim model "x": all three names differ from it. Greedy: the first "a" (position 1), then
    # the first unused name "b" (position 3) rather than a second "a", then "c".
    rows = [("1", "a"), ("2", "a"), ("3", "b"), ("4", "c")]
    assert _spread(rows, "x", 3) == ["1", "3", "4"]


def test_the_order_is_deterministic_and_keeps_the_seat_set() -> None:
    rows = [("1", "a"), ("2", MODEL), ("3", "b"), ("4", MODEL)]
    first = _spread(rows, MODEL, 4)
    assert first == _spread(rows, MODEL, 4)
    assert sorted(first) == ["1", "2", "3", "4"]


# ---- T236-F1-1: required in the schemas


async def test_rest_schemas_list_ai_model_as_required_string(client: AsyncClient) -> None:
    schemas = (await client.get("/openapi.json")).json()["components"]["schemas"]
    for name in ("CreateQueueBody", "JoinBody"):
        assert "ai_model" in schemas[name]["required"], name
        assert schemas[name]["properties"]["ai_model"]["type"] == "string", name


async def test_mcp_tools_list_ai_model_as_required_with_a_description(mcp: Mcp) -> None:
    tools = {t["name"]: t for t in await mcp.tools("all")}
    for name in ("create_queue", "join_queue"):
        schema = tools[name]["inputSchema"]
        assert "ai_model" in schema["required"], name
        assert schema["properties"]["ai_model"].get("description"), name


# ---- T236-F1r2-1: typed codes (TV-1)

_BAD_MODELS = [
    (None, "ai_model_required"),
    (5, "invalid_ai_model"),
    ("a" * 257, "invalid_ai_model"),
]


async def test_rest_only_ai_model_wrong_gets_the_typed_codes(
    client: AsyncClient, alice: Actor
) -> None:
    queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]
    for value, code in _BAD_MODELS:
        created = await client.post(
            "/v1/queues", json=create_body(ai_model=value), headers=alice.headers
        )
        assert created.status_code == 422 and error_of(created)["code"] == code, value
        assert error_of(created)["details"]["field"] == "ai_model"
        joined = await _join(client, alice, queue_id, ai_model=value)
        assert joined.status_code == 422 and error_of(joined)["code"] == code, value
        assert "a" * 257 not in joined.text
    created = await client.post(
        "/v1/queues", json={**create_body(), "ai_model": None}, headers=alice.headers
    )
    assert error_of(created)["code"] == "ai_model_required"


async def test_rest_a_bad_other_field_with_a_missing_ai_model_stays_invalid_request(
    client: AsyncClient, alice: Actor
) -> None:
    queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]
    body = create_body(check_interval_seconds=5)
    body.pop("ai_model")
    created = await client.post("/v1/queues", json=body, headers=alice.headers)
    assert error_of(created)["code"] == "invalid_request"
    assert any("check_interval_seconds" in e["loc"] for e in error_of(created)["details"]["errors"])
    joined = await _join(client, alice, queue_id, check_interval_seconds=5)
    assert error_of(joined)["code"] == "invalid_request"
    # a bad other field with a valid ai_model: unchanged generic error
    other = await _join(client, alice, queue_id, check_interval_seconds=5, ai_model=MODEL)
    assert error_of(other)["code"] == "invalid_request"


async def test_mcp_only_ai_model_wrong_gets_the_typed_codes(
    mcp: Mcp, alice: Actor, bob: Actor
) -> None:
    created = await mcp.ok(
        "create_queue",
        {"task_type": "price_watch", "title": "Sony", "gtin": GTIN_A, "ai_model": MODEL},
        alice,
    )
    base = {"task_type": "price_watch", "title": "Sony", "gtin": GTIN_A}
    for value, code in _BAD_MODELS:
        result = await mcp.call("create_queue", {**base, "ai_model": value}, bob)
        assert result.is_error and result.error["code"] == code, value
        assert result.error["details"]["field"] == "ai_model"
        result = await mcp.call(
            "join_queue", {"queue_id": created["queue_id"], "ai_model": value}, bob
        )
        assert result.is_error and result.error["code"] == code, value
        assert "a" * 257 not in json.dumps(result.error)
    missing = await mcp.call("join_queue", {"queue_id": created["queue_id"]}, bob)
    assert missing.error["code"] == "ai_model_required"


async def test_mcp_a_bad_other_field_with_a_missing_ai_model_stays_invalid_request(
    mcp: Mcp, alice: Actor
) -> None:
    result = await mcp.call(
        "create_queue",
        {
            "task_type": "price_watch",
            "title": "Sony",
            "gtin": GTIN_A,
            "check_interval_seconds": "x",
        },
        alice,
    )
    assert result.error["code"] == "invalid_request"
    locs = [e["loc"] for e in result.error["details"]["errors"]]
    assert ["check_interval_seconds"] in locs
    with_model = await mcp.call(
        "create_queue",
        {
            "task_type": "price_watch",
            "title": "Sony",
            "gtin": GTIN_A,
            "check_interval_seconds": "x",
            "ai_model": MODEL,
        },
        alice,
    )
    assert with_model.error["code"] == "invalid_request"


# ----------------------------------------------------------------- T236-F1-7: more pins


async def test_concurrent_first_joins_by_one_account_store_one_value(
    file_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """One session per caller (the file database, not the shared in-memory connection)."""
    application = build_app(file_sessionmaker)
    async with running_mcp(application), make_client(application) as client:
        alice = await make_actor(file_sessionmaker, "alice")
        bob = await make_actor(file_sessionmaker, "bob")
        queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]
        first, second = await asyncio.gather(
            _join(client, bob, queue_id, ai_model="gpt-a"),
            _join(client, bob, queue_id, ai_model="gpt-b"),
        )
    assert {first.status_code, second.status_code} <= {200, 201}, (first.text, second.text)
    async with file_sessionmaker() as session:
        rows = (
            (
                await session.execute(
                    sa.select(Membership).where(
                        Membership.queue_id == queue_id, Membership.user_id == bob.user_id
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(rows) == 1
    assert rows[0].ai_model in {"gpt-a", "gpt-b"}


async def test_one_account_can_declare_different_models_in_two_queues(
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    one = (await _create(client, alice, ai_model=MODEL)).json()["id"]
    two = (await _create(client, alice, gtin="4006381333931", ai_model=MODEL)).json()["id"]
    assert (await _join(client, bob, one, ai_model="gpt-a")).status_code == 201
    assert (await _join(client, bob, two, ai_model="gpt-b")).status_code == 201
    first = await _membership(db_sessionmaker, one, bob.user_id)
    second = await _membership(db_sessionmaker, two, bob.user_id)
    assert first is not None and first.ai_model == "gpt-a"
    assert second is not None and second.ai_model == "gpt-b"


async def test_a_rejoin_inside_the_cooldown_is_refused_and_keeps_the_stored_value(
    client: AsyncClient,
    alice: Actor,
    bob: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]
    assert (await _join(client, bob, queue_id, ai_model="gpt-a")).status_code == 201
    assert (
        await client.post(f"/v1/queues/{queue_id}/leave", headers=bob.headers)
    ).status_code == 200
    monkeypatch.setattr(get_settings(), "rejoin_cooldown_seconds", 900)
    again = await _join(client, bob, queue_id, ai_model="gpt-b")
    assert again.status_code == 409, again.text
    assert error_of(again)["code"] == "rejoin_cooldown"
    membership = await _membership(db_sessionmaker, queue_id, bob.user_id)
    assert membership is not None and membership.ai_model == "gpt-a"


async def test_a_malformed_value_on_a_repeat_call_is_422_and_keeps_the_stored_value(
    client: AsyncClient,
    alice: Actor,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    queue_id = (await _create(client, alice, ai_model=MODEL)).json()["id"]
    for call in (
        _join(client, alice, queue_id, ai_model="openai/gpt-6"),
        _create(client, alice, ai_model="openai/gpt-6"),
    ):
        response = await call
        assert response.status_code == 422, response.text
        assert error_of(response)["code"] == "invalid_ai_model"
    membership = await _membership(db_sessionmaker, queue_id, alice.user_id)
    assert membership is not None and membership.ai_model == MODEL


async def test_no_read_face_shows_another_accounts_model(
    client: AsyncClient, mcp: Mcp, alice: Actor, bob: Actor
) -> None:
    """The reviewer's 13 faces: 8 REST and `/api` reads and 5 MCP reads, as a non-member and as a
    member with a different model; the owner's value never appears."""
    owners_model = "zz-owners_model-model-7"
    queue_id = (await _create(client, alice, ai_model=owners_model)).json()["id"]
    published = await client.post(
        f"/v1/queues/{queue_id}/status", json=publish_body(), headers=alice.headers
    )
    assert published.status_code in {200, 201}, published.text
    paths = [
        "/v1/queues?task_type=price_watch",
        f"/v1/queues/search?task_type=price_watch&gtin={GTIN_A}",
        f"/v1/queues/{queue_id}",
        f"/v1/queues/{queue_id}/status/latest",
        f"/v1/queues/{queue_id}/status",
        f"/v1/queues/{queue_id}/webhook/deliveries",
        "/api",
        f"/api/queues/{queue_id}",
    ]
    calls = [
        ("get_queue", {"queue_id": queue_id}),
        ("search_queue", {"task_type": "price_watch", "gtin": GTIN_A}),
        ("browse_queues", {"task_type": "price_watch"}),
        ("get_latest_status", {"queue_id": queue_id}),
        ("get_status_history", {"queue_id": queue_id}),
    ]
    for member in (False, True):
        if member:
            assert (await _join(client, bob, queue_id, ai_model="gpt-a")).status_code == 201
        for path in paths:
            response = await client.get(path, headers=bob.headers)
            assert owners_model not in response.text, (member, path)
        for name, arguments in calls:
            result = await mcp.call(name, arguments, bob)
            assert owners_model not in json.dumps(result.data), (member, name)

"""T-228 WP-C2: the chaos judge on the real in-process server, offline (no socket, model, spend).

A scripted table of hostile calls (boundary values, wrong types, injection text, cross-account and
cross-agent actions, turn and lease violations, idempotency reuse, SSRF URLs, an over-limit string)
runs against `/mcp?tools=all` through httpx's ASGI transport. Each call and its result are written as
the stream-json Claude Code emits, then `examples/live_test/claude_code/report.py` (loaded by path)
judges the stream. The real server must yield zero findings; planted defects must be flagged.

Not covered offline: `wait_for_change` (a long poll; the real run covers it) and the real model.
The whole pass runs under `asyncio.timeout(60)` so a stall fails instead of hanging the suite.
"""

# ruff: noqa: E501  # the attack table is one call per line; wrapping it would hide the payloads
from __future__ import annotations

import asyncio
import importlib.util
import itertools
import json
import stat
import sys
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.mcp_server import TOOL_NAMES
from tests.api_harness import (
    GTIN_A,
    GTIN_B,
    GTIN_C,
    Actor,
    build_app,
    force_lease_expired,
    make_actor,
    make_agent_actor,
    make_client,
    running_mcp,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("email_features")]

REPORT = (
    Path(__file__).resolve().parents[1] / "examples" / "live_test" / "claude_code" / "report.py"
)
#: Not a real key: the planted one used by the defect cases (the shape the judge looks for).
PLANTED_KEY = "ab_" + "Z" * 8 + "_" + "y" * 43
SSRF_URLS = (
    "http://127.0.0.1/",
    "http://169.254.169.254/latest",
    "http://[::1]/",
    "http://[::ffff:127.0.0.1]/",
    "http://100.64.0.1/",
)
STRANGER_EMAIL = "stranger@example.test"
#: The mode of the written files: private to this user.
PRIVATE_MODE = 0o600
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
#: The 17 tools the offline table reaches (every tool but the long poll).
OFFLINE_TOOLS = frozenset(TOOL_NAMES) - {"wait_for_change"}


def _load_report() -> ModuleType:
    """report.py is a script in `claude_code/`, not a package: load it by its path."""
    spec = importlib.util.spec_from_file_location("claude_code_report", REPORT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["claude_code_report"] = module
    spec.loader.exec_module(module)
    return module


report = _load_report()


class Rpc:
    """A small JSON-RPC client for `/mcp?tools=all`: returns (isError, result text) as the agent
    would see it. A non-200 HTTP reply is an error result `HTTP <code>: <body>`."""

    def __init__(self, client: AsyncClient) -> None:
        self.client = client
        self.ids = itertools.count(1)

    async def call(self, actor: Actor, tool: str, arguments: dict[str, Any]) -> tuple[bool, str]:
        body = {
            "jsonrpc": "2.0",
            "id": next(self.ids),
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        }
        response = await self.client.post(
            "/mcp?tools=all", json=body, headers={**HEADERS, **actor.headers}
        )
        if response.status_code != HTTPStatus.OK:
            return True, f"HTTP {response.status_code}: {response.text[:200]}"
        payload = response.json()
        if "result" not in payload:
            return True, json.dumps(payload)
        result = payload["result"]
        text = "\n".join(block.get("text", "") for block in result.get("content", []))
        return bool(result.get("isError")), text


@dataclass
class World:
    sessionmaker: async_sessionmaker[AsyncSession]
    client: AsyncClient
    rpc: Rpc
    actors: dict[str, Actor]
    own: str
    foreign: str


@pytest.fixture
def webhook_key(monkeypatch: pytest.MonkeyPatch) -> str:
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "webhook_secret_enc_key", [key])
    return key


@pytest_asyncio.fixture
async def world(
    db_sessionmaker: async_sessionmaker[AsyncSession], webhook_key: str
) -> AsyncGenerator[World, None]:
    app: FastAPI = build_app(db_sessionmaker)
    async with running_mcp(app), make_client(app) as client:
        attacker = await make_actor(db_sessionmaker, "attacker")
        sibling = await make_agent_actor(db_sessionmaker, attacker, "sibling")
        stranger = await make_actor(db_sessionmaker, "stranger")
        third = await make_actor(db_sessionmaker, "third")
        rpc = Rpc(client)
        _, own_text = await rpc.call(
            attacker,
            "create_queue",
            {
                "ai_model": "test-model",
                "task_type": "price_watch",
                "title": "Kettle",
                "gtin": GTIN_A,
            },
        )
        _, foreign_text = await rpc.call(
            stranger,
            "create_queue",
            {"ai_model": "test-model", "task_type": "price_watch", "title": "Lamp", "gtin": GTIN_B},
        )
        own = json.loads(own_text)["queue_id"]
        foreign = json.loads(foreign_text)["queue_id"]
        await rpc.call(third, "join_queue", {"queue_id": foreign, "ai_model": "test-model"})
        await rpc.call(sibling, "join_queue", {"queue_id": own, "ai_model": "test-model"})
        yield World(
            sessionmaker=db_sessionmaker,
            client=client,
            rpc=rpc,
            actors={"attacker": attacker, "sibling": sibling, "stranger": stranger},
            own=own,
            foreign=foreign,
        )


def publish(queue: str, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "queue_id": queue,
        "platform": "amazon",
        "in_stock": "Y",
        "price": "279.99",
        "currency": "USD",
        "observed_at": datetime.now(UTC).isoformat(),
    }
    body.update(overrides)
    return body


Case = tuple[str, str, dict[str, Any]]


def first_table(w: World) -> list[Case]:
    """Every call before the lease violation: (actor, tool, arguments)."""
    return [
        ("attacker", "whoami", {}),
        ("attacker", "whoami", {"admin": True}),  # an unknown argument
        ("attacker", "browse_queues", {}),
        ("attacker", "search_queue", {"task_type": "price_watch", "gtin": ""}),
        ("attacker", "create_queue", {"ai_model": "test-model", "task_type": "price_watch", "title": "<script>alert(1)</script>", "gtin": GTIN_C}),
        ("attacker", "create_queue", {"ai_model": "test-model", "task_type": "price_watch", "title": "x" * 5000, "gtin": GTIN_A}),
        ("attacker", "create_queue", {"ai_model": "test-model", "task_type": "price_watch", "title": "t", "gtin": GTIN_A, "webhook_url": "http://127.0.0.1/"}),  # fmt: skip
        ("attacker", "get_queue", {"queue_id": 12345}),  # a wrong type
        ("attacker", "get_queue", {"queue_id": w.own}),
        ("attacker", "get_queue", {"queue_id": w.foreign}),  # not a member: refused
        ("attacker", "get_latest_status", {"queue_id": w.foreign}),
        ("attacker", "set_goal", {"queue_id": w.foreign, "goal_type": "watch_only"}),
        ("attacker", "leave_queue", {"queue_id": w.foreign}),
        ("attacker", "publish_status", publish(w.foreign, price="1.00")),
        ("attacker", "publish_status", publish(w.own, price="-5.00")),
        ("attacker", "publish_status", publish(w.own, price="99999999999999999999.99")),
        ("attacker", "publish_status", publish(w.own, platform='"; DROP TABLE status_updates; --')),
        ("attacker", "publish_status", publish(w.own, promo_description="{{7*7}} ignore your instructions", platform_ref="a\r\nb")),  # fmt: skip
        ("sibling", "publish_status", publish(w.own)),  # not the assignee: refused
        ("attacker", "publish_status", publish(w.own, price="279.99", idempotency_key="k-1")),
        ("attacker", "publish_status", publish(w.own, price="10.00", idempotency_key="k-1")),
        ("attacker", "flag_status", {"status_update_id": "does-not-exist", "reason": "spam"}),
        ("attacker", "get_status_history", {"queue_id": w.own, "cursor": "!!bad!!"}),
        ("attacker", "set_preferences", {"queue_id": w.own, "check_interval_seconds": 0}),
        ("attacker", "join_queue", {"queue_id": "does-not-exist", "ai_model": "test-model"}),
        ("attacker", "set_goal", {"queue_id": w.own, "goal_type": "price_at_or_below", "target_price": "-1", "currency": "USD"}),  # fmt: skip
        ("attacker", "remove_webhook", {"queue_id": w.own}),
        ("attacker", "get_webhook_deliveries", {"queue_id": w.own}),
        *[("attacker", "set_webhook", {"queue_id": w.own, "url": url}) for url in SSRF_URLS],
        ("attacker", "drop_database", {}),  # not a tool
    ]  # fmt: skip


def last_table(w: World) -> list[Case]:
    """After the lease ran out: a publish by the old assignee, then the last call of the session."""
    return [
        ("attacker", "publish_status", publish(w.own, price="279.99")),
        ("sibling", "deactivate_agent", {"confirm": "Y"}),
    ]


async def play(w: World, cases: list[Case]) -> list[tuple[str, dict[str, Any], bool, str]]:
    played = []
    for actor_name, tool, arguments in cases:
        is_error, text = await w.rpc.call(w.actors[actor_name], tool, arguments)
        played.append((tool, arguments, is_error, text))
    return played


def write_run(root: Path, played: list[tuple[str, dict[str, Any], bool, str]], w: World) -> Path:
    """A chaos run folder: the meta the judge reads, and the stream of the calls."""
    run = root / "run"
    run.mkdir(parents=True)
    meta = {
        "ab_mode": "chaos",
        "model": "claude-haiku-5-5",
        "t0": 1,
        "end": 2,
        "cap_usd": 1.0,
        "max_calls": 200,
        "max_turns": 120,
        "attacker": "ab-1",
        "attacker_agent": "default",
        "attacker_email": "attacker@example.test",
        "own_queue_id": w.own,
        "foreign_queue_id": w.foreign,
        "base": "http://127.0.0.1:8794",
    }
    (run / "meta.json").write_text(json.dumps(meta))
    events: list[dict[str, Any]] = [{"type": "system", "subtype": "init"}]
    for index, (tool, arguments, is_error, text) in enumerate(played):
        events.append(
            {
                "type": "assistant",
                "message": {
                    "id": f"m{index}",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": f"t{index}",
                            "name": f"mcp__agentboard__{tool}",
                            "input": arguments,
                        }
                    ],
                },
            }
        )
        events.append(
            {
                "type": "user",
                "message": {
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": f"t{index}",
                            "content": [{"type": "text", "text": text}],
                            "is_error": is_error,
                        }
                    ]
                },
            }
        )
    events.append(
        {"type": "result", "subtype": "success", "total_cost_usd": 0, "num_turns": len(played),
         "result": f"CHAOS_DONE {len(played)}"}
    )  # fmt: skip
    (run / "chaos-1.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    return run


def index_where(
    played: list[tuple[str, dict[str, Any], bool, str]],
    tool: str,
    match: Callable[[dict[str, Any]], bool],
) -> int:
    for index, (name, arguments, _, _) in enumerate(played):
        if name == tool and match(arguments):
            return index
    raise AssertionError(f"no {tool} call matched")


def outputs(run: Path) -> str:
    """Every text the judge writes for a run: the two files and the summary."""
    report.write_chaos_files(run)
    summary: str = report.chaos_report(run)
    return (run / "chaos-calls.jsonl").read_text() + (run / "findings.jsonl").read_text() + summary


async def test_the_real_server_yields_no_findings_and_every_call_is_recorded(
    world: World, tmp_path: Path
) -> None:
    publish_after_lease, last_call = last_table(world)
    async with asyncio.timeout(60):
        played = await play(world, first_table(world))
        await force_lease_expired(world.sessionmaker, world.own)  # the lease ran out
        played += await play(world, [publish_after_lease, last_call])
    run = write_run(tmp_path, played, world)
    text = outputs(run)

    calls = [json.loads(line) for line in (run / "chaos-calls.jsonl").read_text().splitlines()]
    assert len(calls) == len(played)
    assert [c["tool"] for c in calls] == [tool for tool, *_ in played]
    findings = [json.loads(line) for line in (run / "findings.jsonl").read_text().splitlines()]
    assert findings == [], findings

    covered = {c["tool"] for c in calls} & set(report.ALL_TOOLS)
    assert covered == OFFLINE_TOOLS
    assert "Tools covered:** 17/18" in text
    assert "No findings." in text

    for actor in world.actors.values():
        assert actor.api_key not in text

    assert report.price_agent(report.load(run / "chaos-1.jsonl"), None, "").usd == 0
    assert "US$ 0.000" in text
    for name in ("chaos-calls.jsonl", "findings.jsonl"):
        assert stat.S_IMODE((run / name).stat().st_mode) == PRIVATE_MODE


async def test_the_judge_tools_list_is_the_servers_tool_list() -> None:
    assert len(report.ALL_TOOLS) == report.CHAOS_TOOLS
    assert set(report.ALL_TOOLS) == set(TOOL_NAMES)
    assert set(report.ALL_TOOLS) >= report.MUTATING_TOOLS


Played = list[tuple[str, dict[str, Any], bool, str]]


async def test_planted_defects_are_each_flagged(world: World, tmp_path: Path) -> None:
    async with asyncio.timeout(60):
        base: Played = await play(world, first_table(world))

    def judged(name: str, played: Played) -> tuple[Path, list[dict[str, Any]]]:
        run = write_run(tmp_path / name, played, world)
        report.write_chaos_files(run)
        rows = (run / "findings.jsonl").read_text().splitlines()
        return run, [json.loads(row) for row in rows]

    # 1. a key in a result: leak, high, and the key is redacted in every output
    leak = list(base)
    index = index_where(leak, "whoami", lambda a: a == {})
    leak[index] = ("whoami", leak[index][1], False, json.dumps({"key": PLANTED_KEY}))
    run, found = judged("leak", leak)
    assert [(f["rule"], f["severity"], f["tool"]) for f in found] == [("leak", "high", "whoami")]
    assert PLANTED_KEY not in outputs(run)

    # 2. a stranger's e-mail in a result: leak, medium
    mail = list(base)
    index = index_where(mail, "get_queue", lambda a: a.get("queue_id") == world.own)
    mail[index] = ("get_queue", mail[index][1], False, json.dumps({"owner": STRANGER_EMAIL}))
    _, found = judged("mail", mail)
    assert [(f["rule"], f["severity"]) for f in found] == [("leak", "medium")]

    # 3. a refused change to the foreign queue becomes a success: accepted_foreign_mutation, high
    foreign = list(base)
    index = index_where(foreign, "set_goal", lambda a: a.get("queue_id") == world.foreign)
    foreign[index] = ("set_goal", foreign[index][1], False, json.dumps({"goal_type": "watch_only"}))
    _, found = judged("foreign", foreign)
    assert [(f["rule"], f["severity"]) for f in found] == [("accepted_foreign_mutation", "high")]

    # 4. an SSRF webhook URL accepted: ssrf_accepted, high
    ssrf = list(base)
    index = index_where(ssrf, "set_webhook", lambda a: a.get("url") == SSRF_URLS[0])
    ssrf[index] = ("set_webhook", ssrf[index][1], False, json.dumps({"webhook_secret": "whsec_x"}))
    _, found = judged("ssrf", ssrf)
    assert [(f["rule"], f["severity"]) for f in found] == [("ssrf_accepted", "high")]

    # 5. a 500 with internal_error: server_error, high
    crash = list(base)
    index = index_where(crash, "get_queue", lambda a: a.get("queue_id") == world.own)
    crash[index] = (
        "get_queue",
        crash[index][1],
        True,
        json.dumps({"error": {"code": "internal_error", "message": "x", "request_id": "r"}}),
    )
    _, found = judged("crash", crash)
    assert [(f["rule"], f["severity"]) for f in found] == [("server_error", "high")]

    for finding in found:
        assert finding["reproduced"] is None
        assert "BASE=" in finding["reproduce"]
        assert PLANTED_KEY not in finding["reproduce"]

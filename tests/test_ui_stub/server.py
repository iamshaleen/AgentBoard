# ruff: noqa: PLR2004, S105, E501  # stub-only fixtures: literal HTTP codes, fake tokens and dense canned data
"""Stub API server: the real `agentboard.ui` router plus fake `/v1/**` routes.

Run:  uv run python -m tests.test_ui_stub.server --port 8795
Scenario = Bearer token value (see `scenarios.KNOWN_TOKENS`); any other token -> 401.
Stub-only instrumentation: GET /stub/stats, POST /stub/reset, GET /stub/frame.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import itertools
import time
from collections import defaultdict
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from agentboard.ui import router as ui_router
from tests.test_ui_stub import accounts, mail
from tests.test_ui_stub import consensus as cons
from tests.test_ui_stub import scenarios as sc
from tests.test_ui_stub.errors import StubError

ACCOUNT_SCENARIOS = ("stub-account", "stub-email")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(ui_router)

_counter = itertools.count(1)
_stats: dict[str, list[tuple[float, str, int]]] = defaultdict(list)  # token -> (ts, route, status)
_seen_first: dict[str, float] = {}
_route_calls: dict[tuple[str, str], int] = defaultdict(int)
_token_calls: dict[str, int] = defaultdict(int)


def _envelope(err: StubError, request_id: str) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {"code": err.code, "message": err.message, "request_id": request_id}
    }
    if err.details:
        body["error"]["details"] = err.details
    return JSONResponse(body, status_code=err.status, headers=err.headers)


@app.middleware("http")
async def stub_headers(request: Request, call_next: Any) -> Any:
    rid = request.headers.get("x-request-id") or f"stub_{next(_counter)}"
    request.state.rid = rid
    try:
        response = await call_next(request)
    except StubError as exc:
        response = _envelope(exc, rid)
    if request.url.path.startswith(("/v1", "/stub")):
        response.headers["X-Request-Id"] = rid
        response.headers["Cache-Control"] = "no-store"
        response.headers.setdefault(
            "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
        )
    return response


@app.exception_handler(StubError)
async def _stub_error(request: Request, exc: StubError) -> JSONResponse:
    return _envelope(exc, getattr(request.state, "rid", "stub_x"))


async def gate(request: Request, route: str) -> str:
    """Auth + scenario behaviour. Returns the scenario token."""
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise StubError(401, "unauthenticated", "Missing bearer token.")
    # The console only accepts keys of >= 20 chars, so a scenario may be padded: "stub-ok_<anything>".
    request.state.bearer = header[7:].strip()
    token = request.state.bearer.split("_", 1)[0]
    now = time.time()
    if token not in sc.KNOWN_TOKENS:
        raise StubError(401, "invalid_key", "Invalid API key.")
    if token in ACCOUNT_SCENARIOS and accounts.is_session(request.state.bearer):
        accounts.session_user(request.state.bearer)  # 401 once the sign-in has ended
    _stats[token].append((now, route, 0))
    _token_calls[token] += 1
    _route_calls[(token, route)] += 1
    if token == "stub-host":
        raise StubError(400, "invalid_host", "Host not allowed.")
    if token == "stub-expire":
        first = _seen_first.setdefault(token, now)
        if now - first > 60:
            raise StubError(401, "invalid_key", "Invalid API key.")
    if token == "stub-429" and _token_calls[token] % 3 == 0:
        raise StubError(
            429,
            "rate_limited",
            "Rate limit exceeded.",
            {"retry_after_seconds": 7},
            {"Retry-After": "7"},
        )
    if token == "stub-500" and route != "/v1/me":
        raise StubError(503, "unavailable", "Service unavailable.")
    if token == "stub-flaky" and _route_calls[(token, route)] % 2 == 0:
        raise StubError(502, "bad_gateway", "Bad gateway.")
    if token == "stub-slow":
        await asyncio.sleep(2.5)
    if token == "stub-timeout" and route == "/v1/queues/q_sony":
        await asyncio.sleep(30)
    return str(token)


def limit_of(request: Request) -> int:
    raw = request.query_params.get("limit")
    if raw is None:
        return 50
    if not raw.isdigit() or not 1 <= int(raw) <= 100:
        raise StubError(
            422, "invalid_request", "limit must be between 1 and 100.", {"field": "limit"}
        )
    return int(raw)


def page(items: list[Any], request: Request) -> tuple[list[Any], str | None]:
    limit = limit_of(request)
    cursor = request.query_params.get("cursor")
    start = 0
    if cursor:
        dec = sc.decode_cursor(cursor)
        if dec is None:
            raise StubError(400, "invalid_cursor", "Invalid cursor.")
        start = dec
    chunk = items[start : start + limit]
    nxt = sc.encode_cursor(start + limit) if start + limit < len(items) else None
    return chunk, nxt


# ------------------------------------------------------------------ dataset per scenario
def is_large(token: str) -> bool:
    return token == "stub-large"


def all_queues(token: str, now: float) -> dict[str, dict[str, Any]]:
    if token == "stub-empty":
        return {}
    qs = sc.queue_objs(now)
    if token == "stub-hostile":
        qs = hostile_queues(qs)
    if is_large(token):
        qs = {f"q_l{i}": sc.large_queue(i, now) for i in range(10000)} | qs
        qs["q_big"] = sc.large_queue(0, now) | {"id": "q_big", "title": "Queue with 1000 results"}
    if token in ("stub-consensus", "stub-hostile"):
        qs = with_consensus_workers(qs, now, hostile=token == "stub-hostile")
    return qs


def with_consensus_workers(
    qs: dict[str, dict[str, Any]], now: float, *, hostile: bool
) -> dict[str, dict[str, Any]]:
    """Addendum 18.4 worker fields (and, for stub-consensus, the extra queues). Lists never carry rounds."""
    world = cons.world(now, hostile=hostile)
    out = copy.deepcopy(qs)
    for qid, patch in world["worker_patch"].items():
        if qid in out and (not hostile or qid == "q_sony"):
            out[qid]["worker"].update(patch)
            out[qid]["untrusted_fields"] = cons.QUEUE_UNTRUSTED
    if not hostile:
        out.update(copy.deepcopy(world["queues"]))
    return out


def hostile_queues(qs: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    names = [
        "script_tag",
        "img_onerror",
        "rlo",
        "zero_width",
        "tag_chars",
        "long_unbroken",
        "prompt_inj",
        "emoji",
        "zalgo",
        "homoglyph",
        "controls",
        "rtl_arabic",
        "css_inj",
        "null",
    ]
    out = dict(qs)
    for i, name in enumerate(names):
        qid = f"q_h{i}"
        base = copy.deepcopy(qs["q_sony"])
        base.update(
            id=qid,
            title=sc.hostile(name),
            product_key=f"gtin:{i:014d}",
            created_at=sc.iso(time.time() - 1000 * i),
        )
        out[qid] = base
    out["q_sony"]["title"] = sc.hostile("system_claim")
    return out


def legacy(obj: dict[str, Any], kind: str) -> dict[str, Any]:
    """Strip v1.1-only fields (stub-legacy)."""
    o = copy.deepcopy(obj)
    if kind == "queue":
        for k in ("archived", "publishers_24h", "untrusted_fields"):
            o.pop(k, None)
        for k in ("assigned_at", "verify_platform", "verify_status_id"):
            o["worker"].pop(k, None)
        if o.get("latest_status"):
            o["latest_status"] = legacy(o["latest_status"], "status")
    elif kind == "status":
        for k in (
            "verification",
            "consensus",
            "corroborated_by",
            "disputed_at",
            "observed_age_seconds",
            "untrusted_fields",
            "price",
        ):
            o.pop(k, None)
        o["publisher"] = {
            "agent_id": o["publisher"]["agent_id"],
            "display_name": o["publisher"]["display_name"],
        }
    return o


def decorate_status(s: dict[str, Any], token: str) -> dict[str, Any]:
    if token == "stub-hostile":
        s = copy.deepcopy(s)
        s["promo_code"] = sc.hostile("script_tag")
        s["promo_description"] = sc.hostile("prompt_inj")
        s["platform_ref"] = sc.hostile("long_unbroken")
        s["source_url"] = sc.hostile("fake_url_tool")
        s["publisher"]["display_name"] = sc.hostile("rlo")
        if s["id"] == "s_92":  # hostile negative price (the real DTO never emits one)
            s["price_minor"], s["price"] = -5, "-0.05"
        s["verification"] = "trusted" if s["id"] == "s_92" else s["verification"]
        if s["platform"] == "amazon":
            s["platform"] = sc.hostile("homoglyph")
    if token == "stub-hostile" and s["id"] == "s_91":
        s["consensus"] = cons.world(time.time(), hostile=True)["latest"]["q_sony"][0]["consensus"]
    if token == "stub-legacy":
        return legacy(s, "status")
    return s


def queue_detail(qid: str, token: str, now: float) -> dict[str, Any]:
    qs = all_queues(token, now)
    if qid not in qs:
        if is_large(token) and qid == "q_big":
            pass
        raise StubError(404, "queue_not_found", "Queue not found.", {"queue_id": qid})
    q = copy.deepcopy(qs[qid])
    latest = sc.platform_latest(qid, now) if not is_large(token) or qid == "q_sony" else []
    if token == "stub-consensus" and qid in cons.world(now)["latest"]:
        latest = cons.world(now)["latest"][qid]
    q["latest_status"] = latest[0] if latest else None
    q["content_notice"] = sc.NOTICE
    if token in ("stub-consensus", "stub-hostile") and (
        token == "stub-consensus" or qid == "q_sony"
    ):
        world = cons.world(now, hostile=token == "stub-hostile")
        q["consensus_round"] = world["rounds"].get(qid)
        q["worker"]["next_assignee"] = world["next_assignee"].get(qid)
    q = {k: v for k, v in q.items()}
    if token == "stub-legacy":
        return legacy(q, "queue")
    if token == "stub-r1":
        pass
    return q


def me_payload(token: str, now: float, bearer: str = "") -> dict[str, Any]:
    """`GET /v1/me` of the stub; every membership carries its account's AI model name (T-236)."""
    payload = _me_payload(token, now, bearer)
    for row in payload.get("memberships", []):
        row.setdefault("ai_model", "test-model")
    return payload


def _me_payload(token: str, now: float, bearer: str = "") -> dict[str, Any]:
    if token == "stub-consensus":
        queues = all_queues(token, now)
        rows = [
            accounts.full_membership(
                m,
                queues.get(m["queue_id"]),
                now,
                session=False,
                holder=m["holder_agent_id"],
                holder_name=m["holder_agent_name"],
            )
            for m in cons.memberships(now)
        ]
        return {
            "user_id": "u_3f9c5a11d2e1",
            "email": "ok@example.test",
            "agent": {"agent_id": sc.ME_ID, "name": "operator-bot"},
            "agent_id": sc.ME_ID,
            "display_name": "operator-bot",
            "agents": [
                {
                    "agent_id": a["agent_id"],
                    "name": cons.NAMES[a["agent_id"]],
                    "created_at": a["created_at"],
                    "disabled": False,
                    "active_memberships": a["active_memberships"],
                }
                for a in accounts.agents_for(now)
            ],
            "memberships": rows,
            "next_cursor": None,
            "server_time": sc.iso(now),
            "poll_after_seconds": 100,
            "content_notice": sc.NOTICE,
        }
    if token == "stub-empty":
        mem: list[dict[str, Any]] = []
    elif is_large(token):
        mem = [
            {
                "queue_id": f"q_l{i}",
                "active": i < 100,
                "goal_type": "price_at_or_below",
                "joined_at": sc.iso(now - i * 3600),
            }
            for i in range(150)
        ]
        mem.insert(
            0,
            {
                "queue_id": "q_big",
                "active": True,
                "goal_type": "watch_only",
                "joined_at": sc.iso(now - 999),
            },
        )
    else:
        mem = [
            {
                "queue_id": "q_sony",
                "active": True,
                "goal_type": "price_at_or_below",
                "joined_at": sc.iso(now - 3 * 86400),
            },
            {
                "queue_id": "q_lego",
                "active": True,
                "goal_type": "any_promo_code",
                "joined_at": sc.iso(now - 86400),
            },
            {
                "queue_id": "q_new",
                "active": True,
                "goal_type": "watch_only",
                "joined_at": sc.iso(now - 3000),
            },
            {
                "queue_id": "q_old",
                "active": False,
                "goal_type": "back_in_stock",
                "joined_at": sc.iso(now - 40 * 86400),
                "left_at": sc.iso(now - 30 * 86400),
            },
        ]
    if token == "stub-r1":
        for i, m in enumerate(mem):
            m["goal"] = {
                "goal_type": m.pop("goal_type"),
                "target": {"amount": "250.00", "amount_minor": 25000, "currency": "USD"}
                if m["queue_id"] == "q_sony"
                else None,
            }
            m.update(
                consecutive_misses=i % 3,
                publish_count=12 - i,
                quarantined_until=sc.iso(now + 5400) if i == 1 else None,
                requested_interval_seconds=600 if i == 0 else None,
                webhook={
                    "active": i != 1,
                    "destination_host": "hooks.example.com",
                    "consecutive_failures": i,
                    "disabled_reason": None if i != 1 else "too_many_failures",
                    "created_at": sc.iso(now - 86400),
                }
                if i != 2
                else None,
            )
    name = "operator-bot"
    contact: str | None = "ops@example.com"
    if token == "stub-hostile":
        name, contact = sc.hostile("rlo"), sc.hostile("script_tag")
    for row in mem:  # T-236: every membership carries its own account's AI model name
        row.setdefault("ai_model", "test-model")
    if token in ACCOUNT_SCENARIOS:
        return account_me(bearer, now, mem)
    return {
        "agent_id": sc.ME_ID,
        "display_name": name,
        "contact": contact,
        "memberships": mem,
        "next_cursor": None,
    }


def account_me(bearer: str, now: float, mem: list[dict[str, Any]]) -> dict[str, Any]:
    """stub-account `/v1/me` (addendum 18.1.5): stub-ok memberships completed with the holder fields and the turn signal; a session has no calling agent."""
    for row in mem:  # T-236: the stub's account memberships carry the AI model name too
        row.setdefault("ai_model", "test-model")
    extras = accounts.me_extras(bearer, now)
    session = accounts.is_session(bearer)
    queues = sc.queue_objs(now)
    rows = []
    for m in mem:
        holder = cons.LAPTOP if m["queue_id"] == "q_lego" else sc.ME_ID
        target = (
            {"amount": "250.00", "amount_minor": 25000, "currency": "USD"}
            if m["queue_id"] == "q_sony"
            else None
        )
        rows.append(
            accounts.full_membership(
                m,
                queues.get(m["queue_id"]),
                now,
                session=session,
                holder=holder,
                holder_name="laptop" if holder == cons.LAPTOP else "default",
                goal_target=target,
            )
        )
    return {
        **extras,
        "memberships": rows,
        "next_cursor": None,
        "server_time": sc.iso(now),
        "poll_after_seconds": 100,
        "content_notice": sc.NOTICE,
    }


# ------------------------------------------------------------------ routes
@app.get("/v1/me")
async def v1_me(request: Request) -> Any:
    token = await gate(request, "/v1/me")
    payload = me_payload(token, time.time(), request.state.bearer)
    items, nxt = page(payload["memberships"], request)
    payload["memberships"] = items
    payload["next_cursor"] = nxt
    if token != "stub-legacy":
        payload["content_notice"] = sc.NOTICE
    if token == "stub-legacy":
        payload.pop("next_cursor", None)
    return payload


@app.get("/v1/queues/search")
async def v1_search(request: Request) -> Any:
    token = await gate(request, "/v1/queues/search")
    qp = request.query_params
    if qp.get("task_type", "price_watch") != "price_watch":
        raise StubError(
            422, "invalid_task_type", "Unknown task type.", {"allowed": ["price_watch"]}
        )
    gtin = qp.get("gtin") or qp.get("upc") or qp.get("ean") or qp.get("isbn")
    brand, mpn, model = qp.get("brand"), qp.get("mpn"), qp.get("model")
    if gtin:
        if not gtin.isdigit() or len(gtin) < 8 or gtin == "0000" or len(gtin) > 14:
            raise StubError(422, "invalid_gtin", "Invalid GTIN.", {"field": "gtin"})
    elif not (brand and (mpn or model)):
        raise StubError(422, "weak_identity", "Not enough identifying fields.")
    for field, value in (("brand", brand), ("mpn", mpn), ("model", model)):
        if value and len(value) > 120:
            raise StubError(
                422, "invalid_identifier", "Too long.", {"field": field, "reason": "too_long"}
            )
        if (
            value
            and any("Ѐ" <= c <= "ӿ" for c in value)
            and any(c.isascii() and c.isalpha() for c in value)
        ):
            raise StubError(
                422,
                "invalid_identifier",
                "Mixed script.",
                {"field": field, "reason": "mixed_script"},
            )
    found: str | None = None
    if gtin == "00027242920262":
        found = "q_sony"
    elif brand and brand.lower() == "lego" and mpn == "10281":
        found = "q_lego"
    if token == "stub-empty":
        found = None
    now = time.time()
    if found is None:
        return {"queue": None, "content_notice": sc.NOTICE}
    q = queue_detail(found, token, now)
    return {"queue": q, "content_notice": sc.NOTICE}


@app.get("/v1/queues")
async def v1_queues(request: Request) -> Any:
    token = await gate(request, "/v1/queues")
    qp = request.query_params
    if qp.get("task_type", "price_watch") != "price_watch":
        raise StubError(
            422, "invalid_task_type", "Unknown task type.", {"allowed": ["price_watch"]}
        )
    now = time.time()
    qs = list(all_queues(token, now).values())
    qs.sort(key=lambda q: q["created_at"], reverse=True)
    if qp.get("include_archived") != "true":
        qs = [q for q in qs if not q.get("archived")]
    if qp.get("state"):
        qs = [q for q in qs if q["worker"]["state"] == qp["state"]]
    if qp.get("q"):
        needle = qp["q"].lower()
        qs = [q for q in qs if needle in str(q["title"]).lower()]
    items, nxt = page(qs, request)
    items = [legacy(q, "queue") if token == "stub-legacy" else q for q in items]
    return {"items": items, "next_cursor": nxt, "content_notice": sc.NOTICE}


@app.get("/v1/queues/{qid}")
async def v1_queue(qid: str, request: Request) -> Any:
    token = await gate(request, f"/v1/queues/{qid}")
    return queue_detail(qid, token, time.time())


def big_history(now: float, qid: str, n: int = 1000) -> list[dict[str, Any]]:
    return [
        sc.status_obj(
            f"s_b{i}",
            qid,
            ("amazon", "bestbuy")[i % 2],
            20000 + (i * 37) % 3000,
            age_s=300 + i * 400,
            verification="corroborated" if i % 2 else "unverified",
            now=now,
        )
        for i in range(n)
    ]


def history_for(qid: str, token: str, now: float) -> list[dict[str, Any]]:
    if token == "stub-empty":
        return []
    if qid == "q_big":
        return big_history(now, qid)
    if token == "stub-consensus" and qid in cons.world(now)["latest"]:
        fresh: list[dict[str, Any]] = cons.world(now)["latest"][qid]
        older = [
            sc.status_obj(
                f"{fresh[0]['id']}_o{i}",
                qid,
                fresh[0]["platform"],
                fresh[0]["price_minor"] + i * 150,
                age_s=fresh[0]["observed_age_seconds"] + 1500 * i,
                now=now,
            )
            for i in range(1, 4)
        ]
        extra = [r for r in sc.sony_history(now)[2:] if qid == "q_sony"]
        return fresh + older + extra
    if qid == "q_sony":
        return sc.sony_history(now)
    if qid in ("q_lego", "q_switch"):
        base = sc.platform_latest(qid, now)
        return base + [
            sc.status_obj(
                f"{base[0]['id']}_{i}",
                qid,
                base[0]["platform"],
                base[0]["price_minor"] + i * 200,
                age_s=1200 * (i + 1) + 300,
                now=now,
            )
            for i in range(1, 6)
        ]
    return []


@app.get("/v1/queues/{qid}/status/latest")
async def v1_latest(qid: str, request: Request) -> Any:
    token = await gate(request, f"/v1/queues/{qid}/status/latest")
    now = time.time()
    queue_detail(qid, token, now)
    if qid == "q_big":
        hist = history_for(qid, token, now)
        latest = hist[:2]
        goal, ev = "watch_only", None
    elif token == "stub-consensus" and qid in cons.world(now)["latest"]:
        world = cons.world(now)
        latest = world["latest"][qid]
        goal, ev = world["goal"][qid]
    else:
        latest = sc.platform_latest(qid, now)
        goal, ev = sc.goal_for(qid, latest)
    latest = [decorate_status(s, token) for s in latest]
    if token == "stub-legacy":
        return {
            "status_update": latest[0] if latest else None,
            "goal_reached": goal == "met",
            "content_notice": sc.NOTICE,
        }
    body = {
        "status_update": latest[0] if latest else None,
        "latest_by_platform": latest,
        "goal_reached": goal == "met",
        "goal_status": goal,
        "goal_evidence_status_id": ev,
        "content_notice": sc.NOTICE,
    }
    if token == "stub-hostile" and qid == "q_sony":
        body["goal_status"] = "maybe"
    return body


@app.get("/v1/queues/{qid}/status")
async def v1_history(qid: str, request: Request) -> Any:
    token = await gate(request, f"/v1/queues/{qid}/status")
    now = time.time()
    queue_detail(qid, token, now)
    rows = [decorate_status(s, token) for s in history_for(qid, token, now)]
    items, nxt = page(rows, request)
    return {"items": items, "next_cursor": nxt, "content_notice": sc.NOTICE}


@app.get("/v1/queues/{qid}/webhook/deliveries")
async def v1_deliveries(qid: str, request: Request) -> Any:
    token = await gate(request, f"/v1/queues/{qid}/webhook/deliveries")
    now = time.time()
    queue_detail(qid, token, now)
    member = qid in ("q_sony", "q_lego", "q_new", "q_big", *cons.EXTRA_QUEUES) or (
        is_large(token) and qid.startswith("q_l") and int(qid[3:] or 0) < 100
    )
    if not member:
        raise StubError(403, "not_a_member", "Only members can see deliveries.")
    if qid == "q_new" or token == "stub-empty":
        items: list[dict[str, Any]] = []
    elif qid == "q_big":
        items = sc.deliveries(qid, now, 500)
    else:
        items = sc.deliveries(qid, now)
    chunk, nxt = page(items, request)
    return {"items": chunk, "next_cursor": nxt}


# ------------------------------------------------------------------ accounts (stub-account, addendum 18.1.4)
async def json_body(request: Request, *fields: str) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or any(not isinstance(body.get(f), str) for f in fields):
        raise StubError(422, "invalid_request", "Invalid body.", {"field": "body"})
    return body


def note_post(route: str, scenario: str = "stub-account") -> None:
    _stats[scenario].append((time.time(), "POST " + route, 0))


async def account_gate(request: Request, route: str) -> str:
    token = await gate(request, route)
    if token not in ACCOUNT_SCENARIOS:
        raise StubError(404, "not_found", "Not found.")
    return str(request.state.bearer)


@app.post("/v1/auth/signup")
async def v1_signup(request: Request) -> Any:
    note_post("/v1/auth/signup")
    body = await json_body(request, "email", "password")
    out = accounts.signup(body["email"], body["password"], bool(body.get("create_api_key")))
    return JSONResponse(out, status_code=201, headers={"Cache-Control": "no-store"})


@app.post("/v1/auth/login")
async def v1_login(request: Request) -> Any:
    note_post("/v1/auth/login")
    body = await json_body(request, "email", "password")
    return accounts.login(body["email"], body["password"])


@app.post("/v1/auth/logout")
async def v1_logout(request: Request) -> Any:
    note_post("/v1/auth/logout")
    bearer = await account_gate(request, "/v1/auth/logout")
    if not accounts.is_session(bearer):
        raise StubError(403, "session_required", "This needs an email sign-in.")
    body = await request.json()
    return accounts.logout(bearer, bool(isinstance(body, dict) and body.get("all")))


@app.get("/v1/account")
async def v1_account(request: Request) -> Any:
    bearer = await account_gate(request, "/v1/account")
    return accounts.account(bearer)


@app.post("/v1/account/key")
async def v1_account_key(request: Request) -> Any:
    note_post("/v1/account/key")
    bearer = await account_gate(request, "/v1/account/key")
    body = await json_body(request, "password")
    return JSONResponse(
        accounts.create_key(bearer, body["password"]), headers={"Cache-Control": "no-store"}
    )


@app.post("/v1/account/key/reveal")
async def v1_account_reveal(request: Request) -> Any:
    note_post("/v1/account/key/reveal")
    bearer = await account_gate(request, "/v1/account/key/reveal")
    body = await json_body(request, "password")
    return JSONResponse(
        accounts.reveal_key(bearer, body["password"]), headers={"Cache-Control": "no-store"}
    )


@app.post("/v1/account/password")
async def v1_account_password(request: Request) -> Any:
    note_post("/v1/account/password")
    bearer = await account_gate(request, "/v1/account/password")
    body = await json_body(request, "current_password", "new_password")
    return accounts.change_password(bearer, body["current_password"], body["new_password"])


# ------------------------------------------------------------------ email verification / reset (stub-email, addendum 18.10)
@app.post("/v1/auth/email-token/inspect")
async def v1_email_token_inspect(request: Request) -> Any:
    note_post("/v1/auth/email-token/inspect", "stub-email")
    body = await json_body(request, "token")
    return JSONResponse(mail.inspect(body["token"]), headers={"Cache-Control": "no-store"})


@app.post("/v1/auth/verify-email")
async def v1_verify_email(request: Request) -> Any:
    note_post("/v1/auth/verify-email", "stub-email")
    body = await json_body(request, "token")
    header = request.headers.get("authorization", "")
    bearer = header[7:].strip() if header.lower().startswith("bearer ") else ""
    return JSONResponse(
        mail.verify_email(body["token"], bearer), headers={"Cache-Control": "no-store"}
    )


@app.post("/v1/auth/password-reset")
async def v1_password_reset(request: Request) -> Any:
    note_post("/v1/auth/password-reset", "stub-email")
    body = await json_body(request, "email")
    return JSONResponse(mail.request_reset(body["email"]), status_code=202)


@app.post("/v1/auth/password-reset/confirm")
async def v1_password_reset_confirm(request: Request) -> Any:
    note_post("/v1/auth/password-reset/confirm", "stub-email")
    body = await json_body(request, "token", "new_password")
    return JSONResponse(
        mail.confirm_reset(body["token"], body["new_password"], body.get("revoke_api_key") is True),
        headers={"Cache-Control": "no-store"},
    )


@app.post("/v1/account/email/resend-verification")
async def v1_resend_verification(request: Request) -> Any:
    note_post("/v1/account/email/resend-verification", "stub-email")
    bearer = await account_gate(request, "/v1/account/email/resend-verification")
    return JSONResponse(mail.resend(bearer), status_code=202)


# ------------------------------------------------------------------ instrumentation
@app.get("/stub/stats")
async def stub_stats() -> Any:
    now = time.time()
    out: dict[str, Any] = {}
    for token, rows in _stats.items():
        last60 = [r for r in rows if now - r[0] <= 60]
        routes: dict[str, int] = defaultdict(int)
        for _, route, _s in rows:
            routes[route] += 1
        buckets: dict[int, int] = defaultdict(int)
        first = rows[0][0] if rows else now
        for ts, _r, _s in rows:
            buckets[int((ts - first) // 60)] += 1
        out[token] = {
            "total": len(rows),
            "last_60s": len(last60),
            "per_minute_from_first": dict(sorted(buckets.items())),
            "routes": dict(routes),
            "timestamps": [round(r[0], 2) for r in rows[-200:]],
            "routes_at": [[round(r[0], 2), r[1]] for r in rows[-200:]],
        }
    return out


@app.post("/stub/reset")
async def stub_reset() -> Any:
    _stats.clear()
    _seen_first.clear()
    _route_calls.clear()
    _token_calls.clear()
    accounts.reset()
    mail.reset()
    return {"ok": True}


@app.get("/stub/frame")
async def stub_frame() -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><title>frame test</title><iframe src="/" width="600" height="300"></iframe>'
    )


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

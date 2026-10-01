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
from tests.test_ui_stub import scenarios as sc

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(ui_router)

_counter = itertools.count(1)
_stats: dict[str, list[tuple[float, str, int]]] = defaultdict(list)  # token -> (ts, route, status)
_seen_first: dict[str, float] = {}
_route_calls: dict[tuple[str, str], int] = defaultdict(int)
_token_calls: dict[str, int] = defaultdict(int)


class StubError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status, self.code, self.message, self.details, self.headers = (
            status,
            code,
            message,
            details,
            headers or {},
        )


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
    token = header[7:].strip().split("_", 1)[0]
    now = time.time()
    if token not in sc.KNOWN_TOKENS:
        raise StubError(401, "invalid_key", "Invalid API key.")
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
    return token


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
    return qs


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
    q["latest_status"] = latest[0] if latest else None
    q["content_notice"] = sc.NOTICE
    q = {k: v for k, v in q.items()}
    if token == "stub-legacy":
        return legacy(q, "queue")
    if token == "stub-r1":
        pass
    return q


def me_payload(token: str, now: float) -> dict[str, Any]:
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
    return {
        "agent_id": sc.ME_ID,
        "display_name": name,
        "contact": contact,
        "memberships": mem,
        "next_cursor": None,
    }


# ------------------------------------------------------------------ routes
@app.get("/v1/me")
async def v1_me(request: Request) -> Any:
    token = await gate(request, "/v1/me")
    payload = me_payload(token, time.time())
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
    member = qid in ("q_sony", "q_lego", "q_new", "q_big") or (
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
    return {"ok": True}


@app.get("/stub/frame")
async def stub_frame() -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><title>frame test</title><iframe src="/ui/" width="600" height="300"></iframe>'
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

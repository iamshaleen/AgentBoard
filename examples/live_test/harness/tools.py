"""The tools the model sees, and what executing them does.

AgentBoard integration choice: **REST (`/v1/**`) over `httpx`**, not `/mcp`. The harness is a
measurement rig, not an MCP client: REST needs no session handshake or extra dependency
(`httpx` is already a main dependency), has the same semantics as the MCP tools (parity is a
tested server property), reuses the call shapes of `examples/demo_agent/agent.py`, and lets the
harness read the lease state itself with the very same `GET /v1/queues/{id}` the model's
`get_queue_turn` tool uses.

Lease state is ALWAYS decided from AgentBoard (`worker.state == ASSIGNED` and the assignee is
this agent and the lease has not expired) - never from what the model claims. A verification turn
(`worker.turn_kind == "verification"`) is a normal assignment and counts as holding the lease.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx

from .clock import Clock
from .config import HTTP_TIMEOUT_SECONDS, STORE_PLATFORM, AgentSpec, HarnessConfig
from .recorder import Recorder

MAX_RATE_LIMIT_RETRIES = 3

_SLUG = {"type": "string", "description": "Product slug, e.g. one of the slugs in the goal list."}

TOOL_FETCH: dict[str, Any] = {
    "name": "fetch_store_page",
    "description": (
        "HTTP GET of the store's HTML product page for one product. Returns the page text "
        "(price and availability are shown on it). Costs tokens: the whole page is returned."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"slug": _SLUG},
        "required": ["slug"],
        "additionalProperties": False,
    },
}
TOOL_REPORT: dict[str, Any] = {
    "name": "report_belief",
    "description": (
        "Record what you currently believe about one product. Call it exactly once per product "
        "at the end of every wake. price_minor is the price in minor units (cents) or null if "
        "you have no information; goal_met is whether the goal (price at or below the target "
        "AND in stock) is currently met."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "slug": _SLUG,
            "price_minor": {"type": ["integer", "null"], "minimum": 0},
            "in_stock": {"type": "boolean"},
            "goal_met": {"type": "boolean"},
        },
        "required": ["slug", "price_minor", "in_stock", "goal_met"],
        "additionalProperties": False,
    },
}
TOOL_TURN: dict[str, Any] = {
    "name": "get_queue_turn",
    "description": (
        "AgentBoard: whose turn it is to check this product's store page. my_turn=true means "
        "you currently hold the lease (the turn) for it, until lease_expires_at. Also returns "
        "turn_kind ('regular' or 'verification': an independent re-check of an earlier "
        "report, still a turn that is yours)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"slug": _SLUG},
        "required": ["slug"],
        "additionalProperties": False,
    },
}
TOOL_LATEST: dict[str, Any] = {
    "name": "get_latest_status",
    "description": (
        "AgentBoard: the latest status published to the queue by whichever agent had the turn: "
        "price_minor, in_stock, how old the observation is, its verification state, and "
        "AgentBoard's own evaluation of your goal (goal_status: met / not_met / unverified / ...; "
        "goal_reached)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"slug": _SLUG},
        "required": ["slug"],
        "additionalProperties": False,
    },
}
TOOL_PUBLISH: dict[str, Any] = {
    "name": "publish_status",
    "description": (
        "AgentBoard: publish what you just saw on the store page (fetch_store_page first, in "
        "this same wake) so the other agents can rely on it. Only valid while you hold the turn."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "slug": _SLUG,
            "price_minor": {"type": "integer", "minimum": 0},
            "in_stock": {"type": "boolean"},
        },
        "required": ["slug", "price_minor", "in_stock"],
        "additionalProperties": False,
    },
}


def tool_schemas(kind: str) -> list[dict[str, Any]]:
    """Independent agents get no AgentBoard tools at all."""
    if kind == "ab":
        return [TOOL_TURN, TOOL_LATEST, TOOL_PUBLISH, TOOL_FETCH, TOOL_REPORT]
    return [TOOL_FETCH, TOOL_REPORT]


class ToolError(Exception):
    """A tool failed in a way the model should see (returned as `is_error`)."""


@dataclass(frozen=True, slots=True)
class LeaseState:
    #: True/False as decided from AgentBoard; None when AgentBoard could not be read.
    held: bool | None
    reason: str
    queue_id: str
    worker_state: str | None = None
    turn_kind: str | None = None
    assignee_agent_id: str | None = None
    lease_expires_at: str | None = None


@dataclass(slots=True)
class WakeState:
    """What one agent did during one wake (reset each wake)."""

    wake: int
    fetched: dict[str, datetime] = field(default_factory=dict)
    published: set[str] = field(default_factory=set)
    beliefs: dict[str, dict[str, Any]] = field(default_factory=dict)
    violations: int = 0
    lease_at_start: list[str] = field(default_factory=list)


def _parse_dt(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


class Toolbox:
    def __init__(
        self,
        spec: AgentSpec,
        cfg: HarnessConfig,
        recorder: Recorder,
        clock: Clock,
    ) -> None:
        self.spec = spec
        self._cfg = cfg
        self._rec = recorder
        self._clock = clock
        self._slugs = {p.slug: p for p in cfg.products}
        self.agent_id: str | None = None
        self._store = httpx.AsyncClient(
            base_url=cfg.store_url,
            transport=cfg.store_transport,
            timeout=HTTP_TIMEOUT_SECONDS,
            headers={"User-Agent": f"livetest-agent/{spec.label}"},
        )
        self._ab: httpx.AsyncClient | None = None
        if spec.kind == "ab":
            self._ab = httpx.AsyncClient(
                base_url=cfg.ab_base_url,
                transport=cfg.ab_transport,
                timeout=HTTP_TIMEOUT_SECONDS,
                headers={
                    "Authorization": f"Bearer {spec.api_key}",
                    "X-AgentBoard-Agent": spec.agent_name or spec.label,
                },
            )

    @property
    def schemas(self) -> list[dict[str, Any]]:
        return tool_schemas(self.spec.kind)

    async def setup(self) -> None:
        if self._ab is not None:
            me = await self._ab_request("GET", "/v1/me")
            self.agent_id = str(me["agent_id"])

    async def aclose(self) -> None:
        await self._store.aclose()
        if self._ab is not None:
            await self._ab.aclose()

    # ------------------------------------------------------------------ AgentBoard (REST)
    async def _ab_request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        assert self._ab is not None  # noqa: S101 - only AgentBoard agents call this
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            response = await self._ab.request(method, path, json=json_body, headers=headers)
            if response.status_code == httpx.codes.TOO_MANY_REQUESTS and (
                attempt < MAX_RATE_LIMIT_RETRIES
            ):
                await self._clock.sleep(float(response.headers.get("Retry-After", "1")))
                continue
            break
        if response.is_success:
            data: dict[str, Any] = response.json()
            return data
        try:
            error = response.json()["error"]
            raise ToolError(
                f"AgentBoard {response.status_code} {error['code']}: {error['message']}"
            )
        except (ValueError, KeyError, TypeError):
            raise ToolError(f"AgentBoard {response.status_code}: {response.text[:200]}") from None

    def _queue_id(self, slug: str) -> str:
        if slug not in self._slugs:
            raise ToolError(f"unknown product slug {slug!r}; known: {sorted(self._slugs)}")
        return self._cfg.queues[slug]

    async def lease_state(self, slug: str) -> LeaseState:
        """Decide from AgentBoard whether this agent holds the lease on `slug`'s queue now."""
        queue_id = self._queue_id(slug)
        try:
            queue = await self._ab_request("GET", f"/v1/queues/{queue_id}")
            worker = queue["worker"]
            state = str(worker["state"])
            assignee = worker.get("current_assignee_agent_id")
            expires = worker.get("lease_expires_at")
            common = {
                "queue_id": queue_id,
                "worker_state": state,
                "turn_kind": worker.get("turn_kind"),
                "assignee_agent_id": assignee,
                "lease_expires_at": expires,
            }
            if state != "ASSIGNED":
                return LeaseState(held=False, reason="not_assigned", **common)
            if assignee != self.agent_id:
                return LeaseState(held=False, reason="assigned_to_other", **common)
            deadline = _parse_dt(expires)
            if deadline is not None and self._clock.utcnow() >= deadline:
                return LeaseState(held=False, reason="lease_expired", **common)
            return LeaseState(held=True, reason="held", **common)
        except (ToolError, httpx.HTTPError, KeyError, ValueError) as exc:
            self._rec.log(
                "WARN",
                f"[{self.spec.label}] lease check failed for {slug}: {exc!r}",
                self._clock.utcnow(),
            )
            return LeaseState(held=None, reason="unknown", queue_id=queue_id)

    # ------------------------------------------------------------------ tool dispatch
    async def execute(self, name: str, args: dict[str, Any], wake: WakeState) -> tuple[str, bool]:
        """Run one tool call. Returns (result text, is_error). Never raises for tool failures."""
        stats = self._rec.stats[self.spec.label]
        stats.tool_calls += 1
        try:
            if name not in {s["name"] for s in self.schemas}:
                raise ToolError(f"unknown tool {name!r}")
            handler = {
                "fetch_store_page": self._fetch,
                "report_belief": self._report,
                "get_queue_turn": self._turn,
                "get_latest_status": self._latest,
                "publish_status": self._publish,
            }[name]
            return await handler(args, wake), False
        except ToolError as exc:
            return json.dumps({"error": str(exc)}), True
        except httpx.HTTPError as exc:
            return json.dumps({"error": f"network error: {type(exc).__name__}"}), True
        except (KeyError, TypeError, ValueError) as exc:
            return json.dumps({"error": f"bad arguments: {exc!r}"}), True

    async def _fetch(self, args: dict[str, Any], wake: WakeState) -> str:
        slug = str(args["slug"])
        self._queue_id(slug) if self.spec.kind == "ab" else self._known(slug)
        if self.spec.kind == "ab":
            lease = await self.lease_state(slug)
            if lease.held is not True:
                self._violation(wake, slug, lease)
        response = await self._store.get(f"/products/{slug}")
        wake.fetched[slug] = self._clock.utcnow()
        self._rec.stats[self.spec.label].store_fetches += 1
        if not response.is_success:
            raise ToolError(f"store returned HTTP {response.status_code}")
        return response.text

    def _known(self, slug: str) -> None:
        if slug not in self._slugs:
            raise ToolError(f"unknown product slug {slug!r}; known: {sorted(self._slugs)}")

    def _violation(self, wake: WakeState, slug: str, lease: LeaseState) -> None:
        wake.violations += 1
        self._rec.stats[self.spec.label].violations += 1
        self._rec.violation(
            {
                "ts": self._clock.utcnow().isoformat(),
                "agent": self.spec.label,
                "wake": wake.wake,
                "type": "store_fetch_without_lease",
                "slug": slug,
                "queue_id": lease.queue_id,
                "lease": lease.reason,
                "worker_state": lease.worker_state,
                "turn_kind": lease.turn_kind,
                "assignee_agent_id": lease.assignee_agent_id,
                "lease_expires_at": lease.lease_expires_at,
            }
        )

    async def _report(self, args: dict[str, Any], wake: WakeState) -> str:
        slug = str(args["slug"])
        self._known(slug)
        price = args["price_minor"]
        if price is not None and (not isinstance(price, int) or isinstance(price, bool)):
            raise ToolError("price_minor must be an integer (minor units) or null")
        in_stock, goal_met = args["in_stock"], args["goal_met"]
        if not isinstance(in_stock, bool) or not isinstance(goal_met, bool):
            raise ToolError("in_stock and goal_met must be booleans")
        record = {
            "ts": self._clock.utcnow().isoformat(),
            "agent": self.spec.label,
            "kind": self.spec.kind,
            "wake": wake.wake,
            "slug": slug,
            "price_minor": price,
            "in_stock": in_stock,
            "goal_met": goal_met,
            "fetched_store": slug in wake.fetched,
            "published": slug in wake.published,
        }
        wake.beliefs[slug] = record
        self._rec.stats[self.spec.label].beliefs += 1
        self._rec.belief(record)
        return json.dumps({"ok": True, "slug": slug})

    async def _turn(self, args: dict[str, Any], wake: WakeState) -> str:
        del wake
        slug = str(args["slug"])
        lease = await self.lease_state(slug)
        if lease.held is None:
            raise ToolError("could not read the queue from AgentBoard; try again or skip")
        remaining: float | None = None
        deadline = _parse_dt(lease.lease_expires_at)
        if lease.held and deadline is not None:
            remaining = round((deadline - self._clock.utcnow()).total_seconds(), 1)
        return json.dumps(
            {
                "slug": slug,
                "my_turn": lease.held,
                "turn_kind": lease.turn_kind if lease.held else None,
                "lease_expires_at": lease.lease_expires_at if lease.held else None,
                "lease_seconds_left": remaining,
                "queue_state": lease.worker_state,
            }
        )

    async def _latest(self, args: dict[str, Any], wake: WakeState) -> str:
        del wake
        slug = str(args["slug"])
        data = await self._ab_request("GET", f"/v1/queues/{self._queue_id(slug)}/status/latest")
        update = data.get("status_update")
        out: dict[str, Any] = {
            "slug": slug,
            "has_status": update is not None,
            "goal_status": data.get("goal_status"),
            "goal_reached": data.get("goal_reached"),
        }
        if update is not None:
            out.update(
                price_minor=update["price_minor"],
                currency=update["currency"],
                in_stock=update["in_stock"],
                observed_age_seconds=update["observed_age_seconds"],
                verification=update["verification"],
                published_by_me=update["publisher"]["agent_id"] == self.agent_id,
                disputed=update["disputed"],
            )
        return json.dumps(out)

    async def _publish(self, args: dict[str, Any], wake: WakeState) -> str:
        slug = str(args["slug"])
        queue_id = self._queue_id(slug)
        fetched_at = wake.fetched.get(slug)
        if fetched_at is None:
            raise ToolError("fetch_store_page for this product first (in this wake), then publish")
        price, in_stock = args["price_minor"], args["in_stock"]
        if not isinstance(price, int) or isinstance(price, bool) or not isinstance(in_stock, bool):
            raise ToolError("price_minor must be an integer and in_stock a boolean")
        product = self._slugs[slug]
        body = {
            "platform": STORE_PLATFORM,
            "price_minor": price,
            "currency": product.currency,
            "in_stock": in_stock,
            "observed_at": fetched_at.isoformat(),
            # NOT `source_url`: the server rejects IP-literal / localhost hosts there (ip_literal).
            "platform_ref": f"{STORE_PLATFORM}/products/{slug}",
        }
        try:
            data = await self._ab_request(
                "POST",
                f"/v1/queues/{queue_id}/status",
                json_body=body,
                idempotency_key=uuid.uuid4().hex,
            )
        except ToolError as exc:
            return_text = str(exc)
            raise ToolError(
                return_text + " (if not_your_turn / lease_expired: the turn moved on; do not retry)"
            ) from None
        wake.published.add(slug)
        self._rec.stats[self.spec.label].publishes += 1
        update = data["status_update"]
        return json.dumps(
            {
                "ok": True,
                "slug": slug,
                "verification": update["verification"],
                "replayed": data.get("replayed"),
            }
        )

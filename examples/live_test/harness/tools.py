"""The tools the model sees, and what executing them does.

AgentBoard agents get **the server's real MCP tool surface** (`tools/list`, verbatim, via the
`mcp` client SDK - design S-1, F-1) plus two harness tools both arms share:

* `fetch_store_page(slug)` - HTTP GET of the test store's product page. The result starts with a
  `fetched_at: <UTC time>` line (the same for both arms; the prompt tells the model to use it as
  `observed_at`). Guards (SEC-LT-2): one result per product per turn, text truncated to twice the
  calibrated page weight.
* `report_belief(...)` - records what the agent currently believes (the measurement hook).

Independent agents get only those two and never touch AgentBoard.

AgentBoard tool calls are forwarded unchanged and the server's result text goes back to the model
unchanged; the harness only *observes* (publish bookkeeping, `published_mismatch`).

Lease truth never comes from the model: before a store fetch by an AgentBoard agent the harness
reads the read-only `GET /v1/me` (`worker.is_my_turn`, `lease_remaining_seconds`) - never
`GET /v1/queues/{id}` - and records a
`store_fetch_without_lease` violation when the agent did not hold the turn. The fetch itself still
happens (the cost is what the test measures).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

import httpx

from .activity import MAX_ARGS, summarise_result, trim
from .clock import Clock
from .config import (
    ALLOWED_MCP_TOOLS,
    HTTP_TIMEOUT_SECONDS,
    MAX_FETCH_CHARS,
    MAX_MCP_RESULT_CHARS,
    STORE_PLATFORM,
    AgentSpec,
    HarnessConfig,
)
from .llm import parse_store_page
from .mcp_client import McpConnection, McpError, McpResult
from .recorder import Recorder, safe_exc

_SLUG = {"type": "string", "description": "Product slug, one of the slugs in the goal list."}

TOOL_FETCH: dict[str, Any] = {
    "name": "fetch_store_page",
    "description": (
        "HTTP GET of the store's HTML product page for one product. Returns the page text "
        "(price and availability are shown on it), starting with a `fetched_at:` line that gives "
        "the UTC time of the fetch. Costs tokens: the whole page is returned."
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
        "Record what you currently believe about one product. price_minor is the price in minor "
        "units (cents) or null if you have no information; goal_met is whether the goal (price "
        "at or below the target AND in stock) is currently met."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "slug": _SLUG,
            "price_minor": {"anyOf": [{"type": "integer", "minimum": 0}, {"type": "null"}]},
            "in_stock": {"type": "boolean"},
            "goal_met": {"type": "boolean"},
        },
        "required": ["slug", "price_minor", "in_stock", "goal_met"],
        "additionalProperties": False,
    },
}
LOCAL_TOOLS = (TOOL_FETCH, TOOL_REPORT)


def local_tool_schemas() -> list[dict[str, Any]]:
    """What an independent agent sees: no AgentBoard tools at all."""
    return list(LOCAL_TOOLS)


class ToolError(Exception):
    """A tool failed in a way the model should see (returned as `is_error`)."""


@dataclass(frozen=True, slots=True)
class FetchRecord:
    """What one store fetch returned (parsed by the harness, never shown to the model)."""

    at: datetime
    price_minor: int | None
    in_stock: bool


@dataclass(frozen=True, slots=True)
class LeaseState:
    #: True/False as decided from AgentBoard; None when AgentBoard could not be read.
    held: bool | None
    reason: str
    queue_id: str
    worker_state: str | None = None
    turn_kind: str | None = None
    lease_expires_at: str | None = None


@dataclass(slots=True)
class TurnState:
    """What one agent did during one model turn (reset each turn)."""

    number: int
    kind: str
    #: The product slug a `turn` / `state_change` turn is about (None: all products).
    queue: str | None = None
    scope: list[str] = field(default_factory=list)
    turn_kind: str | None = None
    lease_expires_at: str | None = None
    fetches: dict[str, FetchRecord] = field(default_factory=dict)
    published: set[str] = field(default_factory=set)
    beliefs: dict[str, dict[str, Any]] = field(default_factory=dict)
    violations: int = 0
    mismatches: int = 0
    tool_result_chars: dict[str, int] = field(default_factory=dict)
    llm_calls: int = 0
    tool_calls: int = 0
    #: Attempt number (1-based) of the model call that succeeded last.
    last_attempt: int = 1
    #: Milliseconds spent waiting at the shared pacer: of the last model call, and of the whole turn
    #: (part of the turn's wall time, not model latency).
    call_pacer_wait_ms: int = 0
    pacer_wait_ms: int = 0
    #: Products whose fetch slot is taken (claimed BEFORE the first await, so parallel tool calls
    #: of one response cannot all pass the one-fetch-per-product guard, CR-LT-25).
    fetch_claimed: set[str] = field(default_factory=set)
    #: Monotonic start of the turn (for the retry budget) and whether this is the one re-run of a
    #: failed turn (CR-LT-28).
    started: float = 0.0
    retry: bool = False
    transient_errors: int = 0
    fatal_errors: int = 0
    truncated_tool_calls: int = 0
    #: (tool, original characters) of MCP results cut at the size budget.
    truncated_results: list[tuple[str, int]] = field(default_factory=list)
    #: The turn made no progress (no belief, or ended on a malformed call / max_tokens / refusal).
    empty: bool = False
    #: Working time spent so far (model + tool time + retry backoffs): the turn's time limit
    #: counts this, not the wait at the pacer.
    work_used: float = 0.0
    #: The turn's first model call has started (a state_change that has not is still pending).
    began: bool = False
    #: Replaced by a newer state_change of the same agent (outcome `coalesced`).
    coalesced: bool = False
    #: An in-flight model call was cancelled or timed out (its usage is an estimate).
    aborted: bool = False


def _minor(price: Any) -> int | None:
    """A published price (decimal string, number or None) in minor units, if it is one."""
    try:
        return int((Decimal(str(price)) * 100).to_integral_value())
    except (ArithmeticError, ValueError):  # InvalidOperation, Overflow ("Infinity", "1E+999999")
        return None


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
        self._queue_slug = cfg.queue_slug
        self.agent_id: str | None = None
        self._store = httpx.AsyncClient(
            base_url=cfg.store_url,
            transport=cfg.store_transport,
            timeout=HTTP_TIMEOUT_SECONDS,
            headers={"User-Agent": f"livetest-agent/{spec.label}"},
            trust_env=False,
        )
        self.mcp: McpConnection | None = None
        self._rest: httpx.AsyncClient | None = None
        self._mcp_names: frozenset[str] = frozenset()
        if spec.kind == "ab":
            headers = {
                "Authorization": f"Bearer {spec.api_key}",
                "X-AgentBoard-Agent": spec.agent_name or spec.label,
            }
            # trust_env=False: the bearer key never goes through an environment proxy.
            self._rest = httpx.AsyncClient(
                base_url=cfg.ab_base_url,
                transport=cfg.ab_transport,
                timeout=HTTP_TIMEOUT_SECONDS,
                headers=headers,
                trust_env=False,
            )
            self.mcp = McpConnection(
                f"{cfg.ab_base_url.rstrip('/')}/mcp",
                headers=headers,
                transport=cfg.ab_transport,
                timeout=cfg.mcp_timeout_seconds,
            )

    # ------------------------------------------------------------------ what the model sees
    @property
    def schemas(self) -> list[dict[str, Any]]:
        """The model-facing tool list: the server's MCP tools unchanged (AgentBoard agents),
        then the two harness tools."""
        if self.mcp is None:
            return local_tool_schemas()
        allow = self._cfg.mcp_tools
        mcp_tools = [t for t in self.mcp.tools if allow is None or t["name"] in allow]
        return [*mcp_tools, *LOCAL_TOOLS]

    @property
    def server_instructions(self) -> str:
        """The MCP server's `instructions`, verbatim ('' for independent agents)."""
        return self.mcp.instructions if self.mcp is not None else ""

    async def setup(self) -> None:
        if self.mcp is None or self._rest is None:
            return
        await self.mcp.start()
        allow = self._cfg.mcp_tools
        self._mcp_names = frozenset(
            t["name"] for t in self.mcp.tools if allow is None or t["name"] in allow
        )
        unknown = sorted((allow or frozenset()) - {t["name"] for t in self.mcp.tools})
        if unknown:
            raise ToolError(f"--mcp-tools names tools the server does not have: {unknown}")
        me = await self.rest_get("/v1/me", {"active_only": "true"})
        self.agent_id = str(me["agent_id"])

    async def aclose(self) -> None:
        await self._store.aclose()
        if self.mcp is not None:
            await self.mcp.aclose()
        if self._rest is not None:
            await self._rest.aclose()

    # ------------------------------------------------------------------ code-side probes
    async def rest_get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        """Read-only REST GET for ground truth and lease checks (no tokens). Raises
        `httpx.HTTPError` / `ValueError` / `ToolError`; callers decide what a failure means."""
        assert self._rest is not None  # noqa: S101 - only AgentBoard agents have REST
        response = await self._rest.get(path, params=params)
        if not response.is_success:
            raise ToolError(f"AgentBoard {response.status_code} on GET {path}")
        data = response.json()
        if not isinstance(data, dict):
            raise ToolError(f"AgentBoard GET {path} did not return a JSON object")
        return {str(k): v for k, v in data.items()}

    async def probe_whoami(self) -> dict[str, Any]:
        """`whoami(active_only=true)` over MCP, in code: the turn signal (0 tokens)."""
        assert self.mcp is not None  # noqa: S101
        result = await self.mcp.call("whoami", {"active_only": True})
        if result.is_error:
            raise McpError(f"whoami returned an error: {result.text[:200]}")
        return result.json()

    async def probe_latest(self, queue_id: str) -> dict[str, Any]:
        """`get_latest_status` over MCP, in code (0 tokens): goal status and the shared belief.
        Like a real MCP agent's call it may lazily advance a due queue's rotation in-request
        (only `whoami` and the REST reads are strictly read-only), CR-LT-34."""
        assert self.mcp is not None  # noqa: S101
        result = await self.mcp.call("get_latest_status", {"queue_id": queue_id})
        if result.is_error:
            raise McpError(f"get_latest_status returned an error: {result.text[:200]}")
        return result.json()

    async def lease_state(self, slug: str) -> LeaseState:
        """Decide from AgentBoard (read-only `/v1/me`) whether this agent holds the turn on
        `slug`'s queue now."""
        queue_id = self._cfg.queues[slug]
        self._rec.stats[self.spec.label].lease_checks += 1
        try:
            me = await self.rest_get("/v1/me", {"active_only": "true"})
            for membership in me["memberships"]:
                if membership["queue_id"] != queue_id:
                    continue
                worker = membership.get("worker")
                if worker is None:
                    return LeaseState(held=False, reason="no_active_turn", queue_id=queue_id)
                common = {
                    "queue_id": queue_id,
                    "worker_state": str(worker["state"]),
                    "turn_kind": worker.get("turn_kind"),
                    "lease_expires_at": worker.get("lease_expires_at"),
                }
                if worker["is_my_turn"] is not True:
                    return LeaseState(held=False, reason="not_my_turn", **common)
                remaining = worker.get("lease_remaining_seconds")
                if remaining is not None and remaining <= 0:
                    return LeaseState(held=False, reason="lease_expired", **common)
                return LeaseState(held=True, reason="held", **common)
            return LeaseState(held=False, reason="not_a_member", queue_id=queue_id)
        except (ToolError, httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            self._rec.log(
                "WARN",
                f"[{self.spec.label}] lease check failed for {slug}: {safe_exc(exc)}",
                self._clock.utcnow(),
            )
            return LeaseState(held=None, reason="unknown", queue_id=queue_id)

    # ------------------------------------------------------------------ tool dispatch
    async def execute(self, name: str, args: dict[str, Any], turn: TurnState) -> tuple[str, bool]:
        """Run one tool call. Returns (result text, is_error). Never raises for tool failures."""
        stats = self._rec.stats[self.spec.label]
        stats.tool_calls += 1
        turn.tool_calls += 1
        if not isinstance(args, dict):
            args = {}
        self._act(
            "TOOL->", f"{name} {trim(json.dumps(args, default=str, sort_keys=True), MAX_ARGS)}"
        )
        try:
            text, is_error = await self._dispatch(name, args, turn)
        except ToolError as exc:
            text, is_error = json.dumps({"error": str(exc)}), True
        except McpError as exc:
            text, is_error = json.dumps({"error": f"AgentBoard MCP call failed: {exc}"}), True
        except httpx.HTTPError as exc:
            text, is_error = json.dumps({"error": f"network error: {type(exc).__name__}"}), True
        except Exception as exc:  # a harness bug must not crash the run
            self._rec.log(
                "ERROR",
                f"[{self.spec.label}] tool {name} crashed: {safe_exc(exc)}",
                self._clock.utcnow(),
            )
            text, is_error = json.dumps({"error": "internal tool error"}), True
        size = len(text)
        blocked = (
            is_error and self.mcp is not None and name in self._mcp_names and self._refused(name)
        )
        self._act(
            "TOOL<-",
            ("BLOCKED " if blocked else "")
            + f"{name} {'ERROR ' if is_error else 'ok '}({size} chars) "
            + summarise_result(text, is_error=is_error),
        )
        cut = [orig for n, orig in turn.truncated_results if n == name]
        stats.tool_result_chars[name] = stats.tool_result_chars.get(name, 0) + size
        turn.tool_result_chars[name] = turn.tool_result_chars.get(name, 0) + size
        self._rec.tool_call(
            {
                "ts": self._clock.utcnow().isoformat(),
                "agent": self.spec.label,
                "wake": turn.number,
                "wake_kind": turn.kind,
                "queue": turn.queue,
                "tool": name,
                "is_error": is_error,
                "args_chars": len(json.dumps(args, default=str)),
                "tool_result_chars": size,
                "blocked": blocked,
                "truncated": bool(cut) and size > MAX_MCP_RESULT_CHARS,
                "original_chars": cut[-1] if cut else None,
            }
        )
        return text, is_error

    async def _dispatch(self, name: str, args: dict[str, Any], turn: TurnState) -> tuple[str, bool]:
        if name == "fetch_store_page":
            return await self._fetch(args, turn), False
        if name == "report_belief":
            return self._report(args, turn), False
        if self.mcp is not None and name in self._mcp_names:
            if self._refused(name):
                return self._blocked(name, args, turn), True
            result = await self.mcp.call(name, args)
            if name == "publish_status":
                try:
                    self._after_publish(args, result, turn)
                except Exception as exc:  # bookkeeping must never replace the server's answer
                    self._log_warn(f"publish bookkeeping failed: {safe_exc(exc)}")
            return self._bounded(name, result.text, turn), result.is_error
        raise ToolError(f"unknown tool {name!r}")

    def _act(self, tag: str, text: str) -> None:
        """A line of the human-readable activity log (`agents/<agent>.log`, `timeline.log`)."""
        self._rec.activity(self.spec.label, tag, text, self._clock.utcnow())

    def _log_warn(self, message: str) -> None:
        self._rec.log("WARN", f"[{self.spec.label}] {message}", self._clock.utcnow())

    def _blocked(self, name: str, args: dict[str, Any], turn: TurnState) -> str:
        """Refuse a tool outside the allowed five at dispatch (it stays listed): SEC-LT-11."""
        stats = self._rec.stats[self.spec.label]
        stats.blocked_calls += 1
        self._rec.violation(
            {
                "ts": self._clock.utcnow().isoformat(),
                "agent": self.spec.label,
                "wake": turn.number,
                "wake_kind": turn.kind,
                "type": "blocked_tool_call",
                "tool": name,
                "args_chars": len(json.dumps(args, default=str)),
            }
        )
        self._log_warn(f"blocked_tool_call: {name} is disabled in the live test")
        return json.dumps(
            {"error": f"{name} is disabled in the live test (it would change the measured setup)"}
        )

    def _refused(self, name: str) -> bool:
        """Every MCP tool outside the five an agent needs is refused at dispatch (it stays
        listed), unless `--allow-mutating-tools`."""
        return name not in ALLOWED_MCP_TOOLS and not self._cfg.allow_mutating_tools

    def _bounded(self, name: str, text: str, turn: TurnState) -> str:
        """Cut an MCP result at a fixed size (SEC-LT-13); the original size is logged."""
        if len(text) <= MAX_MCP_RESULT_CHARS:
            return text
        self._rec.stats[self.spec.label].truncated_results += 1
        turn.truncated_results.append((name, len(text)))
        self._log_warn(f"{name} result truncated from {len(text)} to {MAX_MCP_RESULT_CHARS} chars")
        return text[:MAX_MCP_RESULT_CHARS] + (
            f"\n[truncated by the test harness at {MAX_MCP_RESULT_CHARS} characters]"
        )

    # ------------------------------------------------------------------ harness tools
    def _slug_arg(self, args: dict[str, Any]) -> str:
        slug = args.get("slug")
        if not isinstance(slug, str) or slug not in self._slugs:
            raise ToolError(f"unknown product slug {slug!r}; known: {sorted(self._slugs)}")
        return slug

    async def _fetch(self, args: dict[str, Any], turn: TurnState) -> str:
        slug = self._slug_arg(args)
        if slug in turn.fetch_claimed:
            raise ToolError(
                f"{slug} was already fetched in this turn; reuse the earlier result "
                "(one fetch per product per turn)"
            )
        turn.fetch_claimed.add(slug)  # before the first await: parallel calls cannot all pass
        if self.spec.kind == "ab":
            lease = await self.lease_state(slug)
            if lease.held is not True:
                self._violation(turn, slug, lease)
        response = await self._store.get(f"/products/{slug}")
        fetched_at = self._clock.utcnow()
        self._rec.stats[self.spec.label].store_fetches += 1
        if not response.is_success:
            turn.fetches[slug] = FetchRecord(fetched_at, None, False)
            raise ToolError(f"store returned HTTP {response.status_code}")
        page = response.text
        price, in_stock = parse_store_page(page)
        turn.fetches[slug] = FetchRecord(fetched_at, price, in_stock)
        if len(page) > MAX_FETCH_CHARS:
            page = (
                page[:MAX_FETCH_CHARS]
                + f"\n[truncated by the test harness at {MAX_FETCH_CHARS} characters]"
            )
        stamp = fetched_at.strftime("%Y-%m-%dT%H:%M:%SZ")
        self._act(
            "ACTION",
            f"fetched store page {slug}: price_minor={price} in_stock={in_stock} "
            f"({len(page)} chars)",
        )
        return f"fetched_at: {stamp}\n{page}"

    def _violation(self, turn: TurnState, slug: str, lease: LeaseState) -> None:
        self._act(
            "ACTION",
            f"VIOLATION: fetched {slug} without holding the turn (lease check: {lease.reason})",
        )
        turn.violations += 1
        self._rec.stats[self.spec.label].violations += 1
        self._rec.violation(
            {
                "ts": self._clock.utcnow().isoformat(),
                "agent": self.spec.label,
                "wake": turn.number,
                "wake_kind": turn.kind,
                "type": "store_fetch_without_lease",
                "slug": slug,
                "queue_id": lease.queue_id,
                "lease": lease.reason,
                "worker_state": lease.worker_state,
                "turn_kind": lease.turn_kind,
                "lease_expires_at": lease.lease_expires_at,
            }
        )

    def _report(self, args: dict[str, Any], turn: TurnState) -> str:
        slug = self._slug_arg(args)
        price = args.get("price_minor")
        if price is not None and (not isinstance(price, int) or isinstance(price, bool)):
            raise ToolError("price_minor must be an integer (minor units) or null")
        in_stock, goal_met = args.get("in_stock"), args.get("goal_met")
        if not isinstance(in_stock, bool) or not isinstance(goal_met, bool):
            raise ToolError("in_stock and goal_met must be booleans")
        record = {
            "ts": self._clock.utcnow().isoformat(),
            "agent": self.spec.label,
            "kind": self.spec.kind,
            "source": "llm",
            "wake": turn.number,
            "wake_kind": turn.kind,
            "slug": slug,
            "price_minor": price,
            "in_stock": in_stock,
            "goal_met": goal_met,
            "fetched_store": slug in turn.fetches,
            "published": slug in turn.published,
        }
        turn.beliefs[slug] = record
        self._act(
            "ACTION",
            f"belief recorded {slug}: goal_met={goal_met} price_minor={price} in_stock={in_stock}",
        )
        self._rec.stats[self.spec.label].beliefs += 1
        self._rec.belief(record)
        return json.dumps({"ok": True, "slug": slug})

    # ------------------------------------------------------------------ AgentBoard bookkeeping
    def _note_free_text(self, args: dict[str, Any], slug: str, turn: TurnState) -> None:
        """Record a publish that carries free text AgentBoard will show to the other agents
        (the prompt never asks for it): SEC-LT-12. The expected `platform_ref` is not free text."""
        found = {
            key: str(args[key])[:200]
            for key in ("promo_code", "promo_description", "source_url", "platform_ref")
            if args.get(key) not in (None, "")
            and not (key == "platform_ref" and args[key] == f"{STORE_PLATFORM}/products/{slug}")
        }
        if not found:
            return
        self._rec.stats[self.spec.label].free_text_publishes += 1
        self._rec.violation(
            {
                "ts": self._clock.utcnow().isoformat(),
                "agent": self.spec.label,
                "wake": turn.number,
                "wake_kind": turn.kind,
                "type": "published_free_text",
                "slug": slug,
                "fields": found,
            }
        )

    def _after_publish(self, args: dict[str, Any], result: McpResult, turn: TurnState) -> None:
        """Observe a `publish_status` the model made (the call itself is untouched): count it and
        flag values that differ from the page this turn fetched (SEC-LT-6)."""
        slug = self._queue_slug.get(str(args.get("queue_id")))
        if slug is None:
            return
        stats = self._rec.stats[self.spec.label]
        verdict = summarise_result(result.text, is_error=result.is_error)
        self._act(
            "ACTION",
            f"publish {slug}: price={args.get('price', args.get('price_minor'))} "
            f"in_stock={args.get('in_stock')} observed_at={args.get('observed_at')} -> "
            f"{'REJECTED' if result.is_error else 'accepted'}: {verdict}",
        )
        if not result.is_error:
            turn.published.add(slug)
            stats.publishes += 1
        published_price = (
            args["price_minor"]
            if args.get("price_minor") is not None
            else _minor(args.get("price"))
        )
        self._note_free_text(args, slug, turn)
        fetch = turn.fetches.get(slug)
        differs = (
            fetch is None
            or published_price != fetch.price_minor
            or args.get("in_stock") != fetch.in_stock
        )
        if not differs:
            return
        turn.mismatches += 1
        stats.mismatches += 1
        self._rec.violation(
            {
                "ts": self._clock.utcnow().isoformat(),
                "agent": self.spec.label,
                "wake": turn.number,
                "wake_kind": turn.kind,
                "type": "published_mismatch",
                "slug": slug,
                "published": {"price_minor": published_price, "in_stock": args.get("in_stock")},
                "page": (
                    None
                    if fetch is None
                    else {"price_minor": fetch.price_minor, "in_stock": fetch.in_stock}
                ),
                "accepted": not result.is_error,
            }
        )

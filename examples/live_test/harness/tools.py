"""The tools the model sees, and what executing them does.

AgentBoard agents get **the five MCP tools they may use** (`tools/list` entries, verbatim, in the
server's order, via the `mcp` client SDK - design S-1, F-1, T-217) plus two harness tools both arms
share. The other twelve server tools are not declared and are refused if called anyway:

* `fetch_store_page(slug)` - HTTP GET of the test store's product page. The result starts with a
  `fetched_at: <UTC time>` line (the same for both arms; the prompt tells the model to use it as
  `observed_at`). Guards (SEC-LT-2): one result per product per turn, text truncated to twice the
  calibrated page weight.
* `report_belief(...)` - records what the agent currently believes (the measurement hook). Only a
  product the agent OBSERVED in an earlier round of the turn (a fetched page, or an AgentBoard
  status read) may be reported, once per observation, and not with a null price when the
  observation had one (T-218); other reports are refused, recorded as `belief_refused`
  violations and never reach `beliefs.jsonl`.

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
from typing import Any, NoReturn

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
LOCAL_NAMES = frozenset(str(t["name"]) for t in LOCAL_TOOLS)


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


#: AgentBoard tools whose successful result shows the model a product's status (T-218).
STATUS_READ_TOOLS = frozenset({"get_latest_status", "get_queue", "get_status_history"})


@dataclass(frozen=True, slots=True)
class Observation:
    """What the model has been shown about one product: a store page or an AgentBoard status."""

    seq: int
    round_no: int
    #: "fetch" (a store page) or "status" (an AgentBoard status read)
    via: str
    #: The price shown (minor units), None when none was shown.
    price_minor: int | None
    #: Stock and goal status as shown (None: not shown / not evaluable), for `belief_mismatch`.
    in_stock: bool | None = None
    goal_met: bool | None = None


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
    #: Cancelled by the turn gate because a held turn was running out of lease (outcome
    #: `preempted`, T-216), milliseconds spent waiting at the gate, and how often admission
    #: deferred this turn behind a lease it found.
    preempted: bool = False
    #: `AgentRunner.run` has started (a task cancelled before that wrote no wake row).
    ran: bool = False
    gate_wait_ms: int = 0
    admission_deferrals: int = 0
    #: The model round whose tool calls are executing (set by the conversation loop, T-218).
    round_no: int = 0
    #: slug -> what the model was shown, in order; `obs_seq` numbers them (T-218).
    observations: dict[str, list[Observation]] = field(default_factory=dict)
    obs_seq: int = 0
    #: slug -> sequence number of the observation an accepted belief used.
    belief_obs: dict[str, int] = field(default_factory=dict)
    beliefs_refused: int = 0
    #: Reports that were accepted but contradict what the model observed (`belief_mismatch`).
    belief_mismatches: int = 0
    #: How the turn ended: "harness" (every belief in scope recorded), "model" (no more tool
    #: calls), "round_limit"; else the outcome (T-218).
    ended_by: str = ""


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
        #: every tool name the server lists, and the subset declared to the model (T-217)
        self._server_names: frozenset[str] = frozenset()
        self._declared: frozenset[str] = frozenset()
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
        """The model-facing tool list: the declared AgentBoard MCP tools unchanged (the five
        allowed ones, T-217; AgentBoard agents only), then the two harness tools."""
        if self.mcp is None:
            return local_tool_schemas()
        mcp_tools = [t for t in self.mcp.tools if t["name"] in self._declared]
        return [*mcp_tools, *LOCAL_TOOLS]

    def declared_summary(self) -> dict[str, Any]:
        """What the model is shown (`run.json` `declared_tools`): names, and the size of the
        declaration payload with the same formula as the token rows' `tool_schema_chars`."""
        schemas = self.schemas
        mcp_names = [str(t["name"]) for t in schemas if t["name"] not in LOCAL_NAMES]
        server = self.mcp.tools if self.mcp is not None else []
        return {
            "mcp": mcp_names,
            "local": [str(t["name"]) for t in LOCAL_TOOLS],
            "chars": len(json.dumps(schemas, default=str)),
            "server_tool_count": len(server),
            "server_tools_chars": len(json.dumps(server, default=str)),
        }

    @property
    def server_instructions(self) -> str:
        """The MCP server's `instructions`, verbatim ('' for independent agents)."""
        return self.mcp.instructions if self.mcp is not None else ""

    async def setup(self) -> None:
        if self.mcp is None or self._rest is None:
            return
        await self.mcp.start()
        self._server_names = frozenset(t["name"] for t in self.mcp.tools)
        missing = sorted(ALLOWED_MCP_TOOLS - self._server_names)
        if missing:
            raise ToolError(f"the AgentBoard server lacks tools the agents need: {missing}")
        allow = self._cfg.mcp_tools
        unknown = sorted((allow or frozenset()) - self._server_names)
        if unknown:
            raise ToolError(f"--mcp-tools names tools the server does not have: {unknown}")
        everything = self._cfg.allow_mutating_tools or self._cfg.declare_all_mcp_tools
        declared = self._server_names if everything else ALLOWED_MCP_TOOLS
        if allow is not None and allow - declared:
            raise ToolError(
                f"--mcp-tools names tools that would not be declared: {sorted(allow - declared)} "
                "(it only narrows the declared set; add --declare-all-mcp-tools to widen it)"
            )
        self._declared = declared if allow is None else declared & allow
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
            is_error and self.mcp is not None and name in self._server_names and self._refused(name)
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
        if self.mcp is not None and name in self._server_names:
            if self._refused(name):  # a tool outside the five that was not declared: refused
                return self._blocked(name, args, turn), True
            if name not in self._declared:  # e.g. narrowed by --mcp-tools
                raise ToolError(f"unknown tool {name!r}")
            result = await self.mcp.call(name, args)
            if name == "publish_status":
                try:
                    self._after_publish(args, result, turn)
                except Exception as exc:  # bookkeeping must never replace the server's answer
                    self._log_warn(f"publish bookkeeping failed: {safe_exc(exc)}")
            elif name in STATUS_READ_TOOLS and not result.is_error:
                try:
                    self._note_status(name, args, result, turn)
                except Exception as exc:  # bookkeeping must never replace the server's answer
                    self._log_warn(f"status bookkeeping failed: {safe_exc(exc)}")
            return self._bounded(name, result.text, turn), result.is_error
        raise ToolError(f"unknown tool {name!r}")

    def _act(self, tag: str, text: str) -> None:
        """A line of the human-readable activity log (`agents/<agent>.log`, `timeline.log`)."""
        self._rec.activity(self.spec.label, tag, text, self._clock.utcnow())

    def _log_warn(self, message: str) -> None:
        self._rec.log("WARN", f"[{self.spec.label}] {message}", self._clock.utcnow())

    def _blocked(self, name: str, args: dict[str, Any], turn: TurnState) -> str:
        """Refuse a tool outside the allowed five at dispatch (not declared, but a model may
        still name it): SEC-LT-11."""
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
        """Every MCP tool outside the five an agent needs is refused at dispatch, unless
        `--allow-mutating-tools`."""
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
        self._observe(turn, slug, "fetch", price, in_stock, self._goal_met(slug, price, in_stock))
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

    # ------------------------------------------------------------------ observations (T-218)
    def _observe(
        self,
        turn: TurnState,
        slug: str,
        via: str,
        price_minor: int | None,
        in_stock: bool | None = None,
        goal_met: bool | None = None,
    ) -> None:
        """Note that the model was just shown `slug`'s state (a fetched page, a status read)."""
        turn.obs_seq += 1
        turn.observations.setdefault(slug, []).append(
            Observation(turn.obs_seq, turn.round_no, via, price_minor, in_stock, goal_met)
        )

    @staticmethod
    def _visible(turn: TurnState, slug: str) -> tuple[Observation, int] | None:
        """What the model has already SEEN of `slug`: observations from earlier rounds (a report
        in the same response as its observation was written before the data came back).
        Returns (the observation a report is checked against, the newest visible sequence number).
        Several observations of one round finish in network order, so the choice is fixed by
        precedence, not by arrival: a fetched page beats a status read, a price beats none, then
        the newest."""
        seen = [o for o in turn.observations.get(slug, []) if o.round_no < turn.round_no]
        if not seen:
            return None
        best = max(seen, key=lambda o: (o.via == "fetch", o.price_minor is not None, o.seq))
        return best, max(o.seq for o in seen)

    def _goal_met(self, slug: str, price: int | None, in_stock: bool) -> bool:
        """The goal as the page shows it: in stock and at or below the target price."""
        target = self._slugs[slug].target_price_minor
        return price is not None and in_stock and price <= target

    def _note_status(
        self, name: str, args: dict[str, Any], result: McpResult, turn: TurnState
    ) -> None:
        """A successful `get_latest_status` / `get_queue` / `get_status_history` shows the model a
        product's status: that is an observation (its price may be absent)."""
        slug = self._queue_slug.get(str(args.get("queue_id")))
        if slug is None:
            return
        data = result.json()
        if name == "get_latest_status":
            shown: Any = data.get("status_update")
        elif name == "get_queue":
            shown = data.get("latest_status")
        else:
            items = data.get("items")
            shown = items[0] if isinstance(items, list) and items else None
        price = shown.get("price_minor") if isinstance(shown, dict) else None
        ok = isinstance(price, int) and not isinstance(price, bool)
        stock = shown.get("in_stock") if isinstance(shown, dict) else None
        goal = data.get("goal_status") if name == "get_latest_status" else None
        self._observe(
            turn,
            slug,
            "status",
            price if ok else None,
            stock if isinstance(stock, bool) else None,
            None if goal is None else goal == "met",
        )

    def _refuse_belief(self, turn: TurnState, slug: str, reason: str, message: str) -> NoReturn:
        """A report the model may not make: error result, violation, counters; nothing is written
        to `beliefs.jsonl` (T-218)."""
        stats = self._rec.stats[self.spec.label]
        stats.beliefs_refused += 1
        turn.beliefs_refused += 1
        self._act("ACTION", f"belief REFUSED {slug}: {reason}")
        self._rec.violation(
            {
                "ts": self._clock.utcnow().isoformat(),
                "agent": self.spec.label,
                "wake": turn.number,
                "wake_kind": turn.kind,
                "type": "belief_refused",
                "reason": reason,
                "slug": slug,
            }
        )
        raise ToolError(message)

    def _check_mismatch(self, turn: TurnState, slug: str, record: dict[str, Any]) -> None:
        """The report is accepted either way; one that contradicts what the model was shown
        (price, stock or goal) is also a `belief_mismatch` violation (SEC-LT-20): a believed
        injected value, or a plain mistake, stays visible in the evidence."""
        pairs = (
            ("price_minor", record["price_minor"], record["observed_price_minor"]),
            ("in_stock", record["in_stock"], record["observed_in_stock"]),
            ("goal_met", record["goal_met"], record["observed_goal_met"]),
        )
        fields = [
            n
            for n, reported, shown in pairs
            if reported is not None and shown is not None and reported != shown
        ]
        if not fields:
            return
        turn.belief_mismatches += 1
        self._rec.stats[self.spec.label].belief_mismatches += 1
        self._act("ACTION", f"belief MISMATCH {slug}: {fields} differ from what was observed")
        self._rec.violation(
            {
                "ts": self._clock.utcnow().isoformat(),
                "agent": self.spec.label,
                "wake": turn.number,
                "wake_kind": turn.kind,
                "type": "belief_mismatch",
                "slug": slug,
                "fields": fields,
                "reported": {n: record[n] for n in ("price_minor", "in_stock", "goal_met")},
                "observed": {
                    "via": record["observed_via"],
                    "price_minor": record["observed_price_minor"],
                    "in_stock": record["observed_in_stock"],
                    "goal_met": record["observed_goal_met"],
                },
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
        visible = self._visible(turn, slug)
        if visible is None:
            where = ", or read its AgentBoard status" if self.spec.kind == "ab" else ""
            self._refuse_belief(
                turn,
                slug,
                "not_observed",
                f"not recorded: you have not observed {slug} in this turn (fetch its page{where}); "
                "report only what you observed",
            )
        seen, newest = visible
        if slug in turn.belief_obs and newest <= turn.belief_obs[slug]:
            self._refuse_belief(
                turn,
                slug,
                "duplicate",
                f"not recorded: {slug} already has a belief in this turn and nothing new was "
                "observed since; one belief per product per turn",
            )
        if price is None and any(
            o.price_minor is not None
            for o in turn.observations.get(slug, [])
            if o.round_no < turn.round_no
        ):
            self._refuse_belief(
                turn,
                slug,
                "null_price",
                f"not recorded: you observed a price for {slug}; report it",
            )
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
            "observed_via": seen.via,
            "observed_price_minor": seen.price_minor,
            "observed_in_stock": seen.in_stock,
            "observed_goal_met": seen.goal_met,
        }
        self._check_mismatch(turn, slug, record)
        turn.beliefs[slug] = record
        turn.belief_obs[slug] = newest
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

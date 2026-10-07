"""Ground truth and run evidence (design F-9, LT-2): pre-flight, arming the store, `run.json`,
the 30 s queue samples, and the end-of-run server snapshots. All of it is code - no tokens.

Everything here reads AgentBoard through read-only REST (`/v1/me`, `GET /v1/queues`, the status
history). `GET /v1/queues/{id}` is never used for sampling.
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from importlib import metadata
from typing import Any

import httpx

from examples.live_test import profile

from .clock import Clock
from .config import (
    HTTP_TIMEOUT_SECONDS,
    MAX_OUTPUT_TOKENS,
    MODEL_ID,
    PRICING,
    PROVIDER,
    THINKING_LEVEL,
    HarnessConfig,
)
from .recorder import Recorder, safe_exc
from .tools import Toolbox

_AB_NAME = re.compile(r"ab-\d+")
#: A missed turn is tolerated (one is recorded); two mean the agent is on its way to quarantine.
MAX_PREFLIGHT_MISSES = 1
HISTORY_PAGE_LIMIT = 100
HISTORY_MAX_PAGES = 5

#: Per-unit cost estimates behind the projected cost (DESIGN section 3.2 / 4: est.).
_EST_AB_TURN_USD = 0.01
_EST_AGENT_WAKE_USD = 0.006
_EST_INDEPENDENT_WAKE_USD = 0.016
_CHECK_CYCLE_SECONDS = 235.0
_VERIFICATION_CYCLE_SECONDS = 225.0
_GOAL_CHANGE_WAKES_PER_15_MIN = 3
#: Agrees per round at 4 agents (v = 3, q = 2), where `_VERIFICATION_CYCLE_SECONDS` was fitted.
_FITTED_AGREES = 2
_MIN_CONSENSUS_MEMBERS = 3
#: A claim lands a few seconds after the run starts and the others need a probe to notice `met`.
_ROUND_MARGIN_SECONDS = 30.0


class PreflightError(Exception):
    """The run must not start; the message lists every problem found."""


def expected_consensus(cfg: HarnessConfig) -> dict[str, Any] | None:
    """What one consensus round is expected to need with this many AgentBoard agents (DESIGN 11.2):
    seats, agrees needed and the estimated seconds from claim to corroboration; None below 3 agents
    (a lone validator never corroborates). `fits_run` is whether a round ends inside the run."""
    members = len([a for a in cfg.agents if a.kind == "ab"])
    if members < _MIN_CONSENSUS_MEMBERS:
        return None
    round_seconds = profile.expected_round_seconds(members)
    return {
        "members": members,
        "validators": min(members - 1, profile.CONSENSUS_MAX_VALIDATORS),
        "required": profile.consensus_required_for(members),
        "round_seconds_est": round_seconds,
        "step_seconds_est": profile.CONSENSUS_STEP_SECONDS,
        "fits_run": cfg.run_seconds >= round_seconds + _ROUND_MARGIN_SECONDS,
    }


def projected_cost_usd(cfg: HarnessConfig) -> float:
    """The design's back-of-envelope cost of this run (an estimate, printed at start): fleet queue
    turns shared by the AgentBoard agents, per-agent first and goal-change wakes, the control
    agent's status reads, and the independent agents' wakes."""
    ab = [a for a in cfg.agents if a.kind == "ab"]
    ind = [a for a in cfg.agents if a.kind == "independent"]
    run = cfg.run_seconds
    total = 0.0
    if ab:
        # the verification term was fitted at 4 agents (q = 2 agrees per round); it scales with q(N)
        q = profile.consensus_required_for(len(ab))
        verification = (q / _FITTED_AGREES) * run / _VERIFICATION_CYCLE_SECONDS
        turns = len(cfg.products) * run / _CHECK_CYCLE_SECONDS + verification
        wakes = 1 + _GOAL_CHANGE_WAKES_PER_15_MIN * run / 900.0
        total += turns * _EST_AB_TURN_USD + len(ab) * wakes * _EST_AGENT_WAKE_USD
        if any(a.label == cfg.control_agent for a in ab):
            total += (run // cfg.ind_wake_seconds) * _EST_AGENT_WAKE_USD
    total += len(ind) * math.ceil(run / cfg.ind_wake_seconds) * _EST_INDEPENDENT_WAKE_USD
    return total


def _sdk_version() -> str | None:
    try:
        return metadata.version("google-genai")
    except metadata.PackageNotFoundError:
        return None


def _aware(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


class Evidence:
    def __init__(
        self,
        cfg: HarnessConfig,
        recorder: Recorder,
        clock: Clock,
        toolboxes: dict[str, Toolbox],
    ) -> None:
        self._cfg = cfg
        self._rec = recorder
        self._clock = clock
        self._all_boxes = toolboxes
        self._boxes = {label: tb for label, tb in toolboxes.items() if tb.spec.kind == "ab"}
        self.run_id: str | None = None
        self.store_started_at: str | None = None
        self._run_json: dict[str, Any] = {}

    def declared_tools(self) -> dict[str, Any]:
        """What each arm's model is shown (T-217): names and declaration size, from the first
        AgentBoard toolbox and the first independent one (an absent arm is left out)."""
        out: dict[str, Any] = {}
        for arm, kind in (("agentboard", "ab"), ("independent", "independent")):
            box = next((tb for tb in self._all_boxes.values() if tb.spec.kind == kind), None)
            if box is not None:
                out[arm] = box.declared_summary()
        return out

    def declared_line(self) -> str:
        """`declared_tools` in one line for `summary.md`."""
        parts = []
        for arm, label in (("agentboard", "AgentBoard"), ("independent", "independent")):
            info = self.declared_tools().get(arm)
            if info is not None:
                parts.append(
                    f"{label} {len(info['mcp'])} MCP + {len(info['local'])} harness "
                    f"({info['chars']} chars)"
                )
        return ", ".join(parts)

    def _reader(self) -> Toolbox | None:
        return next(iter(self._boxes.values()), None)

    def _log(self, level: str, message: str) -> None:
        self._rec.log(level, message, self._clock.utcnow())

    # ------------------------------------------------------------------ pre-flight
    async def preflight(self) -> None:
        """Refuse to start unless AgentBoard holds exactly the seeded live-test state: every
        AgentBoard agent active, unquarantined, at most one missed turn, both queues pristine, no
        status published yet, nothing but live-test queues and `ab-N` agents on the server."""
        reader = self._reader()
        if reader is None:
            return
        problems: list[str] = []
        report: dict[str, Any] = {"agents": {}, "queues": {}}
        own_queues = set(self._cfg.queues.values())
        for label, box in self._boxes.items():
            await self._check_agent(label, box, own_queues, problems, report)
        try:
            listing = await reader.rest_get("/v1/queues", {"limit": str(HISTORY_PAGE_LIMIT)})
            items = {str(i["id"]): i for i in listing["items"]}
        except Exception as exc:
            problems.append(f"cannot list the queues on the server: {safe_exc(exc)}")
            items = {}
            listing = {}
        foreign = sorted(set(items) - own_queues)
        if foreign or listing.get("next_cursor"):
            problems.append(
                f"the server holds queues that are not the live-test queues: {len(foreign)} found "
                "(this is not a throwaway live-test server)"
            )
        for slug, queue_id in self._cfg.queues.items():
            item = items.get(queue_id)
            if item is None:
                problems.append(f"queue {slug} ({queue_id}) is not on the server")
                continue
            report["queues"][slug] = {
                "queue_id": queue_id,
                "members_count": item.get("members_count"),
                "publishers_24h": item.get("publishers_24h"),
                "worker_state": (item.get("worker") or {}).get("state"),
            }
            if item.get("members_count") != len(self._boxes):
                problems.append(
                    f"queue {slug}: {item.get('members_count')} members, "
                    f"expected {len(self._boxes)}"
                )
            if item.get("publishers_24h"):
                problems.append(f"queue {slug}: a status was already published (not pristine)")
        report["problems"] = problems
        self._rec.write_json("preflight.json", report)
        if problems:
            for problem in problems:
                self._log("ERROR", f"pre-flight: {problem}")
            raise PreflightError("; ".join(problems))
        self._log("INFO", f"pre-flight ok: {len(self._boxes)} agents, {len(own_queues)} queues")

    async def _check_agent(
        self,
        label: str,
        box: Toolbox,
        own_queues: set[str],
        problems: list[str],
        report: dict[str, Any],
    ) -> None:
        try:
            me = await box.rest_get("/v1/me")
        except Exception as exc:
            problems.append(f"{label}: cannot read /v1/me: {safe_exc(exc)}")
            return
        names = [str(a.get("name")) for a in me.get("agents", []) if isinstance(a, dict)]
        # `default` is the agent every account is born with; anything else must be an ab-N
        foreign = [n for n in names if n != "default" and not _AB_NAME.fullmatch(n)]
        if foreign:
            problems.append(f"{label}: the account holds agents not named ab-N: {foreign}")
        if (me.get("agent") or {}).get("name") != box.spec.agent_name:
            problems.append(f"{label}: the key does not belong to agent {box.spec.agent_name!r}")
        now = _aware(me.get("server_time")) or self._clock.utcnow()
        misses = 0
        seen: set[str] = set()
        for m in me.get("memberships", []):
            queue_id = str(m.get("queue_id"))
            seen.add(queue_id)
            if queue_id not in own_queues:
                problems.append(f"{label}: member of a queue that is not a live-test queue")
                continue
            slug = self._cfg.queue_slug[queue_id]
            quarantined = _aware(m.get("quarantined_until"))
            missed = int(m.get("consecutive_misses") or 0)
            misses = max(misses, missed)
            if not m.get("active"):
                problems.append(f"{label}: membership of {slug} is not active")
            if quarantined is not None and quarantined > now:
                problems.append(f"{label}: quarantined on {slug} until {quarantined.isoformat()}")
            if missed > MAX_PREFLIGHT_MISSES:
                problems.append(f"{label}: {missed} missed turns on {slug} (limit 1)")
            if m.get("publish_count"):
                problems.append(f"{label}: already published on {slug}")
        for slug, queue_id in self._cfg.queues.items():
            if queue_id not in seen:
                problems.append(f"{label}: not a member of {slug}")
        report["agents"][label] = {"consecutive_misses": misses, "agent_names": names}

    # ------------------------------------------------------------------ arming and run.json
    async def arm_store(self) -> None:
        """`POST /operator/run/start`: reset both products, write the `run_start` marker and start
        the schedule clock; scheduled offsets count from this moment (CR-LT-1, S-3)."""
        if self._cfg.operator_token is None:
            return
        async with httpx.AsyncClient(
            base_url=self._cfg.store_url,
            transport=self._cfg.store_transport,
            timeout=HTTP_TIMEOUT_SECONDS,
            trust_env=False,
        ) as client:
            response = await client.post(
                "/operator/run/start",
                headers={"Authorization": f"Bearer {self._cfg.operator_token}"},
            )
        if not response.is_success:
            raise PreflightError(
                f"the store refused /operator/run/start: HTTP {response.status_code}"
            )
        data = response.json()
        self.run_id = str(data["run_id"])
        self.store_started_at = str(data["started_at"])
        self._log("INFO", f"store armed: run_id={self.run_id} started_at={self.store_started_at}")

    def write_run_json(self, t0: datetime, pacing: dict[str, Any] | None = None) -> None:
        cfg = self._cfg
        ab = [a.label for a in cfg.agents if a.kind == "ab"]
        ind = [a.label for a in cfg.agents if a.kind == "independent"]
        self._run_json = {
            "run_id": self.run_id,
            "mode": cfg.mode,
            "provider": PROVIDER,
            "model": MODEL_ID,
            "thinking_level": THINKING_LEVEL,
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "sdk_version": _sdk_version(),
            "schema_fallback": cfg.schema_fallback,
            "pricing": {
                "input_per_mtok": PRICING.input_per_mtok,
                "output_per_mtok": PRICING.output_per_mtok,
                "cache_read_per_mtok": PRICING.cache_read_per_mtok,
                "output_includes_thinking": True,
                "source": PRICING.source,
                "as_of": PRICING.as_of,
            },
            "pacing": pacing,
            "t0": t0.isoformat(),
            "store_started_at": self.store_started_at,
            "cadences": {
                "ab_probe_seconds": cfg.probe_seconds,
                "ind_wake_seconds": cfg.ind_wake_seconds,
                "status_read_seconds": cfg.ind_wake_seconds,
                "sample_seconds": cfg.sample_seconds,
                "turn_timeout_seconds": cfg.turn_timeout_seconds,
                "run_seconds": cfg.run_seconds,
            },
            "arms": {
                "agentboard": ab,
                "independent": ind,
                "llm_polling_control": cfg.control_agent if cfg.control_agent in ab else None,
            },
            "caps": {"global_usd": cfg.cost_cap_usd, "per_agent_usd": cfg.agent_cap_usd},
            "projected_cost_usd": round(projected_cost_usd(cfg), 4),
            "expected_consensus": expected_consensus(cfg),
            "mcp_tools_allowlist": None if cfg.mcp_tools is None else sorted(cfg.mcp_tools),
            "declare_all_mcp_tools": cfg.declare_all_mcp_tools,
            "declared_tools": self.declared_tools(),
            "queues": dict(cfg.queues),
            "ab_base_url": cfg.ab_base_url,
            "store_url": cfg.store_url,
            **cfg.meta,
        }
        self._rec.write_json("run.json", self._run_json)

    def finish_run_json(
        self, reason: str, ended: datetime, *, damaged: dict[str, dict[str, str]] | None = None
    ) -> None:
        if self._run_json:
            self._run_json.update({"stop_reason": reason, "ended_at": ended.isoformat()})
            if damaged:
                self._run_json["damaged"] = damaged
            self._rec.write_json("run.json", self._run_json)

    # ------------------------------------------------------------------ samples and snapshots
    async def sample_queues(self) -> None:
        """One `queue-samples.jsonl` line per product: the server's own rotation state."""
        reader = self._reader()
        if reader is None:
            return
        try:
            listing = await reader.rest_get("/v1/queues", {"limit": str(HISTORY_PAGE_LIMIT)})
            items = {str(i["id"]): i for i in listing["items"]}
        except Exception as exc:
            self._log("WARN", f"queue sample failed: {safe_exc(exc)}")
            return
        now = self._clock.utcnow().isoformat()
        for slug, queue_id in self._cfg.queues.items():
            worker = (items.get(queue_id) or {}).get("worker") or {}
            self._rec.queue_sample(
                {
                    "ts": now,
                    "slug": slug,
                    "worker_state": worker.get("state"),
                    "assignee_agent_id": worker.get("current_assignee_agent_id"),
                    "turn_kind": worker.get("turn_kind"),
                    "lease_expires_at": worker.get("lease_expires_at"),
                }
            )

    async def finalize(self) -> None:
        """End-of-run server snapshots: status history per queue, `/v1/me` per agent."""
        reader = self._reader()
        if reader is None:
            return
        for slug, queue_id in self._cfg.queues.items():
            try:
                self._rec.write_json(
                    f"status-history-{slug}.json", await self._history(reader, slug, queue_id)
                )
            except Exception as exc:
                self._log("WARN", f"status history of {slug} not saved: {safe_exc(exc)}")
        for label, box in self._boxes.items():
            try:
                self._rec.write_json(f"whoami-{label}-end.json", await box.rest_get("/v1/me"))
            except Exception as exc:
                self._log("WARN", f"/v1/me of {label} not saved: {safe_exc(exc)}")

    @staticmethod
    async def _history(reader: Toolbox, slug: str, queue_id: str) -> dict[str, Any]:
        items: list[Any] = []
        cursor: str | None = None
        complete = False
        for _ in range(HISTORY_MAX_PAGES):
            params = {"limit": str(HISTORY_PAGE_LIMIT)}
            if cursor:
                params["cursor"] = cursor
            page = await reader.rest_get(f"/v1/queues/{queue_id}/status", params)
            items.extend(page.get("items", []))
            cursor = page.get("next_cursor")
            if not cursor:
                complete = True
                break
        return {"slug": slug, "queue_id": queue_id, "complete": complete, "items": items}

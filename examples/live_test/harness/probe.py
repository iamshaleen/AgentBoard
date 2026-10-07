"""The code-driven half of an AgentBoard agent (design S-2): who may check, and what changed.

Every `probe_seconds` the harness calls `whoami(active_only=true)` over MCP **in code** (0 tokens)
and reads `get_latest_status` per queue (`whoami` carries no price or goal status, so the second
read stays; like any MCP agent's call it may lazily advance a due queue in-request, CR-LT-34).
The result decides when a *model* turn is worth paying for. A model turn starts only

* on the first probe (`first`: read AgentBoard, report beliefs),
* per queue when this agent holds a turn - regular or verification (`turn`: fetch, publish),
* when this agent's goal status for a queue changes by something other than its own turn
  (`state_change`: so it can act on the result).

At every other moment the belief is recorded by code from the shared status (`beliefs.jsonl`
`source: code`: on change plus a 180 s heartbeat). One model turn per held assignment (an
assignment already given a turn is not given a second one; the loop re-runs a failed turn once),
never two for one queue at a time. A held turn outranks a `state_change` turn of the same queue and
every other non-held turn of the agent: the agent runs ONE model turn at a time (`gate.py`, T-216),
held turns first.

Two health signals come out of the same reads (no extra calls): consecutive `whoami` failures (an
agent that cannot be reached for one lease is *deaf*, CR-LT-27) and a tripwire on the agent's
own memberships - a missing or inactive membership, or a changed goal, means the arm was
damaged (SEC-LT-11).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .clock import Clock
from .config import BELIEF_HEARTBEAT_SECONDS, HarnessConfig
from .mcp_client import McpError
from .recorder import Recorder, safe_exc
from .tools import Toolbox


@dataclass(frozen=True, slots=True)
class Dispatch:
    """One model turn the probe wants started."""

    kind: str  # first | turn | state_change
    slug: str | None = None
    turn_kind: str | None = None  # regular | verification (kind == "turn")
    lease_expires_at: str | None = None
    #: What changed (kind == "state_change"): (old, new) goal status.
    change: tuple[str, str] | None = None


GoalSig = tuple[str, bool | None]


def _goal_sig(latest: dict[str, Any]) -> GoalSig:
    return (str(latest.get("goal_status")), latest.get("goal_reached"))


@dataclass(slots=True)
class AbProbe:
    cfg: HarnessConfig
    toolbox: Toolbox
    recorder: Recorder
    clock: Clock
    first_done: bool = False
    #: Monotonic time the current run of failed `whoami` probes began, and its length.
    fail_since: float | None = None
    fail_streak: int = 0
    #: slug -> the seeded goal (JSON) seen on the first poll; reason -> text of arm damage found.
    goal_base: dict[str, str] = field(default_factory=dict)
    damage: dict[str, str] = field(default_factory=dict)
    goal: dict[str, GoalSig] = field(default_factory=dict)
    handled: set[tuple[str, str]] = field(default_factory=set)
    _last_belief: dict[str, tuple[tuple[Any, ...], float]] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return self.toolbox.spec.label

    def _log(self, level: str, message: str) -> None:
        self.recorder.log(level, f"[{self.label}] {message}", self.clock.utcnow())

    def _probe_failed(self) -> None:
        stats = self.recorder.stats[self.label]
        stats.probe_errors += 1
        now = self.clock.monotonic()
        if self.fail_since is None:
            self.fail_since = now
        self.fail_streak += 1
        stats.probe_fail_streak_max = max(stats.probe_fail_streak_max, self.fail_streak)
        if not stats.deaf and now - self.fail_since >= self.cfg.deaf_after_seconds:
            stats.deaf = True
            self._log(
                "ERROR",
                f"DEAF: {self.fail_streak} failed probes in a row over "
                f"{now - self.fail_since:.0f}s - this agent cannot see its turns",
            )

    def _damaged(self, reason: str, text: str) -> None:
        if reason in self.damage:
            return
        self.damage[reason] = text
        self._log("ERROR", f"ARM DAMAGED: {text}")
        self.recorder.violation(
            {
                "ts": self.clock.utcnow().isoformat(),
                "agent": self.label,
                "wake": None,
                "type": "arm_damaged",
                "reason": reason,
                "detail": text,
            }
        )

    def _tripwire(self, by_queue: dict[str, dict[str, Any]]) -> None:
        for slug, queue_id in self.cfg.queues.items():
            member = by_queue.get(queue_id)
            if member is None or member.get("active") is False:
                self._damaged(f"membership:{slug}", f"membership of {slug} is missing or inactive")
                continue
            goal = json.dumps(member.get("goal"), sort_keys=True, default=str)
            base = self.goal_base.setdefault(slug, goal)
            if goal != base:
                self._damaged(f"goal:{slug}", f"the goal on {slug} changed from {base} to {goal}")

    def claim(
        self, queue_id: str, worker: dict[str, Any], busy: Callable[[str], str | None]
    ) -> Dispatch | None:
        """The held turn to start for this assignment, or None. Check-and-add on `handled` with
        no await in between: the probe and an admission check (`loop._held_found`) that see the
        same lease never dispatch it twice, and an assignment is not marked handled while a held
        turn of that queue is still running (it would then be lost). A held turn outranks a
        running `state_change` (it waits for it at the turn gate, or cancels it, T-216)."""
        slug = self.cfg.queue_slug.get(queue_id)
        if slug is None or worker.get("is_my_turn") is not True:
            return None
        key = (queue_id, str(worker.get("assigned_at") or worker.get("lease_expires_at")))
        if key in self.handled or busy(slug) == "turn":
            return None
        self.handled.add(key)
        return Dispatch(
            kind="turn",
            slug=slug,
            turn_kind=worker.get("turn_kind"),
            lease_expires_at=worker.get("lease_expires_at"),
        )

    async def poll(self, busy: Callable[[str], str | None]) -> list[Dispatch]:
        """One probe. `busy(slug)` returns the kind of the model turn running for that queue
        (`turn` / `state_change`), or None."""
        stats = self.recorder.stats[self.label]
        stats.probes += 1
        try:
            me = await self.toolbox.probe_whoami()
        except (McpError, ValueError, KeyError) as exc:
            self._probe_failed()
            self._log("WARN", f"whoami probe failed: {safe_exc(exc)}")
            return []
        self.fail_since, self.fail_streak = None, 0
        by_queue = {
            str(m["queue_id"]): m
            for m in me.get("memberships", [])
            if isinstance(m, dict) and "queue_id" in m
        }
        dispatches: list[Dispatch] = []
        if not self.first_done:
            self.first_done = True
            dispatches.append(Dispatch(kind="first"))
        self._tripwire(by_queue)
        for slug, queue_id in self.cfg.queues.items():
            running = busy(slug)
            latest = await self._latest(slug, queue_id)
            if latest is not None:
                self._record_belief(slug, latest)
            # A held turn comes first: that turn reads the state anyway, and its end refreshes
            # the goal baseline (so it is not also reported as a change).
            worker = (by_queue.get(queue_id) or {}).get("worker")
            if isinstance(worker, dict):
                dispatch = self.claim(queue_id, worker, busy)
                if dispatch is not None:
                    running = "turn"
                    dispatches.append(dispatch)
            if latest is None:
                continue
            sig = _goal_sig(latest)
            previous = self.goal.get(slug)
            if previous is None:
                self.goal[slug] = sig
            elif previous != sig and running is None:
                # not caused by this agent's own turn (that refreshes the baseline)
                self.goal[slug] = sig
                dispatches.append(
                    Dispatch(kind="state_change", slug=slug, change=(previous[0], sig[0]))
                )
        return dispatches

    async def _latest(self, slug: str, queue_id: str) -> dict[str, Any] | None:
        stats = self.recorder.stats[self.label]
        try:
            latest = await self.toolbox.probe_latest(queue_id)
        except (McpError, ValueError, KeyError) as exc:
            stats.probe_errors += 1
            self._log("WARN", f"status read failed for {slug}: {safe_exc(exc)}")
            return None
        stats.probe_status_reads += 1
        return latest

    async def refresh_baseline(self, slug: str) -> None:
        """After this agent's own turn: its goal status moved because of it, which is not a
        `state_change` for it - re-read and take that as the new baseline."""
        latest = await self._latest(slug, self.cfg.queues[slug])
        if latest is not None:
            self.goal[slug] = _goal_sig(latest)

    def _record_belief(self, slug: str, latest: dict[str, Any]) -> None:
        update = latest.get("status_update")
        update = update if isinstance(update, dict) else {}
        goal_status = str(latest.get("goal_status"))
        signature = (
            update.get("price_minor"),
            update.get("in_stock"),
            goal_status,
            latest.get("goal_reached"),
        )
        now = self.clock.monotonic()
        last = self._last_belief.get(slug)
        if last is not None and last[0] == signature and now - last[1] < BELIEF_HEARTBEAT_SECONDS:
            return
        self._last_belief[slug] = (signature, now)
        self.recorder.activity(
            self.label,
            "CODE",
            f"belief from the shared status (no model) {slug}: goal_status={goal_status} "
            f"price_minor={update.get('price_minor')} in_stock={update.get('in_stock')}",
            self.clock.utcnow(),
        )
        self.recorder.belief(
            {
                "ts": self.clock.utcnow().isoformat(),
                "agent": self.label,
                "kind": "ab",
                "source": "code",
                "wake": None,
                "wake_kind": None,
                "slug": slug,
                "price_minor": update.get("price_minor"),
                "in_stock": update.get("in_stock") is True,
                "goal_met": goal_status == "met",
                "goal_status": goal_status,
                "goal_reached": latest.get("goal_reached"),
                "status_id": update.get("id"),
            }
        )

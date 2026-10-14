"""A human-readable activity log, written live (T-214): what every agent does and sees.

`agents/<agent>.log` (one per agent) and `timeline.log` (all agents, in time order) in the run
folder, one line per event, flushed per line. Line format::

    2026-10-07T12:00:03.123Z t+  3.1s ab-1    TAG   text

Tags: WAKE (a model turn starts and why), MODEL (one model call: its text, thought summary when
the API returns one, tokens), TOOL-> (a tool call and its arguments), TOOL<- (the result in short;
BLOCKED when refused), ACTION (a fetch, a publish and the server's verdict, a belief), CODE (what
the token-free code probe recorded), RETRY / RATE_LIMIT / COOL-DOWN, OUTCOME (how a turn ended),
QUEUED / DEFERRED / SUPERSEDED / PREEMPTED (the one-turn-at-a-time gate, T-216).

Everything passes through the run's `Redactor` (no key, token, `AIza...`, bearer string) and is
cut to one short line. Logging must never disturb a run: any error here is swallowed.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import datetime
from typing import IO, Any

#: Longest text of a model output / thought / argument kept on one line.
MAX_TEXT = 400
MAX_ARGS = 300
MAX_RESULT = 220


def trim(text: object, limit: int = MAX_TEXT) -> str:
    """One line, at most `limit` characters (the cut is marked with the number dropped)."""
    flat = " ".join(str(text).split())
    if len(flat) <= limit:
        return flat
    return f"{flat[:limit]}...(+{len(flat) - limit} chars)"


def summarise_result(text: str, *, is_error: bool) -> str:  # noqa: PLR0912 - a flat list of cases
    """The key facts of a tool result in a short line: an error's code/message, status price,
    stock, verification/consensus and goal status, whose turn it is, ... (falls back to the head
    of the text)."""
    if text.startswith("fetched_at:"):  # a store page: the stamp line only, not the HTML
        return trim(text.split("\n", 1)[0], MAX_RESULT) + " (page body not repeated here)"
    try:
        data: Any = json.loads(text)
    except ValueError:
        return trim(text, MAX_RESULT)
    if not isinstance(data, dict):
        return trim(text, MAX_RESULT)
    parts: list[str] = []
    error = data.get("error")
    if error is not None:
        if isinstance(error, dict):
            parts.append(f"error {error.get('code')}: {trim(error.get('message', ''), 120)}")
        else:
            parts.append(f"error: {trim(error, 160)}")
    update = data.get("status_update")
    if isinstance(update, dict):
        consensus = update.get("consensus")
        parts.append(
            "status "
            f"price_minor={update.get('price_minor')} in_stock={update.get('in_stock')} "
            f"verification={update.get('verification')}"
            + (f" consensus={consensus.get('state')}" if isinstance(consensus, dict) else "")
        )
    elif "status_update" in data and update is None:
        parts.append("no status published yet")
    for key in ("goal_status", "goal_reached", "replayed", "ok", "slug"):
        if key in data:
            parts.append(f"{key}={data[key]}")
    for member in data.get("memberships") or []:
        worker = member.get("worker") if isinstance(member, dict) else None
        if isinstance(worker, dict):
            parts.append(
                f"queue {str(member.get('queue_id'))[:8]} my_turn={worker.get('is_my_turn')} "
                f"state={worker.get('state')} kind={worker.get('turn_kind')} "
                f"lease_left={worker.get('lease_remaining_seconds')}"
            )
    if not parts:
        parts.append(trim(text, MAX_RESULT))
    return trim("; ".join(parts), MAX_RESULT * 2)


class ActivityLog:
    def __init__(
        self,
        open_file: Callable[[str], IO[str]],
        redact: Callable[[str], str],
        labels: list[str],
    ) -> None:
        self._redact = redact
        self._width = max((len(label) for label in labels), default=4)
        self.t0: datetime | None = None
        self._timeline: IO[str] | None = None
        self._agents: dict[str, IO[str]] = {}
        try:
            self._timeline = open_file("timeline.log")
            for label in labels:
                self._agents[label] = open_file(f"agents/{label}.log")
        except OSError:
            self._timeline = None  # logging is optional: a run never fails because of it

    def emit(self, agent: str, tag: str, text: str, now: datetime) -> None:
        try:
            elapsed = (now - self.t0).total_seconds() if self.t0 is not None else 0.0
            stamp = now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"
            line = self._redact(f"{stamp} t+{elapsed:7.1f}s {agent:<{self._width}} {tag:<8} {text}")
            for handle in (self._agents.get(agent), self._timeline):
                if handle is not None and not handle.closed:
                    handle.write(line + "\n")
                    handle.flush()
        except Exception:  # noqa: S110 - the activity log must never disturb a run
            pass

    def close(self) -> None:
        for handle in (*self._agents.values(), self._timeline):
            if handle is not None and not handle.closed:
                try:
                    handle.close()
                except OSError:
                    continue


def open_private(path: str) -> IO[str]:
    """Append-open `path` with mode 0600."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    return os.fdopen(fd, "a", encoding="utf-8")

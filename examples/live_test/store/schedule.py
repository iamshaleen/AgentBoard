"""Optional scripted change schedule: repeatable price/stock changes during a run.

The schedule file is a JSON list of `{"at_seconds": int, "slug": str, "price_minor"?: int,
"stock_count"?: int}`; offsets are seconds from the moment the run is armed (`POST
/operator/run/start`, LT-2), never from store start: nothing runs before that call. The clock and
the sleep function are injectable so tests replay a schedule without waiting. The shipped files
live in `examples/live_test/schedules/` (`schedule-pilot-10min.json`,
`schedule-pilot-7min-goal.json`).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable, Collection, Sequence
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .state import StoreState

logger = logging.getLogger("livetest.store.schedule")

#: Upper bound for a price/stock value (guards against typos; far above any test value).
MAX_VALUE = 10**9


class ScheduleError(ValueError):
    """The schedule file is unreadable or invalid."""


class ScheduleEntry(BaseModel):
    """One scripted change."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    at_seconds: int = Field(ge=0, le=7 * 24 * 3600)
    slug: str = Field(min_length=1, max_length=64)
    price_minor: int | None = Field(default=None, ge=0, le=MAX_VALUE)
    stock_count: int | None = Field(default=None, ge=0, le=MAX_VALUE)

    @model_validator(mode="after")
    def _needs_a_change(self) -> Self:
        if self.price_minor is None and self.stock_count is None:
            raise ValueError("an entry needs price_minor and/or stock_count")
        return self


def load_schedule(path: Path, known_slugs: Collection[str]) -> list[ScheduleEntry]:
    """Parse and validate a schedule file; entries are returned sorted by `at_seconds`."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ScheduleError(f"cannot read schedule {path}: {exc}") from exc
    if not isinstance(raw, list):
        raise ScheduleError("schedule must be a JSON list of entries")
    try:
        entries = [ScheduleEntry.model_validate(item) for item in raw]
    except ValidationError as exc:
        raise ScheduleError(f"invalid schedule entry: {exc}") from exc
    unknown = sorted({entry.slug for entry in entries} - set(known_slugs))
    if unknown:
        raise ScheduleError(f"schedule refers to unknown products: {', '.join(unknown)}")
    return sorted(entries, key=lambda entry: entry.at_seconds)  # stable: file order on ties


async def run_schedule(
    state: StoreState,
    entries: Sequence[ScheduleEntry],
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    start: float | None = None,
) -> None:
    """Apply every entry at `start + at_seconds` (`start` = a reading of `clock`, default: now).

    An entry that changes nothing is logged by the state with `changed: false`.
    """
    if start is None:
        start = clock()
    for entry in sorted(entries, key=lambda item: item.at_seconds):
        delay = start + entry.at_seconds - clock()
        if delay > 0:
            await sleep(delay)
        _, changed = state.apply(
            entry.slug,
            price_minor=entry.price_minor,
            stock_count=entry.stock_count,
            source="schedule",
        )
        logger.info(
            "schedule applied at t+%ss: %s%s",
            entry.at_seconds,
            entry.slug,
            "" if changed else " (no effect)",
        )

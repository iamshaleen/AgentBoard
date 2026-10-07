"""Mutable store state plus the JSONL change log (the ground truth for detection latency).

One line is appended per *state change* (not per rejected or no-op operator update):

    {"ts": ISO-8601 UTC, "slug", "price_minor", "stock_count", "in_stock",
     "source": "init" | "operator" | "schedule" | "reset"}

`init` lines are written once per product when the store starts. `POST /operator/run/start`
(LT-2) appends a marker `{"ts", "source": "run_start", "run_id"}` and then one `reset` line per
product (the catalog initial state, in the same shape as above). A scheduled entry that changes
nothing is still logged, with `"changed": false` (state fields as they were), so an analysis can
tell "applied, no effect" from "skipped"; every other line is a change and has no `changed` key.
The log file is opened in append mode, so reusing a path keeps earlier runs' lines; use a fresh
path per run (the `run_start` line is t0 for the analysis).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from .catalog import Product

Source = Literal["init", "operator", "schedule", "reset"]
Clock = Callable[[], datetime]


def utc_now() -> datetime:
    """Default wall clock (timezone-aware UTC)."""
    return datetime.now(UTC)


class UnknownProductError(KeyError):
    """The slug is not in the catalogue."""


@dataclass(frozen=True, slots=True)
class ProductState:
    """The current public state of one product."""

    slug: str
    name: str
    currency: str
    price_minor: int
    stock_count: int
    updated_at: datetime

    @property
    def in_stock(self) -> bool:
        return self.stock_count > 0

    def to_json(self) -> dict[str, object]:
        """The public JSON view (`GET /products/{slug}.json`)."""
        return {
            "slug": self.slug,
            "name": self.name,
            "currency": self.currency,
            "price_minor": self.price_minor,
            "stock_count": self.stock_count,
            "in_stock": self.in_stock,
            "updated_at": self.updated_at.isoformat(),
        }


class StoreState:
    """Thread-safe product state; every change is appended to the change log."""

    def __init__(
        self, products: Iterable[Product], change_log: Path, *, clock: Clock = utc_now
    ) -> None:
        self._clock = clock
        self._products = tuple(products)
        self._change_log = change_log
        self._lock = threading.Lock()
        change_log.parent.mkdir(parents=True, exist_ok=True)
        now = clock()
        self._states: dict[str, ProductState] = {
            product.slug: ProductState(
                slug=product.slug,
                name=product.name,
                currency=product.currency,
                price_minor=product.initial_price_minor,
                stock_count=product.initial_stock,
                updated_at=now,
            )
            for product in self._products
        }
        with self._lock:
            for state in self._states.values():
                self._append(state, "init")

    @property
    def slugs(self) -> tuple[str, ...]:
        return tuple(self._states)

    def get(self, slug: str) -> ProductState:
        with self._lock:
            try:
                return self._states[slug]
            except KeyError:
                raise UnknownProductError(slug) from None

    def all(self) -> list[ProductState]:
        with self._lock:
            return list(self._states.values())

    def update(
        self,
        slug: str,
        *,
        price_minor: int | None = None,
        stock_count: int | None = None,
        source: Source,
    ) -> ProductState:
        """Apply a price and/or stock change; logs a line only if something actually changed
        (a no-op *scheduled* entry is logged with `changed: false`)."""
        return self.apply(slug, price_minor=price_minor, stock_count=stock_count, source=source)[0]

    def apply(
        self,
        slug: str,
        *,
        price_minor: int | None = None,
        stock_count: int | None = None,
        source: Source,
    ) -> tuple[ProductState, bool]:
        """Like `update`, also returning whether anything changed."""
        with self._lock:
            try:
                current = self._states[slug]
            except KeyError:
                raise UnknownProductError(slug) from None
            new_price = current.price_minor if price_minor is None else price_minor
            new_stock = current.stock_count if stock_count is None else stock_count
            if new_price == current.price_minor and new_stock == current.stock_count:
                if source == "schedule":
                    self._append(current, source, changed=False)
                return current, False
            updated = ProductState(
                slug=current.slug,
                name=current.name,
                currency=current.currency,
                price_minor=new_price,
                stock_count=new_stock,
                updated_at=self._clock(),
            )
            self._states[slug] = updated
            self._append(updated, source)
            return updated, True

    def reset(self, run_id: str) -> datetime:
        """Back to the catalog initial state for a new run (`POST /operator/run/start`).

        Appends the `run_start` marker, then one `reset` line per product (always, even when the
        product is already at its initial state). Returns the marker's timestamp.
        """
        with self._lock:
            started_at = self._clock()
            marker: dict[str, object] = {
                "ts": started_at.isoformat(),
                "source": "run_start",
                "run_id": run_id,
            }
            self._write(marker)
            for product in self._products:
                self._states[product.slug] = ProductState(
                    slug=product.slug,
                    name=product.name,
                    currency=product.currency,
                    price_minor=product.initial_price_minor,
                    stock_count=product.initial_stock,
                    updated_at=started_at,
                )
                self._append(self._states[product.slug], "reset")
            return started_at

    def _append(self, state: ProductState, source: Source, *, changed: bool = True) -> None:
        line: dict[str, object] = {
            "ts": (state.updated_at if changed else self._clock()).isoformat(),
            "slug": state.slug,
            "price_minor": state.price_minor,
            "stock_count": state.stock_count,
            "in_stock": state.in_stock,
            "source": source,
        }
        if not changed:
            line["changed"] = False
        self._write(line)

    def _write(self, line: dict[str, object]) -> None:
        with self._change_log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, separators=(",", ":")) + "\n")

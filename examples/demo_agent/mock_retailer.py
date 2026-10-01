"""A MOCK retailer for the demo agent: no network access of any kind.

`MockRetailerAdapter` stands in for "the agent's own browsing/scraping". In a real agent this
is the piece you would replace with your own retailer access (browser automation, a
retailer API you are licensed to use, ...). It lives in the *member agent*, never in AgentBoard,
which does not browse retailers or buy anything.

Determinism: all randomness comes from a `random.Random(seed)` owned by the adapter, and the
timestamp comes from an injectable clock, so a given seed and call sequence always yields the
same observations.

The simulated price falls by a (jittered) step so a "price at or below target" goal is eventually
reached. *When* it falls depends on the mode:

* default ("per visit", the original behaviour): every check after the first lowers the price;
* `manual=True`: the price only moves when `advance()` is called (tests drive it);
* `hold_seconds=N` / `start_schedule(N)`: the price falls once every `N` seconds of the injected
  clock (the CLI demo). The same price is shown for the whole *plateau*, which is what lets a
  second agent's independent verification check agree with the first agent's check (the
  server corroborates two independent observations that agree within 2 percent).
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

#: Placeholder host on the reserved `.invalid` TLD (RFC 2606): can never resolve, so even a
#: buggy consumer cannot reach a real site through `source_url`.
MOCK_HOST = "mock-retailer.invalid"


@dataclass(frozen=True, slots=True)
class Observation:
    """What one (mock) check of a product page found; maps 1:1 onto the publish body."""

    platform: str
    in_stock: bool
    price_minor: int | None
    currency: str | None
    observed_at: datetime
    promo_code: str | None = None
    promo_description: str | None = None
    platform_ref: str | None = None
    source_url: str | None = None

    def to_publish_body(self) -> dict[str, object]:
        """The `POST /v1/queues/{id}/status` JSON body (None-valued optionals omitted)."""
        body: dict[str, object] = {
            "platform": self.platform,
            "in_stock": self.in_stock,
            "observed_at": self.observed_at.isoformat(),
        }
        optional: dict[str, object | None] = {
            "price_minor": self.price_minor,
            "currency": self.currency,
            "promo_code": self.promo_code,
            "promo_description": self.promo_description,
            "platform_ref": self.platform_ref,
            "source_url": self.source_url,
        }
        body.update({key: value for key, value in optional.items() if value is not None})
        return body


class MockRetailerAdapter:
    """Deterministic fake retailer. `check()` is the ONLY thing a real adapter must provide.

    The instance is the simulated retailer's *state*: share one instance between demo agents
    (as the CLI does) to model "one retailer whose price falls over time"; every call to
    `check` counts as one visit (`checks_made`).
    """

    def __init__(
        self,
        *,
        seed: int = 0,
        start_price_minor: int = 29999,
        step_minor: int = 3000,
        floor_minor: int = 9900,
        currency: str = "USD",
        promo_after_checks: int | None = None,
        clock: Callable[[], datetime] | None = None,
        manual: bool = False,
        hold_seconds: float | None = None,
    ) -> None:
        self._rng = random.Random(seed)  # noqa: S311 - deterministic simulation, not security
        self._price = start_price_minor
        self._step = step_minor
        self._floor = floor_minor
        self._currency = currency
        self._promo_after = promo_after_checks
        self._clock = clock or (lambda: datetime.now(UTC))
        self._manual = manual
        self._hold: float | None = None
        self._epoch: datetime | None = None
        self._steps_applied = 0
        self.checks_made = 0
        if hold_seconds is not None:
            self.start_schedule(hold_seconds)

    def start_schedule(self, hold_seconds: float) -> None:
        """From now on the price falls once every `hold_seconds` of the clock (time based)."""
        if hold_seconds <= 0:
            raise ValueError("hold_seconds must be positive")
        self._hold = hold_seconds
        self._epoch = self._clock()
        self._steps_applied = 0

    def advance(self) -> int:
        """One price step down (jittered, never below the floor); returns the new price."""
        jitter = self._rng.randint(-200, 200)
        self._price = max(self._floor, self._price - self._step + jitter)
        return self._price

    def _apply_schedule(self) -> None:
        if self._hold is not None and self._epoch is not None:
            due = int((self._clock() - self._epoch).total_seconds() // self._hold)
            while self._steps_applied < due:
                self.advance()
                self._steps_applied += 1
        elif not self._manual and self.checks_made > 1:
            self.advance()

    @property
    def current_price_minor(self) -> int:
        """The price the mock shop currently shows (peeking is not a visit)."""
        return self._price

    def check(self, product_key: str, platform: str = "mockmart") -> Observation:
        """Simulate visiting `platform` for `product_key` (see the module docstring for when the
        price moves)."""
        self.checks_made += 1
        self._apply_schedule()
        promo = self._promo_after is not None and self.checks_made >= self._promo_after
        slug = product_key.replace(":", "-")
        return Observation(
            platform=platform,
            in_stock=True,
            price_minor=self._price,
            currency=self._currency,
            observed_at=self._clock(),
            promo_code="MOCKSAVE10" if promo else None,
            promo_description="Mock 10 percent off" if promo else None,
            platform_ref=f"MOCK-{slug}",
            source_url=f"https://{MOCK_HOST}/dp/{slug}",
        )

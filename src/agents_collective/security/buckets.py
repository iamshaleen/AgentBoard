# Copied from src/agentboard/security/buckets.py at 9f1069e; maintained independently.
# Ledger rows B1-B3. Not copied: get_default_store, _default_store, RateLimitAction, the
# AgentBoard action-name constants, ActionLimit and action_limit. PROTECTED_KEY_PREFIXES and
# PINNED_KEY_PREFIXES are replaced below (own block): AgentBoard's bucket names do not exist here.
"""Token-bucket mechanics and client-IP resolution for Agents Collective (plan P1.11, P1-T08).

Pure building blocks: a bucket store behind the small `BucketStore` protocol (single process
only, `UVICORN_WORKERS=1`), a bounded in-memory implementation, and client-IP resolution that
honours `X-Forwarded-For` only from trusted proxies.
"""

from __future__ import annotations

import ipaddress
import math
import time
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from fastapi import Request

#: Run an opportunistic idle-bucket sweep every this many `consume` calls.
_SWEEP_EVERY = 1024


class RateLimitExceeded(Exception):
    """Raised when a bucket has no tokens left. Carries the number of seconds the
    caller should wait before retrying (surfaced as the `Retry-After` header)."""

    def __init__(self, retry_after_seconds: float) -> None:
        self.retry_after_seconds = max(retry_after_seconds, 0.0)
        super().__init__(f"rate limited; retry after {self.retry_after_seconds:.1f}s")


@dataclass
class _Bucket:
    capacity: float
    tokens: float
    refill_per_second: float
    updated_at: float  # monotonic time of the last `consume` (== "last seen")

    def projected_tokens(self, now: float) -> float:
        """Tokens available at `now` without mutating the bucket."""
        elapsed = max(0.0, now - self.updated_at)
        if math.isinf(self.refill_per_second):
            return self.capacity
        return min(self.capacity, self.tokens + elapsed * self.refill_per_second)

    def wait_for_token(self, tokens: float) -> float | None:
        """`None` if `tokens >= 1`, else the seconds until one token is available."""
        if tokens >= 1.0:
            return None
        if self.refill_per_second <= 0:
            return math.inf
        return (1.0 - tokens) / self.refill_per_second

    def consume(self, now: float) -> float | None:
        """Refill for elapsed time, then try to take one token.

        Returns `None` if a token was available (and consumed), else the number of
        seconds until the next token will be available.
        """
        self.tokens = self.projected_tokens(now)
        self.updated_at = max(now, self.updated_at)
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return None
        return self.wait_for_token(self.tokens)

    def period_seconds(self) -> float:
        """Time a fully drained bucket needs to refill completely."""
        if math.isinf(self.refill_per_second):
            return 0.0
        if self.refill_per_second <= 0:
            return math.inf
        return self.capacity / self.refill_per_second


class BucketStore(Protocol):
    """Interface a rate-limit bucket store must satisfy (ARCHITECTURE §11 S2): kept
    behind this so the in-process implementation can later be swapped for a shared
    store without changing call sites."""

    def consume(
        self, key: str, *, capacity: int, refill_per_second: float, now: float
    ) -> float | None:
        """Consume one token from `key`'s bucket (creating it with `capacity` tokens
        if it doesn't exist yet). Returns `None` if allowed, else the number of
        seconds until a token will next be available."""
        ...

    def peek(
        self, key: str, *, capacity: int, refill_per_second: float, now: float
    ) -> float | None:
        """Like `consume` but read-only: nothing is consumed and no bucket is created.
        Returns `None` if a token is available, else the seconds until one is."""
        ...

    def refund(self, key: str, *, capacity: int, refill_per_second: float, now: float) -> None:
        """Give one token back to `key`'s bucket (never above `capacity`); a no-op when the
        bucket does not exist (evicted or never created: a new bucket starts full anyway)."""
        ...


#: Bucket keys with these prefixes guard credential guessing (invite redemption failures and
#: preview, login attempts and login codes). They live in a separate, separately capped region
#: of the store, so buckets an attacker can create in bulk cannot evict them.
PROTECTED_KEY_PREFIXES: tuple[str, ...] = (
    "api-auth:",
    "console-keys:",
    "invite-create:",
    "invite-refusal-audit:",
    "invite_redeem_fail",
    "invite_preview",
    "login",
    "login_code",
    "workspace-create:",
)

#: Pinned global counters. None in Collective yet (AgentBoard's mail and global-login buckets
#: do not exist here), so LRU eviction may remove any bucket.
PINNED_KEY_PREFIXES: tuple[str, ...] = ()


class InMemoryBucketStore:
    """Single-process token-bucket store (ARCHITECTURE §11 S2). Not shared across
    processes — v1 requires `UVICORN_WORKERS=1` precisely so this is safe."""

    def __init__(self, max_buckets: int = 100_000) -> None:
        self.max_buckets = max_buckets
        # Insertion/recency ordered: the first item is the least recently consumed.
        self._buckets: OrderedDict[str, _Bucket] = OrderedDict()
        # Credential-guessing buckets (`PROTECTED_KEY_PREFIXES`): own region, own hard cap.
        self._protected: OrderedDict[str, _Bucket] = OrderedDict()
        self._consumes = 0
        #: Once-per-period log gates (`once_per`) and the actions last seen in flood mode.
        self._gates: dict[str, float] = {}
        self.flooding: set[str] = set()

    def __len__(self) -> int:
        return len(self._buckets) + len(self._protected)

    def _region(self, key: str) -> OrderedDict[str, _Bucket]:
        return self._protected if key.startswith(PROTECTED_KEY_PREFIXES) else self._buckets

    def consume(
        self, key: str, *, capacity: int, refill_per_second: float, now: float
    ) -> float | None:
        self._consumes += 1
        if self._consumes % _SWEEP_EVERY == 0:
            self.prune(now)
        region = self._region(key)
        bucket = region.get(key)
        if bucket is None:
            while len(region) >= self.max_buckets:
                if not self._evict_lru(region):
                    break
            bucket = _Bucket(
                capacity=float(capacity),
                tokens=float(capacity),
                refill_per_second=refill_per_second,
                updated_at=now,
            )
            region[key] = bucket
        else:
            region.move_to_end(key)
        return bucket.consume(now)

    @staticmethod
    def _evict_lru(region: OrderedDict[str, _Bucket]) -> bool:
        """Drop the least-recently-used bucket that is not a pinned global counter."""
        for key in region:
            if not key.startswith(PINNED_KEY_PREFIXES):
                del region[key]
                return True
        return False

    def refund(self, key: str, *, capacity: int, refill_per_second: float, now: float) -> None:
        bucket = self._region(key).get(key)
        if bucket is None:
            return
        bucket.tokens = min(bucket.capacity, bucket.projected_tokens(now) + 1.0)
        bucket.updated_at = max(now, bucket.updated_at)

    def peek(
        self, key: str, *, capacity: int, refill_per_second: float, now: float
    ) -> float | None:
        bucket = self._region(key).get(key)
        if bucket is None:
            return None  # a new bucket starts full
        return bucket.wait_for_token(bucket.projected_tokens(now))

    def remaining_fraction(self, key: str, *, now: float | None = None) -> float:
        """Tokens left as a fraction of the capacity (`1.0` when the bucket does not exist)."""
        now = now if now is not None else time.monotonic()
        bucket = self._region(key).get(key)
        if bucket is None or bucket.capacity <= 0:
            return 1.0
        return bucket.projected_tokens(now) / bucket.capacity

    def mark(self, key: str, *, period_seconds: float, now: float | None = None) -> None:
        """Set a presence marker: a one-token bucket emptied now, full again after the period."""
        now = now if now is not None else time.monotonic()
        region = self._region(key)
        bucket = region.get(key)
        if bucket is None:
            while len(region) >= self.max_buckets:
                if not self._evict_lru(region):
                    break
            bucket = _Bucket(
                capacity=1.0, tokens=0.0, refill_per_second=1.0 / period_seconds, updated_at=now
            )
            region[key] = bucket
        else:
            bucket.tokens = 0.0
            bucket.updated_at = now
            region.move_to_end(key)

    def is_marked(self, key: str, *, now: float | None = None) -> bool:
        """A marker set by `mark` that has not yet refilled (its period has not elapsed)."""
        now = now if now is not None else time.monotonic()
        bucket = self._region(key).get(key)
        return bucket is not None and bucket.projected_tokens(now) < 1.0

    def once_per(self, gate: str, seconds: float, *, now: float | None = None) -> bool:
        """`True` the first time per `seconds` (a log gate: one WARNING per hour)."""
        now = now if now is not None else time.monotonic()
        last = self._gates.get(gate)
        if last is not None and now - last < seconds:
            return False
        self._gates[gate] = now
        return True

    def prune(self, now: float | None = None) -> int:
        """Evict buckets that are full and have been idle for at least their period.

        Returns the number of buckets evicted. Safe to call at any time (the hourly
        maintenance task and the opportunistic sweep both do).
        """
        now = now if now is not None else time.monotonic()
        evicted = 0
        for region in (self._buckets, self._protected):
            stale = [
                key
                for key, bucket in region.items()
                if now - bucket.updated_at >= bucket.period_seconds()
                and bucket.projected_tokens(now) >= bucket.capacity
            ]
            for key in stale:
                del region[key]
            evicted += len(stale)
        return evicted

    def reset(self) -> None:
        """Test helper: clear all bucket state (a fresh process would start empty)."""
        self._buckets.clear()
        self._protected.clear()
        self._consumes = 0
        self._gates.clear()
        self.flooding.clear()


def _refill_per_second(capacity: int, period_seconds: float) -> float:
    return capacity / period_seconds if period_seconds > 0 else math.inf


def check_rate_limit(
    store: BucketStore,
    key: str,
    *,
    capacity: int,
    period_seconds: float,
    now: float | None = None,
) -> None:
    """Consume one token from `key`'s bucket (allowing `capacity` actions per
    `period_seconds`) or raise `RateLimitExceeded`."""
    now = now if now is not None else time.monotonic()
    wait = store.consume(
        key,
        capacity=capacity,
        refill_per_second=_refill_per_second(capacity, period_seconds),
        now=now,
    )
    if wait is not None:
        raise RateLimitExceeded(wait)


def refund_rate_limit(
    store: BucketStore,
    key: str,
    *,
    capacity: int,
    period_seconds: float,
    now: float | None = None,
) -> None:
    """Return one token taken earlier by `check_rate_limit` (a reservation that turned out to be
    a success). Never raises."""
    now = now if now is not None else time.monotonic()
    store.refund(
        key,
        capacity=capacity,
        refill_per_second=_refill_per_second(capacity, period_seconds),
        now=now,
    )


def peek_rate_limit(
    store: BucketStore,
    key: str,
    *,
    capacity: int,
    period_seconds: float,
    now: float | None = None,
) -> None:
    """Raise `RateLimitExceeded` if `key`'s bucket is empty; never consumes a token."""
    now = now if now is not None else time.monotonic()
    wait = store.peek(
        key,
        capacity=capacity,
        refill_per_second=_refill_per_second(capacity, period_seconds),
        now=now,
    )
    if wait is not None:
        raise RateLimitExceeded(wait)


def resolve_client_ip(request: Request, *, trusted_proxy_cidrs: Sequence[str]) -> str:
    """Resolve the caller's IP for the per-IP limits (ARCHITECTURE §11 S9).

    Uses the socket peer by default. `X-Forwarded-For` is honoured **only** when the
    immediate peer is inside `trusted_proxy_cidrs`, in which case the right-most
    *untrusted* hop is used (walk the comma-separated list from the right, skipping
    hops that are themselves trusted proxies, and return the first one that isn't).
    A spoofed `X-Forwarded-For` presented by an untrusted peer is ignored entirely —
    the socket peer is used instead — which is what prevents limit evasion.

    `TRUSTED_PROXY_CIDRS` is the **only** source of truth for this decision: the process
    entry point starts uvicorn with `proxy_headers=False` (`main.build_uvicorn_config`),
    so `request.client` is always the real socket peer here (SEC-3).
    """
    return aggregate_ip(_resolve_raw_client_ip(request, trusted_proxy_cidrs))


def aggregate_ip(ip_str: str) -> str:
    """The per-IP bucket identity of `ip_str` (T-167): IPv4 unchanged, an IPv4-mapped IPv6
    address (`::ffff:a.b.c.d`) as that IPv4, any other IPv6 address as its /64 network (one
    subscriber is routinely handed a whole /64, so the full address is no identity). Anything
    unparsable (`"unknown"`) is returned as is."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return ip_str
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return ip_str


def aggregate_net(ip_str: str) -> str | None:
    """The /48 network of an IPv6 address (the second, coarser tier of the open routes' per-IP
    limits, §18.11.7); `None` for IPv4, an IPv4-mapped address or anything unparsable."""
    try:
        ip = ipaddress.ip_address(ip_str.split("/")[0])
    except ValueError:
        return None
    if not isinstance(ip, ipaddress.IPv6Address) or ip.ipv4_mapped is not None:
        return None
    return str(ipaddress.ip_network(f"{ip}/48", strict=False))


def aggregate_net32(ip_str: str) -> str | None:
    """The /32 of an IPv6 address (the widest tier of the open routes' limits, §18.11.12)."""
    try:
        ip = ipaddress.ip_address(ip_str.split("/")[0])
    except ValueError:
        return None
    if not isinstance(ip, ipaddress.IPv6Address) or ip.ipv4_mapped is not None:
        return None
    return str(ipaddress.ip_network(f"{ip}/32", strict=False))


def _resolve_raw_client_ip(request: Request, trusted_proxy_cidrs: Sequence[str]) -> str:
    peer_ip = request.client.host if request.client is not None else "unknown"

    networks = []
    for cidr in trusted_proxy_cidrs:
        try:
            networks.append(ipaddress.ip_network(cidr, strict=False))
        except ValueError:
            continue

    def _is_trusted(ip_str: str) -> bool:
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False
        return any(ip in net for net in networks)

    if not networks or not _is_trusted(peer_ip):
        return peer_ip

    forwarded_for = request.headers.get("x-forwarded-for")
    if not forwarded_for:
        return peer_ip

    hops = [hop.strip() for hop in forwarded_for.split(",") if hop.strip()]
    if not hops:
        return peer_ip

    for hop in reversed(hops):
        if not _is_trusted(hop):
            return hop

    # Every hop was itself a trusted proxy (a fully trusted internal chain): fall
    # back to the left-most (originating) hop rather than the trusted peer.
    return hops[0]

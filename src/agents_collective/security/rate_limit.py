"""Per-IP login buckets backed by the existing bounded protected in-memory store."""

from __future__ import annotations

import time

from fastapi import Request

from agents_collective.config import CollectiveSettings
from agents_collective.security.buckets import (
    InMemoryBucketStore,
    RateLimitExceeded,
    check_rate_limit,
    resolve_client_ip,
)


class Limiter:
    def __init__(self, store: InMemoryBucketStore | None = None) -> None:
        self.store = store if store is not None else InMemoryBucketStore(max_buckets=100_000)

    def check(self, request: Request, action: str, settings: CollectiveSettings) -> None:
        if action == "login":
            capacity = settings.rl_login_per_minute
        elif action == "callback":
            capacity = settings.rl_callback_per_minute
        else:
            raise ValueError("unknown login limiter action")
        ip = resolve_client_ip(request, trusted_proxy_cidrs=settings.trusted_proxy_cidrs)
        try:
            check_rate_limit(
                self.store,
                f"login:{action}:{ip}",
                capacity=capacity,
                period_seconds=60,
                now=time.monotonic(),
            )
        except RateLimitExceeded as exc:
            raise RateLimitExceeded(exc.retry_after_seconds) from None

    def _consume(self, key: str, capacity: int) -> None:
        check_rate_limit(
            self.store, key, capacity=capacity, period_seconds=60, now=time.monotonic()
        )

    def check_api_auth(self, request: Request, settings: CollectiveSettings) -> None:
        ip = resolve_client_ip(request, trusted_proxy_cidrs=settings.trusted_proxy_cidrs)
        self._consume(f"api-auth:{ip}", settings.rl_api_auth_per_minute)

    def check_api_read(self, key_id: str, settings: CollectiveSettings) -> None:
        self._consume(f"api-read:{key_id}", settings.rl_api_read_per_minute)

    def check_console_keys(self, request: Request, settings: CollectiveSettings) -> None:
        ip = resolve_client_ip(request, trusted_proxy_cidrs=settings.trusted_proxy_cidrs)
        self._consume(f"console-keys:{ip}", settings.rl_console_keys_per_minute)

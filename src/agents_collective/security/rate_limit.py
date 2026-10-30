"""Per-IP login buckets backed by the existing bounded protected in-memory store."""

from __future__ import annotations

import ipaddress
import time

from fastapi import Request

from agents_collective.config import CollectiveSettings
from agents_collective.security.buckets import (
    InMemoryBucketStore,
    RateLimitExceeded,
    aggregate_net,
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

    def check_oauth(self, request: Request, action: str, settings: CollectiveSettings) -> None:
        capacities = {
            "register": (settings.rl_oauth_register_per_hour, 3600),
            "authorize": (settings.rl_oauth_authorize_per_minute, 60),
            "token": (settings.rl_oauth_token_per_minute, 60),
            "revoke": (settings.rl_oauth_revoke_per_minute, 60),
        }
        capacity, period = capacities[action]
        resolved = resolve_client_ip(request, trusted_proxy_cidrs=settings.trusted_proxy_cidrs)
        try:
            ip = ipaddress.ip_network(resolved, strict=False)
            network = str(
                ipaddress.ip_network(
                    f"{ip.network_address}/{24 if isinstance(ip, ipaddress.IPv4Network) else 64}",
                    strict=False,
                )
            )
        except ValueError:
            network = "unknown"
        check_rate_limit(
            self.store,
            f"login:oauth:{action}:{network}",
            capacity=capacity,
            period_seconds=period,
            now=time.monotonic(),
        )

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

    def check_workspace_auth(self, request: Request, settings: CollectiveSettings) -> None:
        ip = resolve_client_ip(request, trusted_proxy_cidrs=settings.trusted_proxy_cidrs)
        network = aggregate_net(ip) or ip
        check_rate_limit(
            self.store,
            f"workspace-auth:{network}",
            capacity=60,
            period_seconds=60,
            now=time.monotonic(),
        )

    def check_workspace_read(self, user_id: str) -> None:
        check_rate_limit(
            self.store,
            f"workspace-read:{user_id}",
            capacity=120,
            period_seconds=60,
            now=time.monotonic(),
        )

    def check_workspace_create(self, user_id: str) -> None:
        check_rate_limit(
            self.store,
            f"workspace-create:{user_id}",
            capacity=10,
            period_seconds=3600,
            now=time.monotonic(),
        )

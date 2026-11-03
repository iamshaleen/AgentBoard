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

    def check_agent_control_auth(self, request: Request, settings: CollectiveSettings) -> None:
        ip = resolve_client_ip(request, trusted_proxy_cidrs=settings.trusted_proxy_cidrs)
        self._consume(f"agent-control-auth:{aggregate_net(ip) or ip}", 60)

    def check_agent_control_read(self, user_id: str) -> None:
        self._consume(f"agent-control-read:{user_id}", 120)

    def check_agent_mutation(self, user_id: str, *, revoking: bool = False) -> None:
        key = "agent-revoke" if revoking else "agent-configure"
        self._consume(f"{key}:{user_id}", 20)

    def check_agent_read(self, user_id: str, family_id: str, settings: CollectiveSettings) -> None:
        self._consume(f"agent-read-owner:{user_id}", 120)
        self._consume(f"agent-read-family:{family_id}", settings.rl_api_read_per_minute)

    def check_task_mutation(self, user_id: str, workspace_id: str) -> None:
        self._consume(f"task-write-owner:{user_id}", 60)
        self._consume(f"task-write-workspace:{workspace_id}", 300)

    def check_messaging(
        self, user_id: str, agent_id: str, workspace_id: str, *, write: bool
    ) -> None:
        action = "write" if write else "read"
        for kind, identity, capacity in [
            ("owner", user_id, 30 if write else 120),
            ("agent", agent_id, 20 if write else 60),
            ("workspace", workspace_id, 100 if write else 300),
        ]:
            self._consume(f"messaging-{action}-{kind}:{identity}", capacity)

    def check_workspace_create(self, user_id: str) -> None:
        check_rate_limit(
            self.store,
            f"workspace-create:{user_id}",
            capacity=10,
            period_seconds=3600,
            now=time.monotonic(),
        )

    def _invite_net(self, request: Request, settings: CollectiveSettings) -> str:
        resolved = resolve_client_ip(request, trusted_proxy_cidrs=settings.trusted_proxy_cidrs)
        try:
            ip = ipaddress.ip_network(resolved, strict=False)
            return str(
                ipaddress.ip_network(
                    f"{ip.network_address}/{24 if isinstance(ip, ipaddress.IPv4Network) else 64}",
                    strict=False,
                )
            )
        except ValueError:
            return "unknown"

    def check_invite_create(self, user_id: str, settings: CollectiveSettings) -> None:
        check_rate_limit(
            self.store,
            f"invite-create:{user_id}",
            capacity=settings.rl_invite_create_per_hour,
            period_seconds=3600,
            now=time.monotonic(),
        )

    def check_invite_guess(
        self, request: Request, settings: CollectiveSettings, user_id: str | None = None
    ) -> None:
        now = time.monotonic()
        if user_id is not None:
            key = f"invite_redeem_fail:lock:{user_id}"
            if self.store.is_marked(key, now=now):
                wait = self.store.peek(key, capacity=1, refill_per_second=1 / 900, now=now)
                raise RateLimitExceeded(wait or 1)
        network = self._invite_net(request, settings)
        wait = self.store.peek(
            f"invite_redeem_fail:net:{network}",
            capacity=settings.rl_invite_failures_per_net,
            refill_per_second=settings.rl_invite_failures_per_net / 900,
            now=now,
        )
        if wait is not None:
            raise RateLimitExceeded(wait)

    def check_invite_preview(
        self, request: Request, settings: CollectiveSettings, user_id: str | None = None
    ) -> None:
        self.check_invite_guess(request, settings, user_id)
        now = time.monotonic()
        check_rate_limit(
            self.store,
            f"invite_preview:net:{self._invite_net(request, settings)}",
            capacity=settings.rl_invite_preview_per_net,
            period_seconds=900,
            now=now,
        )
        if user_id is not None:
            check_rate_limit(
                self.store,
                f"invite_preview:user:{user_id}",
                capacity=settings.rl_invite_preview_per_user,
                period_seconds=900,
                now=now,
            )

    def record_invite_failure(
        self, request: Request, settings: CollectiveSettings, user_id: str | None
    ) -> None:
        now = time.monotonic()
        if user_id is not None:
            for slot in range(settings.rl_invite_failures_per_user):
                key = f"invite_redeem_fail:slot:{user_id}:{slot}"
                if not self.store.is_marked(key, now=now):
                    self.store.mark(key, period_seconds=900, now=now)
                    break
            if all(
                self.store.is_marked(f"invite_redeem_fail:slot:{user_id}:{slot}", now=now)
                for slot in range(settings.rl_invite_failures_per_user)
            ):
                self.store.mark(f"invite_redeem_fail:lock:{user_id}", period_seconds=900, now=now)
        check_rate_limit(
            self.store,
            f"invite_redeem_fail:net:{self._invite_net(request, settings)}",
            capacity=settings.rl_invite_failures_per_net,
            period_seconds=900,
            now=now,
        )

    def invite_refusal_audit(
        self, request: Request, settings: CollectiveSettings, user_id: str | None
    ) -> bool:
        key = "invite-refusal-audit:" + (user_id or self._invite_net(request, settings))
        now = time.monotonic()
        if self.store.is_marked(key, now=now):
            return False
        self.store.mark(key, period_seconds=60, now=now)
        return True

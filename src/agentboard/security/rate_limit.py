"""Rate-limit FastAPI dependencies (ARCHITECTURE §11; DESIGN_ADDENDUM §7.3, §7.4).

Per-**agent** token buckets, one per action class (`create_queue`, `publish`, `flag`,
`membership`, `general_read`, `key_rotation` — limits from
`agentboard.config.Settings.RATE_LIMIT_*`). `register` is the sole unauthenticated
write, so it is keyed by client IP instead of agent id (S9); failed authentication is
metered per IP in `security.auth`.

The bucket mechanics live in `security.buckets` (`InMemoryBucketStore`, `peek`,
`prune`, `check_rate_limit`, `resolve_client_ip`, ...) and are re-exported here, so
`agentboard.security.rate_limit` remains the one import path for callers.

Layering, low to high:
  1. `buckets` — pure bucket mechanics, raise the typed `RateLimitExceeded`.
  2. `require_rate_limit(action)` / `enforce_register_rate_limit` — ready-made
     FastAPI dependencies that call (1) and convert a `RateLimitExceeded` into `429`
     with a `Retry-After` header, and log a structured `rate_limit.hit` event
     (`action`, `agent_id` or `client_ip`, `route`; never a key) for every refusal.
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from agentboard.config import get_settings
from agentboard.errors import RateLimited
from agentboard.models.agent import Agent
from agentboard.security.auth import require_agent, to_http_exception
from agentboard.security.buckets import (
    REGISTER_ACTION,
    ActionLimit,
    BucketStore,
    InMemoryBucketStore,
    RateLimitAction,
    RateLimitExceeded,
    action_limit,
    check_rate_limit,
    get_default_store,
    peek_rate_limit,
    resolve_client_ip,
)
from agentboard.security.events import log_event

__all__ = [
    "ActionLimit",
    "BucketStore",
    "InMemoryBucketStore",
    "RateLimitAction",
    "RateLimitExceeded",
    "action_limit",
    "check_rate_limit",
    "enforce_register_rate_limit",
    "get_default_store",
    "peek_rate_limit",
    "require_rate_limit",
    "resolve_client_ip",
]

_REGISTER_ACTION = REGISTER_ACTION


def _retry_after_http_exception(retry_after_seconds: float) -> HTTPException:
    return to_http_exception(RateLimited(max(1, math.ceil(retry_after_seconds))))


async def enforce_register_rate_limit(request: Request) -> None:
    """FastAPI dependency guarding `POST /v1/agents/register` — the only
    unauthenticated write, so the only per-IP action limit (ARCHITECTURE §11 R1/S9)."""
    settings = get_settings()
    client_ip = resolve_client_ip(request, trusted_proxy_cidrs=settings.trusted_proxy_cidrs)
    limit = action_limit(settings, _REGISTER_ACTION)
    try:
        check_rate_limit(
            get_default_store(),
            f"{_REGISTER_ACTION}:{client_ip}",
            capacity=limit.capacity,
            period_seconds=limit.period_seconds,
        )
    except RateLimitExceeded as exc:
        log_event(
            "rate_limit.hit",
            action=_REGISTER_ACTION,
            client_ip=client_ip,
            route=request.url.path,
        )
        raise _retry_after_http_exception(exc.retry_after_seconds) from exc


def require_rate_limit(action: RateLimitAction) -> Callable[..., Awaitable[Agent]]:
    """Build a per-**agent** rate-limit dependency for `action` (any action class
    except `register`, which has no agent to key on — use
    `enforce_register_rate_limit` for that route instead).

    Resolves the caller via `require_agent` (so using this dependency alone is
    sufficient to get both authentication and rate limiting), consumes one token
    from that agent's `action` bucket, and returns the `Agent` so routes can depend
    on just this one callable. It takes only the resolved agent, so it can also be
    awaited directly (`await require_rate_limit(action)(agent)`) from MCP tool calls;
    the `route` of the refusal event comes from the edge-bound request path.
    """

    async def _dependency(agent: Annotated[Agent, Depends(require_agent)]) -> Agent:
        settings = get_settings()
        limit = action_limit(settings, action)
        try:
            check_rate_limit(
                get_default_store(),
                f"{action}:{agent.id}",
                capacity=limit.capacity,
                period_seconds=limit.period_seconds,
            )
        except RateLimitExceeded as exc:
            log_event("rate_limit.hit", action=action, agent_id=agent.id)
            raise _retry_after_http_exception(exc.retry_after_seconds) from exc
        return agent

    return _dependency

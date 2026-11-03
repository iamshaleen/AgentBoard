"""Login rate limits use peer IP and the protected login bucket namespace."""

from __future__ import annotations

from typing import Any

import pytest
from cryptography.fernet import Fernet
from starlette.requests import Request

from agents_collective.config import CollectiveSettings
from agents_collective.security.buckets import InMemoryBucketStore, RateLimitExceeded
from agents_collective.security.rate_limit import Limiter


def _settings(**values: Any) -> CollectiveSettings:
    return CollectiveSettings(
        _env_file=None,
        token_pepper="p" * 32,
        secret_enc_key=Fernet.generate_key().decode(),
        **values,
    )


def _request(
    peer: str = "198.51.100.4", headers: list[tuple[bytes, bytes]] | None = None
) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/auth/google",
            "headers": headers or [],
            "client": (peer, 1234),
            "server": ("test", 80),
            "scheme": "http",
            "query_string": b"",
        }
    )


def test_login_limit_is_per_ip_and_bounded_protected_key() -> None:
    store = InMemoryBucketStore(max_buckets=100)
    limiter = Limiter(store)
    settings = _settings(rl_login_per_minute=2)
    limiter.check(_request(), "login", settings)
    limiter.check(_request(), "login", settings)
    with pytest.raises(RateLimitExceeded):
        limiter.check(_request(), "login", settings)
    assert any(key.startswith("login:") for key in store._protected)


def test_spoofed_forwarded_for_does_not_change_untrusted_peer_limit() -> None:
    limiter = Limiter(InMemoryBucketStore())
    settings = _settings(rl_login_per_minute=1)
    limiter.check(_request(headers=[(b"x-forwarded-for", b"203.0.113.99")]), "login", settings)
    with pytest.raises(RateLimitExceeded):
        limiter.check(_request(headers=[(b"x-forwarded-for", b"203.0.113.100")]), "login", settings)


def test_trusted_proxy_uses_forwarded_client_ip() -> None:
    limiter = Limiter(InMemoryBucketStore())
    settings = _settings(rl_login_per_minute=1, trusted_proxy_cidrs="10.0.0.0/8")
    request = _request("10.1.2.3", [(b"x-forwarded-for", b"203.0.113.44")])
    limiter.check(request, "login", settings)
    with pytest.raises(RateLimitExceeded):
        limiter.check(request, "login", settings)


def test_workspace_buckets_have_declared_limits_and_protected_create_prefix() -> None:
    from agents_collective.security.buckets import PROTECTED_KEY_PREFIXES

    store = InMemoryBucketStore(max_buckets=2)
    limiter = Limiter(store)
    settings = _settings()
    limiter.check_workspace_auth(_request(), settings)
    limiter.check_workspace_read("synthetic-user")
    for _ in range(10):
        limiter.check_workspace_create("synthetic-user")
    with pytest.raises(RateLimitExceeded):
        limiter.check_workspace_create("synthetic-user")
    assert "workspace-create:" in PROTECTED_KEY_PREFIXES
    assert any(key.startswith("workspace-create:") for key in store._protected)


def test_agent_read_and_human_control_namespaces_are_disjoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now)
    limiter = Limiter(InMemoryBucketStore())
    settings = _settings(rl_api_read_per_minute=1)
    limiter.check_agent_read("owner", "family", settings)
    with pytest.raises(RateLimitExceeded):
        limiter.check_agent_read("owner", "family", settings)
    limiter.check_agent_control_auth(_request(), settings)
    limiter.check_agent_control_read("owner")
    for _ in range(20):
        limiter.check_agent_mutation("owner")
    with pytest.raises(RateLimitExceeded):
        limiter.check_agent_mutation("owner")
    for _ in range(20):
        limiter.check_agent_mutation("owner", revoking=True)
    with pytest.raises(RateLimitExceeded):
        limiter.check_agent_mutation("owner", revoking=True)


def test_task_mutation_limits_do_not_block_authority_removal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now)
    limiter = Limiter(InMemoryBucketStore())
    for _ in range(60):
        limiter.check_task_mutation("owner", "workspace")
    with pytest.raises(RateLimitExceeded):
        limiter.check_task_mutation("owner", "workspace")
    limiter.check_agent_mutation("owner", revoking=True)
    limiter.check_agent_control_read("owner")

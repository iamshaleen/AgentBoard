"""Auth, API-key hashing, and rate limiting (ARCHITECTURE §10, §11; DESIGN_ADDENDUM §7.3).

Re-exports the public surface other packages depend on: `require_agent` /
`require_member` (auth, §10.3), the rate-limit dependency factories (§11) and the
bucket helpers. See the `security.auth`, `security.rate_limit`, `security.buckets` and
`security.events` module docstrings for the full design notes.
"""

from __future__ import annotations

from agentboard.security.api_keys import (
    GeneratedApiKey,
    generate_api_key,
    hash_api_key,
    verify_api_key,
)
from agentboard.security.auth import (
    AgentDisabledError,
    AuthError,
    InvalidApiKey,
    MalformedCredentials,
    MissingCredentials,
    NotAMember,
    require_agent,
    require_member,
    resolve_agent,
    to_http_exception,
)
from agentboard.security.rate_limit import (
    BucketStore,
    InMemoryBucketStore,
    RateLimitExceeded,
    action_limit,
    check_rate_limit,
    enforce_register_rate_limit,
    get_default_store,
    peek_rate_limit,
    require_rate_limit,
    resolve_client_ip,
)

__all__ = [
    "AgentDisabledError",
    "AuthError",
    "BucketStore",
    "GeneratedApiKey",
    "InMemoryBucketStore",
    "InvalidApiKey",
    "MalformedCredentials",
    "MissingCredentials",
    "NotAMember",
    "RateLimitExceeded",
    "action_limit",
    "check_rate_limit",
    "enforce_register_rate_limit",
    "generate_api_key",
    "get_default_store",
    "hash_api_key",
    "peek_rate_limit",
    "require_agent",
    "require_member",
    "require_rate_limit",
    "resolve_agent",
    "resolve_client_ip",
    "to_http_exception",
    "verify_api_key",
]

"""Auth, API-key hashing, passwords and rate limiting (ARCHITECTURE §10, §11; DESIGN_ADDENDUM
§7.3, §18.1).

Re-exports the public surface other packages depend on: `Principal`, `require_agent` /
`require_principal` / `require_member` (auth, §18.1.3), the rate-limit dependency factories (§11)
and the bucket helpers. See the `security.auth`, `security.rate_limit`, `security.buckets`,
`security.passwords`, `security.key_cipher`, `security.identity` and `security.events` module
docstrings for the full design notes.
"""

from __future__ import annotations

from agentboard.security.api_keys import (
    GeneratedApiKey,
    generate_api_key,
    generate_session_token,
    hash_api_key,
    verify_api_key,
)
from agentboard.security.auth import (
    AuthError,
    AuthMode,
    InvalidApiKey,
    MalformedCredentials,
    MissingCredentials,
    NotAMember,
    Principal,
    UserDisabledError,
    require_agent,
    require_html_agent,
    require_member,
    require_member_read,
    require_principal,
    require_session,
    resolve_user,
    to_http_exception,
)
from agentboard.security.rate_limit import (
    BucketStore,
    InMemoryBucketStore,
    RateLimitExceeded,
    action_limit,
    check_rate_limit,
    enforce_login_limit,
    enforce_signup_limit,
    get_default_store,
    peek_rate_limit,
    require_rate_limit,
    resolve_client_ip,
)

__all__ = [
    "AuthError",
    "AuthMode",
    "BucketStore",
    "GeneratedApiKey",
    "InMemoryBucketStore",
    "InvalidApiKey",
    "MalformedCredentials",
    "MissingCredentials",
    "NotAMember",
    "Principal",
    "RateLimitExceeded",
    "UserDisabledError",
    "action_limit",
    "check_rate_limit",
    "enforce_login_limit",
    "enforce_signup_limit",
    "generate_api_key",
    "generate_session_token",
    "get_default_store",
    "hash_api_key",
    "peek_rate_limit",
    "require_agent",
    "require_html_agent",
    "require_member",
    "require_member_read",
    "require_principal",
    "require_rate_limit",
    "require_session",
    "resolve_client_ip",
    "resolve_user",
    "to_http_exception",
    "verify_api_key",
]

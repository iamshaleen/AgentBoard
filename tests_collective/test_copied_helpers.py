"""Copied helpers: golden vectors and behaviour checks (plan P1.11, P1-T08).

Expected values were obtained once by running AgentBoard's original code in a shell (not by
importing AgentBoard here). The commands are recorded in agent-logs/coder-agents-collective-p1.md.
"""

from __future__ import annotations

import hmac
from typing import Any

import pytest

from agents_collective.mcp_server.schema_slim import slim_schema
from agents_collective.outbound.guard import address_block_reason
from agents_collective.security.buckets import (
    InMemoryBucketStore,
    RateLimitExceeded,
    check_rate_limit,
)
from agents_collective.security.tokens import SCHEMES, extract_prefix, hash_token, verify_token

# `hash_api_key('ac_abcdefgh_' + 's'*43, pepper='p'*32)` in AgentBoard (9f1069e).
_HASH_VECTOR = "6c10d7811981d4491810da32729ccd3e22b2773cc56684359d2de415b7dff0df"
_MAX_BUCKETS = 2
_EXPECTED_VERIFY_COMPARES = 2


def test_token_hash_vector() -> None:
    assert hash_token("ac_abcdefgh_" + "s" * 43, pepper="p" * 32) == _HASH_VECTOR


@pytest.mark.parametrize("scheme", sorted(SCHEMES))
def test_extract_prefix_each_scheme(scheme: str) -> None:
    token = f"{scheme}_abcdefgh_" + "s" * 43
    assert extract_prefix(token, scheme=scheme) == "abcdefgh"
    other = "aco" if scheme == "ac" else "ac"
    assert extract_prefix(token, scheme=other) is None
    assert extract_prefix(f"{scheme}_abcdefgh", scheme=scheme) is None
    assert extract_prefix("zz_abcdefgh_" + "s" * 43, scheme=scheme) is None


def test_verify_token_uses_compare_digest(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str]] = []
    real_compare = hmac.compare_digest

    def spy(a: str, b: str) -> bool:
        calls.append((a, b))
        return real_compare(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)
    token = "ac_abcdefgh_" + "s" * 43
    stored = hash_token(token, pepper="p" * 32)
    assert verify_token(token, stored_hash=stored, pepper="p" * 32) is True
    assert verify_token("ac_abcdefgh_" + "t" * 43, stored_hash=stored, pepper="p" * 32) is False
    assert len(calls) == _EXPECTED_VERIFY_COMPARES


def test_bucket_consume_refill_evict() -> None:
    store = InMemoryBucketStore(max_buckets=_MAX_BUCKETS)
    # Capacity 2 per 60 s: two consumes pass at once, the third is refused for 30 s.
    check_rate_limit(store, "ip:a", capacity=2, period_seconds=60.0, now=0.0)
    check_rate_limit(store, "ip:a", capacity=2, period_seconds=60.0, now=0.0)
    with pytest.raises(RateLimitExceeded) as refused:
        check_rate_limit(store, "ip:a", capacity=2, period_seconds=60.0, now=0.0)
    assert refused.value.retry_after_seconds == pytest.approx(30.0)
    # One token refills after 30 s.
    check_rate_limit(store, "ip:a", capacity=2, period_seconds=60.0, now=30.0)
    # A third key evicts the least recently used bucket (max_buckets=2).
    check_rate_limit(store, "ip:b", capacity=2, period_seconds=60.0, now=31.0)
    check_rate_limit(store, "ip:c", capacity=2, period_seconds=60.0, now=32.0)
    assert len(store) == _MAX_BUCKETS
    # The evicted key restarts full: two consumes pass at once again.
    check_rate_limit(store, "ip:a", capacity=2, period_seconds=60.0, now=33.0)
    check_rate_limit(store, "ip:a", capacity=2, period_seconds=60.0, now=33.0)


def test_address_policy_vectors() -> None:
    # `address_block_reason` over these inputs in AgentBoard (9f1069e), in this order.
    expected: list[tuple[str, str | None]] = [
        ("127.0.0.1", "loopback"),
        ("10.0.0.1", "private"),
        ("100.64.0.1", "cgnat_ipv4"),
        ("169.254.169.254", "link_local"),
        ("::ffff:127.0.0.1", "ipv4_mapped_loopback"),
        ("2002:7f00:1::", "6to4_loopback"),
        ("2001::1", "teredo_server_unspecified"),
        ("64:ff9b::1", "nat64"),
        ("8.8.8.8", None),
    ]
    for address, reason in expected:
        assert address_block_reason(address) == reason, address


def test_slim_schema_golden() -> None:
    schema: dict[str, Any] = {
        "title": "Args",
        "type": "object",
        "properties": {
            "name": {"title": "Name", "type": "string"},
            "flag": {"title": "Flag", "type": "boolean", "default": False},
            "maybe": {
                "title": "Maybe",
                "anyOf": [{"type": "string"}, {"type": "null"}],
                "default": None,
            },
            "ref": {"$ref": "#/$defs/Item"},
        },
        "required": ["name"],
        "additionalProperties": False,
        "$defs": {
            "Item": {
                "title": "Item",
                "description": "An item.",
                "type": "object",
                "properties": {"id": {"title": "Id", "type": "integer"}},
            }
        },
    }
    # `json.dumps(slim_schema(schema), sort_keys=True)` in AgentBoard (9f1069e), parsed back.
    assert slim_schema(schema) == {
        "properties": {
            "flag": {"default": "N", "enum": ["Y", "N"], "type": "string"},
            "maybe": {"type": "string"},
            "name": {"type": "string"},
            "ref": {"properties": {"id": {"type": "integer"}}, "type": "object"},
        },
        "required": ["name"],
        "type": "object",
    }

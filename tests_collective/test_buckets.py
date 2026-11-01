"""Token buckets and client-IP resolution, exercised for real (plan P1.11, P1-T08 follow-up).

No mocks: every test drives the copied `InMemoryBucketStore` and helpers with explicit `now`
values, so the refill windows are deterministic."""

from __future__ import annotations

import math
from typing import Any

import pytest
from starlette.requests import Request

from agents_collective.security.buckets import (
    InMemoryBucketStore,
    RateLimitExceeded,
    aggregate_ip,
    aggregate_net,
    aggregate_net32,
    check_rate_limit,
    peek_rate_limit,
    refund_rate_limit,
    resolve_client_ip,
)

_PERIOD = 60.0
_CAPACITY = 3
_REFILL_PER_SECOND = _CAPACITY / _PERIOD  # one token every 20 s
_TWENTY_SECONDS = 20.0
_TWO = 2
_RETRY_AFTER = 7.5


def _request(peer: str | None, forwarded: str | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if forwarded is not None:
        headers.append((b"x-forwarded-for", forwarded.encode()))
    client = (peer, 1234) if peer is not None else None
    return Request(
        {"type": "http", "method": "GET", "path": "/", "headers": headers, "client": client}
    )


def test_bucket_allows_capacity_then_refuses_with_retry_after() -> None:
    store = InMemoryBucketStore()
    for _ in range(_CAPACITY):
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    with pytest.raises(RateLimitExceeded) as refused:
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    assert refused.value.retry_after_seconds == pytest.approx(_TWENTY_SECONDS)


def test_bucket_refills_over_time() -> None:
    store = InMemoryBucketStore()
    for _ in range(_CAPACITY):
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    # Not yet: 19 s is one token short.
    with pytest.raises(RateLimitExceeded):
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=19.0)
    # 20 s after the drain, exactly one token is back.
    check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=20.0)
    with pytest.raises(RateLimitExceeded):
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=20.0)


def test_bucket_never_refills_above_capacity() -> None:
    store = InMemoryBucketStore()
    check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    # An hour later the bucket holds at most `capacity` tokens, not more.
    for _ in range(_CAPACITY):
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=3600.0)
    with pytest.raises(RateLimitExceeded):
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=3600.0)


def test_zero_refill_bucket_never_recovers() -> None:
    store = InMemoryBucketStore()
    assert store.consume("k", capacity=1, refill_per_second=0.0, now=0.0) is None
    wait = store.consume("k", capacity=1, refill_per_second=0.0, now=1000.0)
    assert wait == math.inf


def test_infinite_refill_period_zero_never_limits() -> None:
    store = InMemoryBucketStore()
    for _ in range(10):
        check_rate_limit(store, "ip:a", capacity=1, period_seconds=0.0, now=0.0)
    assert store.remaining_fraction("ip:a", now=0.0) == 1.0


def test_refund_returns_one_token() -> None:
    store = InMemoryBucketStore()
    for _ in range(_CAPACITY):
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    refund_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    with pytest.raises(RateLimitExceeded):
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)


def test_refund_of_missing_bucket_is_a_no_op() -> None:
    store = InMemoryBucketStore()
    refund_rate_limit(store, "ip:never", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    assert len(store) == 0


def test_peek_reports_empty_without_consuming() -> None:
    store = InMemoryBucketStore()
    for _ in range(_CAPACITY):
        check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    with pytest.raises(RateLimitExceeded) as refused:
        peek_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    assert refused.value.retry_after_seconds == pytest.approx(_TWENTY_SECONDS)
    # Peeking consumed nothing: after the refill window one token is available as usual.
    check_rate_limit(store, "ip:a", capacity=_CAPACITY, period_seconds=_PERIOD, now=20.0)


def test_peek_of_missing_bucket_passes_and_creates_nothing() -> None:
    store = InMemoryBucketStore()
    peek_rate_limit(store, "ip:new", capacity=_CAPACITY, period_seconds=_PERIOD, now=0.0)
    assert len(store) == 0


def test_check_rate_limit_without_explicit_now_uses_monotonic_clock() -> None:
    store = InMemoryBucketStore()
    check_rate_limit(store, "ip:a", capacity=1, period_seconds=_PERIOD)
    with pytest.raises(RateLimitExceeded):
        check_rate_limit(store, "ip:a", capacity=1, period_seconds=_PERIOD)


def test_mark_and_is_marked_expire_after_period() -> None:
    store = InMemoryBucketStore()
    assert store.is_marked("login_ok:x", now=0.0) is False
    store.mark("login_ok:x", period_seconds=100.0, now=0.0)
    assert store.is_marked("login_ok:x", now=50.0) is True
    assert store.is_marked("login_ok:x", now=100.0) is False


def test_mark_twice_restarts_the_period() -> None:
    store = InMemoryBucketStore()
    store.mark("login_ok:x", period_seconds=100.0, now=0.0)
    store.mark("login_ok:x", period_seconds=100.0, now=90.0)
    assert store.is_marked("login_ok:x", now=150.0) is True
    assert store.is_marked("login_ok:x", now=190.0) is False


def test_remaining_fraction_tracks_consumption() -> None:
    store = InMemoryBucketStore()
    assert store.remaining_fraction("ip:a", now=0.0) == 1.0
    store.consume("ip:a", capacity=4, refill_per_second=0.0, now=0.0)
    assert store.remaining_fraction("ip:a", now=0.0) == pytest.approx(0.75)


def test_remaining_fraction_of_zero_capacity_bucket_is_full() -> None:
    store = InMemoryBucketStore()
    store.consume("ip:zero", capacity=0, refill_per_second=1.0, now=0.0)
    assert store.remaining_fraction("ip:zero", now=0.0) == 1.0


def test_remaining_fraction_defaults_to_monotonic_clock() -> None:
    store = InMemoryBucketStore()
    store.consume("ip:a", capacity=2, refill_per_second=0.0, now=0.0)
    assert 0.0 <= store.remaining_fraction("ip:a") <= 1.0


def test_once_per_gates_repeated_events() -> None:
    store = InMemoryBucketStore()
    assert store.once_per("warn", 3600.0, now=0.0) is True
    assert store.once_per("warn", 3600.0, now=10.0) is False
    assert store.once_per("warn", 3600.0, now=3600.0) is True
    assert store.once_per("other", 3600.0) is True  # monotonic clock default


def test_prune_evicts_full_idle_buckets_only() -> None:
    store = InMemoryBucketStore()
    store.consume("ip:idle", capacity=1, refill_per_second=0.1, now=0.0)  # period 10 s
    store.consume("ip:recent", capacity=1, refill_per_second=0.1, now=95.0)
    assert store.prune(now=100.0) == 1
    assert len(store) == 1
    assert store.prune(now=100.0) == 0


def test_prune_keeps_buckets_with_infinite_period() -> None:
    store = InMemoryBucketStore()
    store.consume("ip:a", capacity=1, refill_per_second=0.0, now=0.0)
    assert store.prune(now=1e9) == 0
    assert len(store) == 1


def test_prune_defaults_to_monotonic_clock() -> None:
    store = InMemoryBucketStore()
    store.consume("ip:a", capacity=1, refill_per_second=0.0, now=0.0)
    assert store.prune() == 0


def test_lru_cap_evicts_least_recently_used_bucket() -> None:
    store = InMemoryBucketStore(max_buckets=2)
    store.consume("ip:a", capacity=1, refill_per_second=0.0, now=0.0)
    store.consume("ip:b", capacity=1, refill_per_second=0.0, now=1.0)
    store.consume("ip:a", capacity=1, refill_per_second=0.0, now=2.0)  # touches ip:a
    store.consume("ip:c", capacity=1, refill_per_second=0.0, now=3.0)  # evicts ip:b
    assert store.remaining_fraction("ip:b", now=3.0) == 1.0  # restarted as a new bucket
    assert len(store) == _TWO


def test_protected_prefix_lives_in_its_own_region() -> None:
    store = InMemoryBucketStore(max_buckets=1)
    store.consume("login:a", capacity=1, refill_per_second=0.0, now=0.0)
    store.consume("ip:a", capacity=1, refill_per_second=0.0, now=0.0)
    # One bucket per region, so both survive a cap of one.
    assert len(store) == _TWO
    assert store.remaining_fraction("login:a", now=0.0) == 0.0
    assert store.remaining_fraction("ip:a", now=0.0) == 0.0


def test_reset_clears_buckets_gates_and_flooding() -> None:
    store = InMemoryBucketStore()
    store.consume("ip:a", capacity=1, refill_per_second=0.0, now=0.0)
    store.consume("login:a", capacity=1, refill_per_second=0.0, now=0.0)
    store.once_per("warn", 60.0, now=0.0)
    store.flooding.add("login_failure")
    store.reset()
    assert len(store) == 0
    assert store.flooding == set()
    assert store.once_per("warn", 60.0, now=0.0) is True


def test_rate_limit_exceeded_clamps_negative_wait() -> None:
    assert RateLimitExceeded(-5.0).retry_after_seconds == 0.0
    assert RateLimitExceeded(_RETRY_AFTER).retry_after_seconds == _RETRY_AFTER


def test_resolve_client_ip_uses_socket_peer_without_trusted_proxies() -> None:
    assert resolve_client_ip(_request("8.8.8.8", "1.2.3.4"), trusted_proxy_cidrs=[]) == "8.8.8.8"


def test_resolve_client_ip_honours_forwarded_for_from_trusted_proxy() -> None:
    result = resolve_client_ip(
        _request("10.0.0.1", "203.0.113.5, 10.0.0.2"), trusted_proxy_cidrs=["10.0.0.0/8"]
    )
    assert result == "203.0.113.5"


def test_resolve_client_ip_ignores_spoofed_forwarded_for_from_untrusted_peer() -> None:
    result = resolve_client_ip(
        _request("8.8.8.8", "203.0.113.5"), trusted_proxy_cidrs=["10.0.0.0/8"]
    )
    assert result == "8.8.8.8"


def test_resolve_client_ip_all_trusted_chain_falls_back_to_leftmost_hop() -> None:
    result = resolve_client_ip(
        _request("10.0.0.1", "10.0.0.5, 10.0.0.6"), trusted_proxy_cidrs=["10.0.0.0/8"]
    )
    assert result == "10.0.0.5"


def test_resolve_client_ip_trusted_peer_without_forwarded_for_uses_peer() -> None:
    assert resolve_client_ip(_request("10.0.0.1"), trusted_proxy_cidrs=["10.0.0.0/8"]) == "10.0.0.1"


def test_resolve_client_ip_empty_forwarded_for_uses_peer() -> None:
    result = resolve_client_ip(_request("10.0.0.1", " , "), trusted_proxy_cidrs=["10.0.0.0/8"])
    assert result == "10.0.0.1"


def test_resolve_client_ip_unparseable_hop_is_returned_as_is() -> None:
    result = resolve_client_ip(
        _request("10.0.0.1", "not-an-ip"), trusted_proxy_cidrs=["10.0.0.0/8"]
    )
    assert result == "not-an-ip"


def test_resolve_client_ip_skips_invalid_cidr_entries() -> None:
    result = resolve_client_ip(
        _request("10.0.0.1", "203.0.113.5"), trusted_proxy_cidrs=["not-a-cidr", "10.0.0.0/8"]
    )
    assert result == "203.0.113.5"
    only_invalid = resolve_client_ip(
        _request("10.0.0.1", "203.0.113.5"), trusted_proxy_cidrs=["not-a-cidr"]
    )
    assert only_invalid == "10.0.0.1"


def test_resolve_client_ip_without_client_is_unknown() -> None:
    assert resolve_client_ip(_request(None), trusted_proxy_cidrs=["10.0.0.0/8"]) == "unknown"


def test_resolve_client_ip_aggregates_ipv6_to_slash_64() -> None:
    result = resolve_client_ip(_request("2001:db8:1:2:3:4:5:6"), trusted_proxy_cidrs=[])
    assert result == "2001:db8:1:2::/64"


def test_aggregate_ip_tiers() -> None:
    assert aggregate_ip("203.0.113.5") == "203.0.113.5"
    assert aggregate_ip("::ffff:203.0.113.5") == "203.0.113.5"
    assert aggregate_ip("2001:db8:1:2:3:4:5:6") == "2001:db8:1:2::/64"
    assert aggregate_ip("unknown") == "unknown"


def test_aggregate_net_is_slash_48_for_ipv6_only() -> None:
    assert aggregate_net("2001:db8:1:2:3:4:5:6") == "2001:db8:1::/48"
    assert aggregate_net("2001:db8:1:2:3:4:5:6/64") == "2001:db8:1::/48"
    assert aggregate_net("203.0.113.5") is None
    assert aggregate_net("::ffff:203.0.113.5") is None
    assert aggregate_net("unknown") is None


def test_aggregate_net32_is_slash_32_for_ipv6_only() -> None:
    assert aggregate_net32("2001:db8:1:2:3:4:5:6") == "2001:db8::/32"
    assert aggregate_net32("203.0.113.5") is None
    assert aggregate_net32("::ffff:203.0.113.5") is None
    assert aggregate_net32("unknown") is None


def test_unauthenticated_credential_churn_cannot_evict_authenticated_reads() -> None:
    store = InMemoryBucketStore(max_buckets=2)
    store.consume("api-read:verified-uuid", capacity=1, refill_per_second=0, now=0)
    for i in range(10):
        store.consume(f"api-auth:192.0.2.{i}", capacity=1, refill_per_second=0, now=0)
        store.consume(f"console-keys:192.0.2.{i}", capacity=1, refill_per_second=0, now=0)
    assert store.peek("api-read:verified-uuid", capacity=1, refill_per_second=0, now=0) is not None
    assert len(store._protected) == store.max_buckets and len(store._buckets) == 1


def test_invite_failure_lockout_is_full_deadline_and_protected_from_ordinary_churn(
    key_settings: Any, monkeypatch: Any
) -> None:
    from agents_collective.security import rate_limit
    from agents_collective.security.buckets import InMemoryBucketStore, RateLimitExceeded
    from tests_collective.test_join_pages import _request

    clock = [100.0]
    import time

    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    limiter = rate_limit.Limiter(InMemoryBucketStore(max_buckets=20))
    request = _request(key_settings, None)
    for _ in range(5):
        limiter.record_invite_failure(request, key_settings, "user")
    for index in range(100):
        limiter.store.consume(f"ordinary:{index}", capacity=1, refill_per_second=1, now=clock[0])
    clock[0] += 899
    with pytest.raises(RateLimitExceeded) as error:
        limiter.check_invite_guess(request, key_settings, "user")
    assert 0 < error.value.retry_after_seconds <= 1
    clock[0] += 1
    limiter.check_invite_guess(request, key_settings, "user")
    assert len(limiter.store) <= 2 * limiter.store.max_buckets


def test_invite_network_limits_aggregate_and_audit_markers_are_bounded(key_settings: Any) -> None:
    from agents_collective.security.buckets import InMemoryBucketStore, RateLimitExceeded
    from agents_collective.security.rate_limit import Limiter
    from tests_collective.test_join_pages import _request

    limiter = Limiter(InMemoryBucketStore(max_buckets=100))
    a = _request(key_settings, None)
    b = _request(key_settings, None)
    b.scope["client"] = ("192.0.2.250", 4321)
    assert limiter._invite_net(a, key_settings) == limiter._invite_net(b, key_settings)
    for _ in range(20):
        limiter.record_invite_failure(a, key_settings, None)
    with pytest.raises(RateLimitExceeded):
        limiter.check_invite_guess(b, key_settings)
    for index in range(500):
        limiter.invite_refusal_audit(a, key_settings, f"user-{index}")
    assert len(limiter.store) <= limiter.store.max_buckets

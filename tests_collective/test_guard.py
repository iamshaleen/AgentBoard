"""Outbound address policy, exercised for real (plan P1.11, P1-T08 follow-up).

Each expected reason was observed from the copied `address_block_reason` and matches AgentBoard's
original (9f1069e) for the same input. No mocks: the vectors are the inputs a DNS answer or a URL
could produce, including DNS-rebinding style answers where one address of several is internal."""

from __future__ import annotations

import ipaddress

import pytest

# ruff: noqa: S104  (address literals being classified, not bind addresses)
from agents_collective.outbound.guard import ValidatedTarget, address_block_reason, parse_ip

# (address, reason). `None` means the address is globally routable and may be connected to.
_VECTORS: tuple[tuple[str, str | None], ...] = (
    ("8.8.8.8", None),
    ("0.0.0.0", "unspecified"),
    ("224.0.0.1", "multicast"),
    ("240.0.0.1", "reserved"),
    ("255.255.255.255", "reserved"),
    ("192.0.2.1", "private"),
    ("0.1.2.3", "private"),
    ("10.0.0.1", "private"),
    ("100.64.0.1", "cgnat_ipv4"),
    ("127.0.0.1", "loopback"),
    ("169.254.169.254", "link_local"),
    ("::1", "loopback_ipv6"),
    ("fe80::1", "link_local_ipv6"),
    ("ff02::1", "multicast_ipv6"),
    ("::", "unspecified_ipv6"),
    ("fd00::1", "private_ipv6"),
    ("2001:db8::1", "private_ipv6"),
    ("3fff::1", "private_ipv6"),
    ("100::1", "reserved_ipv6"),
    ("::8.8.8.8", "reserved_ipv6"),
    ("fec0::1", "not_global_unicast_ipv6"),
    ("::ffff:8.8.8.8", "not_global_unicast_ipv6"),
    ("::ffff:10.0.0.1", "ipv4_mapped_private"),
    ("::ffff:127.0.0.1", "ipv4_mapped_loopback"),
    ("2002:0a00:0001::", "6to4_private"),
    ("2002:7f00:0001::", "6to4_loopback"),
    ("2002:0808:0808::", "private_ipv6"),
    ("2001:0000:4136:e378:8000:63bf:3fff:fdd2", "teredo_client_private"),
    ("2001::1", "teredo_server_unspecified"),
    ("64:ff9b::1", "nat64"),
    ("64:ff9b:1::1", "nat64"),
    ("2606:4700:4700::1111", None),
)


@pytest.mark.parametrize(("address", "reason"), _VECTORS)
def test_address_policy_reason(address: str, reason: str | None) -> None:
    assert address_block_reason(address) == reason


def test_scoped_ipv6_link_local_is_blocked_after_zone_is_dropped() -> None:
    assert address_block_reason("fe80::1%eth0") == "link_local_ipv6"


def test_unparseable_address_is_blocked() -> None:
    assert address_block_reason("not-an-ip") == "unparseable_address"
    assert address_block_reason("") == "unparseable_address"


def test_ip_objects_are_accepted_as_input() -> None:
    assert address_block_reason(ipaddress.IPv4Address("8.8.8.8")) is None
    assert address_block_reason(ipaddress.IPv4Address("10.0.0.1")) == "private"
    assert address_block_reason(ipaddress.IPv6Address("2606:4700::1")) is None


def test_parse_ip_drops_zone_and_returns_typed_address() -> None:
    parsed = parse_ip("fe80::1%eth0")
    assert parsed == ipaddress.IPv6Address("fe80::1")
    assert isinstance(parse_ip("8.8.8.8"), ipaddress.IPv4Address)
    assert parse_ip(ipaddress.IPv4Address("8.8.8.8")) == ipaddress.IPv4Address("8.8.8.8")


def test_parse_ip_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        parse_ip("not-an-ip")


def test_mixed_answer_set_contains_a_blocked_record() -> None:
    """A mixed answer set (one public, one internal record) has exactly one blocked record.

    This only checks `address_block_reason` per record. The resolver-based rebinding test
    (`test_rebinding_answer_rejects_whole_target`) arrives with `validate_outbound_url` in P2.1.
    """
    answers = ["93.184.216.34", "169.254.169.254"]
    reasons = [address_block_reason(answer) for answer in answers]
    assert reasons == [None, "link_local"]
    assert any(reason is not None for reason in reasons)


def test_public_only_answer_passes_every_record() -> None:
    answers = ["93.184.216.34", "2606:4700:4700::1111"]
    assert all(address_block_reason(answer) is None for answer in answers)


@pytest.mark.parametrize(
    ("scheme", "port", "hostname", "expected"),
    [
        ("https", 443, "example.com", "example.com"),
        ("http", 80, "example.com", "example.com"),
        ("https", 8443, "example.com", "example.com:8443"),
        ("http", 443, "example.com", "example.com:443"),
        ("https", 443, "2606:4700::1", "[2606:4700::1]"),
        ("https", 8443, "2606:4700::1", "[2606:4700::1]:8443"),
    ],
)
def test_validated_target_host_header(scheme: str, port: int, hostname: str, expected: str) -> None:
    target = ValidatedTarget(
        url=f"{scheme}://{hostname}:{port}/hook",
        scheme=scheme,
        hostname=hostname,
        port=port,
        request_target="/hook",
        addresses=("93.184.216.34",),
    )
    assert target.host_header == expected

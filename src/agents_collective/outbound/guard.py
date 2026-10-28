# Copied from src/agentboard/webhooks/ssrf_guard.py at 9f1069e; maintained independently.
# Ledger rows S1-S2 (lines 73-82 and 120-221 only). Not copied: the hostname regex and Resolver
# (83-92, needed in P2.1), UnsafeWebhookUrl and WebhookHostUnresolvable (94-118, AgentBoard
# errors), and the URL-validation functions.
"""Outbound address policy for Agents Collective (plan P1.11, P1-T08).

Address policy (no hand-maintained CIDR deny-list; Python's `ipaddress` decides):
1. Embedded IPv4 forms are normalised and re-checked: IPv4-mapped IPv6, 6to4 and Teredo.
2. Reject unless `ip.is_global`, and reject the explicit categories by name.
3. Reject CGNAT `100.64.0.0/10`, NAT64 `64:ff9b::/96` and `64:ff9b:1::/48`, and anything outside
   global unicast `2000::/3`.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Final

_IPv4 = ipaddress.IPv4Address
_IPv6 = ipaddress.IPv6Address
IPAddress = _IPv4 | _IPv6

_CGNAT_V4: Final = ipaddress.ip_network("100.64.0.0/10")
_NAT64_NETWORKS: Final = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
)
_GLOBAL_UNICAST_V6: Final = ipaddress.ip_network("2000::/3")


def _category_reason(ip: IPAddress) -> str | None:
    """Explicit category checks. `is_global` alone is not enough: e.g. IPv4 multicast
    (224.0.0.0/4) is reported global by `ipaddress`, so the categories the design forbids
    are also tested by name (belt and suspenders; `is_global` still gates below)."""
    checks = (
        ("multicast", ip.is_multicast),
        ("loopback", ip.is_loopback),
        ("link_local", ip.is_link_local),
        ("unspecified", ip.is_unspecified),
        ("reserved", ip.is_reserved),
        ("private", ip.is_private),
    )
    return next((label for label, hit in checks if hit), None)


def _v4_reason(ip: ipaddress.IPv4Address) -> str | None:
    category = _category_reason(ip)
    if category is not None:
        return category
    if ip in _CGNAT_V4:
        return "cgnat_ipv4"
    if not ip.is_global:
        return "non_global_ipv4"
    return None


def _embedded_ipv4(ip: ipaddress.IPv6Address) -> list[tuple[str, ipaddress.IPv4Address]]:
    found: list[tuple[str, ipaddress.IPv4Address]] = []
    if ip.ipv4_mapped is not None:
        found.append(("ipv4_mapped", ip.ipv4_mapped))
    if ip.sixtofour is not None:
        found.append(("6to4", ip.sixtofour))
    if ip.teredo is not None:
        server, client = ip.teredo
        found.append(("teredo_server", server))
        found.append(("teredo_client", client))
    return found


def _v6_reason(ip: ipaddress.IPv6Address) -> str | None:
    for label, embedded in _embedded_ipv4(ip):
        reason = _v4_reason(embedded)
        if reason is not None:
            return f"{label}_{reason}"
    if any(ip in network for network in _NAT64_NETWORKS):
        return "nat64"
    category = _category_reason(ip)
    if category is not None:
        return f"{category}_ipv6"
    if not ip.is_global:
        return "non_global_ipv6"
    if ip not in _GLOBAL_UNICAST_V6:
        return "not_global_unicast_ipv6"
    return None


def parse_ip(value: str | IPAddress) -> IPAddress:
    """Parse an address string (dropping an IPv6 zone id); raise `ValueError` if invalid."""
    if isinstance(value, _IPv4 | _IPv6):
        return value
    return ipaddress.ip_address(value.split("%", 1)[0])


def address_block_reason(value: str | IPAddress) -> str | None:
    """Return a short reason token if `value` must not be connected to, else ``None``."""
    try:
        ip = parse_ip(value)
    except ValueError:
        return "unparseable_address"
    if isinstance(ip, _IPv4):
        return _v4_reason(ip)
    return _v6_reason(ip)


# ---------------------------------------------------------------------------
# URL validation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ValidatedTarget:
    """A URL that passed the guard, plus the only addresses it may be connected to.

    `addresses` are all global (every resolved record was validated). The sender connects
    to one of these IP literals and sends `hostname` as Host/SNI.
    """

    url: str
    scheme: str
    hostname: str
    port: int
    request_target: str
    addresses: tuple[str, ...]

    @property
    def host_header(self) -> str:
        """Value for the ``Host`` header (port only when non-default)."""
        default = 443 if self.scheme == "https" else 80
        host = f"[{self.hostname}]" if ":" in self.hostname else self.hostname
        return host if self.port == default else f"{host}:{self.port}"

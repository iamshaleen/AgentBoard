"""SSRF guard for outbound webhooks (ARCHITECTURE §14.4, §18 A10, R8).

The guard runs at registration (fail fast) **and before every send attempt** (defeats DNS
rebinding). It never trusts a hostname: it resolves the name, validates *every* returned
address, and hands the caller a `ValidatedTarget` whose addresses are the only ones the
sender may connect to (IP pinning, see `sender.post_signed`).

Address policy (no hand-maintained CIDR deny-list; Python's `ipaddress` decides):
1. Embedded IPv4 forms are normalised and re-checked: IPv4-mapped IPv6 (`::ffff:a.b.c.d`),
   6to4 (`2002:V4::/16`) and Teredo (`2001::/32`: both server and client IPv4).
2. Reject unless `ip.is_global` (covers loopback, RFC1918, link-local incl. the cloud
   metadata address 169.254.169.254, ULA, multicast, reserved, unspecified, documentation).
3. Additionally reject what `is_global` lets through but we must not reach: CGNAT
   `100.64.0.0/10`, NAT64 `64:ff9b::/96` and `64:ff9b:1::/48`, and — as a defence-in-depth
   allow-list for IPv6 — anything outside global unicast `2000::/3` (this catches
   IPv4-compatible `::a.b.c.d`, IPv4-translated `::ffff:0:a.b.c.d` and deprecated
   site-local `fec0::/10`, all of which `ip.is_global` reports as global on some Python
   versions).
4. If **any** resolved address fails, the whole URL is rejected.

Other rules: scheme allow-list (https only unless `ENV=dev` and
`ALLOW_INSECURE_WEBHOOKS=true`), port allow-list (443; also 80 in that dev mode), no URL
credentials, ASCII-only URL with a strict hostname grammar, length cap.

Opaque errors (DESIGN_ADDENDUM §6.6, SEC-15): every DNS-derived outcome (non-public
address of any category, unresolvable host, no addresses) is one
`WebhookUrlNotAllowed` (`422 webhook_url_not_allowed`, no reason); the category is logged
server-side only (`webhook.ssrf_blocked`). Purely syntactic failures (scheme, port,
credentials, malformed, length, characters) keep `InvalidWebhookUrl` (`422
invalid_webhook_url {reason}`) - they reveal nothing the caller did not type. Both are
`agentboard.errors.DomainError`s.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlsplit

from agentboard.config import Settings, get_settings
from agentboard.errors import InvalidWebhookUrl, WebhookUrlNotAllowed

__all__ = [
    "GUARD_ERRORS",
    "MAX_HOSTNAME_LENGTH",
    "MAX_URL_LENGTH",
    "IPAddress",
    "InvalidWebhookUrl",
    "Resolver",
    "UnsafeWebhookUrl",
    "ValidatedTarget",
    "WebhookHostUnresolvable",
    "address_block_reason",
    "allowed_ports",
    "allowed_schemes",
    "parse_ip",
    "parse_webhook_url",
    "system_resolver",
    "validate_webhook_url",
]

logger = logging.getLogger("agentboard.webhooks.ssrf")

MAX_URL_LENGTH: Final = 2048
MAX_HOSTNAME_LENGTH: Final = 253

_IPv4 = ipaddress.IPv4Address
_IPv6 = ipaddress.IPv6Address
IPAddress = _IPv4 | _IPv6

_CGNAT_V4: Final = ipaddress.ip_network("100.64.0.0/10")
_NAT64_NETWORKS: Final = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
)
_GLOBAL_UNICAST_V6: Final = ipaddress.ip_network("2000::/3")

_HOSTNAME_RE: Final = re.compile(
    r"^(?=.{1,253}\.?$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.?$"
)

#: Signature of a hostname resolver: ``(host, port) -> list of IP address strings``.
#: Tests inject a fake; production uses `system_resolver`.
Resolver = Callable[[str, int], Awaitable[Sequence[str]]]


class UnsafeWebhookUrl(WebhookUrlNotAllowed):
    """The URL resolves to (or is) a non-public destination, or does not resolve at all.

    Public face: `422 webhook_url_not_allowed` with **no** reason. `category` is a short
    machine token (e.g. ``private``) for server-side logging only; it is deliberately not
    part of the client-visible error.
    """

    def __init__(self, message: str | None = None, *, category: str = "blocked") -> None:
        super().__init__(message)
        self.category = category


class WebhookHostUnresolvable(UnsafeWebhookUrl):
    """The hostname did not resolve to any address (same public code as any block)."""


#: Everything `validate_webhook_url` can raise; catch this to treat any guard outcome alike.
GUARD_ERRORS: Final = (UnsafeWebhookUrl, InvalidWebhookUrl)


# ---------------------------------------------------------------------------
# Address policy
# ---------------------------------------------------------------------------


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


@dataclass(frozen=True, slots=True)
class _ParsedUrl:
    url: str
    scheme: str
    hostname: str
    port: int
    request_target: str


def allowed_schemes(settings: Settings) -> frozenset[str]:
    """`https` always; `http` only when ENV=dev and ALLOW_INSECURE_WEBHOOKS=true (§14.4.1)."""
    if settings.env == "dev" and settings.allow_insecure_webhooks:
        return frozenset({"https", "http"})
    return frozenset({"https"})


def allowed_ports(settings: Settings) -> frozenset[int]:
    """443; also 80 only in the same insecure dev mode (§14.4.7)."""
    if settings.env == "dev" and settings.allow_insecure_webhooks:
        return frozenset({443, 80})
    return frozenset({443})


def parse_webhook_url(url: str, settings: Settings | None = None) -> _ParsedUrl:
    """Syntactic + policy validation (no DNS). Raises `InvalidWebhookUrl`."""
    settings = settings or get_settings()
    if not url or len(url) > MAX_URL_LENGTH:
        raise InvalidWebhookUrl("bad_length", "Webhook URL is empty or too long.")
    if not url.isascii() or any(ch.isspace() or not ch.isprintable() for ch in url) or "\\" in url:
        raise InvalidWebhookUrl(
            "bad_characters",
            "Webhook URL must be ASCII without whitespace, control characters or backslashes.",
        )
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise InvalidWebhookUrl("malformed", "Webhook URL is malformed.") from None

    scheme = parts.scheme.lower()
    if scheme not in allowed_schemes(settings):
        raise InvalidWebhookUrl("scheme_not_allowed", "Webhook URL scheme is not allowed.")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise InvalidWebhookUrl("credentials_in_url", "Webhook URL must not contain credentials.")
    hostname = (parts.hostname or "").lower()
    if not hostname:
        raise InvalidWebhookUrl("no_host", "Webhook URL has no host.")
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        if not _HOSTNAME_RE.fullmatch(hostname):
            raise InvalidWebhookUrl(
                "bad_hostname", "Webhook URL host is not a valid hostname."
            ) from None
    effective_port = port if port is not None else (443 if scheme == "https" else 80)
    if effective_port not in allowed_ports(settings):
        raise InvalidWebhookUrl("port_not_allowed", "Webhook URL port is not allowed.")

    request_target = parts.path or "/"
    if parts.query:
        request_target = f"{request_target}?{parts.query}"
    # Fragments are never sent; drop them from the stored/normalised URL too.
    netloc = f"[{hostname}]" if ":" in hostname else hostname
    if port is not None:
        netloc = f"{netloc}:{port}"
    normalised = f"{scheme}://{netloc}{request_target}"
    return _ParsedUrl(normalised, scheme, hostname, effective_port, request_target)


async def system_resolver(host: str, port: int) -> list[str]:
    """Resolve `host` to **all** A/AAAA addresses using the OS resolver (order kept)."""
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


async def validate_webhook_url(
    url: str,
    *,
    settings: Settings | None = None,
    resolver: Resolver | None = None,
) -> ValidatedTarget:
    """Full guard: URL policy, DNS resolution of every record, per-address policy.

    Call at registration and again immediately before each send attempt. Raises
    `InvalidWebhookUrl` (syntactic, `422 invalid_webhook_url {reason}`) or
    `UnsafeWebhookUrl` / `WebhookHostUnresolvable` (DNS-derived, `422
    webhook_url_not_allowed`, no reason).
    """
    settings = settings or get_settings()
    parsed = parse_webhook_url(url, settings)

    try:
        literal = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        literal = None

    if literal is not None:
        raw_addresses: Sequence[str] = [str(literal)]
    else:
        resolve = resolver or system_resolver
        try:
            raw_addresses = await asyncio.wait_for(
                resolve(parsed.hostname, parsed.port),
                timeout=float(settings.webhook_timeout_seconds),
            )
        except (OSError, TimeoutError):
            logger.warning(
                "webhook.dns_failure", extra={"host": parsed.hostname, "category": "dns_failure"}
            )
            raise WebhookHostUnresolvable(category="dns_failure") from None
    if not raw_addresses:
        raise WebhookHostUnresolvable(category="no_addresses")

    validated: list[str] = []
    for raw in raw_addresses:
        reason = address_block_reason(raw)
        if reason is not None:
            # Server-side detail only (category + address); the exception is opaque (§6.6).
            logger.warning(
                "webhook.ssrf_blocked",
                extra={"host": parsed.hostname, "category": reason, "address": raw},
            )
            raise UnsafeWebhookUrl(category=reason)
        validated.append(str(parse_ip(raw)))

    return ValidatedTarget(
        url=parsed.url,
        scheme=parsed.scheme,
        hostname=parsed.hostname,
        port=parsed.port,
        request_target=parsed.request_target,
        addresses=tuple(dict.fromkeys(validated)),
    )

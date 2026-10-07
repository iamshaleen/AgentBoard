"""Operator access control: loopback-only clients, a loopback `Host`, plus a bearer token.

The token is read from (or, if the file is missing, generated into) a 0600 file and is never
logged, printed or echoed back in a response. A token file that is group/world accessible or
whose token is shorter than `MIN_TOKEN_LENGTH` is refused, not just warned about (SEC-LT-8).
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets
import stat
from ipaddress import IPv6Address, ip_address
from pathlib import Path

logger = logging.getLogger("livetest.store.auth")

#: A user-supplied token shorter than this is refused (a generated one is 43 characters).
MIN_TOKEN_LENGTH = 32


class TokenFileError(ValueError):
    """The operator token file is unusable (empty, unreadable...)."""


def load_or_create_token(path: Path) -> str:
    """Return the operator token stored in `path`, creating the file (0600) if it is missing."""
    try:
        existing = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        existing = None
    except OSError as exc:
        raise TokenFileError(f"cannot read operator token file {path}: {exc.strerror}") from exc
    if existing is not None:
        if not existing:
            raise TokenFileError(f"operator token file {path} is empty")
        if path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise TokenFileError(
                f"operator token file {path} is accessible by other users; run: chmod 600 {path}"
            )
        if len(existing) < MIN_TOKEN_LENGTH:
            raise TokenFileError(
                f"operator token in {path} is shorter than {MIN_TOKEN_LENGTH} characters; "
                "delete the file to generate a strong one"
            )
        return existing
    token = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(token + "\n")
    logger.info("generated a new operator token in %s", path)
    return token


def is_loopback_host(host: str | None) -> bool:
    """True for 127.0.0.0/8, ::1 and IPv4-mapped loopback; anything else (or unparsable) is not."""
    if not host:
        return False
    try:
        address = ip_address(host)
    except ValueError:
        return False
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped.is_loopback
    return address.is_loopback


def is_loopback_host_header(value: str | None) -> bool:
    """True when a `Host` header names this machine: `localhost` or a loopback IP, any port.

    The store is only meant to be reached as `127.0.0.1`, `[::1]` or `localhost`; any other name
    (a DNS-rebinding hostname, say) is refused on the operator routes.
    """
    if not value:
        return False
    host = value.strip().lower()
    if host.startswith("["):
        host = host[1:].partition("]")[0]
    elif host.count(":") == 1:
        host = host.partition(":")[0]
    return host == "localhost" or is_loopback_host(host)


def bearer_token(authorization: str | None) -> str | None:
    """The token from an `Authorization: Bearer <token>` header value, else None."""
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


def token_matches(presented: str | None, expected: str) -> bool:
    """Constant-time comparison; a missing token never matches."""
    if presented is None:
        return False
    return hmac.compare_digest(presented.encode("utf-8"), expected.encode("utf-8"))

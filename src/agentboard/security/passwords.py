"""Passwords, emails and the keyed email hash (DESIGN_ADDENDUM §18.1.4, B3, S10).

* **Hash**: stdlib `hashlib.scrypt` with `n=2**15, r=8, p=1, dklen=32` and a 16-byte random salt,
  encoded `scrypt$15$8$1$<salt b64>$<hash b64>` so the parameters can be raised later. These
  parameters need exactly 32 MiB, which is OpenSSL's default `maxmem`: without an explicit
  `maxmem` scrypt fails with `ValueError: memory limit exceeded` (B3). `MAXMEM` (64 MiB) is
  therefore **mandatory**; never "fix" a failure by lowering `n`.
* **Discipline (B3)**: every hash / verify runs through one `asyncio.Semaphore` of
  `PASSWORD_HASH_CONCURRENCY` slots and then `asyncio.to_thread`, so a burst can neither pin more
  than N x 32 MiB nor starve other `to_thread` users. Callers must **never** hold a database
  transaction while hashing (SQLite's `BEGIN IMMEDIATE` would hold the write lock for the whole
  computation): they read the row, end the transaction, then call in here.
* **Unknown account**: login verifies against `DUMMY_HASH` (a real hash of a random password)
  so an unknown email costs the same as a wrong password (no timing oracle).
* **Email**: trimmed, lower-cased, ASCII-domain regex, <= 254. `email_hash` is
  `HMAC-SHA256(API_KEY_PEPPER, email)[:16]`: a keyed hash, so a dictionary of guessable addresses
  cannot reverse it (S10); logs and rate-limit keys carry it, never the address.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import re
import secrets
import unicodedata
import weakref
from typing import Final

from agentboard.config import get_settings
from agentboard.errors import InvalidEmail, WeakPassword

__all__ = [
    "MAX_EMAIL_LENGTH",
    "MAX_PASSWORD_LENGTH",
    "DUMMY_HASH",
    "MAXMEM",
    "SCRYPT_DKLEN",
    "SCRYPT_N",
    "SCRYPT_P",
    "SCRYPT_R",
    "email_hash",
    "hash_password",
    "normalise_email",
    "normalise_password",
    "validate_password",
    "verify_dummy",
    "verify_password",
]

SCRYPT_N: Final = 2**15
SCRYPT_R: Final = 8
SCRYPT_P: Final = 1
SCRYPT_DKLEN: Final = 32
SALT_BYTES: Final = 16
#: scrypt's memory limit: mandatory (B3). 128 * N * r = 32 MiB is needed; OpenSSL allows 32 MiB.
MAXMEM: Final = 64 * 1024 * 1024
#: A stored hash may carry larger parameters later; refuse absurd ones (a tampered database must
#: not be able to make a login allocate gigabytes).
_MAX_N_EXPONENT: Final = 20

MIN_PASSWORD_LENGTH: Final = 12
MAX_PASSWORD_LENGTH: Final = 128
MAX_EMAIL_LENGTH: Final = 254

#: Local part: RFC 5322 `atext` runs joined by single dots (no quotes, no `,;:()<>[]\\`, no
#: whitespace or control characters, no NUL), at most 64 characters. A looser class let
#: `a,b,victim@x.com` parse as three recipients in the mail header (T-184 SO-1).
_ATEXT: Final = r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+"
_EMAIL_RE: Final = re.compile(
    rf"^(?=[^@]{{1,64}}@){_ATEXT}(?:\.{_ATEXT})*@[a-z0-9.-]{{1,253}}\.[a-z]{{2,63}}$"
)


# --- email ------------------------------------------------------------------------------


def normalise_email(raw: str) -> str:
    """Trimmed, lower-cased address, or `InvalidEmail` (ASCII domains only in v1; not verified)."""
    email = raw.strip().lower()
    if len(email) > MAX_EMAIL_LENGTH or _EMAIL_RE.fullmatch(email) is None:
        raise InvalidEmail
    return email


def email_hash(email: str, *, pepper: str | None) -> str:
    """`HMAC-SHA256(API_KEY_PEPPER, email)[:16]` (S10): the only form of an address that may
    appear in a log record or a rate-limit key. `email` should already be normalised."""
    key = (pepper or "").encode()
    return hmac.new(key, email.encode(), hashlib.sha256).hexdigest()[:16]


# --- password policy ----------------------------------------------------------------------


def normalise_password(raw: str) -> str:
    """NFC-normalise (so the same password typed on two platforms hashes equal)."""
    return unicodedata.normalize("NFC", raw)


def validate_password(raw: str, *, email: str | None = None) -> str:
    """The NFC password if it satisfies the policy (12-128 code points, not equal to the
    email, case-folded), else `WeakPassword(reason)`."""
    password = normalise_password(raw)
    if len(password) < MIN_PASSWORD_LENGTH:
        raise WeakPassword("too_short")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise WeakPassword("too_long")
    if email is not None and password.casefold() == email.strip().casefold():
        raise WeakPassword("equals_email")
    return password


# --- scrypt -------------------------------------------------------------------------------


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _scrypt(password: bytes, salt: bytes, *, n: int, r: int, p: int, dklen: int) -> bytes:
    """The blocking computation (runs in a worker thread). Module-level so tests can observe
    it (parameters, concurrency, open transactions)."""
    maxmem = max(MAXMEM, 2 * 128 * n * r)
    return hashlib.scrypt(password, salt=salt, n=n, r=r, p=p, dklen=dklen, maxmem=maxmem)


_semaphores: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)


def _semaphore() -> asyncio.Semaphore:
    """The semaphore of the running loop (one per loop: an `asyncio.Semaphore` must not be
    shared across loops, which matters to tests; production has exactly one loop)."""
    loop = asyncio.get_running_loop()
    semaphore = _semaphores.get(loop)
    if semaphore is None:
        semaphore = asyncio.Semaphore(get_settings().password_hash_concurrency)
        _semaphores[loop] = semaphore
    return semaphore


def reset_semaphores() -> None:
    """Test helper: forget the per-loop semaphores (re-read `PASSWORD_HASH_CONCURRENCY`)."""
    _semaphores.clear()


async def hash_password(password: str) -> str:
    """Encode `password` (already validated and NFC) as `scrypt$15$8$1$<salt>$<hash>`."""
    salt = secrets.token_bytes(SALT_BYTES)
    async with _semaphore():
        digest = await asyncio.to_thread(
            _scrypt,
            password.encode(),
            salt,
            n=SCRYPT_N,
            r=SCRYPT_R,
            p=SCRYPT_P,
            dklen=SCRYPT_DKLEN,
        )
    exponent = SCRYPT_N.bit_length() - 1
    return f"scrypt${exponent}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def _parse(encoded: str) -> tuple[int, int, int, bytes, bytes] | None:
    parts = encoded.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":  # noqa: PLR2004  # the encoded form has 6 fields
        return None
    try:
        exponent, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.b64decode(parts[4], validate=True)
        digest = base64.b64decode(parts[5], validate=True)
    except ValueError:
        return None
    if not (1 <= exponent <= _MAX_N_EXPONENT and 1 <= r <= 32 and 1 <= p <= 16):  # noqa: PLR2004
        return None
    return 2**exponent, r, p, salt, digest


async def verify_password(password: str, encoded: str) -> bool:
    """Constant-time check of `password` (NFC-normalised here) against `encoded`; `False` for a
    malformed encoding."""
    parsed = _parse(encoded)
    if parsed is None:
        return False
    n, r, p, salt, expected = parsed
    async with _semaphore():
        digest = await asyncio.to_thread(
            _scrypt,
            normalise_password(password).encode(),
            salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
    return hmac.compare_digest(digest, expected)


#: `scrypt` of a random password nobody knows, with the production parameters: login verifies an
#: unknown email (or an account without a password) against it, so every path costs one scrypt.
DUMMY_HASH: Final = (
    "scrypt$15$8$1$Bvbku4gf5QJ9Ctt77eM+Ug==$VUx25/uUXC8saEVJBDUJRm0l5JgDQuEYN7a529Vf3D0="
)


async def verify_dummy(password: str) -> None:
    """Spend the cost of a verification on `DUMMY_HASH` (always fails)."""
    await verify_password(password, DUMMY_HASH)

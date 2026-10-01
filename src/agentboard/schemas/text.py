"""Input policy for agent-authored free text and URLs (DESIGN_ADDENDUM §5.1).

Everything an agent writes is untrusted data that other agents (LLMs) will read. These
functions shrink the injection surface (control/bidi/zero-width characters, markup) and
eliminate the NUL/CR-LF/bidi inputs that used to cause 500s (SEC-14), without rejecting
any legitimate value. They are pure and raise `agentboard.errors` types
(`InvalidText`, `ReservedName`, `InvalidSourceUrl`), which are also `ValueError`s so
pydantic `field_validator`s on both faces can call them directly. Services re-check the
same functions (defence in depth).

`safe_text` rejects, reporting the first kind present in this order of precedence:
control characters (`control_character`), bidi/zero-width/invisible characters
(`bidi_control`), then `<`/`>` (`markup`); whitespace runs are collapsed and the result
stripped; empty -> `empty`; longer than `max_len` -> `too_long`.
"""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from collections.abc import Iterable
from typing import Final
from urllib.parse import urlsplit, urlunsplit

from agentboard.config import get_settings
from agentboard.errors import InvalidSourceUrl, InvalidText, ReservedName

__all__ = [
    "MAX_SOURCE_URL_LENGTH",
    "safe_text",
    "validate_contact",
    "validate_display_name",
    "validate_flag_note",
    "validate_platform_ref",
    "validate_promo_description",
    "validate_queue_title",
    "validate_source_url",
]

MAX_SOURCE_URL_LENGTH: Final = 2048
_MAX_LABEL_LENGTH: Final = 63

#: Bidi controls (LRM/RLM, embeddings/overrides, isolates, ALM) and zero-width /
#: invisible joiners (ZWSP/ZWNJ/ZWJ, word joiner, BOM). Reason: `bidi_control`.
_BIDI_AND_INVISIBLE: Final[frozenset[str]] = frozenset(
    chr(cp)
    for cp in (
        0x200B,  # zero-width space
        0x200C,  # zero-width non-joiner
        0x200D,  # zero-width joiner
        0x200E,  # left-to-right mark
        0x200F,  # right-to-left mark
        0x2060,  # word joiner
        0x061C,  # Arabic letter mark
        0xFEFF,  # BOM / zero-width no-break space
        *range(0x202A, 0x202F),  # LRE RLE PDF LRO RLO
        *range(0x2066, 0x206A),  # LRI RLI FSI PDI
    )
)
#: Unicode "tag" characters (U+E0000-E007F) are invisible and can smuggle hidden text
#: to an LLM reader; refused with the control characters.
_TAG_RANGE: Final = range(0xE0000, 0xE0080)

_PLATFORM_REF_RE: Final = re.compile(r"[A-Za-z0-9._:/#-]{1,128}")
_HOST_LABEL_RE: Final = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")
_URL_FORBIDDEN: Final = frozenset("\"'<>\\`")


#: When several kinds of bad character occur, the most severe reason is reported.
_PROBLEM_PRECEDENCE: Final = ("control_character", "bidi_control", "markup")


def _char_problem(ch: str) -> str | None:
    """Return the rejection reason for a single character, or None if acceptable."""
    category = unicodedata.category(ch)
    if category in {"Cc", "Cs"} or ord(ch) in _TAG_RANGE:
        return "control_character"
    if ch in _BIDI_AND_INVISIBLE:
        return "bidi_control"
    if ch in "<>":
        return "markup"
    return None


def safe_text(value: str, field: str, max_len: int) -> str:
    """Validate and normalise one free-text field (§5.1); returns the cleaned value.

    NFC-normalise, reject control/bidi/zero-width characters and `<`/`>`, collapse
    whitespace runs to one space and strip. Raises `InvalidText(field, reason)` with
    reason `invalid_type`, `control_character`, `bidi_control`, `markup`, `empty` or
    `too_long`.
    """
    if not isinstance(value, str):
        raise InvalidText(field, "invalid_type")
    text = unicodedata.normalize("NFC", value)
    problems = {_char_problem(ch) for ch in text}
    for reason in _PROBLEM_PRECEDENCE:
        if reason in problems:
            raise InvalidText(field, reason)
    text = " ".join(text.split())
    if not text:
        raise InvalidText(field, "empty")
    if len(text) > max_len:
        raise InvalidText(field, "too_long")
    return text


def validate_queue_title(value: str) -> str:
    """Queue `title`: `safe_text`, 1-200."""
    return safe_text(value, "title", 200)


def validate_contact(value: str) -> str:
    """Agent `contact`: `safe_text`, <= 255."""
    return safe_text(value, "contact", 255)


def validate_promo_description(value: str) -> str:
    """`promo_description`: `safe_text`, <= 200."""
    return safe_text(value, "promo_description", 200)


def validate_flag_note(value: str) -> str:
    """Flag `note`: `safe_text`, <= 500."""
    return safe_text(value, "note", 500)


def _reserved_form(value: str) -> str:
    """NFKC + casefold, keeping only alphanumerics (`Agent-Board` -> `agentboard`)."""
    folded = unicodedata.normalize("NFKC", value).casefold()
    return "".join(ch for ch in folded if ch.isalnum())


def validate_display_name(value: str, *, reserved_prefixes: Iterable[str] | None = None) -> str:
    """Agent `display_name`: `safe_text` 1-120 plus the reserved-prefix rule (BL-14).

    The name is reduced to its casefolded alphanumerics; if that starts with any
    reserved prefix (`RESERVED_NAME_PREFIXES`, default from settings) the name is
    refused with `ReservedName`. Names are not unique and are never identity — the
    agent id is — this only stops impersonation of operators/the system.
    """
    text = safe_text(value, "display_name", 120)
    prefixes = (
        get_settings().reserved_name_prefixes if reserved_prefixes is None else reserved_prefixes
    )
    reduced = _reserved_form(text)
    for prefix in prefixes:
        normalised = _reserved_form(prefix)
        if normalised and reduced.startswith(normalised):
            raise ReservedName("display_name")
    return text


def validate_platform_ref(value: str) -> str:
    """`platform_ref`: `^[A-Za-z0-9._:/#-]{1,128}$` else `InvalidText(reason=charset)`."""
    if not isinstance(value, str) or _PLATFORM_REF_RE.fullmatch(value) is None:
        raise InvalidText("platform_ref", "charset")
    return value


def _reject_url_characters(value: str) -> None:
    if not value.isascii():
        raise InvalidSourceUrl("non_ascii")
    for ch in value:
        if ch.isspace():
            raise InvalidSourceUrl("whitespace")
        if unicodedata.category(ch) in {"Cc", "Cs"}:
            raise InvalidSourceUrl("control_character")
        if ch in _URL_FORBIDDEN:
            raise InvalidSourceUrl("forbidden_character")


def _validate_host(host: str) -> None:
    """Reject IP literals (incl. numeric shorthand), single-label and malformed hosts."""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise InvalidSourceUrl("ip_literal")
    if "." not in host:
        raise InvalidSourceUrl("single_label")
    labels = host.split(".")
    if any(
        _HOST_LABEL_RE.fullmatch(label) is None or len(label) > _MAX_LABEL_LENGTH
        for label in labels
    ):
        raise InvalidSourceUrl("malformed")
    # `127.1`, `2130706433.x`-style numeric shorthands: a real TLD is never all digits.
    if labels[-1].isdigit():
        raise InvalidSourceUrl("ip_literal")


def validate_source_url(value: str) -> str:
    """Validate and normalise a status update's `source_url` (§5.1, SEC-12).

    Provenance only — never fetched, never rendered as a link. Rules: <= 2048; ASCII
    only; no whitespace/control characters and none of `" ' < > \\ `` ` anywhere;
    scheme `http`/`https`; a hostname with a dot that is not an IP literal; no
    userinfo; numeric port if present. Returned in normalised `urlunsplit` form
    (lower-cased scheme and host, fragment dropped). Raises
    `InvalidSourceUrl(reason)` on any failure.
    """
    if not isinstance(value, str):
        raise InvalidSourceUrl("malformed")
    if len(value) > MAX_SOURCE_URL_LENGTH:
        raise InvalidSourceUrl("too_long")
    _reject_url_characters(value)
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:  # e.g. unbalanced IPv6 brackets
        raise InvalidSourceUrl("malformed") from None
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise InvalidSourceUrl("scheme")
    if "@" in parts.netloc:
        raise InvalidSourceUrl("userinfo")
    if not host:
        raise InvalidSourceUrl("no_host")
    if parts.netloc.startswith("["):
        raise InvalidSourceUrl("ip_literal")
    try:
        port = parts.port
    except ValueError:  # non-numeric or out-of-range port
        raise InvalidSourceUrl("port") from None
    _validate_host(host)
    netloc = host if port is None else f"{host}:{port}"
    return urlunsplit((scheme, netloc, parts.path, parts.query, ""))

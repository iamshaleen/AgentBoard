"""Canonical task identity (DESIGN_ADDENDUM §4, superseding ARCHITECTURE §5 normalisation):
"same product across platforms" -> one `product_key`.

`canonical_key()` is the single function used by both create and search (§5.2), so
"does my queue already exist?" and "create it" agree exactly. It never touches the
database or I/O — pure, deterministic, unit-tested (no FastAPI/ORM imports, consistent
with CODING_STANDARDS §3's transport-agnostic rule for domain code). Failures are the
typed `agentboard.errors` exceptions (`WeakIdentity`, `InvalidGtin`,
`InvalidIdentifier`, `InvalidTaskType`), re-exported here for existing importers.

Identifier priority (strongest wins):
    1. GTIN-14 / EAN-13 / UPC-A(12) / GTIN-8 / EAN-8 / ISBN-13  -> `identity_source=gtin`
    2. brand + MPN (manufacturer part number)                   -> `identity_source=brand_mpn`
    3. brand + model                                             -> `identity_source=brand_model`

Platform-specific ids (ASIN, retailer SKU, Shopify variant id) are never part of
identity; callers simply should not put them in `identifiers`.

Normalisation (§4):
- **Barcodes**: NFKC, every Unicode decimal digit (`Nd`: Arabic-Indic, Devanagari,
  fullwidth, ...) mapped to its ASCII digit, whitespace/`-`/`.` dropped, any other
  character -> `invalid_gtin`; then length + check digit + zero-pad. Every digit-script
  variant of one GTIN therefore yields the same ASCII key (BL-5).
- **Text identifiers**: NFKC + casefold, format characters (`Cf`) removed, combining
  marks stripped only after a Latin base letter (`Café` = `Cafe`; Japanese dakuten and
  Indic signs are kept), a mixed Latin/Cyrillic/Greek letter mix is refused (a brand
  spelled with a Cyrillic look-alike of the Latin letter o), every character that is
  not a letter, digit or mark becomes a space, runs of whitespace collapse. Unicode
  letters and digits are kept, so CJK brands work (BL-6, CR-22). The normalised length
  is capped so NFKC expansion can never overflow `product_key`.
- **task_type** is an allow-list (`TASK_TYPES_ALLOWED`); enforced here so create and
  search cannot disagree.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from agentboard.config import get_settings
from agentboard.errors import (
    InvalidGtin,
    InvalidIdentifier,
    InvalidTaskType,
    WeakIdentity,
)
from agentboard.models.enums import IdentitySource

__all__ = [
    "CanonicalIdentity",
    "InvalidGtin",
    "InvalidIdentifier",
    "InvalidTaskType",
    "WeakIdentity",
    "canonical_key",
    "code_norm",
    "norm",
    "normalize_gtin",
    "validate_task_type",
]

#: `identifiers` keys that carry a GS1/ISBN barcode, in the order they are checked.
#: Order has no semantic effect (any one is priority-1) beyond which is preferred when
#: a caller mistakenly supplies more than one.
_BARCODE_FIELDS: Final[tuple[str, ...]] = ("gtin", "ean", "upc", "isbn")

#: Digit lengths accepted for a barcode, before zero-padding to GTIN-14 (S5):
#: GTIN-8/EAN-8 (8), UPC-A (12), EAN-13/ISBN-13 (13), GTIN-14 (14).
_VALID_BARCODE_LENGTHS: Final[frozenset[int]] = frozenset({8, 12, 13, 14})

_GTIN14_LENGTH: Final[int] = 14

#: Post-condition asserted on every barcode key (BL-5): pure ASCII digits.
_GTIN_KEY_RE: Final[re.Pattern[str]] = re.compile(r"gtin:[0-9]{14}")

#: Normalised length cap for brand / mpn / model (§4): keeps `product_key` well inside
#: `String(255)` even after NFKC expansion.
_MAX_NORMALISED_LENGTH: Final[int] = 64

#: Scripts whose letters may not be mixed inside one identifier (homoglyph defence).
_CONFUSABLE_SCRIPTS: Final[tuple[str, ...]] = ("LATIN", "CYRILLIC", "GREEK")

_WHITESPACE_RE: Final[re.Pattern[str]] = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class CanonicalIdentity:
    """The result of resolving a caller's identifiers to one canonical identity."""

    product_key: str
    identity_source: IdentitySource
    identity_raw: dict[str, str] = field(default_factory=dict)


def validate_task_type(value: str, *, allowed: Sequence[str] | None = None) -> str:
    """Return `value` (surrounding whitespace stripped) if it is an allowed task type,
    else raise `InvalidTaskType(allowed)` (`422 invalid_task_type`).

    `allowed=None` reads `Settings.task_types_allowed` (`TASK_TYPES_ALLOWED`). New task
    types are a configuration change, never an agent choice (§4).
    """
    allowed_types = list(allowed) if allowed is not None else get_settings().task_types_allowed
    candidate = value.strip() if isinstance(value, str) else ""
    if candidate not in allowed_types:
        raise InvalidTaskType(allowed_types)
    return candidate


def _script_of(char: str) -> str | None:
    """The confusable script (`LATIN`/`CYRILLIC`/`GREEK`) of a letter, else `None`."""
    name = unicodedata.name(char, "")
    for script in _CONFUSABLE_SCRIPTS:
        if name.startswith(script):
            return script
    return None


def _strip_latin_diacritics(text: str) -> str:
    """Drop combining marks that follow a Latin base letter (`Café` -> `Cafe`), keep the
    rest (Japanese dakuten, Indic signs, ...). Returns NFC text."""
    kept: list[str] = []
    base_is_latin = False
    for char in unicodedata.normalize("NFKD", text):
        if unicodedata.category(char) == "Mn":
            if base_is_latin:
                continue
        else:
            base_is_latin = _script_of(char) == "LATIN"
        kept.append(char)
    return unicodedata.normalize("NFC", "".join(kept))


def _fold_text(value: str, field_name: str) -> str:
    """Steps 1-5 of §4: NFKC/casefold, drop `Cf`, fold Latin diacritics, refuse mixed
    scripts, turn every non-alphanumeric character into a space (whitespace not yet
    collapsed)."""
    text = unicodedata.normalize("NFKC", value).casefold()
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    text = _strip_latin_diacritics(text)
    scripts = {script for ch in text if ch.isalpha() and (script := _script_of(ch)) is not None}
    if len(scripts) > 1:
        raise InvalidIdentifier(field_name, "mixed_script")
    # Letters, digits and combining marks (Indic signs) are kept; everything else
    # (punctuation, symbols, separators) becomes a word break.
    return "".join(
        ch if ch.isalnum() or unicodedata.category(ch).startswith("M") else " " for ch in text
    )


def norm(value: str, field_name: str = "identifier") -> str:
    """Normalise a brand-like string (§4): fold, drop punctuation *to spaces*, then
    collapse whitespace and strip. Spaces are preserved (unlike `code_norm`), so
    `Bang & Olufsen`, `Bang-Olufsen` and `Bang Olufsen` all give `bang olufsen`.

    Raises `InvalidIdentifier(field_name, "mixed_script")` for a Latin/Cyrillic/Greek mix.
    """
    return _WHITESPACE_RE.sub(" ", _fold_text(value, field_name)).strip()


def code_norm(value: str, field_name: str = "identifier") -> str:
    """Normalise an MPN/model string (§4, R6): like `norm` with every space removed.

    So `ABC-123`, `ABC 123`, and `abc123` all normalise to `abc123` — one key.
    """
    return _WHITESPACE_RE.sub("", _fold_text(value, field_name))


def _gtin_check_digit(body: str) -> int:
    """Compute the GS1 mod-10 check digit for `body` (the digits before the check
    digit). The weighting (3 for the digit adjacent to the check digit, alternating)
    is defined relative to the check digit's position, so this one routine is correct
    for GTIN-8, UPC-A(12), EAN-13/ISBN-13, and GTIN-14 alike.
    """
    total = 0
    for index, ch in enumerate(reversed(body)):
        weight = 3 if index % 2 == 0 else 1
        total += int(ch) * weight
    return (10 - (total % 10)) % 10


def _barcode_digits(raw_value: str) -> str:
    """The ASCII digits of a barcode string (§4): NFKC, every Unicode decimal digit mapped
    to its ASCII value, whitespace, `-` and `.` dropped; anything else is `invalid_gtin`
    (letters are no longer silently stripped)."""
    digits: list[str] = []
    for char in unicodedata.normalize("NFKC", raw_value):
        if unicodedata.category(char) == "Nd":
            digits.append(str(unicodedata.digit(char)))
        elif char.isspace() or char in "-.":
            continue
        else:
            msg = "barcode may only contain digits, spaces, '-' and '.'"
            raise InvalidGtin(msg)
    return "".join(digits)


def normalize_gtin(raw_value: str) -> str:
    """Normalise any supported barcode to a zero-padded GTIN-14 string (S5, BL-5).

    Maps every Unicode decimal digit to ASCII, drops whitespace/`-`/`.`, rejects any
    other character, validates the length is one of the supported barcode forms,
    validates the mod-10 check digit, then zero-pads to 14 digits. Raises
    `InvalidGtin` on any failure. The result is always `[0-9]{14}`.
    """
    digits = _barcode_digits(raw_value)
    if len(digits) not in _VALID_BARCODE_LENGTHS:
        msg = (
            f"unsupported barcode length {len(digits)}; "
            "expected 8 (GTIN-8/EAN-8), 12 (UPC-A), 13 (EAN-13/ISBN-13), or 14 (GTIN-14) digits"
        )
        raise InvalidGtin(msg)

    body, check_digit = digits[:-1], digits[-1]
    if _gtin_check_digit(body) != int(check_digit):
        msg = "invalid GTIN check digit"
        raise InvalidGtin(msg)

    return digits.zfill(_GTIN14_LENGTH)


def _capped(value: str, field_name: str) -> str:
    """`value` if its normalised length is within the cap, else `too_long` (§4)."""
    if len(value) > _MAX_NORMALISED_LENGTH:
        raise InvalidIdentifier(field_name, "too_long")
    return value


def canonical_key(
    task_type: str,
    identifiers: Mapping[str, str | None],
    *,
    allowed_task_types: Sequence[str] | None = None,
) -> CanonicalIdentity:
    """Resolve a caller's `task_type` + `identifiers` to one `CanonicalIdentity`.

    `task_type` must be on the allow-list (`allowed_task_types`, default
    `Settings.task_types_allowed`) or `InvalidTaskType` is raised — so create **and**
    search enforce it identically. Then tries priority 1 (barcode), 2 (brand+MPN),
    3 (brand+model). Raises `WeakIdentity` if no tier is satisfied, `InvalidGtin` if a
    barcode is present but malformed, `InvalidIdentifier` for a mixed-script or
    over-long text identifier. `identity_raw` captures every non-empty identifier the
    caller supplied (for audit, ARCHITECTURE §4.2), regardless of which tier won.
    """
    validate_task_type(task_type, allowed=allowed_task_types)

    raw: dict[str, str] = {
        key: value.strip() for key, value in identifiers.items() if value and value.strip()
    }

    for field_name in _BARCODE_FIELDS:
        barcode = raw.get(field_name)
        if barcode:
            product_key = f"gtin:{normalize_gtin(barcode)}"
            if _GTIN_KEY_RE.fullmatch(product_key) is None:  # pragma: no cover - defensive
                msg = "barcode did not normalise to 14 ASCII digits"
                raise InvalidGtin(msg)
            return CanonicalIdentity(
                product_key=product_key,
                identity_source=IdentitySource.GTIN,
                identity_raw=raw,
            )

    brand = raw.get("brand")
    mpn = raw.get("mpn")
    if brand and mpn:
        brand_key = _capped(norm(brand, "brand"), "brand")
        mpn_key = _capped(code_norm(mpn, "mpn"), "mpn")
        if brand_key and mpn_key:
            return CanonicalIdentity(
                product_key=f"mpn:{brand_key}:{mpn_key}",
                identity_source=IdentitySource.BRAND_MPN,
                identity_raw=raw,
            )

    model = raw.get("model")
    if brand and model:
        brand_key = _capped(norm(brand, "brand"), "brand")
        model_key = _capped(code_norm(model, "model"), "model")
        if brand_key and model_key:
            return CanonicalIdentity(
                product_key=f"bm:{brand_key}:{model_key}",
                identity_source=IdentitySource.BRAND_MODEL,
                identity_raw=raw,
            )

    msg = (
        "no priority-1/2/3 identifier combination supplied "
        "(need a barcode, or brand+mpn, or brand+model)"
    )
    raise WeakIdentity(msg)

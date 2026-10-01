"""Tests for `agentboard.canonical` (DESIGN_ADDENDUM §4, superseding ARCHITECTURE §5).

Pure unit tests — no DB, no I/O. Covers the T6 fixes BL-5 (non-ASCII digit variants),
BL-6 (punctuation variants, mixed scripts, task_type allow-list) and CR-22 (Unicode
brands kept, diacritics folded, NFKC expansion capped).
"""

from __future__ import annotations

import pytest

from agentboard import errors
from agentboard.canonical import (
    CanonicalIdentity,
    InvalidGtin,
    InvalidIdentifier,
    InvalidTaskType,
    WeakIdentity,
    canonical_key,
    code_norm,
    norm,
    normalize_gtin,
    validate_task_type,
)
from agentboard.config import get_settings
from agentboard.models.enums import IdentitySource

# A real, valid UPC-A (12-digit) barcode commonly used in check-digit tutorials.
_VALID_UPC_A = "036000291452"
# A real, valid ISBN-13 (The Pragmatic Programmer, 20th Anniversary Edition).
_VALID_ISBN_13 = "9780135957059"
# A real, valid EAN-8 (commonly cited GS1 example number).
_VALID_EAN_8 = "40063812"
_GTIN14_LENGTH = 14
_HTTP_422 = 422
_PRODUCT_KEY_COLUMN_LENGTH = 255


class TestNormalizeGtin:
    def test_upc_a_and_its_ean13_and_gtin14_forms_match(self) -> None:
        """The same physical barcode, presented as UPC-A(12) / EAN-13 (0-prefixed) /
        GTIN-14 (00-prefixed), must normalise to the identical GTIN-14 key — leading
        zeros never change the check digit or the padded result."""
        upc_a14 = normalize_gtin(_VALID_UPC_A)
        ean13_14 = normalize_gtin("0" + _VALID_UPC_A)
        gtin14_14 = normalize_gtin("00" + _VALID_UPC_A)

        assert upc_a14 == ean13_14 == gtin14_14 == "00036000291452"
        assert len(upc_a14) == _GTIN14_LENGTH

    def test_upc_a_accepts_punctuated_input(self) -> None:
        """Non-digit separators (dashes/spaces) are stripped before validation."""
        punctuated = "036-00029145-2"
        assert normalize_gtin(punctuated) == normalize_gtin(_VALID_UPC_A)

    def test_isbn13_normalises_and_pads_to_14(self) -> None:
        result = normalize_gtin(_VALID_ISBN_13)
        assert result == "0" + _VALID_ISBN_13
        assert len(result) == _GTIN14_LENGTH

    def test_gtin8_ean8_normalises_and_pads_to_14(self) -> None:
        result = normalize_gtin(_VALID_EAN_8)
        assert result == "000000" + _VALID_EAN_8
        assert len(result) == _GTIN14_LENGTH

    def test_bad_check_digit_rejected(self) -> None:
        bad = _VALID_UPC_A[:-1] + str((int(_VALID_UPC_A[-1]) + 1) % 10)
        with pytest.raises(InvalidGtin):
            normalize_gtin(bad)

    @pytest.mark.parametrize("length", [1, 5, 6, 7, 9, 10, 11, 15, 20])
    def test_unsupported_length_rejected(self, length: int) -> None:
        with pytest.raises(InvalidGtin):
            normalize_gtin("1" * length)

    def test_empty_or_non_numeric_rejected(self) -> None:
        with pytest.raises(InvalidGtin):
            normalize_gtin("not-a-barcode")

    def test_canonical_errors_are_the_shared_typed_errors(self) -> None:
        """The domain exceptions are `agentboard.errors` classes, not private copies."""
        assert InvalidGtin is errors.InvalidGtin
        assert WeakIdentity is errors.WeakIdentity
        assert InvalidIdentifier is errors.InvalidIdentifier
        assert InvalidTaskType is errors.InvalidTaskType


class TestNorm:
    def test_case_and_whitespace_normalised(self) -> None:
        assert norm("  Sony   Electronics  ") == "sony electronics"
        assert norm("SONY") == norm("sony") == "sony"

    def test_punctuation_becomes_a_word_break(self) -> None:
        # §4: every non-alphanumeric character becomes a space *before* whitespace is
        # collapsed, so punctuation between words never changes the key (BL-6 a).
        assert norm("Sony,Inc.") == "sony inc"
        assert norm("Sony, Inc.") == "sony inc"

    def test_unicode_nfkc_and_casefold(self) -> None:
        # Fullwidth Unicode letters (U+FF21 = fullwidth 'A') normalise under NFKC
        # before casefolding. Built via chr() to avoid an ambiguous-character literal
        # in the source file.
        fullwidth_a = chr(0xFF21)
        assert norm("SONY" + fullwidth_a) == "sonya"


class TestCodeNorm:
    def test_separator_variants_collapse_to_one_key(self) -> None:
        """R6: `ABC-123`, `ABC 123`, `abc123` must all normalise to the same key."""
        variants = ["ABC-123", "ABC 123", "abc123", "ABC_123", "abc.123", "  ABC-123  "]
        keys = {code_norm(v) for v in variants}
        assert keys == {"abc123"}

    def test_spaces_are_stripped_entirely_unlike_norm(self) -> None:
        assert code_norm("ABC 123") == "abc123"


class TestCanonicalKey:
    def test_gtin_priority_wins_over_brand_model(self) -> None:
        identity = canonical_key(
            "price_watch",
            {
                "gtin": _VALID_UPC_A,
                "brand": "Acme",
                "model": "X100",
            },
        )
        assert isinstance(identity, CanonicalIdentity)
        assert identity.identity_source is IdentitySource.GTIN
        assert identity.product_key == "gtin:00036000291452"
        assert identity.identity_raw["gtin"] == _VALID_UPC_A
        # Raw audit trail keeps everything supplied, even the losing identifiers.
        assert identity.identity_raw["brand"] == "Acme"

    def test_brand_mpn_priority_over_brand_model(self) -> None:
        identity = canonical_key(
            "price_watch",
            {"brand": "Sony", "mpn": "WH-1000XM5", "model": "Different Model"},
        )
        assert identity.identity_source is IdentitySource.BRAND_MPN
        assert identity.product_key == f"mpn:sony:{code_norm('WH-1000XM5')}"

    def test_brand_model_fallback(self) -> None:
        identity = canonical_key("price_watch", {"brand": "Sony", "model": "WH-1000XM5"})
        assert identity.identity_source is IdentitySource.BRAND_MODEL
        assert identity.product_key == f"bm:sony:{code_norm('WH-1000XM5')}"

    def test_mpn_separator_variants_produce_the_same_queue_key(self) -> None:
        """R6 end-to-end: different separator styles for the same MPN must resolve to
        one `product_key` (so they'd land on the same queue)."""
        keys = {
            canonical_key("price_watch", {"brand": "Acme", "mpn": mpn}).product_key
            for mpn in ["ABC-123", "ABC 123", "abc123"]
        }
        assert len(keys) == 1

    def test_brand_variants_with_punctuation_and_case_produce_same_key(self) -> None:
        keys = {
            canonical_key("price_watch", {"brand": brand, "model": "X100"}).product_key
            for brand in ["Best Buy", "  best   buy  ", "BEST BUY", "Best, Buy."]
        }
        assert len(keys) == 1

    def test_asin_or_sku_alone_does_not_produce_identity(self) -> None:
        """Platform-specific ids are excluded from identity (§5.1) — supplying only
        an ASIN/SKU-like field (not one of gtin/ean/upc/isbn/brand+mpn/brand+model)
        must not satisfy any tier."""
        with pytest.raises(WeakIdentity):
            canonical_key("price_watch", {"asin": "B09XS7JWHH", "sku": "SKU-123"})

    def test_weak_identity_raised_when_nothing_supplied(self) -> None:
        with pytest.raises(WeakIdentity):
            canonical_key("price_watch", {})

    def test_weak_identity_when_only_brand_supplied(self) -> None:
        with pytest.raises(WeakIdentity):
            canonical_key("price_watch", {"brand": "Sony"})

    def test_weak_identity_when_only_model_supplied(self) -> None:
        with pytest.raises(WeakIdentity):
            canonical_key("price_watch", {"model": "WH-1000XM5"})

    def test_invalid_gtin_propagates(self) -> None:
        bad = _VALID_UPC_A[:-1] + str((int(_VALID_UPC_A[-1]) + 1) % 10)
        with pytest.raises(InvalidGtin):
            canonical_key("price_watch", {"gtin": bad})

    def test_blank_task_type_is_not_an_allowed_task_type(self) -> None:
        with pytest.raises(InvalidTaskType):
            canonical_key("   ", {"gtin": _VALID_UPC_A})

    def test_search_and_create_agree_exactly(self) -> None:
        """create and search must use the identical function -> identical key for
        identical input (§5.2)."""
        identifiers = {"gtin": _VALID_EAN_8}
        create_identity = canonical_key("price_watch", identifiers)
        search_identity = canonical_key("price_watch", dict(identifiers))
        assert create_identity.product_key == search_identity.product_key
        assert create_identity.identity_source == search_identity.identity_source


# ---------------------------------------------------------------------------------------
# T6 regression tests (DESIGN_ADDENDUM §4)
# ---------------------------------------------------------------------------------------

_GTIN13 = "0027242920262"  # ASCII form of the barcode used by the digit-script variants


def _digits_in_script(digits: str, zero: int) -> str:
    """`digits` written with the decimal-digit block whose `0` is at code point `zero`."""
    return "".join(chr(zero + int(d)) for d in digits)


_ARABIC_INDIC = _digits_in_script(_GTIN13, 0x0660)
_FULLWIDTH = _digits_in_script(_GTIN13, 0xFF10)
_DEVANAGARI = _digits_in_script(_GTIN13, 0x0966)
# Mixed per position: ASCII, Arabic-Indic, Devanagari and fullwidth digits interleaved.
_MIXED = "".join(
    (chr(zero + int(d)) if zero else d)
    for d, zero in zip(_GTIN13, [0, 0x0660, 0x0966, 0xFF10] * 4, strict=False)
)


class TestUnicodeDigitVariants:
    """BL-5: every digit-script variant of one GTIN yields the same ASCII key."""

    @pytest.mark.parametrize(
        "variant",
        [_ARABIC_INDIC, _FULLWIDTH, _DEVANAGARI, _MIXED],
        ids=["arabic_indic", "fullwidth", "devanagari", "mixed"],
    )
    def test_unicode_digit_variants_same_key(self, variant: str) -> None:
        assert not variant.isascii()
        expected = canonical_key("price_watch", {"gtin": _GTIN13})
        got = canonical_key("price_watch", {"gtin": variant})
        assert got.product_key == expected.product_key == "gtin:00027242920262"
        assert got.product_key.isascii()

    @pytest.mark.parametrize("field", ["gtin", "ean", "upc", "isbn"])
    def test_every_barcode_field_takes_the_same_path(self, field: str) -> None:
        key = canonical_key("price_watch", {field: _ARABIC_INDIC}).product_key
        assert key == "gtin:00027242920262"

    @pytest.mark.parametrize(
        "bad",
        ["00272429202A2", "0027242920262x", "abc", "0027 2429 2026 2z", "0027242920262\u00b2"],
    )
    def test_gtin_letters_rejected(self, bad: str) -> None:
        """Letters (and other stray characters) are `invalid_gtin`, not silently stripped."""
        with pytest.raises(InvalidGtin):
            canonical_key("price_watch", {"gtin": bad})

    def test_separators_still_accepted(self) -> None:
        assert normalize_gtin("0 027-242.920 262") == "00027242920262"

    def test_key_postcondition_is_ascii_gtin14(self) -> None:
        for value in (_GTIN13, _ARABIC_INDIC, _VALID_UPC_A, _VALID_EAN_8):
            key = canonical_key("price_watch", {"gtin": value}).product_key
            assert len(key) == len("gtin:") + _GTIN14_LENGTH
            assert key[5:].isdigit()
            assert key.isascii()


class TestTextIdentifierNormalisation:
    @pytest.mark.parametrize(
        "brand",
        ["Bang & Olufsen", "Bang-Olufsen", "Bang Olufsen", "bang  &  olufsen", "BANG.OLUFSEN"],
    )
    def test_brand_punctuation_variants_same_key(self, brand: str) -> None:
        key = canonical_key("price_watch", {"brand": brand, "model": "Beoplay"}).product_key
        assert key == "bm:bang olufsen:beoplay"

    def test_mpn_variants_still_collapse_to_one_key(self) -> None:
        keys = {
            canonical_key("price_watch", {"brand": "Acme", "mpn": m}).product_key
            for m in ("ABC-123", "ABC 123", "abc123", "A.B.C/123")
        }
        assert keys == {"mpn:acme:abc123"}

    @pytest.mark.parametrize(
        "brand",
        ["S\u043ey", "S\u03bfny", "\u0441ompany"],  # Cyrillic o / Greek omicron / Cyrillic es
        ids=["cyrillic_o", "greek_omicron", "cyrillic_es"],
    )
    def test_mixed_script_rejected(self, brand: str) -> None:
        with pytest.raises(InvalidIdentifier) as excinfo:
            canonical_key("price_watch", {"brand": brand, "mpn": "X1"})
        assert excinfo.value.reason == "mixed_script"
        assert excinfo.value.details == {"field": "brand", "reason": "mixed_script"}
        assert excinfo.value.status_code == _HTTP_422

    def test_mixed_script_in_mpn_names_the_field(self) -> None:
        with pytest.raises(InvalidIdentifier) as excinfo:
            canonical_key("price_watch", {"brand": "Sony", "mpn": "WH\u0410-1000"})
        assert excinfo.value.details == {"field": "mpn", "reason": "mixed_script"}

    def test_single_non_latin_script_is_fine(self) -> None:
        cyrillic = "\u0421\u043e\u043d\u0438"  # an all-Cyrillic brand: its own key
        key = canonical_key("price_watch", {"brand": cyrillic, "mpn": "X1"}).product_key
        assert key == "mpn:\u0441\u043e\u043d\u0438:x1"

    def test_non_ascii_brand_kept(self) -> None:
        """CR-22: CJK brands work and different non-ASCII brands never collapse."""
        sony = "\u30bd\u30cb\u30fc"  # ソニー
        nintendo = "\u4efb\u5929\u5802"  # 任天堂
        a = canonical_key("price_watch", {"brand": sony, "model": "X1"}).product_key
        b = canonical_key("price_watch", {"brand": nintendo, "model": "X1"}).product_key
        assert a == f"bm:{sony}:x1"
        assert b == f"bm:{nintendo}:x1"
        assert a != b

    def test_non_latin_combining_marks_are_kept(self) -> None:
        """Only Latin diacritics fold; Japanese dakuten / Indic signs are significant."""
        ka, ga = "\u304b", "\u304b\u3099"  # か vs が (combining dakuten)
        assert norm(ka) != norm(ga)
        devanagari = "\u0935\u093f"  # vi = va + vowel sign i
        assert norm(devanagari) == devanagari

    @pytest.mark.parametrize(
        ("value", "folded"),
        [
            ("Caf\u00e9", "cafe"),
            ("Cafe\u0301", "cafe"),
            ("Nestl\u00e9", "nestle"),
            ("\u00c5ngstr\u00f6m", "angstrom"),
        ],
    )
    def test_latin_diacritics_folded(self, value: str, folded: str) -> None:
        assert norm(value) == folded
        assert canonical_key("price_watch", {"brand": value, "model": "1"}).product_key == (
            f"bm:{folded}:1"
        )

    def test_cafe_and_caf_are_different_brands(self) -> None:
        """CR-22 false merge: non-ASCII letters no longer vanish (`Caf\u00e9` != `Caf`)."""
        a = canonical_key("price_watch", {"brand": "Caf\u00e9", "model": "1"}).product_key
        b = canonical_key("price_watch", {"brand": "Caf", "model": "1"}).product_key
        assert a != b

    def test_zero_width_removed(self) -> None:
        zero_widths = "\u200b\u200c\u200d\u2060\ufeff\u200e\u202e"
        plain = canonical_key("price_watch", {"brand": "Sony", "mpn": "WH1000"}).product_key
        for zw in zero_widths:
            spaced = canonical_key(
                "price_watch", {"brand": f"So{zw}ny", "mpn": f"WH{zw}1000"}
            ).product_key
            assert spaced == plain

    def test_nfkc_expansion_too_long_422(self) -> None:
        """NFKC turns one code point into up to ~18; the cap keeps `product_key` bounded."""
        expanding = "\ufdfa" * 4  # ARABIC LIGATURE SALLALLAHOU ALAYHE WASALLAM
        with pytest.raises(InvalidIdentifier) as excinfo:
            canonical_key("price_watch", {"brand": expanding, "mpn": "X1"})
        assert excinfo.value.details == {"field": "brand", "reason": "too_long"}
        with pytest.raises(InvalidIdentifier) as excinfo:
            canonical_key("price_watch", {"brand": "Sony", "model": "X" * 65})
        assert excinfo.value.details == {"field": "model", "reason": "too_long"}
        with pytest.raises(InvalidIdentifier):
            canonical_key("price_watch", {"brand": "Sony", "mpn": "9" * 65})

    def test_length_cap_boundary_is_inclusive(self) -> None:
        key = canonical_key("price_watch", {"brand": "b" * 64, "mpn": "m" * 64}).product_key
        assert len(key) == len("mpn:") + 64 + 1 + 64
        assert (
            len(key) < _PRODUCT_KEY_COLUMN_LENGTH
        )  # fits `product_key String(255)` with room to spare

    def test_empty_after_normalisation_is_weak_identity(self) -> None:
        with pytest.raises(WeakIdentity):
            canonical_key("price_watch", {"brand": "---", "mpn": "***"})
        with pytest.raises(WeakIdentity):
            canonical_key("price_watch", {"brand": "\u200b\u200b", "model": "X1"})


class TestTaskTypeAllowList:
    def test_default_allow_list_is_price_watch(self) -> None:
        assert validate_task_type("price_watch") == "price_watch"
        assert validate_task_type("  price_watch  ") == "price_watch"

    @pytest.mark.parametrize(
        "variant",
        ["price_watch_", "price-watch", "price_watch2", "Price_Watch", "", "   ", "pricewatch"],
    )
    def test_task_type_allow_list(self, variant: str) -> None:
        """BL-6 c: each variant used to mint its own queue for the same GTIN."""
        with pytest.raises(InvalidTaskType) as excinfo:
            canonical_key(variant, {"gtin": _VALID_UPC_A})
        assert excinfo.value.status_code == _HTTP_422
        assert excinfo.value.code == "invalid_task_type"
        assert excinfo.value.details == {"allowed": ["price_watch"]}

    def test_explicit_allow_list_overrides_settings(self) -> None:
        identity = canonical_key(
            "stock_watch", {"gtin": _VALID_UPC_A}, allowed_task_types=["stock_watch", "price_watch"]
        )
        assert identity.product_key == "gtin:00036000291452"
        with pytest.raises(InvalidTaskType) as excinfo:
            canonical_key("price_watch", {"gtin": _VALID_UPC_A}, allowed_task_types=["stock_watch"])
        assert excinfo.value.details == {"allowed": ["stock_watch"]}

    def test_settings_drive_the_default_allow_list(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TASK_TYPES_ALLOWED", "price_watch,stock_watch")
        get_settings.cache_clear()
        try:
            assert validate_task_type("stock_watch") == "stock_watch"
            assert canonical_key("stock_watch", {"gtin": _VALID_UPC_A}).product_key
        finally:
            monkeypatch.delenv("TASK_TYPES_ALLOWED")
            get_settings.cache_clear()

    def test_search_and_create_share_the_check(self) -> None:
        """One function for both faces: an unknown task_type is rejected identically."""
        for _ in range(2):
            with pytest.raises(InvalidTaskType):
                canonical_key("nope", {"gtin": _VALID_UPC_A})

    def test_task_type_is_checked_before_identifiers(self) -> None:
        with pytest.raises(InvalidTaskType):
            canonical_key("nope", {})

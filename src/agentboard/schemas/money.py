"""Money: exact decimal amounts in, integer minor units stored, both out (DESIGN_ADDENDUM §18.2).

Storage is integer minor units + ISO-4217 currency — never float (CODING_STANDARDS §2). The
public contract also speaks **decimal amounts** (`"250.00"`): `to_minor` converts them with
integer arithmetic only (never `float`/`Decimal` rounding), `format_amount` renders the
canonical string back. `currency_exponent` is byte-for-byte the table of
`ui/static/lib/money.js` (a test parses that file). Money in requests is the shape-only
`MoneyIn`; the **services** call `to_minor` so REST and MCP return the same typed error.
"""

from __future__ import annotations

import math
import re
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field, field_validator

from agentboard.errors import InvalidAmount, InvalidCurrency

#: Active ISO-4217 alphabetic currency codes recognised by AgentBoard. Not an
#: exhaustive/authoritative registry — good enough to reject obviously bogus codes at
#: the input boundary (ARCHITECTURE §8's "currency ... in known set").
KNOWN_CURRENCIES: Final[frozenset[str]] = frozenset(
    {
        "AED",
        "AFN",
        "ALL",
        "AMD",
        "ANG",
        "AOA",
        "ARS",
        "AUD",
        "AWG",
        "AZN",
        "BAM",
        "BBD",
        "BDT",
        "BGN",
        "BHD",
        "BIF",
        "BMD",
        "BND",
        "BOB",
        "BRL",
        "BSD",
        "BTN",
        "BWP",
        "BYN",
        "BZD",
        "CAD",
        "CDF",
        "CHF",
        "CLP",
        "CNY",
        "COP",
        "CRC",
        "CUP",
        "CVE",
        "CZK",
        "DJF",
        "DKK",
        "DOP",
        "DZD",
        "EGP",
        "ERN",
        "ETB",
        "EUR",
        "FJD",
        "FKP",
        "GBP",
        "GEL",
        "GHS",
        "GIP",
        "GMD",
        "GNF",
        "GTQ",
        "GYD",
        "HKD",
        "HNL",
        "HTG",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "IQD",
        "IRR",
        "ISK",
        "JMD",
        "JOD",
        "JPY",
        "KES",
        "KGS",
        "KHR",
        "KMF",
        "KPW",
        "KRW",
        "KWD",
        "KYD",
        "KZT",
        "LAK",
        "LBP",
        "LKR",
        "LRD",
        "LSL",
        "LYD",
        "MAD",
        "MDL",
        "MGA",
        "MKD",
        "MMK",
        "MNT",
        "MOP",
        "MRU",
        "MUR",
        "MVR",
        "MWK",
        "MXN",
        "MYR",
        "MZN",
        "NAD",
        "NGN",
        "NIO",
        "NOK",
        "NPR",
        "NZD",
        "OMR",
        "PAB",
        "PEN",
        "PGK",
        "PHP",
        "PKR",
        "PLN",
        "PYG",
        "QAR",
        "RON",
        "RSD",
        "RUB",
        "RWF",
        "SAR",
        "SBD",
        "SCR",
        "SDG",
        "SEK",
        "SGD",
        "SHP",
        "SLE",
        "SOS",
        "SRD",
        "SSP",
        "STN",
        "SYP",
        "SZL",
        "THB",
        "TJS",
        "TMT",
        "TND",
        "TOP",
        "TRY",
        "TTD",
        "TWD",
        "TZS",
        "UAH",
        "UGX",
        "USD",
        "UYU",
        "UYI",
        "UZS",
        "VES",
        "VND",
        "VUV",
        "WST",
        "XAF",
        "XCD",
        "XOF",
        "XPF",
        "YER",
        "ZAR",
        "ZMW",
        "ZWL",
    }
)

#: Cap on `amount_minor` shared with ARCHITECTURE §8's `price_minor <= 10^11`.
MAX_AMOUNT_MINOR: Final[int] = 10**11

#: ISO-4217 minor-unit exponents other than 2 (mirrors `ui/static/lib/money.js`).
_EXPONENT_0: Final[frozenset[str]] = frozenset(
    "BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF".split()
)
_EXPONENT_3: Final[frozenset[str]] = frozenset("BHD IQD JOD KWD LYD OMR TND".split())
_EXPONENT_4: Final[frozenset[str]] = frozenset("CLF UYW".split())

#: A decimal amount string: up to 15 integer digits, optional fraction of 1-6 digits.
_AMOUNT_RE: Final = re.compile(r"[0-9]{1,15}(?:\.[0-9]{1,6})?")
_AMOUNT_MAX_CHARS: Final = 32


def is_known_currency(code: str) -> bool:
    """Return whether `code` (case-insensitive) is a recognised ISO-4217 code."""
    return code.upper() in KNOWN_CURRENCIES


def currency_exponent(code: str) -> int:
    """Number of minor-unit fraction digits of an (upper-case) ISO-4217 code."""
    if code in _EXPONENT_0:
        return 0
    if code in _EXPONENT_3:
        return 3
    if code in _EXPONENT_4:
        return 4
    return 2


def _decimal_text(value: object, field: str) -> str:
    """The textual form of an accepted amount value, else `InvalidAmount(format|negative)`."""
    if isinstance(value, bool):
        raise InvalidAmount(field, "format")
    if isinstance(value, int):
        if value < 0:
            raise InvalidAmount(field, "negative")
        if value > MAX_AMOUNT_MINOR:  # any exponent keeps minor >= value; avoids huge str()
            raise InvalidAmount(field, "too_large")
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise InvalidAmount(field, "format")
        if value < 0:
            raise InvalidAmount(field, "negative")
        return repr(value)  # shortest round-trip repr: 250.5 -> "250.5", 1e-05 -> "1e-05"
    if isinstance(value, str) and len(value) <= _AMOUNT_MAX_CHARS:
        return value
    raise InvalidAmount(field, "format")


def to_minor(value: object, currency: str, *, field: str) -> int:
    """Convert a decimal amount to integer minor units (§18.2.2; integer arithmetic only).

    `currency` is checked first (`InvalidCurrency`). `value` may be a JSON string
    (recommended), a non-negative JSON integer or a finite float whose shortest `repr` is a
    plain decimal. Raises `InvalidAmount` with reason `format`, `negative`,
    `too_many_decimals` (digits beyond the currency exponent must all be zero) or
    `too_large` (above `MAX_AMOUNT_MINOR`).
    """
    code = currency.strip().upper()
    if not is_known_currency(code):
        raise InvalidCurrency
    text = _decimal_text(value, field)
    if _AMOUNT_RE.fullmatch(text) is None:
        raise InvalidAmount(field, "format")
    whole, _, fraction = text.partition(".")
    exponent = currency_exponent(code)
    if fraction[exponent:].strip("0"):
        raise InvalidAmount(field, "too_many_decimals", max_decimals=exponent)
    minor = int(whole + fraction[:exponent].ljust(exponent, "0"))  # whole·10^exp + fraction
    if minor > MAX_AMOUNT_MINOR:
        raise InvalidAmount(field, "too_large")
    return minor


def format_amount(minor: int, currency: str) -> str:
    """Canonical decimal string of `minor` units: exactly the currency's exponent of fraction
    digits (`25000`, USD -> `"250.00"`; JPY `250` -> `"250"`; KWD `1234` -> `"1.234"`)."""
    exponent = currency_exponent(currency)
    digits = str(minor).rjust(exponent + 1, "0")
    if exponent == 0:
        return digits
    return f"{digits[:-exponent]}.{digits[-exponent:]}"


#: A decimal amount as sent by a client; untyped on purpose (see `MoneyIn`), the schema says
#: string-or-number so API clients still see the intended shape.
AmountInput = Annotated[
    object,
    Field(
        description='Exact decimal amount, e.g. "250.00" (a string is recommended).',
        json_schema_extra={"anyOf": [{"type": "string"}, {"type": "number"}]},
    ),
]


class MoneyIn(BaseModel):
    """Money in a request: `{amount | amount_minor, currency}` — shape only.

    Exactly one of `amount` (decimal, see `to_minor`) / `amount_minor` is required; that, the
    value format and the currency code are checked by the services (typed 422s, §18.2).
    `amount` is deliberately untyped here so a malformed value (a boolean, a list) yields
    `invalid_amount` rather than a generic pydantic error.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    amount: AmountInput = None
    amount_minor: int | None = Field(
        default=None, ge=0, le=MAX_AMOUNT_MINOR, description="Legacy: integer minor units."
    )
    currency: str = Field(description="ISO-4217 code, e.g. USD.")

    @field_validator("currency", mode="after")
    @classmethod
    def _upper_currency(cls, value: str) -> str:
        """Trim and upper-case. An over-long string is not a pydantic error: the service answers
        it as the typed `invalid_currency` like any other unknown code (T-162, gate-o D-3); the
        request-body cap (`MAX_REQUEST_BODY_BYTES`) bounds its size."""
        return value.strip().upper()


class MoneyOut(BaseModel):
    """Money in a response: canonical decimal `amount` next to integer `amount_minor`."""

    model_config = ConfigDict(frozen=True)

    amount: str
    amount_minor: int
    currency: str

    @classmethod
    def of(cls, minor: int, currency: str) -> MoneyOut:
        return cls(amount=format_amount(minor, currency), amount_minor=minor, currency=currency)

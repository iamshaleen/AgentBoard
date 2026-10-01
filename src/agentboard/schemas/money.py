"""Money as integer minor units + ISO-4217 currency — never float (CODING_STANDARDS §2).

Provides the known-currency-code check and the shared `Money` DTO used in REST/MCP
payloads (`{"amount_minor": int, "currency": str}`, ARCHITECTURE §12.1/§12.2). The
unused ISO-4217 exponent helpers/tables were removed (DESIGN_ADDENDUM §8 CR-16); the
ARCHITECTURE §8 "valid currency exponent" coherence check is withdrawn.
"""

from __future__ import annotations

from typing import Final

from pydantic import BaseModel, ConfigDict, Field, field_validator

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


def is_known_currency(code: str) -> bool:
    """Return whether `code` (case-insensitive) is a recognised ISO-4217 code."""
    return code.upper() in KNOWN_CURRENCIES


class Money(BaseModel):
    """`{amount_minor, currency}` — the shared money shape used across REST/MCP."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    amount_minor: int = Field(ge=0, le=MAX_AMOUNT_MINOR)
    currency: str = Field(min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _currency_is_known(cls, value: str) -> str:
        upper = value.upper()
        if not is_known_currency(upper):
            msg = f"unknown ISO-4217 currency code: {value!r}"
            raise ValueError(msg)
        return upper

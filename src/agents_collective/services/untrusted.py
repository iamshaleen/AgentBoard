"""Normalization and explicit markers for peer-authored workspace text."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Untrusted[T]:
    value: T


def peer_text(value: str, *, name: bool = False) -> str:
    normalized = unicodedata.normalize("NFC", value)
    bidi_controls = {"LRE", "RLE", "PDF", "LRO", "RLO", "LRI", "RLI", "FSI", "PDI"}
    cleaned = "".join(
        char
        for char in normalized
        if char in "\n\t"
        or not (
            unicodedata.category(char) == "Cc"
            or unicodedata.category(char) == "Cs"
            or unicodedata.bidirectional(char) in bidi_controls
            or "ZERO WIDTH" in unicodedata.name(char, "")
            or "BIDI" in unicodedata.name(char, "")
            or char in "\u200b\u200c\u200d\u2060\ufeff"
        )
    )
    return cleaned.strip() if name else cleaned


def response_with_markers(data: dict[str, object]) -> dict[str, object]:
    return {**data, "untrusted_fields": ["/name", "/brief"]}

"""Fail-closed workspace peer-content secret scanner."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from importlib.resources import files
from typing import Literal

from agents_collective.errors import CredentialStoreUnavailable, SecretDetected

_ENTROPY_THRESHOLD = 4.0


@dataclass(frozen=True, slots=True)
class ScanResult:
    block_ids: tuple[str, ...]
    warn_ids: tuple[str, ...]


def _rules() -> list[dict[str, str]]:
    try:
        raw = files("agents_collective").joinpath("contract/scrubber-rules.v1.json").read_bytes()
        data = json.loads(raw)
        rules = data["rules"]
        if data["version"] != 1 or not isinstance(rules, list):
            raise ValueError
        for item in rules:
            pattern = item["pattern"]
            if re.search(r"\\[1-9]|\(\?[=!<]", pattern):
                raise ValueError
            re.compile(pattern)
            if item["severity_hub"] not in {"block", "warn"}:
                raise ValueError
        return rules
    except Exception:
        raise CredentialStoreUnavailable() from None


def _entropy_warn(text: str) -> bool:
    for match in re.finditer(r"[A-Za-z0-9+/=_-]{32,}", text):
        counts = Counter(match.group())
        entropy = -sum(
            (n / len(match.group())) * math.log2(n / len(match.group())) for n in counts.values()
        )
        if entropy >= _ENTROPY_THRESHOLD:
            return True
    return False


def scan(text: str, *, severity: Literal["edge", "hub"] = "hub") -> ScanResult:
    rules = _rules()
    blocks: set[str] = set()
    warns: set[str] = set()
    for rule in rules:
        level = rule["severity_" + severity]
        if re.search(rule["pattern"], text):
            (blocks if level == "block" else warns).add(rule["id"])
    if _entropy_warn(text):
        warns.add("high_entropy")
    return ScanResult(tuple(sorted(blocks)), tuple(sorted(warns)))


def require_clean(raw: str, normalized: str) -> ScanResult:
    results = (scan(raw), scan(normalized))
    block_ids = tuple(sorted({rule for result in results for rule in result.block_ids}))
    warn_ids = tuple(sorted({rule for result in results for rule in result.warn_ids}))
    if block_ids:
        raise SecretDetected(details={"rule_ids": list(block_ids)})
    return ScanResult(block_ids, warn_ids)

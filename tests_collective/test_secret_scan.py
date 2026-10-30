from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from agents_collective.security.secret_scan import scan


def test_every_scrubber_vector_matches_contract() -> None:
    vectors = json.loads(Path("contract/scrubber-vectors.v1.json").read_text())["vectors"]
    for vector in vectors:
        result = scan(vector["text"])
        category = "block" if result.block_ids else "warn" if result.warn_ids else "clean"
        assert category == vector["expected"], vector["rule_id"]
        if vector["rule_id"]:
            assert vector["rule_id"] in result.block_ids + result.warn_ids


def test_scanner_regex_subset_forbids_lookaround_and_backreferences() -> None:
    rules = json.loads(Path("contract/scrubber-rules.v1.json").read_text())["rules"]
    for rule in rules:
        assert not re.search(r"\\[1-9]|\(\?[=!<]", rule["pattern"])
        re.compile(rule["pattern"])


def test_missing_packaged_rules_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    import agents_collective.security.secret_scan as scanner
    from agents_collective.errors import CredentialStoreUnavailable

    def unavailable(_package: Any) -> Any:
        raise FileNotFoundError

    monkeypatch.setattr(scanner, "files", unavailable)
    with pytest.raises(CredentialStoreUnavailable):
        scanner.scan("untrusted text")

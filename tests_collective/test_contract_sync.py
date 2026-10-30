from __future__ import annotations

from pathlib import Path


def test_packaged_contract_matches_canonical_bytes() -> None:
    for name in ("scrubber-rules.v1.json", "scrubber-vectors.v1.json"):
        assert (Path("contract") / name).read_bytes() == (
            Path("src/agents_collective/contract") / name
        ).read_bytes()

"""T-231: the live-test turn deny-list stays in step with the server's default tool profile.

A turn session in `examples/live_test/claude_code/lib.sh` denies the server's other default-profile
tools (`TURN_EXTRA_DENY`) so that, with tool search off, only `publish_status` is loaded. The
live-test project must not import the AgentBoard package, so the cross-check lives here, in the
root project where the package is importable.
"""

from __future__ import annotations

import re
from pathlib import Path

from agentboard.mcp_server import CORE_TOOL_NAMES

LIB_SH = Path(__file__).resolve().parents[1] / "examples" / "live_test" / "claude_code" / "lib.sh"
PREFIX = "mcp__agentboard__"


def test_the_turn_deny_list_is_the_core_profile_without_publish() -> None:
    match = re.search(r"^TURN_EXTRA_DENY=\(([^)]*)\)", LIB_SH.read_text(), re.MULTILINE)
    assert match, "TURN_EXTRA_DENY=( ... ) literal array not found in lib.sh"
    entries = match.group(1).split()
    assert len(entries) == len(set(entries)), "duplicate entries in TURN_EXTRA_DENY"
    assert all(entry.startswith(PREFIX) for entry in entries), entries
    assert {entry.removeprefix(PREFIX) for entry in entries} == set(CORE_TOOL_NAMES) - {
        "publish_status"
    }
    assert "publish_status" in CORE_TOOL_NAMES

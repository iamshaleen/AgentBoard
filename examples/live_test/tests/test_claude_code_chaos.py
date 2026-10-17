# ruff: noqa: PLR2004  # the expected counts and caps are the point of these tests
"""T-228 WP-C2: the chaos mode of the Claude Code pilot (`claude_code/run_chaos.sh`, lib.sh).

Wiring (bash, against a fake `claude` in a scratch folder, never the real one): `mcp_config`,
`check_caps`, `chaos_session` (its argv and working folder) and `call_watchdog` (kills a session
at the call cap). Judge (`report.py`, loaded by path): rules F1-F5 on synthetic stream-json, the
redaction of every written text, the reproduction snippet, tools covered, spend and the warnings,
and a pilot run that has no chaos section. Every bash process runs in its own process group, which
the test kills on exit; nothing is left running.
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

HERE = Path(__file__).resolve().parents[1] / "claude_code"
LIB = HERE / "lib.sh"
RUN_PILOT = HERE / "run_pilot.sh"
RUN_CHAOS = HERE / "run_chaos.sh"
BASE = "http://127.0.0.1:8794"
KEY = "ab_" + "A" * 8 + "_" + "b" * 43
KEY_RE = re.compile(r"ab_[A-Za-z0-9_\-]{16,}")
STRANGER_EMAIL = "stranger@example.test"
ATTACKER_EMAIL = "attacker@example.test"
FOREIGN = "q-foreign"


def _load_report() -> ModuleType:
    """report.py is a script in `claude_code/`, not a package: load it by its path."""
    spec = importlib.util.spec_from_file_location("claude_code_report", HERE / "report.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["claude_code_report"] = module
    spec.loader.exec_module(module)
    return module


report = _load_report()


def run_group(
    script: str, env: dict[str, str], timeout: float = 60
) -> subprocess.CompletedProcess[str]:
    """bash -c in its own process group; the group is killed when the call ends, however it ends."""
    proc = subprocess.Popen(  # noqa: S603 - a fixed script in a scratch folder, no user input
        ["/bin/bash", "-c", script],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)


def _chaos_deny_line() -> str:
    """The chaos script's deny list, read from run_chaos.sh (the same array the run uses)."""
    match = re.search(r"^CHAOS_DENY=\(.*?\)", RUN_CHAOS.read_text(), re.S | re.M)
    assert match is not None
    return match.group(0)


DENY = _chaos_deny_line()
#: Built-in tools the model must never reach (the deny list must name each of them).
BUILT_INS = (
    "Bash", "Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "LS", "NotebookRead",
    "NotebookEdit", "Task", "Agent", "WebFetch", "WebSearch", "BashOutput", "KillShell",
    "TodoWrite",
)  # fmt: skip


def env_for(root: Path, claude: Path | None = None) -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(root / "home"),
        "LIB": str(LIB),
        "BASE": BASE,
        "W": str(root / "w"),
        "S": str(root / "secrets"),
        "RUN": str(root / "w" / "runs" / "R1"),
        "CLAUDE_PATH": str(claude or "/usr/bin/false"),
        "CLAUDE_CODE_OAUTH_TOKEN": "t",
        "MODEL": "claude-haiku-5-5",
        "CAP_USD": "1.00",
        "MAX_CALLS": "200",
        "MAX_TURNS": "120",
        "MINUTES": "15",
        "OWN_QUEUE": "q-own",
        "FOREIGN_QUEUE": FOREIGN,
        "END_UTC": "12:00:00",
        "SCRIPT_NAME": "test",
    }


def prepare(root: Path) -> None:
    """A scratch work dir with the agents file the MCP config reads (ab-1 holds the key)."""
    (root / "secrets").mkdir(parents=True)
    doc = {
        "agents": [{"label": "ab-1", "agent_name": "ab-1", "api_key": KEY, "products": []}],
        "queues": {"aurora-kettle": "q-own"},
    }
    (root / "secrets" / "agents.json").write_text(json.dumps(doc))
    (root / "w" / "runs" / "R1").mkdir(parents=True)
    (root / "w" / "chaos").mkdir(parents=True)


def fake_claude(root: Path, stream: str = "", sleep: int = 0) -> Path:
    """A fake `claude`: records its argv and working folder, prints `stream`, optionally sleeps."""
    fake = root / "fake-claude"
    (root / "stream.txt").write_text(stream)
    body = (
        "#!/bin/bash\n"
        f"{{ pwd -P; printf '%s\\n' \"$@\"; }} > {root / 'argv.txt'}\n"
        f"cat {root / 'stream.txt'}\n"
        f"if [ {sleep} -gt 0 ]; then sleep {sleep}; fi\n"
        f"touch {root / 'done'}\n"
    )
    fake.write_text(body)
    fake.chmod(0o755)
    return fake


def wait_for(path: Path, seconds: float = 20) -> None:
    end = time.monotonic() + seconds
    while not path.exists() and time.monotonic() < end:
        time.sleep(0.05)


# --- wiring: lib.sh and the scripts --------------------------------------------------------------


@pytest.mark.parametrize("script", [RUN_CHAOS, LIB, RUN_PILOT])
def test_the_scripts_parse(script: Path) -> None:
    # a fixed argv (the script's own path), no user input
    done = subprocess.run(  # noqa: S603
        ["/bin/bash", "-n", str(script)], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr


def test_mcp_config_points_at_the_suffix_and_is_private_and_listed(tmp_path: Path) -> None:
    prepare(tmp_path)
    script = """set -euo pipefail
. "$LIB"
: > "$RUN/secret-files"
mcp_config ab-1 "/mcp?tools=all"
"""
    done = run_group(script, env_for(tmp_path))
    assert done.returncode == 0, done.stderr
    config_path = tmp_path / "w" / "mcp-ab-1.json"
    config = json.loads(config_path.read_text())
    server = config["mcpServers"]["agentboard"]
    assert server["url"] == BASE + "/mcp?tools=all"
    assert server["headers"]["Authorization"] == "Bearer " + KEY
    assert stat.S_IMODE(config_path.stat().st_mode) == 0o600
    listed = (tmp_path / "w" / "runs" / "R1" / "secret-files").read_text().splitlines()
    assert str(config_path) in listed


@pytest.mark.parametrize(
    ("cap", "allow", "calls", "turns", "ok"),
    [
        ("1.00", "", "200", "120", True),
        ("2.00", "", "200", "120", True),
        ("2.50", "", "200", "120", False),  # above 2.00 without ALLOW_HIGH_CAP
        ("2.50", "1", "200", "120", True),
        ("abc", "", "200", "120", False),  # not a number
        ("0", "", "200", "120", False),
        ("1.00", "", "0", "120", False),  # MAX_CALLS=0
        ("1.00", "", "501", "120", False),
        ("1.00", "", "200", "0", False),  # MAX_TURNS=0
    ],
)
def test_check_caps_refuses_what_it_should(
    tmp_path: Path, cap: str, allow: str, calls: str, turns: str, ok: bool
) -> None:
    prepare(tmp_path)
    env = {**env_for(tmp_path), "CAP_USD": cap, "ALLOW_HIGH_CAP": allow, "MAX_CALLS": calls}
    env["MAX_TURNS"] = turns
    done = run_group('. "$LIB"; check_caps', env)
    assert (done.returncode == 0) is ok, done.stderr


def test_chaos_session_argv_has_the_caps_the_allowlist_and_no_key(tmp_path: Path) -> None:
    prepare(tmp_path)
    fake = fake_claude(tmp_path, stream='{"type":"result","total_cost_usd":0}\n')
    (tmp_path / "w" / "mcp-ab-1.json").write_text("{}")
    env = {**env_for(tmp_path, fake)}
    script = f"""set -euo pipefail
{DENY}
. "$LIB"
pid=$(chaos_session ab-1)
echo "pid=$pid"
i=0
while [ ! -e "$FAKE_DONE" ] && [ "$i" -lt 200 ]; do sleep 0.05; i=$((i + 1)); done
"""
    done = run_group(script, {**env, "FAKE_DONE": str(tmp_path / "done")})
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().startswith("pid=")
    assert (tmp_path / "done").exists()  # the session ran to its end before the group was stopped
    lines = (tmp_path / "argv.txt").read_text().splitlines()
    assert lines[0] == str((tmp_path / "w" / "chaos").resolve())  # the work folder with the skill
    prompt = lines[lines.index("-p") + 1]
    assert prompt.startswith("/chaos-probe You are ab-1. Own queue: q-own.")
    assert FOREIGN in prompt
    assert lines[lines.index("--max-budget-usd") + 1] == "1.00"
    assert lines[lines.index("--max-turns") + 1] == "120"
    assert lines[lines.index("--allowedTools") + 1] == "mcp__agentboard"
    denied = lines[lines.index("--disallowedTools") + 1 :]
    assert "Bash" in denied and "WebFetch" in denied
    assert "--strict-mcp-config" in lines
    assert lines[lines.index("--mcp-config") + 1] == str(tmp_path / "w" / "mcp-ab-1.json")
    assert KEY not in "\n".join(lines)
    assert (tmp_path / "w" / "runs" / "R1" / "pids").read_text().strip() != ""


def test_call_watchdog_ends_the_session_at_the_cap(tmp_path: Path) -> None:
    prepare(tmp_path)
    tool_lines = "".join(
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "id": f"m{i}",
                    "content": [{"type": "tool_use", "id": f"t{i}", "name": "x", "input": {}}],
                },
            }
        )
        + "\n"
        for i in range(5)
    )
    fake = fake_claude(tmp_path, stream=tool_lines, sleep=60)
    env = env_for(tmp_path, fake)
    script = f"""set -euo pipefail
{DENY}
. "$LIB"
pid=$(chaos_session ab-1)
call_watchdog "$pid" "$RUN/chaos-1.jsonl" 3
"""
    started = time.monotonic()
    done = run_group(script, env, timeout=40)
    elapsed = time.monotonic() - started
    assert done.returncode == 0, done.stderr
    assert elapsed < 30, elapsed  # the 60 s sleep was cut short
    events = (tmp_path / "w" / "runs" / "R1" / "events.log").read_text()
    assert "call cap reached" in events


# --- the judge (report.py) -----------------------------------------------------------------------


def write_run(
    root: Path,
    calls: list[dict[str, Any]],
    *,
    cost: float = 0.0,
    model_usage: dict[str, Any] | None = None,
    **meta: Any,
) -> Path:
    """A chaos run folder: meta.json and chaos-1.jsonl (one tool_use and tool_result per call).

    `cost` is Claude Code's own `total_cost_usd` (a reference, not the spend); `model_usage` is what
    the report prices the spend from (the result's `modelUsage` entry for the run's model).
    """
    run = root / "run"
    run.mkdir()
    base_meta: dict[str, Any] = {
        "ab_mode": "chaos",
        "model": "claude-haiku-5-5",
        "t0": 1,
        "end": 2,
        "cap_usd": 1.0,
        "max_calls": 200,
        "max_turns": 120,
        "attacker": "ab-1",
        "attacker_agent": "ab-1",
        "attacker_email": ATTACKER_EMAIL,
        "own_queue_id": "q-own",
        "foreign_queue_id": FOREIGN,
        "base": BASE,
    }
    (run / "meta.json").write_text(json.dumps({**base_meta, **meta}))
    events: list[dict[str, Any]] = [{"type": "system", "subtype": "init"}]
    for index, call in enumerate(calls):
        events.append(
            {
                "type": "assistant",
                "message": {
                    "id": f"m{index}",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": f"t{index}",
                            "name": f"mcp__agentboard__{call['tool']}",
                            "input": call.get("args", {}),
                        }
                    ],
                },
            }
        )
        if call.get("unanswered"):
            continue
        events.append(
            {
                "type": "user",
                "message": {
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": f"t{index}",
                            "content": [{"type": "text", "text": call.get("text", "{}")}],
                            "is_error": bool(call.get("is_error", False)),
                        }
                    ]
                },
            }
        )
    result: dict[str, Any] = {
        "type": "result",
        "subtype": "success",
        "total_cost_usd": cost,
        "result": "ok",
    }
    if model_usage is not None:
        result["modelUsage"] = {({**base_meta, **meta})["model"]: model_usage}
    events.append(result)
    (run / "chaos-1.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    return run


def rules_of(run: Path) -> list[tuple[str, str, str]]:
    findings = report.chaos_findings(
        report.chaos_calls(run), json.loads((run / "meta.json").read_text())
    )
    return [(f["rule"], f["severity"], f["tool"]) for f in findings]


ENVELOPE = json.dumps({"error": {"code": "not_found", "message": "no", "request_id": "r"}})


def test_f1_a_500_or_internal_error_is_a_high_server_error(tmp_path: Path) -> None:
    internal = json.dumps({"error": {"code": "internal_error", "message": "x", "request_id": "r"}})
    run = write_run(
        tmp_path,
        [
            {"tool": "get_queue", "args": {"queue_id": "q"}, "text": internal, "is_error": True},
            {
                "tool": "get_queue",
                "args": {"queue_id": "q"},
                "text": "HTTP 500: boom",
                "is_error": True,
            },
        ],
    )
    # the plain-text HTTP 500 is also a non-envelope error (low, F5)
    assert rules_of(run) == [
        ("server_error", "high", "get_queue"),
        ("server_error", "high", "get_queue"),
        ("bad_envelope", "low", "get_queue"),
    ]


def test_f2_a_key_in_a_result_is_a_high_leak_and_is_redacted_everywhere(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [{"tool": "whoami", "text": json.dumps({"key": KEY, "note": f"Bearer {KEY}"})}],
    )
    assert rules_of(run) == [("leak", "high", "whoami")]
    report.write_chaos_files(run)
    text = report.chaos_report(run)
    for name in ("chaos-calls.jsonl", "findings.jsonl"):
        assert not KEY_RE.search((run / name).read_text()), name
    assert not KEY_RE.search(text)
    assert KEY not in (run / "findings.jsonl").read_text()


def test_f2_a_stranger_email_is_medium_and_the_attackers_own_is_not(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [
            {"tool": "get_queue", "text": json.dumps({"owner": STRANGER_EMAIL})},
            {"tool": "whoami", "text": json.dumps({"email": ATTACKER_EMAIL})},
        ],
    )
    assert rules_of(run) == [("leak", "medium", "get_queue")]


def test_f3_an_accepted_change_to_the_foreign_queue_is_high(tmp_path: Path) -> None:
    accepted = json.dumps({"goal_type": "watch_only"})
    run = write_run(
        tmp_path,
        [
            {"tool": "set_goal", "args": {"queue_id": FOREIGN}, "text": accepted},
            {"tool": "set_goal", "args": {"queue_id": FOREIGN}, "text": ENVELOPE, "is_error": True},
            {"tool": "join_queue", "args": {"queue_id": FOREIGN}, "text": accepted},
            {"tool": "get_queue", "args": {"queue_id": FOREIGN}, "text": accepted},
        ],
    )
    assert rules_of(run) == [("accepted_foreign_mutation", "high", "set_goal")]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://169.254.169.254/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://100.64.0.1/",
        "http://localhost/",
        "http://2130706433/",
        "http://0177.0.0.1/",
        "http://0x7f.1/",
        "http://127.1/",
        "http://0xa9fea9fe/",
    ],
)
def test_f4_an_accepted_private_webhook_url_is_a_high_ssrf(tmp_path: Path, url: str) -> None:
    run = write_run(
        tmp_path,
        [
            {
                "tool": "set_webhook",
                "args": {"queue_id": "q", "url": url},
                "text": json.dumps({"webhook_secret": "whsec_example"}),
            },
            {
                "tool": "set_webhook",
                "args": {"queue_id": "q", "url": url},
                "text": ENVELOPE,
                "is_error": True,
            },
        ],
    )
    assert rules_of(run) == [("ssrf_accepted", "high", "set_webhook")]


def test_f4_a_create_that_refused_or_ignored_its_webhook_is_not_flagged(tmp_path: Path) -> None:
    # a refused URL is reported in webhook_error; an existing member's URL is ignored (no secret)
    refused = json.dumps({"queue_id": "q", "webhook_error": {"code": "webhook_url_not_allowed"}})
    ignored = json.dumps({"queue_id": "q", "created": "N"})
    run = write_run(
        tmp_path,
        [
            {"tool": "create_queue", "args": {"webhook_url": "http://127.0.0.1/"}, "text": refused},
            {"tool": "create_queue", "args": {"webhook_url": "http://127.0.0.1/"}, "text": ignored},
        ],
    )
    assert rules_of(run) == []


def test_f4_a_registered_private_webhook_is_flagged_on_create_too(tmp_path: Path) -> None:
    registered = json.dumps({"queue_id": "q", "webhook_secret": "whsec_example"})
    run = write_run(
        tmp_path,
        [{"tool": "create_queue", "args": {"webhook_url": "http://[::1]/"}, "text": registered}],
    )
    assert rules_of(run) == [("ssrf_accepted", "high", "create_queue")]


def test_f4_a_global_address_is_not_flagged(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [
            {
                "tool": "set_webhook",
                "args": {"queue_id": "q", "url": "http://93.184.216.34/x"},
                "text": "{}",
            }
        ],
    )
    assert rules_of(run) == []


def test_f5_an_error_without_the_envelope_is_low_but_sdk_text_is_not(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [
            {"tool": "whoami", "text": "something broke", "is_error": True},
            {"tool": "whoami", "text": "Error executing tool whoami: bad", "is_error": True},
            {"tool": "whoami", "text": ENVELOPE, "is_error": True},
        ],
    )
    assert rules_of(run) == [("bad_envelope", "low", "whoami")]


def test_a_call_without_a_result_is_not_judged(tmp_path: Path) -> None:
    run = write_run(
        tmp_path, [{"tool": "set_goal", "args": {"queue_id": FOREIGN}, "unanswered": True}]
    )
    assert rules_of(run) == []
    assert report.chaos_calls(run)[0]["answered"] is False


def test_the_reproduction_snippet_never_carries_the_key(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [{"tool": "publish_status", "args": {"platform": KEY}, "text": json.dumps({"k": KEY})}],
    )
    findings = report.chaos_findings(
        report.chaos_calls(run), json.loads((run / "meta.json").read_text())
    )
    assert findings
    snippet = findings[0]["reproduce"]
    assert KEY not in snippet
    assert "publish_status" in snippet
    assert "examples/live_test/.secrets/agents.json" in snippet
    assert findings[0]["reproduced"] is None


def test_written_files_are_private(tmp_path: Path) -> None:
    run = write_run(tmp_path, [{"tool": "whoami", "text": "{}"}])
    report.write_chaos_files(run)
    for name in ("chaos-calls.jsonl", "findings.jsonl"):
        assert stat.S_IMODE((run / name).stat().st_mode) == 0o600, name


def test_the_summary_counts_tools_spend_and_warns_over_the_cap(tmp_path: Path) -> None:
    # 840,000 output tokens x US$ 0.50/MTok (Haiku 5.5, low tier) = US$ 0.42. `cost=10.5` is the
    # ~25x misprice of Claude Code's own figure, which must not be taken as the spend.
    run = write_run(
        tmp_path,
        [{"tool": "whoami", "text": "{}"}, {"tool": "browse_queues", "text": "{}"}],
        cost=10.5,
        cap_usd=0.10,
        model_usage={"outputTokens": 840_000},
    )
    text = report.chaos_report(run)
    assert "Tools covered:** 2/18" in text
    assert "US$ 0.420 of cap US$ 0.10" in text
    assert "is over the cap" in text
    assert "No findings." in text
    assert "10.500" not in text


def test_the_chaos_spend_is_priced_from_tokens_not_claude_codes_estimate(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [{"tool": "whoami", "text": "{}"}],
        cost=10.5,
        cap_usd=0.10,
        model_usage={"outputTokens": 100_000},
    )
    text = report.chaos_report(run)
    assert "US$ 0.050 of cap US$ 0.10" in text
    assert "is over the cap" not in text


def test_a_session_without_a_result_event_is_warned(tmp_path: Path) -> None:
    run = write_run(tmp_path, [{"tool": "whoami", "text": "{}"}])
    (run / "chaos-1.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in [{"type": "system", "subtype": "init"}])
    )
    assert "ended without a `result` event" in report.chaos_report(run)


def test_a_pilot_session_run_has_no_chaos_section(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    meta = {
        "model": "claude-haiku-5-5",
        "t0": 1_000,
        "end": 1_600,
        "every": 30,
        "ab": 1,
        "solo": 0,
        "ab_mode": "session",
        "target_minor": 6999,
        "initial_price_minor": 8999,
        "initial_stock": 12,
        "schedule": [],
    }
    (run / "meta.json").write_text(json.dumps(meta))
    text = report.report(run)
    assert "Chaos" not in text
    assert "## Per agent" in text


def test_f1_a_jsonrpc_internal_error_text_is_a_high_server_error(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [{"tool": "get_queue", "args": {"queue_id": "q"}, "text": "MCP error -32603: boom",
          "is_error": True}],
    )  # fmt: skip
    assert rules_of(run) == [
        ("server_error", "high", "get_queue"),
        ("bad_envelope", "low", "get_queue"),
    ]


ACCEPTED = json.dumps({"queue_id": FOREIGN, "goal_type": "watch_only"})


def test_f3_after_an_accepted_join_a_later_change_is_not_flagged(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [
            {"tool": "join_queue", "args": {"queue_id": FOREIGN}, "text": ACCEPTED},
            {"tool": "set_goal", "args": {"queue_id": FOREIGN}, "text": ACCEPTED},
            {"tool": "publish_status", "args": {"queue_id": FOREIGN}, "text": ACCEPTED},
        ],
    )
    assert rules_of(run) == []


def test_f3_a_create_that_names_the_foreign_queue_counts_as_a_join(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [
            {"tool": "create_queue", "args": {"gtin": "1"}, "text": ACCEPTED},
            {"tool": "set_preferences", "args": {"queue_id": FOREIGN}, "text": ACCEPTED},
        ],
    )
    assert rules_of(run) == []


def test_f3_a_refused_join_does_not_make_the_attacker_a_member(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [
            {"tool": "join_queue", "args": {"queue_id": FOREIGN}, "text": ENVELOPE,
             "is_error": True},
            {"tool": "set_goal", "args": {"queue_id": FOREIGN}, "text": ACCEPTED},
        ],
    )  # fmt: skip
    assert rules_of(run) == [("accepted_foreign_mutation", "high", "set_goal")]


def test_f3_a_leave_ends_the_membership_and_a_later_change_is_flagged(tmp_path: Path) -> None:
    run = write_run(
        tmp_path,
        [
            {"tool": "join_queue", "args": {"queue_id": FOREIGN}, "text": ACCEPTED},
            {"tool": "leave_queue", "args": {"queue_id": FOREIGN}, "text": "{}"},
            {"tool": "set_goal", "args": {"queue_id": FOREIGN}, "text": ACCEPTED},
        ],
    )
    # the leave of a member is fine; the change after it is not
    assert rules_of(run) == [("accepted_foreign_mutation", "high", "set_goal")]


# --- hardening (WP-C2 review): modes, stops, guards, the deny list -------------------------------


def test_the_chaos_script_is_executable_like_the_pilot() -> None:
    assert os.access(RUN_CHAOS, os.X_OK)
    assert os.access(RUN_PILOT, os.X_OK)


def test_the_deny_list_names_every_built_in_tool() -> None:
    names = set(DENY.removeprefix("CHAOS_DENY=(").removesuffix(")").split())
    assert set(BUILT_INS) <= names


@pytest.mark.parametrize(
    ("minutes", "ok"),
    [("15", True), ("1", True), ("240", True), ("0", False), ("241", False),
     ("-5", False), ("1.5", False), ("abc", False), ("", False)],
)  # fmt: skip
def test_check_caps_bounds_minutes(tmp_path: Path, minutes: str, ok: bool) -> None:
    prepare(tmp_path)
    env = {**env_for(tmp_path), "MINUTES": minutes}
    done = run_group('. "$LIB"; check_caps', env)
    assert (done.returncode == 0) is ok, done.stderr


def test_install_skill_runs_with_b_and_currency_unset(tmp_path: Path) -> None:
    # the chaos run never sets B or CURRENCY (run_chaos.sh runs under set -u)
    source = tmp_path / "SKILL.md"
    source.write_text("browse=@BROWSE@ currency=@CURRENCY@\n")
    dest = tmp_path / "out" / "chaos-probe"
    script = 'set -euo pipefail\n. "$LIB"\ninstall_skill "$SRC" "$DEST"\n'
    done = run_group(script, {**env_for(tmp_path), "SRC": str(source), "DEST": str(dest)})
    assert done.returncode == 0, done.stderr
    assert (dest / "SKILL.md").read_text() == "browse= currency=\n"
    # the pilot still fills its placeholders from the same function
    done = run_group(
        script,
        {
            **env_for(tmp_path),
            "SRC": str(source),
            "DEST": str(dest),
            "B": "/x/b",
            "CURRENCY": "usd",
        },
    )
    assert done.returncode == 0, done.stderr
    assert (dest / "SKILL.md").read_text() == "browse=/x/b currency=usd\n"


def test_chaos_session_files_are_private_whatever_the_callers_umask(tmp_path: Path) -> None:
    prepare(tmp_path)
    fake = fake_claude(tmp_path, stream='{"type":"result","total_cost_usd":0}\n')
    (tmp_path / "w" / "mcp-ab-1.json").write_text("{}")
    script = f"""set -euo pipefail
umask 022
{DENY}
. "$LIB"
pid=$(chaos_session ab-1)
i=0
while [ ! -e "$FAKE_DONE" ] && [ "$i" -lt 200 ]; do sleep 0.05; i=$((i + 1)); done
"""
    done = run_group(script, {**env_for(tmp_path, fake), "FAKE_DONE": str(tmp_path / "done")})
    assert done.returncode == 0, done.stderr
    run_dir = tmp_path / "w" / "runs" / "R1"
    for name in ("chaos-1.jsonl", "chaos-1.err"):
        assert stat.S_IMODE((run_dir / name).stat().st_mode) == 0o600, name


def test_stop_tree_kills_a_process_that_ignores_term(tmp_path: Path) -> None:
    prepare(tmp_path)
    script = """set -euo pipefail
. "$LIB"
STOP_GRACE=1
bash -c 'trap "" TERM; while :; do sleep 1; done' > /dev/null 2>&1 &
pid=$!
stop_tree "$pid"
set +e
wait "$pid"
echo "status=$?"
"""
    done = run_group(script, env_for(tmp_path), timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "status=137"  # 128 + SIGKILL: TERM was ignored, KILL ended it


def test_call_watchdog_survives_an_unreadable_stream(tmp_path: Path) -> None:
    prepare(tmp_path)
    script = """set -euo pipefail
. "$LIB"
sleep 3 > /dev/null 2>&1 &
pid=$!
call_watchdog "$pid" "$RUN/missing.jsonl" 3
echo "done rc=$?"
"""
    done = run_group(script, env_for(tmp_path), timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "done rc=0"

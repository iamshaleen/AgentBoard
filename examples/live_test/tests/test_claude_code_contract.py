# ruff: noqa: PLR2004, E501  # the expected numbers are the point of these tests
"""T-226 WP-C contract tests: the producers against the consumer, and the generated programs.

Producer: `examples.waiter.waiter.Waiter` writes the lines that `report.py` reads. Driving
the real code (against a stub transport) makes a renamed field fail here, not in the
pilot. The consumer side is `report.py`.

Generated programs: `claude_code/lib.sh` (sourced by `run_pilot.sh`) writes the key file and the
turn program. They run in a scratch folder with the constants that `run_pilot.sh` defines (read from
that file, so the test uses the real values): the key file's mode and type, the program's mode, the
key text in no program, the turn program's stream and allowlist, the platform sentence, and the
schedule check that `run_pilot.sh` runs in its pre-flight.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest

from examples.live_test.store.schedule import load_schedule
from examples.waiter import waiter

HERE = Path(__file__).resolve().parents[1] / "claude_code"
REPO = Path(__file__).resolve().parents[3]
RUN_PILOT = HERE / "run_pilot.sh"
LIB = HERE / "lib.sh"
T0 = datetime(2026, 10, 14, 1, 0, 0, tzinfo=UTC)
BASE = "http://127.0.0.1:8794"
KEY = "sk-agentboard-test-" + "0123456789abcdef" * 2
#: The constants of run_pilot.sh that the generated programs use, copied by line from that file.
CONSTANTS = (
    "B", "BASE", "STORE", "SLUG", "PLATFORM", "CURRENCY", "MODEL",
    "STORE_RULE", "TURN_ALLOW", "DENY",
)  # fmt: skip
BASE_META: dict[str, Any] = {
    "model": "claude-haiku-5-5",
    "t0": int(T0.timestamp()),
    "end": int(T0.timestamp()) + 600,
    "every": 30,
    "target_minor": 6999,
    "initial_price_minor": 8999,
    "initial_stock": 12,
    "schedule": [
        {"at_seconds": 240, "price_minor": 5999, "stock_count": 0},
        {"at_seconds": 300, "price_minor": 8999, "stock_count": 12},
        {"at_seconds": 480, "price_minor": 6499, "stock_count": 12},
    ],
}


def iso(offset: float) -> str:
    return (T0 + timedelta(seconds=offset)).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_report() -> ModuleType:
    """report.py is a script in `claude_code/`, not a package: load it by its path."""
    spec = importlib.util.spec_from_file_location("claude_code_report", HERE / "report.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["claude_code_report"] = module
    spec.loader.exec_module(module)
    return module


report = load_report()


def run_folder(root: Path, ab: int, solo: int, mode: str, logs: dict[str, list[Any]]) -> Path:
    run = root / "run"
    run.mkdir()
    meta = {**BASE_META, "ab": ab, "solo": solo, "ab_mode": mode}
    (run / "meta.json").write_text(json.dumps(meta))
    for name, events in logs.items():
        (run / name).write_text("".join(json.dumps(event) + "\n" for event in events))
    return run


def shell_constants() -> str:
    """The constant lines of run_pilot.sh, unchanged, in order (STORE_RULE before TURN_ALLOW)."""
    text = RUN_PILOT.read_text()
    lines = []
    for name in CONSTANTS:
        match = re.search(rf"^{name}=.*$", text, re.MULTILINE)
        assert match is not None, name
        lines.append(match.group(0))
    return "\n".join(lines)


def run_bash(script: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - a fixed script in a scratch folder, no user input
        ["/bin/bash", "-c", script], env=env, capture_output=True, text=True, check=False
    )


def scratch_env(root: Path, claude: Path | None = None) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(root / "home"),
        "REPO": str(REPO),
        "LIB": str(LIB),
        "W": str(root / "w"),
        "S": str(root / "secrets"),
        "RUN": str(root / "w" / "runs" / "R1"),
        "END": "1900000000",
        "CLAUDE_PATH": str(claude or "/usr/bin/false"),
    }
    return env


def write_secrets(root: Path, key: str) -> None:
    (root / "secrets").mkdir(parents=True, exist_ok=True)
    doc = {
        "agents": [
            {"label": "ab-1", "agent_name": "ab-1", "api_key": key, "products": ["aurora-kettle"]}
        ],
        "queues": {"aurora-kettle": "q-1"},
    }
    (root / "secrets" / "agents.json").write_text(json.dumps(doc))


def generate(root: Path, key: str = KEY, extra: str = "") -> subprocess.CompletedProcess[str]:
    """Run lib.sh's generators as run_pilot.sh does (key file, turn program)."""
    write_secrets(root, key)
    script = f"""set -euo pipefail
{shell_constants()}
mkdir -p "$W" "$RUN" "$W/hooks" "$W/abt" "$W/browse/ab-1/.gstack"
. "$LIB"
END=1900000000
key_file ab-1
turn_wrapper ab-1
{extra}
"""
    return run_bash(script, scratch_env(root))


def test_the_real_waiter_lines_feed_the_report(tmp_path: Path) -> None:
    replies = [
        # 1. state: my turn with a 30 s lease: the hook runs
        {
            "event": "state",
            "since": "c1",
            "server_time": iso(0),
            "events": [member("your_turn", lease=iso(30), mine=True)],
        },  # fmt: skip
        # 2. a turn with 3 s of lease left: skipped (below the 8 s minimum)
        {
            "event": "your_turn",
            "since": "c2",
            "server_time": iso(100),
            "events": [member("your_turn", lease=iso(103), mine=True)],
        },  # fmt: skip
        # 3. the goal: the membership leaves; the goal text carries the server time
        {
            "event": "goal_met",
            "since": "c3",
            "server_time": iso(500),
            "events": [
                member(
                    "goal_met",
                    lease=None,
                    mine=False,
                    active=False,
                    status={
                        "price": "64.99",
                        "currency": "USD",
                        "in_stock": True,
                        "observed_at": iso(495),
                    },
                )
            ],
        },  # fmt: skip
        # 4. a state read with no active membership: the waiter exits
        {"event": "state", "since": "c4", "server_time": iso(501), "events": []},
    ]
    seen: list[httpx.Request] = []
    hooks: list[list[str]] = []
    captured: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=replies.pop(0))

    async def run_hook(argv: Any, env: Any, kill_after: float) -> int:
        hooks.append(list(argv))
        return 0

    async def drive() -> int:
        client = httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(handler))
        try:
            config = waiter.WaiterConfig(
                base_url=BASE,
                agent="ab-1",
                on_turn="/bin/true",
                min_lease_seconds=8.0,
                kill_grace_seconds=5.0,
            )
            machine = waiter.Waiter(
                config=config,
                client=client,
                api_key=KEY,
                run_hook=run_hook,
                environ={},
                log=lambda line: captured.append(dict(line)),
            )
            return await machine.run()
        finally:
            await client.aclose()

    code = asyncio.run(drive())

    assert code == 0
    assert [line["event"] for line in captured] == ["your_turn", "warning", "goal_met", "exit"]
    assert captured[0]["hook_exit"] == 0
    assert hooks == [["/bin/true"]]
    assert str(captured[1]["text"]).startswith("lease_too_short")
    assert captured[2]["text"] == f"GOAL_MET q1 64.99 {iso(500)}"
    assert captured[3]["text"] == "no active membership left"
    # the key goes in the header of each request, and in no log line
    assert all(request.headers["X-AgentBoard-Agent"] == "ab-1" for request in seen)
    assert all(request.headers["Authorization"] == f"Bearer {KEY}" for request in seen)
    assert KEY not in json.dumps(captured)

    run = run_folder(tmp_path, ab=1, solo=0, mode="waiter-llm",
                     logs={"ab-1.jsonl": captured})  # fmt: skip
    agent = report.load(run / "ab-1.jsonl")
    assert agent.wakes == 1  # the skipped turn is not a wake
    assert agent.skipped_turns == 1
    assert agent.waiter_events == {"your_turn": 1, "warning": 1, "goal_met": 1, "exit": 1}
    assert report.first_goal(agent) == float(BASE_META["t0"] + 500)
    text = report.report(run).splitlines()
    assert "| ab-1 | 1 | 0 | 0 | 1 | 0 | 1 | 0 | 0 |" in text
    assert (
        "| ab-1 | 0 | 0 | 0 | 0 | 0 | 0 | 0.000 | 0.000 | 0.000 | 0 | 0 | 0 (0) | 0 | t+500 s |"
        in text
    )


def member(
    kind: str,
    *,
    lease: str | None,
    mine: bool,
    active: bool = True,
    status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One entry of a wait reply, as the server sends it."""
    return {
        "kind": kind,
        "queue_id": "q1",
        "membership_id": "m1",
        "active": active,
        "is_my_turn": mine,
        "turn_kind": "regular" if mine else None,
        "lease_expires_at": lease,
        "verify_platform": None,
        "status": status,
    }


# --- the generated programs ----------------------------------------------------------------------


def test_key_file_is_a_private_regular_file_and_no_program_holds_the_key(tmp_path: Path) -> None:
    done = generate(tmp_path)
    assert done.returncode == 0, done.stderr

    key_file = tmp_path / "w" / "key-ab-1"
    assert stat.S_IMODE(key_file.lstat().st_mode) == 0o600
    assert stat.S_ISREG(key_file.lstat().st_mode)
    assert key_file.read_text() == KEY
    path = tmp_path / "w" / "hooks" / "ab-1-llm.sh"
    assert stat.S_IMODE(path.lstat().st_mode) == 0o700
    assert KEY not in path.read_text()


def test_a_short_key_is_refused_without_printing_it(tmp_path: Path) -> None:
    done = generate(tmp_path, key="zzkeyzz")
    assert done.returncode != 0
    assert "shorter than 16 characters" in done.stderr
    assert "zzkeyzz" not in done.stderr


def test_a_leftover_symlink_is_replaced_and_its_target_is_untouched(tmp_path: Path) -> None:
    (tmp_path / "w").mkdir()
    victim = tmp_path / "victim"
    victim.write_text("untouched")
    (tmp_path / "w" / "key-ab-1").symlink_to(victim)

    done = generate(tmp_path)

    assert done.returncode == 0, done.stderr
    assert not (tmp_path / "w" / "key-ab-1").is_symlink()
    assert victim.read_text() == "untouched"


def write_fake_claude(tmp_path: Path) -> Path:
    fake = tmp_path / "fake-claude"
    fake.write_text(
        "#!/bin/bash\n"
        '{ pwd -P; printf "%s\\n" "$@"; printf "BROWSE=%s\\n" "${BROWSE_STATE_FILE:-}"; } '
        '> "$FAKE_LOG"\n'
        'echo \'{"type":"system","subtype":"init"}\'\n'
        'echo \'{"type":"result","subtype":"success","num_turns":1,'
        '"total_cost_usd":0,"result":"PUBLISHED 89.99 Y"}\'\n'
    )
    fake.chmod(0o755)
    return fake


def regenerate_turn_program(tmp_path: Path, claude: Path) -> None:
    """generate() wrote the turn program with a fallback CLAUDE_PATH; write it again."""
    script = f"""set -euo pipefail
{shell_constants()}
mkdir -p "$W" "$RUN" "$W/hooks" "$W/abt" "$W/browse/ab-1/.gstack"
. "$LIB"
CLAUDE_PATH={claude}
turn_wrapper ab-1
"""
    done = run_bash(script, scratch_env(tmp_path))
    assert done.returncode == 0, done.stderr


def run_turn(tmp_path: Path, *, verify: str, kind: str) -> subprocess.CompletedProcess[str]:
    """Run the generated turn program as the waiter would, with its AGENTBOARD_* variables."""
    env = {
        **scratch_env(tmp_path),
        "FAKE_LOG": str(tmp_path / "argv.txt"),
        "AGENTBOARD_QUEUE_ID": "q-1",
        "AGENTBOARD_TURN_KIND": kind,
        "AGENTBOARD_LEASE_EXPIRES_AT": iso(30),
        "AGENTBOARD_LEASE_SECONDS_LEFT": "29",
        "AGENTBOARD_SERVER_TIME": iso(1),
        "AGENTBOARD_VERIFY_PLATFORM": verify,
    }
    return subprocess.run(  # noqa: S603 - the generated program, in a scratch folder
        ["/bin/bash", str(tmp_path / "w" / "hooks" / "ab-1-llm.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_turn_program_streams_after_a_blank_line_and_gets_one_tool(tmp_path: Path) -> None:
    fake = write_fake_claude(tmp_path)
    done = generate(tmp_path)
    assert done.returncode == 0, done.stderr
    regenerate_turn_program(tmp_path, fake)

    turn = run_turn(tmp_path, verify="", kind="regular")
    assert turn.returncode == 0, turn.stderr

    stream = (tmp_path / "w" / "runs" / "R1" / "ab-1.jsonl").read_text()
    assert stream.startswith("\n")  # the blank line first
    assert '"type":"system"' in stream
    assert '"type":"result"' in stream

    argv = (tmp_path / "argv.txt").read_text().splitlines()
    assert argv[0] == str((tmp_path / "w" / "abt").resolve())  # the work dir of the turn
    prompt = argv[argv.index("-p") + 1]
    assert prompt.startswith("/price-turn You are ab-1.")
    assert 'queue "q-1"' in prompt
    assert (
        'Publish with platform exactly "hearthside-goods" (copy it character for character).'
        in prompt
    )
    assert "Verify platform" not in prompt
    allowed = argv[argv.index("--allowedTools") + 1 : argv.index("--disallowedTools")]
    assert "mcp__agentboard__publish_status" in allowed
    assert "mcp__agentboard" not in allowed  # the whole server is not allowed to a turn
    assert len(allowed) == 4
    assert any(rule.endswith("/products/aurora-kettle)") for rule in allowed)
    disallowed = argv[argv.index("--disallowedTools") + 1 :]
    assert disallowed[:3] == ["WebFetch", "WebSearch", "Bash(curl:*)"]
    assert f"BROWSE={tmp_path / 'w' / 'browse' / 'ab-1' / '.gstack' / 'browse.json'}" in argv
    assert KEY not in (tmp_path / "argv.txt").read_text()


def test_a_verification_turn_publishes_on_the_server_verify_platform(tmp_path: Path) -> None:
    fake = write_fake_claude(tmp_path)
    assert generate(tmp_path).returncode == 0
    regenerate_turn_program(tmp_path, fake)

    turn = run_turn(tmp_path, verify="hearthside-recheck", kind="verification")

    assert turn.returncode == 0, turn.stderr
    argv = (tmp_path / "argv.txt").read_text().splitlines()
    prompt = argv[argv.index("-p") + 1]
    assert (
        'Publish with platform exactly "hearthside-recheck" (copy it character for character).'
        in prompt
    )
    assert "hearthside-goods" not in prompt  # the configured platform is not offered on this turn


def test_a_verify_platform_outside_the_rule_is_refused_before_claude_runs(tmp_path: Path) -> None:
    fake = write_fake_claude(tmp_path)
    assert generate(tmp_path).returncode == 0
    regenerate_turn_program(tmp_path, fake)

    turn = run_turn(tmp_path, verify="Hearthside Verify", kind="verification")

    assert turn.returncode == 2
    assert "outside the platform rule" in turn.stderr
    assert not (tmp_path / "argv.txt").exists()  # claude was never started


def test_install_skill_fills_the_placeholders(tmp_path: Path) -> None:
    source = HERE / "skills" / "ab_turn" / "SKILL.md"
    target = tmp_path / "skill"
    script = f"""set -euo pipefail
{shell_constants()}
. "$LIB"
install_skill "{source}" "{target}"
"""
    done = run_bash(script, scratch_env(tmp_path))
    assert done.returncode == 0, done.stderr
    text = (target / "SKILL.md").read_text()
    for placeholder in ("@BROWSE@", "@CURRENCY@"):
        assert placeholder not in text
    assert "hearthside-goods" not in text  # the platform comes from the message, not the skill
    assert "Publish with platform exactly" in text
    assert "currency: USD" in text
    assert '"12.34"' in text


def test_the_waiter_accepts_the_flags_the_pilot_passes() -> None:
    done = subprocess.run(  # noqa: S603 - the project's own module, its help text
        [sys.executable, "-m", "examples.waiter", "--help"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "--min-lease-seconds" in done.stdout
    assert "--kill-grace-seconds" in done.stdout
    assert "--log-polls" in done.stdout


def test_the_7min_goal_schedule_loads_in_the_store_and_puts_the_goal_at_420_seconds() -> None:
    path = REPO / "examples" / "live_test" / "schedules" / "schedule-pilot-7min-goal.json"
    entries = load_schedule(path, {"aurora-kettle"})  # the store's own validation
    assert [(entry.at_seconds, entry.price_minor, entry.stock_count) for entry in entries] == [
        (180, 5999, 0),
        (240, 8999, 12),
        (420, 6499, 12),
    ]
    # the report reads the same file (run_pilot.sh puts it in meta.json as the schedule)
    meta = {**BASE_META, "schedule": json.loads(path.read_text())}
    assert report.goal_met_at(meta) == float(BASE_META["t0"] + 420)
    assert report.store_state(meta, BASE_META["t0"] + 180) == (5999, False)  # the decoy


def test_the_schedule_check_in_pre_flight_refuses_what_is_not_a_schedule(tmp_path: Path) -> None:
    """The jq line of run_pilot.sh's pre-flight, run on its own against four files."""
    line = next(
        text
        for text in RUN_PILOT.read_text().splitlines()
        if text.startswith('jq -e \'type=="array"')
    )
    script = f"""set -euo pipefail
. "$LIB"
{line}
echo accepted
"""
    cases = {
        "good": ('[{"at_seconds": 180, "slug": "aurora-kettle", "price_minor": 5999}]', True),
        "object": ('{"at_seconds": 180, "slug": "aurora-kettle"}', False),
        "empty": ("[]", False),
        "no slug": ('[{"at_seconds": 180, "price_minor": 5999}]', False),
    }
    for name, (text, accepted) in cases.items():
        path = tmp_path / f"{name.replace(' ', '-')}.json"
        path.write_text(text)
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LIB": str(LIB),
            "SCHEDULE": str(path),
        }
        done = run_bash(script, env)
        if accepted:
            assert done.returncode == 0, (name, done.stderr)
            assert done.stdout.strip() == "accepted"
        else:
            assert done.returncode == 1, name
            assert "is not a JSON list of schedule entries" in done.stderr, name


def turn_program(tmp_path: Path, extra_env: str = "") -> str:
    script = f"""set -euo pipefail
{shell_constants()}
mkdir -p "$W" "$RUN" "$W/hooks" "$W/abt" "$W/browse/ab-1/.gstack"
. "$LIB"
{extra_env}
turn_wrapper ab-1
"""
    write_secrets(tmp_path, KEY)
    done = run_bash(script, scratch_env(tmp_path))
    assert done.returncode == 0, done.stderr
    return (tmp_path / "w" / "hooks" / "ab-1-llm.sh").read_text()


def test_the_turn_program_turns_mcp_tool_search_off_by_default(tmp_path: Path) -> None:
    """AB_TOOL_PRELOAD defaults to 1: ENABLE_TOOL_SEARCH=false is exported before claude starts,
    so the MCP tool's schema is loaded up front and no model call goes to ToolSearch."""
    program = turn_program(tmp_path, "AB_TOOL_PRELOAD=1")

    assert "export ENABLE_TOOL_SEARCH=false\n" in program
    assert program.index("export ENABLE_TOOL_SEARCH=false") < program.index('"$CLAUDE_BIN" -p')


def test_ab_tool_preload_zero_leaves_tool_search_alone(tmp_path: Path) -> None:
    program = turn_program(tmp_path, "AB_TOOL_PRELOAD=0")

    assert "export ENABLE_TOOL_SEARCH" not in program
    assert "unset ENABLE_TOOL_SEARCH\n" in program  # not the operator's shell value


def test_the_turn_program_exports_the_variable_to_claude(tmp_path: Path) -> None:
    """A fake claude that prints its environment sees ENABLE_TOOL_SEARCH=false."""
    fake = tmp_path / "fake-claude"
    fake.write_text('#!/bin/bash\necho "TS=${ENABLE_TOOL_SEARCH:-unset}" > "$FAKE_LOG"\n')
    fake.chmod(0o755)
    assert generate(tmp_path).returncode == 0
    regenerate_turn_program(tmp_path, fake)

    turn = run_turn(tmp_path, verify="", kind="regular")

    assert turn.returncode == 0, turn.stderr
    assert (tmp_path / "argv.txt").read_text().strip() == "TS=false"


def test_the_pilot_starts_the_waiter_with_poll_logging_and_records_the_knob() -> None:
    lib = (REPO / "examples" / "live_test" / "claude_code" / "lib.sh").read_text()
    pilot = (REPO / "examples" / "live_test" / "claude_code" / "run_pilot.sh").read_text()

    assert "--log-polls" in lib
    assert "AB_TOOL_PRELOAD=${AB_TOOL_PRELOAD:-1}" in pilot
    assert "ab_tool_preload: ($preload == 1 and" in pilot
    assert '--metrics "$RUN/metrics.json"' in pilot
    assert '$mode == "waiter-llm"' in pilot  # session mode records ab_tool_preload false
    assert "unset ENABLE_TOOL_SEARCH && BROWSE_STATE_FILE" in pilot  # the solo arm


def test_a_turn_session_denies_the_servers_other_tools_so_only_publish_is_loaded(
    tmp_path: Path,
) -> None:
    """With tool search off every exposed MCP tool is loaded: the turn denies the other five
    default-profile tools. The root test tests/test_livetest_tool_lists.py keeps that set equal to
    the server's CORE_TOOL_NAMES minus publish_status."""
    fake = write_fake_claude(tmp_path)
    assert generate(tmp_path).returncode == 0
    regenerate_turn_program(tmp_path, fake)
    assert run_turn(tmp_path, verify="", kind="regular").returncode == 0

    argv = (tmp_path / "argv.txt").read_text().splitlines()
    disallowed = argv[argv.index("--disallowedTools") + 1 :]
    others = {
        "wait_for_change", "whoami", "create_queue", "get_latest_status", "leave_queue",
    }  # fmt: skip
    assert {name for name in disallowed if name.startswith("mcp__agentboard__")} == {
        f"mcp__agentboard__{name}" for name in others
    }
    assert "mcp__agentboard__publish_status" not in disallowed


def solo_stops(tmp_path: Path, result_text: str) -> bool:
    """Run the solo loop's stop test (the pattern and the jq | grep line of run_pilot.sh) on one result.

    Runs under run_pilot.sh's own `set -euo pipefail`.
    """
    lines = RUN_PILOT.read_text().splitlines()
    stop_lines = [
        ln.strip()
        for ln in lines
        if ln.strip().startswith("if jq -Rr") and ("GOAL_LINE_ERE" in ln or "GOAL_MET" in ln)
    ]
    assert len(stop_lines) == 1
    assignments = [ln for ln in lines if ln.startswith("GOAL_LINE_ERE=")]
    assert len(assignments) <= 1
    cur = tmp_path / "cur.jsonl"
    cur.write_text(json.dumps({"type": "result", "result": result_text}) + "\n")
    script = "\n".join(
        ["set -euo pipefail", *assignments, f'cur="{cur}"', stop_lines[0], " echo stop; fi"]
    )
    out = subprocess.run(  # noqa: S603
        ["bash", "-c", script],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    return out.stdout.strip() == "stop"


def test_the_solo_loop_stops_on_a_goal_line_not_on_prose_that_names_it(tmp_path: Path) -> None:
    prose = (
        "CHECK 59.99 N NOT_MET 2026-10-16T05:00:00Z\n"
        "The price is out of stock, so no GOAL_MET line is printed."
    )
    assert not solo_stops(tmp_path, prose)
    real = (
        "CHECK 64.99 Y MET 2026-10-16T05:07:00Z\nGOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z"
    )
    assert solo_stops(tmp_path, real)


GOAL_LINES = (
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z", id="real"),
    pytest.param("GOAL_MET aurora-kettle 6499 2026-10-16T05:51:07Z", id="cents"),
    pytest.param("GOAL_MET aurora-kettle $64.99 2026-10-16T05:41:33Z", id="dollar"),
    pytest.param(
        "CHECK 64.99 Y MET 2026-10-16T05:07:00Z\r\n"
        "GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z\r\n",
        id="crlf",
    ),
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z \t", id="trailing-blanks"),
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00.123Z", id="fraction"),
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-10-16T13:07:00+08:00", id="offset-colon"),
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00+0000", id="offset-plain"),
    pytest.param(
        "GOAL_MET 0b6f1c2e-7d3a-4c1e-9f00-1234567890ab 64.99 2026-10-16T05:07:00Z", id="queue-id"
    ),
)

NOT_GOAL_LINES = (
    pytest.param("GOAL_MET was not reached", id="prose-1"),
    pytest.param("GOAL_MET was not reached, the item is out of stock.", id="prose-2"),
    pytest.param("The price is out of stock, so no GOAL_MET line is printed.", id="prose-names-it"),
    pytest.param(
        "GOAL_MET not met: price 74.99 above the 69.99 target at 2026-10-16T05:07:00Z",
        id="prose-with-time",
    ),
    pytest.param("GOAL_MET aurora-kettle", id="no-price-no-time"),
    pytest.param("GOAL_MET aurora-kettle 64.99", id="no-time"),
    pytest.param("GOAL_MET aurora-kettle 2026-10-16T05:07:00Z", id="no-price"),
    pytest.param("GOAL_MET aurora-kettle sixty 2026-10-16T05:07:00Z", id="price-not-number"),
    pytest.param("GOAL_MET aurora-kettle 64.99 soon", id="time-not-time"),
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-10-16", id="date-only"),
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00", id="no-zone"),
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-10-16T05:07Z", id="no-seconds"),
    pytest.param("GOAL_MET aurora-kettle 64.99 Wed Oct 14 00:34:23 UTC 2026", id="date-u-form"),
    pytest.param(
        "GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z and stopping", id="trailing-words"
    ),
    pytest.param("`GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z`", id="backticks"),
    pytest.param("GOAL_MET  aurora-kettle 64.99 2026-10-16T05:07:00Z", id="two-spaces"),
    pytest.param("GOAL_MET q1 - 2026-10-16T05:07:00Z", id="dash-price"),
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-13-16T05:07:00Z", id="month-13"),
    pytest.param("GOAL_MET aurora-kettle 64.99 2026-10-16T25:07:00Z", id="hour-25"),
)

NOT_GOAL_PREFIX = "CHECK 59.99 N NOT_MET 2026-10-16T05:00:00Z\n"


@pytest.mark.parametrize("text", GOAL_LINES)
def test_the_solo_loop_stops_on_every_goal_line_form(tmp_path: Path, text: str) -> None:
    assert solo_stops(tmp_path, text)


@pytest.mark.parametrize("text", NOT_GOAL_LINES)
def test_the_solo_loop_does_not_stop_on_prose_or_a_partial_line(tmp_path: Path, text: str) -> None:
    assert not solo_stops(tmp_path, NOT_GOAL_PREFIX + text)


def test_every_line_that_stops_the_solo_loop_counts_as_a_goal_in_the_report(
    tmp_path: Path,
) -> None:
    stopped_goal_lines = 0
    for param in (*GOAL_LINES, *NOT_GOAL_LINES):
        text = str(param.values[0])
        is_goal = param in GOAL_LINES
        full = text if is_goal else NOT_GOAL_PREFIX + text
        if solo_stops(tmp_path, full):
            stopped_goal_lines += is_goal
            agent = report.Agent("solo-1")
            agent.texts.append(full)
            assert report.first_goal(agent) is not None, text
    assert stopped_goal_lines == len(GOAL_LINES) == 9


def test_a_huge_result_with_a_goal_line_still_stops_the_solo_loop(tmp_path: Path) -> None:
    text = str(GOAL_LINES[0].values[0]) + "\n" + "filler line of prose\n" * 8000
    assert solo_stops(tmp_path, text)


def test_the_solo_skill_prints_the_line_the_loop_stops_on(tmp_path: Path) -> None:
    skill = (HERE / "skills" / "solo" / "SKILL.md").read_text()
    assert "date -u +%Y-%m-%dT%H:%M:%SZ" in skill
    assert "GOAL_MET <slug> <price> <the time from step 1>" in skill
    lines = RUN_PILOT.read_text().splitlines()
    assert sum(ln.startswith("GOAL_LINE_ERE=") for ln in lines) == 1
    stop = [ln for ln in lines if ln.strip().startswith("if jq -Rr") and "GOAL_LINE_ERE" in ln]
    assert len(stop) == 1
    assert '"$GOAL_LINE_ERE"' in stop[0]
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert solo_stops(tmp_path, f"GOAL_MET aurora-kettle 64.99 {now}")

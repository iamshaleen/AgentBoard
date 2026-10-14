"""Live-test harness CLI (T-205: F-8 guards, F-11 cadence defaults, F-15 validation, F-16 top-level
handler): every refusal, the defaults, and the exit codes. No server, no API call."""

# ruff: noqa: PLR2004 - literal test values are the point of these assertions

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from examples.live_test import profile
from examples.live_test.harness import cli, config
from examples.live_test.harness.loop import RunResult
from examples.live_test.tests.support import OPERATOR_TOKEN

SECRET_KEY = "ab_ABCDEFGH_" + "s" * 40


def write_secrets(path: Path, *, mode: int = 0o600, n: int = 4, **overrides: Any) -> Path:
    products = cli.load_products()
    data: dict[str, Any] = {
        "base_url": "http://127.0.0.1:8794",
        "store_url": "http://127.0.0.1:8100",
        "agents": [
            {
                "label": f"ab-{i}",
                "email": f"ab-{i}@example.test",
                "agent_name": f"ab-{i}",
                "api_key": f"{SECRET_KEY}{i}",
                "user_id": f"u{i}",
            }
            for i in range(1, n + 1)
        ],
        "queues": {p.slug: f"queue-{p.slug}" for p in products},
    }
    data.update(overrides)
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(mode)
    return path


def token_file(path: Path, token: str = OPERATOR_TOKEN, mode: int = 0o600) -> Path:
    path.write_text(token, encoding="utf-8")
    path.chmod(mode)
    return path


def build(tmp_path: Path, *extra: str, secrets: Path | None = None) -> config.HarnessConfig:
    secrets = secrets or write_secrets(tmp_path / "agents.json")
    args = cli.build_parser().parse_args(
        ["--secrets", str(secrets), "--out", str(tmp_path / "out"), "--fake-model", *extra]
    )
    return cli.build_config(args)[0]


# ------------------------------------------------------------------ defaults (F-11)
def test_cadence_defaults_come_from_the_profile_and_match_lt2(tmp_path: Path) -> None:
    cfg = build(tmp_path)
    assert (cfg.probe_seconds, cfg.ind_wake_seconds, cfg.turn_timeout_seconds) == (
        15.0,
        180.0,
        100.0,
    )
    assert cfg.probe_seconds == profile.AB_PROBE_SECONDS
    assert cfg.ind_wake_seconds == profile.IND_WAKE_SECONDS
    assert cfg.turn_timeout_seconds == profile.TURN_TIMEOUT_SECONDS
    assert cfg.run_seconds == 60.0 * profile.RUN_MINUTES
    assert (cfg.cost_cap_usd, cfg.agent_cap_usd) == (2.0, 0.5)
    assert [a.label for a in cfg.agents] == ["ab-1", "ab-2", "ab-3", "ab-4", "ind-1"]
    assert cfg.mode == "fake" and cfg.control_agent == "ab-4"
    assert (
        cfg.llm_timeout_seconds == pytest.approx(90.0)
        and cfg.llm_timeout_seconds is not None
        and cfg.llm_timeout_seconds < cfg.turn_timeout_seconds
    )
    assert cfg.meta["profile"]["AB_PROBE_SECONDS"] == 15 and "git_commit" in cfg.meta
    assert cfg.ab_base_url == "http://127.0.0.1:8794"  # the live-test port, not the dev server's


def test_flags_override_the_defaults(tmp_path: Path) -> None:
    cfg = build(
        tmp_path,
        "--independent",
        "3",
        "--independent-wake-seconds",
        "60",
        "--ab-probe-seconds",
        "5",
        "--minutes",
        "5",
        "--cost-cap-usd",
        "1",
        "--agent-cap-usd",
        "0.4",
        "--mcp-tools",
        "whoami, publish_status",
    )
    assert [a.label for a in cfg.agents if a.kind == "independent"] == ["ind-1", "ind-2", "ind-3"]
    assert (cfg.ind_wake_seconds, cfg.probe_seconds, cfg.run_seconds) == (60.0, 5.0, 300.0)
    assert (cfg.cost_cap_usd, cfg.agent_cap_usd) == (1.0, 0.4)
    assert cfg.mcp_tools == frozenset({"whoami", "publish_status"})


def test_only_the_five_tools_are_declared_unless_the_sensitivity_flag_says_otherwise(
    tmp_path: Path,
) -> None:
    """T-217: the default declares the five allowed tools; `--declare-all-mcp-tools` is the
    reported sensitivity (the run-1 surface) and is recorded in run.json's meta."""
    default = build(tmp_path)
    assert default.declare_all_mcp_tools is False
    assert default.meta["declare_all_mcp_tools"] is False
    (tmp_path / "b").mkdir()
    flagged = build(tmp_path / "b", "--declare-all-mcp-tools")
    assert flagged.declare_all_mcp_tools is True
    assert flagged.meta["declare_all_mcp_tools"] is True
    assert "--declare-all-mcp-tools" in cli.build_parser().format_help()


def test_an_mcp_tools_list_that_would_declare_nothing_is_refused(tmp_path: Path) -> None:
    """CR-LT-42: `--mcp-tools` only narrows the five declared tools."""
    with pytest.raises(cli.UsageError, match="flag_status"):
        build(tmp_path, "--mcp-tools", "flag_status")
    with pytest.raises(cli.UsageError, match="names no AgentBoard tool"):
        build(tmp_path, "--mcp-tools", " , ")
    wide = build(tmp_path, "--mcp-tools", "flag_status", "--declare-all-mcp-tools")
    assert wide.mcp_tools == frozenset({"flag_status"})


def test_zero_minutes_and_zero_independent_agents_are_allowed(tmp_path: Path) -> None:
    cfg = build(tmp_path, "--minutes", "0", "--independent", "0")
    assert cfg.run_seconds == 0.0 and all(a.kind == "ab" for a in cfg.agents)


# ------------------------------------------------------------------ validation (F-15)
@pytest.mark.parametrize(
    "bad",
    [
        ["--cost-cap-usd", "nan"],
        ["--cost-cap-usd", "inf"],
        ["--cost-cap-usd", "-1"],
        ["--cost-cap-usd", "0"],
        ["--cost-cap-usd", "51"],
        ["--agent-cap-usd", "0"],
        ["--agent-cap-usd", "nan"],
        ["--independent-wake-seconds", "0"],
        ["--independent-wake-seconds", "-5"],
        ["--independent-wake-seconds", "nan"],
        ["--ab-probe-seconds", "-1"],
        ["--ab-probe-seconds", "inf"],
        ["--turn-timeout-seconds", "0"],
        ["--turn-timeout-seconds", "150"],  # not below the lease
        ["--minutes", "-1"],
        ["--minutes", "nan"],
        ["--independent", "-1"],
        ["--independent", "21"],
    ],
)
def test_bad_numbers_are_refused(
    tmp_path: Path, bad: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    secrets = write_secrets(tmp_path / "agents.json")
    code = cli.main(["--secrets", str(secrets), "--out", str(tmp_path / "o"), "--fake-model", *bad])
    assert code == 2 and capsys.readouterr().err.startswith("error:")
    assert not (tmp_path / "o").exists()


def test_a_high_cap_needs_an_explicit_override(tmp_path: Path) -> None:
    assert build(tmp_path, "--cost-cap-usd", "80", "--allow-high-cap").cost_cap_usd == 80.0


def test_an_existing_run_directory_is_not_reused(tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "harness.log").write_text("x")
    with pytest.raises(cli.UsageError, match="already holds a run"):
        build(tmp_path)


# ------------------------------------------------------------------ wrong-target guards (F-8)
def test_remote_urls_are_refused_unless_allowed(tmp_path: Path) -> None:
    with pytest.raises(cli.UsageError, match="--store-url is not loopback"):
        build(tmp_path, "--store-url", "http://example.com:8100")
    remote = write_secrets(tmp_path / "remote.json", base_url="http://agentboard.example.com")
    with pytest.raises(cli.UsageError, match="base_url in the secrets file is not loopback"):
        build(tmp_path, secrets=remote)
    cfg = build(
        tmp_path, "--allow-remote", "--store-url", "http://example.com:8100", secrets=remote
    )
    assert cfg.store_url == "http://example.com:8100"
    assert cfg.meta["allow_remote"] is True


def test_a_base_url_that_differs_from_the_secrets_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(cli.UsageError, match="differs from base_url"):
        build(tmp_path, "--base-url", "http://127.0.0.1:8000")
    assert (
        build(tmp_path, "--base-url", "http://127.0.0.1:8794/").ab_base_url
        == "http://127.0.0.1:8794"
    )


def test_a_loose_or_foreign_secrets_file_is_refused(tmp_path: Path) -> None:
    loose = write_secrets(tmp_path / "loose.json", mode=0o644)
    with pytest.raises(cli.UsageError, match="readable by group/others"):
        build(tmp_path, secrets=loose)
    with pytest.raises(cli.UsageError, match="cannot read"):
        build(tmp_path, secrets=tmp_path / "missing.json")


def test_a_secrets_file_owned_by_someone_else_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secrets = write_secrets(tmp_path / "agents.json")
    monkeypatch.setattr(os, "getuid", lambda: os.stat(secrets).st_uid + 1)
    with pytest.raises(cli.UsageError, match="not owned by you"):
        build(tmp_path, secrets=secrets)


def test_agents_must_be_named_ab_n_and_queues_must_cover_the_catalog(tmp_path: Path) -> None:
    bad_name = write_secrets(
        tmp_path / "n.json",
        agents=[{"label": "x", "agent_name": "default", "api_key": "k" * 12}],
    )
    with pytest.raises(cli.UsageError, match="named ab-N"):
        build(tmp_path, secrets=bad_name)
    with pytest.raises(cli.UsageError, match="no queue for product"):
        build(tmp_path, secrets=write_secrets(tmp_path / "q.json", queues={"other": "q"}))
    with pytest.raises(cli.UsageError, match="not a seed.py agents.json"):
        build(tmp_path, secrets=write_secrets(tmp_path / "e.json", agents=[]))


def test_the_operator_token_file_must_be_private_and_long(tmp_path: Path) -> None:
    cfg = build(tmp_path, "--store-operator-token-file", str(token_file(tmp_path / "tok")))
    assert cfg.operator_token == OPERATOR_TOKEN and OPERATOR_TOKEN in cfg.secrets  # redacted
    with pytest.raises(cli.UsageError, match="readable by group/others"):
        build(tmp_path, "--store-operator-token-file", str(token_file(tmp_path / "t2", mode=0o644)))
    with pytest.raises(cli.UsageError, match="shorter than"):
        build(tmp_path, "--store-operator-token-file", str(token_file(tmp_path / "t3", "short")))


GEMINI_KEY = "AIzaSyTestKeyForTheCliTests0123456789"


def test_the_api_key_is_redacted_but_never_stored_in_the_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_KEY)
    cfg = build(tmp_path)
    assert GEMINI_KEY in cfg.secrets  # for redaction only
    assert GEMINI_KEY not in json.dumps(cfg.meta)


# ------------------------------------------------------------------ real-run guards (F-23)
def run_main(tmp_path: Path, *extra: str) -> int:
    secrets = write_secrets(tmp_path / "agents.json")
    return cli.main(["--secrets", str(secrets), "--out", str(tmp_path / "o"), *extra])


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """No Gemini/Google/proxy variable of the developer's shell leaks into a test."""
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", *cli.FORBIDDEN_ENV, *cli.PROXY_ENV):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_a_real_run_needs_confirmation_naming_the_provider_and_the_cap(
    tmp_path: Path, clean_env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_main(tmp_path) == 2
    err = capsys.readouterr().err
    assert "--confirm-spend" in err and "Google Gemini" in err and "gemini-3.5-flash-lite" in err
    assert "$2" in err  # the global cap it is about to spend up to
    assert run_main(tmp_path, "--cost-cap-usd", "0.5") == 2 and "$0.5" in capsys.readouterr().err
    assert run_main(tmp_path, "--confirm-spend") == 2
    assert "GEMINI_API_KEY is not set" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_only_gemini_api_key_counts_and_a_differing_google_api_key_is_refused(
    tmp_path: Path, clean_env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clean_env.setenv("GOOGLE_API_KEY", GEMINI_KEY)  # only GOOGLE_API_KEY: not used
    assert run_main(tmp_path, "--confirm-spend") == 2
    assert "GEMINI_API_KEY is not set" in capsys.readouterr().err
    clean_env.setenv(
        "GEMINI_API_KEY", GEMINI_KEY + "x"
    )  # both set, different: GOOGLE wins in the SDK
    assert run_main(tmp_path, "--confirm-spend") == 2
    assert "GOOGLE_API_KEY is set to a different value" in capsys.readouterr().err
    assert GEMINI_KEY not in capsys.readouterr().err


@pytest.mark.parametrize("name", cli.FORBIDDEN_ENV)
def test_variables_that_reroute_the_key_or_switch_the_backend_are_refused(
    tmp_path: Path, clean_env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    clean_env.setenv("GEMINI_API_KEY", GEMINI_KEY)
    clean_env.setenv(name, "http://127.0.0.1:9999" if "URL" in name else "1")
    assert run_main(tmp_path, "--confirm-spend") == 2
    assert name in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


@pytest.mark.parametrize("name", ["HTTPS_PROXY", "http_proxy", "ALL_PROXY"])
def test_a_proxy_variable_is_refused_unless_allowed(
    tmp_path: Path, clean_env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    clean_env.setenv("GEMINI_API_KEY", GEMINI_KEY)
    clean_env.setenv(name, "http://proxy.example:3128")
    assert run_main(tmp_path, "--confirm-spend") == 2
    err = capsys.readouterr().err
    assert name in err and "--allow-proxy" in err
    cli._check_real_run(
        cli.build_parser().parse_args(["--secrets", "x", "--confirm-spend", "--allow-proxy"])
    )


def test_fake_mode_needs_no_key_and_ignores_the_guards(
    clean_env: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    clean_env.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    assert cli.main(["--secrets", str(tmp_path / "missing.json"), "--fake-model"]) == 2
    assert "cannot read" in capsys.readouterr().err  # past the key checks


def test_the_old_provider_flag_is_gone() -> None:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--secrets", "x", "--allow-anthropic-base-url"])
    args = cli.build_parser().parse_args(["--secrets", "x", "--allow-proxy", "--schema-fallback"])
    assert args.allow_proxy and args.schema_fallback


def test_a_missing_sdk_gets_the_uv_group_hint(
    tmp_path: Path, clean_env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clean_env.setenv("GEMINI_API_KEY", GEMINI_KEY)
    clean_env.setitem(sys.modules, "google.genai", None)  # `import google.genai` -> ImportError
    assert run_main(tmp_path, "--confirm-spend") == 2
    assert "uv run --project examples/live_test" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("reason", "code"),
    [
        ("completed", 0),
        ("killed", 130),
        ("cost_cap", 1),
        ("llm_error", 1),
        ("errors", 1),
        ("preflight_failed", 1),
        ("no_model_calls", 1),
    ],
)
def test_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: str, code: int
) -> None:
    async def fake_run(cfg: config.HarnessConfig, *_a: Any, **_k: Any) -> RunResult:
        return RunResult(reason, 1, 0.0, cfg.out_dir, None)  # type: ignore[arg-type]

    monkeypatch.setattr(cli, "run_harness", fake_run)
    assert run_main(tmp_path, "--fake-model") == code


def test_an_unexpected_exception_prints_a_redacted_one_liner_not_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(_argv: Any) -> int:
        raise RuntimeError(
            f"upstream: bad key {GEMINI_KEY} and AIzaTruncatedKeyValue12345678\nforged: line"
        )

    monkeypatch.setattr(cli, "_run", boom)
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_KEY)
    assert cli.main(["--secrets", "x"]) == 1
    err = capsys.readouterr().err
    assert "RuntimeError" in err and GEMINI_KEY not in err and "AIzaTruncated" not in err
    assert "Traceback" not in err and err.count("\n") == 1  # one line; the newline is escaped


# ------------------------------------------------------------------ N AgentBoard agents (T-224)
def build_n(tmp_path: Path, n: int, *extra: str) -> config.HarnessConfig:
    return build(tmp_path, *extra, secrets=write_secrets(tmp_path / "agents.json", n=n))


@pytest.mark.parametrize(("n", "control"), [(4, "ab-4"), (10, "ab-10"), (2, "ab-2"), (1, None)])
def test_control_agent_defaults_to_the_highest_numbered_agent(
    tmp_path: Path, n: int, control: str | None
) -> None:
    cfg = build_n(tmp_path, n)
    assert cfg.control_agent == control
    assert cfg.meta["control_agent"] == control and cfg.meta["ab_agents"] == n
    assert len(cfg.ab_agents) == n


def test_control_agent_none_and_explicit_label_and_unknown_label(tmp_path: Path) -> None:
    assert build_n(tmp_path, 10, "--control-agent", "none").control_agent is None
    (tmp_path / "b").mkdir()
    explicit = build_n(tmp_path / "b", 10, "--control-agent", "ab-3")
    assert explicit.control_agent == "ab-3" and explicit.meta["control_agent"] == "ab-3"
    (tmp_path / "c").mkdir()
    with pytest.raises(cli.UsageError, match="--control-agent 'ab-11'"):
        build_n(tmp_path / "c", 10, "--control-agent", "ab-11")
    with pytest.raises(cli.UsageError, match="--control-agent 'ind-1'"):
        build_n(tmp_path / "c", 10, "--control-agent", "ind-1")  # not an AgentBoard agent
    assert "--control-agent" in cli.build_parser().format_help()


def test_agents_flag_must_match_the_secrets_file(tmp_path: Path) -> None:
    assert len(build_n(tmp_path, 10, "--agents", "10").ab_agents) == 10
    (tmp_path / "b").mkdir()
    with pytest.raises(cli.UsageError, match=r"agents.json has 4 agents, --agents says 10.*seed"):
        build(tmp_path / "b", "--agents", "10")
    (tmp_path / "c").mkdir()
    with pytest.raises(cli.UsageError, match="has 10 agents, --agents says 4"):
        build_n(tmp_path / "c", 10, "--agents", "4")


def test_secrets_labels_must_be_contiguous_and_at_most_twelve(tmp_path: Path) -> None:
    assert len(build_n(tmp_path, 12).ab_agents) == profile.MAX_AB_AGENTS == 12
    (tmp_path / "b").mkdir()
    with pytest.raises(cli.UsageError, match=r"ab-1\.\.ab-M in order with M <= 12"):
        build_n(tmp_path / "b", 13)
    (tmp_path / "c").mkdir()
    gap = write_secrets(tmp_path / "gap.json", n=4)
    data = json.loads(gap.read_text())
    del data["agents"][1]  # ab-1, ab-3, ab-4
    gap.write_text(json.dumps(data))
    with pytest.raises(cli.UsageError, match="in order"):
        build(tmp_path / "c", secrets=gap)


def test_run_json_meta_carries_the_consensus_profile(tmp_path: Path) -> None:
    cfg = build_n(tmp_path, 10)
    p = cfg.meta["profile"]
    assert (p["CONSENSUS_MAX_VALIDATORS"], p["CONSENSUS_QUORUM_PCT"], p["MAX_AB_AGENTS"]) == (
        10,
        50,
        12,
    )

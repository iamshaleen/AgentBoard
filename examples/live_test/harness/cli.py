"""`python -m examples.live_test.harness`: argument parsing, guards and wiring.

Every guard here protects either the owner's money (caps, `--confirm-spend`, bounded numbers) or
the wrong-target risk (a real AgentBoard or a remote host receiving the test's keys): loopback
only unless `--allow-remote`, the secrets file must be 0600 and the user's own, no environment
proxies, no Gemini base-URL / Vertex / enterprise variables (they would reroute the key).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import (
    AGENT_CAP_FRACTION,
    ALLOWED_MCP_TOOLS,
    API_KEY_ENV,
    DEFAULT_AGENT_CAP_USD,
    DEFAULT_COST_CAP_USD,
    DEFAULT_MAX_CONCURRENT_LLM_CALLS,
    DEFAULT_MIN_LLM_CALL_SPACING_MS,
    DEFAULT_START_STAGGER_SECONDS,
    LLM_TIMEOUT_FRACTION,
    MAX_CONCURRENT_LLM_CALLS_LIMIT,
    MAX_COST_CAP_USD,
    MAX_INDEPENDENT_AGENTS,
    MAX_START_STAGGER_SECONDS,
    MODEL_ID,
    AgentSpec,
    HarnessConfig,
    Mode,
    ProductSpec,
)
from .evidence import projected_cost_usd
from .llm import FakeLLM, GeminiLLM, LLMClient
from .loop import KILLED_EXIT_CODE, RunResult, run_harness
from .recorder import Redactor, safe_exc

RUNS_DIR = Path(__file__).resolve().parent.parent / "runs"
MIN_OPERATOR_TOKEN_LENGTH = 32
MAX_SPACING_MS = 60_000
_PROFILE_NAMES = (
    "CHECK_INTERVAL_SECONDS",
    "LEASE_SECONDS",
    "ROTATION_TICK_SECONDS",
    "AB_PROBE_SECONDS",
    "IND_WAKE_SECONDS",
    "TURN_TIMEOUT_SECONDS",
    "RUN_MINUTES",
    "SMOKE_MINUTES",
    "P95_TURN_SECONDS",
    "CLOCK_SKEW_SECONDS",
    "VERIFICATION_RECHECK_SECONDS",
    "NEWCOMER_MAX_MISSES",
    "QUARANTINE_BASE_SECONDS",
    "QUARANTINE_MAX_SECONDS",
    "SERVER_PORT",
    "MAX_AB_AGENTS",
    "CONSENSUS_QUORUM_PCT",
    "CONSENSUS_MAX_VALIDATORS",
    "CONSENSUS_MIN_AGREE",
    "CONSENSUS_STEP_SECONDS",
)


class UsageError(Exception):
    pass


def _profile() -> Any:
    from examples.live_test import profile

    return profile


def build_parser() -> argparse.ArgumentParser:
    profile = _profile()
    p = argparse.ArgumentParser(
        prog="python -m examples.live_test.harness",
        description=f"AgentBoard live-test harness: AgentBoard agents + independent agents, "
        f"all on {MODEL_ID}.",
    )
    p.add_argument("--secrets", type=Path, required=True, help="agents.json written by seed.py")
    p.add_argument("--store-url", help="store base URL (default: store_url from the secrets file)")
    p.add_argument(
        "--base-url",
        help="AgentBoard URL; must equal base_url of the secrets file (default: that value)",
    )
    p.add_argument("--out", type=Path, help="run directory (default: runs/<UTC timestamp>/)")
    p.add_argument(
        "--agents",
        type=int,
        help="expected number of AgentBoard agents: must equal the agents in the secrets file "
        "(seed.py --agents N makes them; default: whatever the file holds, at most "
        f"{profile.MAX_AB_AGENTS})",
    )
    p.add_argument(
        "--control-agent",
        default="last",
        metavar="last|none|ab-K",
        help="the AgentBoard agent that also runs a model status read every "
        "--independent-wake-seconds (the always-LLM control): the highest-numbered one "
        "(default; none when there is only one), none, or an explicit label",
    )
    p.add_argument(
        "--independent",
        type=int,
        default=1,
        help=f"independent agents, 0-{MAX_INDEPENDENT_AGENTS} (default 1)",
    )
    p.add_argument(
        "--minutes",
        type=float,
        help=f"run length (default profile.RUN_MINUTES = {profile.RUN_MINUTES}; smoke: "
        f"{profile.SMOKE_MINUTES})",
    )
    p.add_argument(
        "--independent-wake-seconds",
        type=float,
        default=float(profile.IND_WAKE_SECONDS),
        help="model-turn cadence of the independent agents and of the control agent's status reads "
        f"(default profile.IND_WAKE_SECONDS = {profile.IND_WAKE_SECONDS})",
    )
    p.add_argument(
        "--ab-probe-seconds",
        type=float,
        default=float(profile.AB_PROBE_SECONDS),
        help="AgentBoard agents' code probe cadence "
        f"(default profile.AB_PROBE_SECONDS = {profile.AB_PROBE_SECONDS})",
    )
    p.add_argument(
        "--start-stagger-seconds",
        type=float,
        default=DEFAULT_START_STAGGER_SECONDS,
        help="spread the agents' FIRST model wakes evenly over this window (ab-1 at 0 ... the "
        "independent agent last); held AgentBoard turns are never delayed by it "
        f"(default {DEFAULT_START_STAGGER_SECONDS:g})",
    )
    p.add_argument(
        "--max-concurrent-llm-calls",
        type=int,
        default=DEFAULT_MAX_CONCURRENT_LLM_CALLS,
        help="at most this many model calls in flight, all agents together: the STARTING limit of "
        "the adaptive pacing (halved on a 429, +1 per 60 s without one, up to this value) "
        f"(default {DEFAULT_MAX_CONCURRENT_LLM_CALLS})",
    )
    p.add_argument(
        "--min-llm-call-spacing-ms",
        type=int,
        default=DEFAULT_MIN_LLM_CALL_SPACING_MS,
        help="minimum time between two model call starts, all agents together "
        f"(default {DEFAULT_MIN_LLM_CALL_SPACING_MS})",
    )
    p.add_argument(
        "--turn-timeout-seconds",
        type=float,
        default=float(profile.TURN_TIMEOUT_SECONDS),
        help="abort a model turn after this much WORKING time: model + tool time, not the wait "
        f"at the pacer (default {profile.TURN_TIMEOUT_SECONDS})",
    )
    p.add_argument(
        "--cost-cap-usd",
        type=float,
        default=DEFAULT_COST_CAP_USD,
        help=f"stop cleanly at this estimated cost (default {DEFAULT_COST_CAP_USD}; "
        f"at most {MAX_COST_CAP_USD:g} without --allow-high-cap)",
    )
    p.add_argument(
        "--agent-cap-usd",
        type=float,
        default=None,
        help="runaway sub-cap per agent (default: min("
        f"{DEFAULT_AGENT_CAP_USD}, global cap x {AGENT_CAP_FRACTION:g}), so a $0.50 smoke "
        "gets $0.25 per agent)",
    )
    p.add_argument(
        "--store-operator-token-file",
        type=Path,
        help="store operator token file (0600): arms the store schedule at t0 "
        "(POST /operator/run/start)",
    )
    p.add_argument(
        "--mcp-tools",
        help="comma-separated allowlist that NARROWS the AgentBoard MCP tools shown to the model "
        "(a reported sensitivity only; default: the five allowed tools)",
    )
    p.add_argument(
        "--declare-all-mcp-tools",
        action="store_true",
        help="show the model the server's whole MCP tool list (17 tools, the run-1 surface; a "
        "reported sensitivity only). The tools outside the allowed five are still refused if "
        "called; by default only the five allowed tools are declared",
    )
    p.add_argument(
        "--fake-model",
        action="store_true",
        help=f"deterministic fake LLM: no Gemini API call, {API_KEY_ENV} not needed",
    )
    p.add_argument(
        "--confirm-spend",
        action="store_true",
        help="required for a real run: acknowledges that it spends Google Gemini API money",
    )
    p.add_argument("--allow-remote", action="store_true", help="allow non-loopback URLs")
    p.add_argument(
        "--allow-mutating-tools",
        action="store_true",
        help="let the model use the state-changing AgentBoard tools (deactivate_agent, "
        "leave_queue, set_webhook, ...) and declare them; by default they are neither declared "
        "nor allowed (sensitivity runs only)",
    )
    p.add_argument(
        "--allow-high-cap", action="store_true", help=f"allow a cap above ${MAX_COST_CAP_USD:g}"
    )
    p.add_argument(
        "--allow-proxy",
        action="store_true",
        help="allow a real run while HTTP_PROXY / HTTPS_PROXY / ALL_PROXY is set (the harness's "
        "own clients ignore environment proxies; this only acknowledges the variable)",
    )
    p.add_argument(
        "--schema-fallback",
        action="store_true",
        help="send simplified tool schemas (inline $defs, no title/default) instead of the MCP "
        "inputSchema verbatim - only if the API rejected the verbatim ones in the smoke",
    )
    return p


# ------------------------------------------------------------------------------- validation
def _positive(name: str, value: float) -> float:
    if not math.isfinite(value) or value <= 0:
        raise UsageError(f"{name} must be a finite number > 0 (got {value})")
    return value


def is_loopback(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"} or host.endswith(".localhost")


def _require_private_file(path: Path, what: str) -> None:
    try:
        info = path.stat()
    except OSError as exc:
        raise UsageError(f"cannot read {what} {path}: {type(exc).__name__}") from None
    if info.st_mode & 0o077:
        raise UsageError(f"{what} {path} is readable by group/others: chmod 600 it")
    if info.st_uid != os.getuid():
        raise UsageError(f"{what} {path} is not owned by you")


def load_secrets(path: Path, *, allow_remote: bool = False) -> dict[str, Any]:
    _require_private_file(path, "secrets file")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UsageError(f"cannot read secrets file {path}: {type(exc).__name__}") from None
    if not isinstance(data, dict) or not data.get("agents") or not data.get("queues"):
        raise UsageError(f"{path} is not a seed.py agents.json (needs 'agents' and 'queues')")
    for entry in data["agents"]:
        if not str(entry.get("agent_name", "")).startswith("ab-"):
            raise UsageError("every agent in the secrets file must be named ab-N")
    max_agents = _profile().MAX_AB_AGENTS
    labels = [str(entry.get("label", "")) for entry in data["agents"]]
    if len(labels) > max_agents or labels != [f"ab-{i}" for i in range(1, len(labels) + 1)]:
        raise UsageError(
            f"the secrets file must hold agents ab-1..ab-M in order with M <= {max_agents} "
            f"(found {labels}); re-seed with seed --agents N --reset"
        )
    for key in ("base_url", "store_url"):
        if not allow_remote and not is_loopback(str(data.get(key, ""))):
            raise UsageError(f"{key} in the secrets file is not loopback (use --allow-remote)")
    return {str(k): v for k, v in data.items()}


def load_operator_token(path: Path) -> str:
    _require_private_file(path, "operator token file")
    token = path.read_text(encoding="utf-8").strip()
    if len(token) < MIN_OPERATOR_TOKEN_LENGTH:
        raise UsageError(f"operator token is shorter than {MIN_OPERATOR_TOKEN_LENGTH} characters")
    return token


def load_products() -> list[ProductSpec]:
    from examples.live_test.store.catalog import PRODUCTS

    return [ProductSpec(p.slug, p.name, p.currency, p.target_price_minor) for p in PRODUCTS]


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            cwd=Path(__file__).resolve().parent,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _control_agent(choice: str, labels: list[str]) -> str | None:
    """`--control-agent last|none|ab-K` -> the label (D-224c); `last` of a single agent is none."""
    if choice == "none":
        return None
    if choice == "last":
        return labels[-1] if len(labels) > 1 else None
    if choice not in labels:
        raise UsageError(f"--control-agent {choice!r} is not one of {labels} (or last / none)")
    return choice


def _agent_count_and_control(
    args: argparse.Namespace, entries: list[Any]
) -> tuple[int, str | None]:
    """The AgentBoard agents of the secrets file: checks `--agents`, derives the control agent."""
    count = len(entries)
    if args.agents is not None and args.agents != count:
        raise UsageError(
            f"agents.json has {count} agents, --agents says {args.agents}; "
            f"re-seed with seed --agents {args.agents}"
        )
    return count, _control_agent(str(args.control_agent), [str(e["label"]) for e in entries])


def _normal(url: str) -> str:
    return url.rstrip("/")


def _validate_pacing(args: argparse.Namespace) -> float:
    """Checks the pacing flags (T-212); returns the start-stagger window."""
    stagger = float(args.start_stagger_seconds)
    if not math.isfinite(stagger) or not 0 <= stagger <= MAX_START_STAGGER_SECONDS:
        raise UsageError(
            f"--start-stagger-seconds must be between 0 and {MAX_START_STAGGER_SECONDS:g}"
        )
    if not 1 <= args.max_concurrent_llm_calls <= MAX_CONCURRENT_LLM_CALLS_LIMIT:
        raise UsageError(
            f"--max-concurrent-llm-calls must be between 1 and {MAX_CONCURRENT_LLM_CALLS_LIMIT}"
        )
    if not 0 <= args.min_llm_call_spacing_ms <= MAX_SPACING_MS:
        raise UsageError(f"--min-llm-call-spacing-ms must be between 0 and {MAX_SPACING_MS}")
    return stagger


def _parse_mcp_tools(args: argparse.Namespace) -> frozenset[str] | None:
    """`--mcp-tools`: only NARROWS the declared tools (CR-LT-42)."""
    if not args.mcp_tools:
        return None
    allow = frozenset(n.strip() for n in args.mcp_tools.split(",") if n.strip())
    widened = args.declare_all_mcp_tools or args.allow_mutating_tools
    outside = sorted(allow - ALLOWED_MCP_TOOLS) if not widened else []
    if outside:
        raise UsageError(
            f"--mcp-tools only narrows the five declared AgentBoard tools; {outside} would "
            "not be declared (add --declare-all-mcp-tools to widen the set)"
        )
    if not allow:
        raise UsageError("--mcp-tools names no AgentBoard tool, so none would be declared")
    return allow


def build_config(args: argparse.Namespace) -> tuple[HarnessConfig, list[str]]:
    """Returns the config and the secrets to redact (never printed)."""
    profile = _profile()
    secrets_file = load_secrets(args.secrets, allow_remote=args.allow_remote)
    products = load_products()
    queues = {str(k): str(v) for k, v in dict(secrets_file["queues"]).items()}
    missing = [p.slug for p in products if p.slug not in queues]
    if missing:
        raise UsageError(f"secrets file has no queue for product(s): {missing}")
    base_url = str(secrets_file["base_url"])
    if args.base_url and _normal(args.base_url) != _normal(base_url):
        raise UsageError(
            "--base-url differs from base_url in the secrets file: refusing to send "
            "the agents' keys to a different server"
        )
    store_url = args.store_url or str(secrets_file["store_url"])
    if not args.allow_remote and not is_loopback(store_url):
        raise UsageError("--store-url is not loopback (use --allow-remote)")

    n_ab, control = _agent_count_and_control(args, secrets_file["agents"])
    if not 0 <= args.independent <= MAX_INDEPENDENT_AGENTS:
        raise UsageError(f"--independent must be between 0 and {MAX_INDEPENDENT_AGENTS}")
    minutes = float(profile.RUN_MINUTES) if args.minutes is None else float(args.minutes)
    if not math.isfinite(minutes) or minutes < 0:
        raise UsageError("--minutes must be a finite number >= 0")
    ind_wake = _positive("--independent-wake-seconds", args.independent_wake_seconds)
    probe = _positive("--ab-probe-seconds", args.ab_probe_seconds)
    timeout = _positive("--turn-timeout-seconds", args.turn_timeout_seconds)
    if timeout >= float(profile.LEASE_SECONDS):
        raise UsageError(
            f"--turn-timeout-seconds must stay below the lease ({profile.LEASE_SECONDS}s)"
        )
    stagger = _validate_pacing(args)
    cap = _positive("--cost-cap-usd", args.cost_cap_usd)
    if cap > MAX_COST_CAP_USD and not args.allow_high_cap:
        raise UsageError(f"--cost-cap-usd above ${MAX_COST_CAP_USD:g} needs --allow-high-cap")
    agent_cap = (
        _positive("--agent-cap-usd", args.agent_cap_usd)
        if args.agent_cap_usd is not None
        else min(DEFAULT_AGENT_CAP_USD, cap * AGENT_CAP_FRACTION)
    )

    agents: list[AgentSpec] = []
    secrets: list[str] = []
    for entry in secrets_file["agents"]:
        agents.append(
            AgentSpec(
                label=str(entry["label"]),
                kind="ab",
                api_key=str(entry["api_key"]),
                agent_name=str(entry["agent_name"]),
            )
        )
        secrets.append(str(entry["api_key"]))
    agents.extend(
        AgentSpec(label=f"ind-{i}", kind="independent") for i in range(1, args.independent + 1)
    )
    token: str | None = None
    if args.store_operator_token_file is not None:
        token = load_operator_token(args.store_operator_token_file)
        secrets.append(token)
    allow = _parse_mcp_tools(args)
    out = args.out or RUNS_DIR / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    if (out / "harness.log").exists():
        raise UsageError(f"{out} already holds a run; pass a fresh --out directory")
    env_key = os.environ.get(API_KEY_ENV)
    if env_key:
        secrets.append(env_key)  # redaction only; the value is never stored or printed
    mode: Mode = "fake" if args.fake_model else "real"
    cfg = HarnessConfig(
        out_dir=out,
        ab_base_url=_normal(base_url),
        store_url=_normal(store_url),
        agents=agents,
        products=products,
        queues=queues,
        probe_seconds=probe,
        ind_wake_seconds=ind_wake,
        turn_timeout_seconds=timeout,
        run_seconds=60.0 * minutes,
        cost_cap_usd=cap,
        agent_cap_usd=agent_cap,
        mode=mode,
        control_agent=control,
        mcp_tools=allow,
        declare_all_mcp_tools=bool(args.declare_all_mcp_tools),
        start_stagger_seconds=stagger,
        max_concurrent_llm_calls=int(args.max_concurrent_llm_calls),
        min_llm_call_spacing_ms=int(args.min_llm_call_spacing_ms),
        schema_fallback=bool(args.schema_fallback),
        allow_mutating_tools=bool(args.allow_mutating_tools),
        deaf_after_seconds=float(profile.LEASE_SECONDS),
        operator_token=token,
        llm_timeout_seconds=timeout * LLM_TIMEOUT_FRACTION,
        secrets=secrets,
        meta={
            "git_commit": _git("rev-parse", "HEAD"),
            "git_dirty": bool(_git("status", "--porcelain")),
            "profile": {n: getattr(profile, n) for n in _PROFILE_NAMES if hasattr(profile, n)},
            "ab_agents": n_ab,
            "control_agent": control,
            "allow_remote": bool(args.allow_remote),
            "allow_mutating_tools": bool(args.allow_mutating_tools),
            "declare_all_mcp_tools": bool(args.declare_all_mcp_tools),
        },
    )
    return cfg, secrets


def _make_llm(cfg: HarnessConfig, args: argparse.Namespace) -> LLMClient:
    if args.fake_model:
        return FakeLLM(cfg.products)
    try:
        return GeminiLLM(
            timeout_seconds=cfg.llm_timeout_seconds or cfg.turn_timeout_seconds,
            schema_fallback=cfg.schema_fallback,
        )
    except ImportError:
        raise UsageError(
            "the google-genai SDK is not installed: run from the repository root with "
            "`uv run --project examples/live_test ...` "
            "(`uv sync --frozen --project examples/live_test`)"
        ) from None


#: Environment variables that would reroute the Gemini key or switch the SDK to another backend
#: (verified in the installed `google.genai` source: `_api_client.py`, `client.py`): refused.
FORBIDDEN_ENV: tuple[str, ...] = (
    "GOOGLE_GEMINI_BASE_URL",
    "GOOGLE_VERTEX_BASE_URL",
    "GOOGLE_GENAI_USE_VERTEXAI",
    "GOOGLE_GENAI_USE_ENTERPRISE",
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_LOCATION",
    # test/replay modes of the SDK: they answer from files instead of the API
    "GOOGLE_GENAI_CLIENT_MODE",
    "GOOGLE_GENAI_REPLAYS_DIRECTORY",
    "GOOGLE_GENAI_REPLAY_ID",
    # read by the SDK's other clients (`google/genai/_gaos`): debug logging would bypass the
    # redactor, the others would swap credentials or headers (SEC-LT-18)
    "GOOGLE_GENAI_DEBUG",
    "GOOGLE_GENAI_API_KEY",
    "GOOGLE_GENAI_ACCESS_TOKEN",
    "GOOGLE_GENAI_DEFAULT_HEADERS",
)
PROXY_ENV: tuple[str, ...] = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)


def _check_real_run(args: argparse.Namespace) -> None:
    if args.fake_model:
        return
    if not args.confirm_spend:
        raise UsageError(
            f"a real run spends Google Gemini API money ({MODEL_ID}; global cap "
            f"${args.cost_cap_usd:g}): add --confirm-spend (or use --fake-model for a free run)"
        )
    key = os.environ.get(API_KEY_ENV)
    if not key:
        raise UsageError(f"{API_KEY_ENV} is not set in the environment")
    other = os.environ.get("GOOGLE_API_KEY")
    if other is not None and other != key:
        raise UsageError(
            "GOOGLE_API_KEY is set to a different value and would win over "
            f"{API_KEY_ENV}: unset it"
        )
    forbidden = [name for name in FORBIDDEN_ENV if os.environ.get(name)]
    if forbidden:
        raise UsageError(
            f"{', '.join(forbidden)} is set: the key could be sent to another endpoint or the "
            "SDK switched to another backend (unset it)"
        )
    proxies = [name for name in PROXY_ENV if os.environ.get(name)]
    if proxies and not args.allow_proxy:
        raise UsageError(
            f"{', '.join(proxies)} is set: unset it, or pass --allow-proxy "
            "(the harness's own clients ignore environment proxies)"
        )


async def _main(cfg: HarnessConfig, shared: LLMClient) -> RunResult:
    try:
        return await run_harness(cfg, lambda _spec: shared, install_signal_handlers=True, echo=True)
    finally:
        close = getattr(shared, "aclose", None)
        if close is not None:
            await close()


def _run(argv: Sequence[str] | None) -> int:
    os.umask(0o077)
    args = build_parser().parse_args(argv)
    try:
        _check_real_run(args)
        cfg, _ = build_config(args)
        shared = _make_llm(cfg, args)
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        f"{'FAKE-MODEL' if args.fake_model else 'REAL'} run: model={MODEL_ID} "
        f"agents={len(cfg.agents)} probe={cfg.probe_seconds:g}s "
        f"ind_wake={cfg.ind_wake_seconds:g}s run={cfg.run_seconds / 60:g}min "
        f"cost_cap=${cfg.cost_cap_usd:.2f} agent_cap=${cfg.agent_cap_usd:.2f} "
        f"projected~${projected_cost_usd(cfg):.2f} out={cfg.out_dir}",
        file=sys.stderr,
    )
    result = asyncio.run(_main(cfg, shared))
    print(
        f"done: {result.reason}, ${result.cost_usd:.4f} estimated; see {cfg.out_dir}/summary.md",
        file=sys.stderr,
    )
    if result.reason == "killed":
        return KILLED_EXIT_CODE
    return 0 if result.reason == "completed" else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Top-level handler: an unexpected exception prints its type and a redacted, escaped
    message (never a raw traceback, which could carry a key)."""
    try:
        return _run(argv)
    except KeyboardInterrupt:
        return KILLED_EXIT_CODE
    except Exception as exc:
        known = [os.environ.get(API_KEY_ENV, "")]
        print(f"error: {Redactor(known)(safe_exc(exc))}", file=sys.stderr)
        return 1

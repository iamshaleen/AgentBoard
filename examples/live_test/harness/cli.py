"""`python -m examples.live_test.harness`: argument parsing and wiring (no logic of its own)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from .config import DEFAULT_COST_CAP_USD, MODEL_ID, AgentSpec, HarnessConfig, ProductSpec
from .llm import AnthropicLLM, FakeLLM, LLMClient
from .loop import run_harness

RUNS_DIR = Path(__file__).resolve().parent.parent / "runs"
KILLED_EXIT_CODE = 130


class UsageError(Exception):
    pass


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m examples.live_test.harness",
        description=f"AgentBoard live-test harness: AgentBoard agents + independent agents, "
        f"all on {MODEL_ID}.",
    )
    p.add_argument("--secrets", type=Path, required=True, help="agents.json written by seed.py")
    p.add_argument("--store-url", help="store base URL (default: store_url from the secrets file)")
    p.add_argument("--base-url", help="AgentBoard URL (default: base_url from the secrets file)")
    p.add_argument("--out", type=Path, help="run directory (default: runs/<UTC timestamp>/)")
    p.add_argument("--independent", type=int, default=1, help="independent agents (default 1)")
    p.add_argument("--minutes", type=float, help="run length (default profile.RUN_MINUTES)")
    p.add_argument("--wake-seconds", type=float, help="override profile.WAKE_SECONDS")
    p.add_argument(
        "--turn-timeout-seconds", type=float, help="override profile.TURN_TIMEOUT_SECONDS"
    )
    p.add_argument(
        "--cost-cap-usd",
        type=float,
        default=DEFAULT_COST_CAP_USD,
        help=f"stop cleanly at this estimated cost (default {DEFAULT_COST_CAP_USD})",
    )
    p.add_argument(
        "--fake-model",
        action="store_true",
        help="deterministic fake LLM: no Anthropic API call, ANTHROPIC_API_KEY not needed",
    )
    p.add_argument(
        "--confirm-spend",
        action="store_true",
        help="required for a real run: acknowledges that it spends Anthropic API money",
    )
    return p


def load_secrets(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UsageError(f"cannot read secrets file {path}: {type(exc).__name__}") from None
    if not isinstance(data, dict) or not data.get("agents") or not data.get("queues"):
        raise UsageError(f"{path} is not a seed.py agents.json (needs 'agents' and 'queues')")
    return data


def load_products() -> list[ProductSpec]:
    from examples.live_test.store.catalog import PRODUCTS

    return [ProductSpec(p.slug, p.name, p.currency, p.target_price_minor) for p in PRODUCTS]


def build_config(args: argparse.Namespace) -> tuple[HarnessConfig, list[str]]:
    """Returns the config and the secrets to redact (never printed)."""
    from examples.live_test import profile

    secrets_file = load_secrets(args.secrets)
    products = load_products()
    queues = {str(k): str(v) for k, v in dict(secrets_file["queues"]).items()}  # type: ignore[call-overload]
    missing = [p.slug for p in products if p.slug not in queues]
    if missing:
        raise UsageError(f"secrets file has no queue for product(s): {missing}")
    agents: list[AgentSpec] = []
    secrets: list[str] = []
    for entry in secrets_file["agents"]:  # type: ignore[attr-defined]
        agents.append(
            AgentSpec(
                label=str(entry["label"]),
                kind="ab",
                api_key=str(entry["api_key"]),
                agent_name=str(entry["agent_name"]),
            )
        )
        secrets.append(str(entry["api_key"]))
    if args.independent < 0:
        raise UsageError("--independent must be >= 0")
    agents.extend(
        AgentSpec(label=f"ind-{i}", kind="independent") for i in range(1, args.independent + 1)
    )
    if args.cost_cap_usd <= 0:
        raise UsageError("--cost-cap-usd must be > 0")
    out = args.out or RUNS_DIR / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    if (out / "harness.log").exists():
        raise UsageError(f"{out} already holds a run; pass a fresh --out directory")
    env_key = os.environ.get("ANTHROPIC_API_KEY")
    if env_key:
        secrets.append(env_key)  # redaction only; the value is never stored or printed
    cfg = HarnessConfig(
        out_dir=out,
        ab_base_url=args.base_url or str(secrets_file["base_url"]),
        store_url=args.store_url or str(secrets_file["store_url"]),
        agents=agents,
        products=products,
        queues=queues,
        wake_seconds=args.wake_seconds or float(profile.WAKE_SECONDS),
        turn_timeout_seconds=args.turn_timeout_seconds or float(profile.TURN_TIMEOUT_SECONDS),
        run_seconds=60.0 * (args.minutes if args.minutes is not None else profile.RUN_MINUTES),
        cost_cap_usd=args.cost_cap_usd,
        secrets=secrets,
        notes={"fake_model": bool(args.fake_model)},
    )
    return cfg, secrets


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if not args.fake_model:
            if not args.confirm_spend:
                raise UsageError(
                    "a real run spends Anthropic API money: add --confirm-spend "
                    "(or use --fake-model for a free run)"
                )
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise UsageError("ANTHROPIC_API_KEY is not set in the environment")
        cfg, _ = build_config(args)
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    shared: LLMClient = FakeLLM(cfg.products) if args.fake_model else AnthropicLLM()
    print(
        f"{'FAKE-MODEL' if args.fake_model else 'REAL'} run: model={MODEL_ID} "
        f"agents={len(cfg.agents)} wake={cfg.wake_seconds:g}s run={cfg.run_seconds / 60:g}min "
        f"cost_cap=${cfg.cost_cap_usd:.2f} out={cfg.out_dir}",
        file=sys.stderr,
    )
    result = asyncio.run(
        run_harness(cfg, lambda _spec: shared, install_signal_handlers=True, echo=True)
    )
    print(
        f"done: {result.reason}, ${result.cost_usd:.4f} estimated; see {cfg.out_dir}/summary.md",
        file=sys.stderr,
    )
    return KILLED_EXIT_CODE if result.reason == "killed" else 0

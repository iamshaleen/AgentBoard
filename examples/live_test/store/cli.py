"""Command line entry point: `python -m examples.live_test.store`."""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from .app import DEFAULT_PAGE_WEIGHT_KB, StoreConfig, create_app
from .catalog import PRODUCTS
from .operator_auth import TokenFileError, is_loopback_host, load_or_create_token
from .schedule import ScheduleError, load_schedule

logger = logging.getLogger("livetest.store")

MAX_PAGE_WEIGHT_KB = 4096


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m examples.live_test.store",
        description="AgentBoard live-test store: two products, a loopback-only operator control.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="bind address (loopback only)")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument(
        "--operator-token-file",
        type=Path,
        required=True,
        help="file holding the operator bearer token (created with mode 0600 if missing)",
    )
    parser.add_argument(
        "--change-log", type=Path, required=True, help="JSONL file recording every change"
    )
    parser.add_argument(
        "--schedule",
        type=Path,
        default=None,
        help=(
            'JSON list of {"at_seconds", "slug", "price_minor"?, "stock_count"?} changes, e.g. '
            "examples/live_test/schedules/schedule-15min.json; offsets count from the "
            "POST /operator/run/start call, nothing runs before it"
        ),
    )
    parser.add_argument(
        "--page-weight-kb",
        type=int,
        default=DEFAULT_PAGE_WEIGHT_KB,
        help="target size of each product page in KiB (default %(default)s; 0 = minimal)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    os.umask(0o077)  # token file, change log: owner only (SEC-LT-8)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if args.host != "localhost" and not is_loopback_host(args.host):
        parser.error("--host must be a loopback address (127.0.0.1, ::1 or localhost)")
    if not 0 <= args.page_weight_kb <= MAX_PAGE_WEIGHT_KB:
        parser.error(f"--page-weight-kb must be between 0 and {MAX_PAGE_WEIGHT_KB}")
    try:
        token = load_or_create_token(args.operator_token_file)
        schedule = (
            load_schedule(args.schedule, {product.slug for product in PRODUCTS})
            if args.schedule
            else []
        )
    except (TokenFileError, ScheduleError) as exc:
        parser.error(str(exc))
    config = StoreConfig(
        operator_token=token,
        change_log=args.change_log,
        schedule=schedule,
        page_weight_kb=args.page_weight_kb,
    )
    app = create_app(config)
    logger.info(
        "store on http://%s:%s (operator token in %s, change log %s, %d scheduled changes, "
        "armed by POST /operator/run/start)",
        args.host,
        args.port,
        args.operator_token_file,
        args.change_log,
        len(schedule),
    )
    uvicorn.run(app, host=args.host, port=args.port, proxy_headers=False, log_level="info")
    return 0

"""Process entry point for Agents Collective (plan P1.9): `python -m agents_collective.main`.

One uvicorn worker, proxy headers not trusted here (trusted proxies are configured in the app,
plan section 4.13). `--host` and `--port` override the settings for this process only.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

import uvicorn

from agents_collective.config import CollectiveSettings, get_settings
from agents_collective.logging import configure_logging

APP_FACTORY = "agents_collective.app:create_app"


def build_uvicorn_config(settings: CollectiveSettings) -> uvicorn.Config:
    """uvicorn configuration for the app factory. `log_config=None`: logging is set up by
    `configure_logging`, not by uvicorn's default dictConfig."""
    return uvicorn.Config(
        APP_FACTORY,
        factory=True,
        host=settings.host,
        port=settings.port,
        workers=1,
        proxy_headers=False,
        log_config=None,
    )


def main(argv: Sequence[str] = ()) -> None:
    parser = argparse.ArgumentParser(prog="python -m agents_collective.main")
    parser.add_argument("--host", default=None, help="bind address (overrides settings)")
    parser.add_argument("--port", type=int, default=None, help="bind port (overrides settings)")
    args = parser.parse_args(list(argv))
    settings = get_settings()
    resolved = settings.model_copy(
        update={
            "host": args.host if args.host is not None else settings.host,
            "port": args.port if args.port is not None else settings.port,
        }
    )
    configure_logging(resolved.log_level)
    uvicorn.Server(build_uvicorn_config(resolved)).run()


if __name__ == "__main__":
    # The command-line arguments are passed on so that `--port` and `--host` take effect.
    main(sys.argv[1:])

"""Process entry point (DESIGN_ADDENDUM §7.2; SEC-3, CR-20, SEC-18).

Run with `uv run python -m agentboard.main` (builds the app exactly once via the uvicorn
app factory) or `uv run uvicorn agentboard.main:app --no-proxy-headers` (`main.app` is
built lazily on first access, so importing this module never constructs the app).

`build_uvicorn_config` is the single description of how the server is started:

* **`proxy_headers=False`** — uvicorn's own `ProxyHeadersMiddleware` would rewrite the
  client address from a spoofable `X-Forwarded-For` *before* the application's per-IP
  limits run (SEC-3). With it off, `Settings.trusted_proxy_cidrs`
  (`security.buckets.resolve_client_ip`) is the **single source of truth** for client
  IPs. A direct `uvicorn ...` launch **must** therefore pass `--no-proxy-headers`.
* `host` defaults to loopback (`HOST=127.0.0.1`); binding all interfaces is an explicit
  operator choice (`HOST=0.0.0.0`).
* One worker (the in-process rate limiter, rotation tick and webhook worker assume it),
  bounded concurrency and a short keep-alive (`UVICORN_LIMIT_CONCURRENCY`,
  `UVICORN_TIMEOUT_KEEP_ALIVE`), the `Date` header stays on (the console estimates clock
  skew from it) and the `Server` header is dropped.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from functools import lru_cache
from typing import TYPE_CHECKING

import uvicorn

from agentboard.config import Settings, get_settings

if TYPE_CHECKING:
    from fastapi import FastAPI

__all__ = ["STARTUP_FAILURE_EXIT_CODE", "build_uvicorn_config", "main"]

#: Import string of the app factory uvicorn calls (once) when the server starts.
APP_FACTORY = "agentboard.app:create_app"

#: Process exit code when the server could not start (same as `uvicorn.run()`).
STARTUP_FAILURE_EXIT_CODE = 3


def build_uvicorn_config(settings: Settings) -> uvicorn.Config:
    """The `uvicorn.Config` `main()` runs (see the module docstring for the rationale)."""
    return uvicorn.Config(
        APP_FACTORY,
        factory=True,
        host=settings.host,
        port=settings.port,
        workers=settings.uvicorn_workers,
        proxy_headers=False,
        limit_concurrency=settings.uvicorn_limit_concurrency,
        timeout_keep_alive=settings.uvicorn_timeout_keep_alive,
        log_level=settings.log_level.lower(),
        date_header=True,
        server_header=False,
    )


_USAGE_EPILOG = """\
This command takes no options: the server is configured entirely through environment
variables (or a `.env` file in the working directory), read at start-up.

  HOST / PORT            bind address (default 127.0.0.1:8000)
  DATABASE_URL           default sqlite+aiosqlite:///./agentboard.db
  ENV                    dev (default) or prod (turns on fail-fast configuration checks)
  WEBHOOK_SECRET_ENC_KEY Fernet key(s) that encrypt webhook signing secrets
  LOG_LEVEL              default INFO

Every setting is documented in .env.example; see README.md (Quickstart, Configuration).
Start it with:  uv run python -m agentboard.main
"""


def _parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        prog="python -m agentboard.main",
        description="Start the AgentBoard server (one process, loopback by default).",
        epilog=_USAGE_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


def main(argv: Sequence[str] = ()) -> None:
    """Start the server described by `build_uvicorn_config(get_settings())`.

    `argv` is only parsed to answer `--help` (exit 0, nothing started) and to reject unknown
    arguments (exit 2); the `python -m` entry point passes `sys.argv[1:]`.
    """
    _parser().parse_args(list(argv))
    server = uvicorn.Server(build_uvicorn_config(get_settings()))
    server.run()
    if not server.started:
        # Startup failed (for example T-130: the database schema drifted): uvicorn has logged why
        # and returned; `uvicorn.run()` would exit 3 here, so do the same, or a supervisor and
        # scripts would see a refused startup as success.
        raise SystemExit(STARTUP_FAILURE_EXIT_CODE)


@lru_cache
def _build_app() -> FastAPI:
    # Deferred so that importing this module never builds the app (CR-20).
    from agentboard.app import create_app

    return create_app()


def __getattr__(name: str) -> FastAPI:
    """`agentboard.main:app` compatibility, built lazily and exactly once (CR-20)."""
    if name == "app":
        return _build_app()
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)


if __name__ == "__main__":
    import sys

    main(sys.argv[1:])

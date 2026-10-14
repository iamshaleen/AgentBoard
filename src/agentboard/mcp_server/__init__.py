"""MCP transport (ARCHITECTURE §13): official `mcp` SDK, streamable HTTP, same app.

`mount(app)` is the fixed entry point `wiring.py` calls: it builds the server, registers
its `/mcp` route on the FastAPI app, and stores the server on `app.state.mcp_server` so
`wiring.lifespan` can run its session manager.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from mcp.server.fastmcp import FastMCP

from agentboard.mcp_server.server import CORE_TOOL_NAMES, TOOL_NAMES, build_server

__all__ = ["CORE_TOOL_NAMES", "TOOL_NAMES", "build_server", "mount"]


def mount(app: FastAPI) -> FastMCP[Any]:
    """Register the streamable-HTTP MCP endpoint at exactly `/mcp` on `app`.

    A plain route (rather than `app.mount("/mcp", ...)`) is used so that `POST /mcp`
    works without Starlette's trailing-slash redirect, which many MCP clients do not
    follow. The server's session manager must be running for the app's lifetime — that
    is done by `wiring.lifespan` (a mounted/added route never runs its own lifespan).
    """
    server = build_server(app)
    starlette_app = server.streamable_http_app()
    app.router.routes.append(starlette_app.routes[0])
    app.state.mcp_server = server
    return server

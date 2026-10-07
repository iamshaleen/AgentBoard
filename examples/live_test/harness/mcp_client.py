"""The AgentBoard MCP client (design S-1: MCP is the only model-facing path to AgentBoard).

One long-lived `mcp` SDK session per AgentBoard agent over streamable HTTP, with the agent's own
headers (`Authorization: Bearer <key>`, `X-AgentBoard-Agent: <name>`). The server runs stateless,
so the session is only a client-side convenience; each tool call is a self-contained POST.

What goes to the model is exactly what the server says: `tools/list` (names, descriptions, input
schemas), the `initialize` `instructions`, and the text of every tool result - nothing is
trimmed, renamed or wrapped here (CR-LT-5). The same connection is used by the code-side probes
(`whoami`, `get_latest_status`), which cost no tokens.

The SDK's transport is an anyio task group that must be exited by the task that entered it, while
a connection is used from many tasks (probe loop, turn tasks): a dedicated owner task enters and
exits the contexts, like `tests/api_harness.running_mcp` does for the server.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from .config import MCP_TIMEOUT_SECONDS


class McpError(Exception):
    """The MCP connection could not be opened or a call failed at the transport level."""


@dataclass(frozen=True, slots=True)
class McpResult:
    """One tool result as the server returned it: `text` is what the model is shown."""

    text: str
    structured: dict[str, Any] | None
    is_error: bool

    def json(self) -> dict[str, Any]:
        """The result as a dict (structured content, else the JSON text block, else empty)."""
        if self.structured is not None:
            return self.structured
        try:
            value = json.loads(self.text)
        except ValueError:
            return {}
        return value if isinstance(value, dict) else {}


class McpConnection:
    def __init__(
        self,
        url: str,
        *,
        headers: dict[str, str],
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = MCP_TIMEOUT_SECONDS,
    ) -> None:
        self._url = url
        self._headers = headers
        self._transport = transport
        self._timeout = timeout
        self._session: ClientSession | None = None
        self._owner: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()
        self._stop = asyncio.Event()
        self._error: BaseException | None = None
        self._closed = False
        self._reopen_lock = asyncio.Lock()
        #: How often a dead session was reopened (CR-LT-27).
        self.reopens = 0
        #: `tools/list` as the Anthropic API takes it (name, description, input_schema).
        self.tools: list[dict[str, Any]] = []
        self.instructions: str = ""

    async def start(self) -> None:
        await self._open()
        if self._session is None:
            error, self._error = self._error, None
            await self.aclose()
            raise McpError(f"cannot open the MCP session at {self._url}: {error!r}") from None

    async def _open(self) -> None:
        self._ready = asyncio.Event()
        self._stop = asyncio.Event()
        self._error = None
        self._owner = asyncio.create_task(self._run(), name="mcp-owner")
        await self._ready.wait()

    @property
    def alive(self) -> bool:
        return self._session is not None and self._owner is not None and not self._owner.done()

    async def _drop(self) -> None:
        owner, self._owner = self._owner, None
        if owner is not None:
            owner.cancel()
            await asyncio.gather(owner, return_exceptions=True)
        self._session = None

    async def _reopen(self) -> None:
        """The owner task ended (stream or transport died): start a fresh session. One attempt per
        call; the caller (a probe every 15 s) retries on the next one."""
        async with self._reopen_lock:
            if self.alive or self._closed:
                return
            await self._drop()
            await self._open()
            if self._session is not None:
                self.reopens += 1

    async def _run(self) -> None:
        try:
            async with (
                httpx.AsyncClient(
                    transport=self._transport,
                    headers=self._headers,
                    timeout=self._timeout,
                    trust_env=False,
                ) as http,
                streamable_http_client(self._url, http_client=http) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                init = await asyncio.wait_for(session.initialize(), timeout=self._timeout)
                listed = await asyncio.wait_for(session.list_tools(), timeout=self._timeout)
                self.instructions = init.instructions or ""
                self.tools = [
                    {
                        "name": tool.name,
                        "description": tool.description or "",
                        "input_schema": tool.inputSchema,
                    }
                    for tool in listed.tools
                ]
                self._session = session
                self._ready.set()
                await self._stop.wait()
        except Exception as exc:
            self._error = exc
        finally:
            self._session = None
            self._ready.set()

    async def call(self, name: str, arguments: dict[str, Any]) -> McpResult:
        if not self.alive and not self._closed:
            await self._reopen()
        session = self._session
        if session is None:
            raise McpError("the MCP session is not open")
        try:
            result = await asyncio.wait_for(
                session.call_tool(name, arguments), timeout=self._timeout
            )
        except (TimeoutError, httpx.HTTPError, OSError) as exc:
            if isinstance(exc, TimeoutError):
                # A call that timed out may have lost its stream (the SDK does not answer a request
                # whose POST failed at the transport): drop the session as a precaution, so the
                # next call opens a fresh one (CR-LT-27).
                await self._drop()
            raise McpError(f"{name}: {type(exc).__name__}") from None
        except Exception as exc:  # the SDK raises McpError subclasses for protocol failures
            raise McpError(f"{name}: {type(exc).__name__}: {exc}"[:300]) from None
        text = "\n".join(c.text for c in result.content if isinstance(c, TextContent))
        structured = result.structuredContent
        return McpResult(
            text=text,
            structured=dict(structured) if isinstance(structured, dict) else None,
            is_error=bool(result.isError),
        )

    async def aclose(self) -> None:
        self._closed = True
        self._stop.set()
        if self._owner is not None:
            owner, self._owner = self._owner, None
            try:
                await asyncio.wait_for(asyncio.shield(owner), timeout=self._timeout)
            except TimeoutError:
                owner.cancel()
                await asyncio.gather(owner, return_exceptions=True)
            except asyncio.CancelledError:
                owner.cancel()
                raise
            except Exception:  # noqa: S110 - closing is best effort
                pass

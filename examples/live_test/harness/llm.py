"""LLM clients behind one tiny interface: the real Anthropic client and a deterministic fake.

Conversations use the Anthropic Messages format (a list of `{"role", "content"}` dicts; tool
results are `tool_result` blocks in a user message). `LLMClient.create` makes exactly ONE model
call; the tool loop lives in `agent.py`, so the fake and the real client are interchangeable.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from .config import EFFORT, MAX_OUTPUT_TOKENS, MODEL_ID, STORE_PLATFORM, ProductSpec


@dataclass(frozen=True, slots=True)
class Usage:
    """The API `usage` fields the test records (all counts in tokens)."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass(slots=True)
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    usage: Usage
    stop_reason: str
    #: Appended verbatim to the conversation as the assistant turn (SDK blocks for the real
    #: client, so thinking blocks round-trip unchanged; plain dicts for the fake).
    assistant_content: list[Any] = field(default_factory=list)


class LLMClient(Protocol):
    async def create(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse: ...


# ------------------------------------------------------------------------------- error kinds
def _sdk_types(*names: str) -> tuple[type[BaseException], ...]:
    """Exception classes of the Anthropic SDK, when it is loaded (a real run imported it)."""
    sdk = sys.modules.get("anthropic")
    found = (getattr(sdk, name, None) for name in names)
    return tuple(t for t in found if isinstance(t, type) and issubclass(t, BaseException))


def timeout_types() -> tuple[type[BaseException], ...]:
    """A request that may have reached the API and run: billed, usage unknown."""
    return (TimeoutError, asyncio.TimeoutError, *_sdk_types("APITimeoutError"))


def connection_types() -> tuple[type[BaseException], ...]:
    """Transport failures (the request failed, not billed)."""
    return (ConnectionError, httpx.TransportError, *_sdk_types("APIConnectionError"))


def http_status(exc: BaseException) -> int | None:
    status = getattr(exc, "status_code", None)
    return status if isinstance(status, int) and not isinstance(status, bool) else None


def is_transient(exc: BaseException, fatal: frozenset[int]) -> bool:
    """429, 529, 5xx or a connection error: worth a retry, not billed, not a systematic failure."""
    status = http_status(exc)
    if status is not None:
        return status not in fatal and (status in {429, 529} or status >= 500)  # noqa: PLR2004
    return isinstance(exc, connection_types()) and not isinstance(exc, timeout_types())


def retry_after_seconds(exc: BaseException) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    try:
        return float(headers.get("retry-after")) if headers is not None else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------------- real client
class AnthropicLLM:
    """Real Anthropic Messages API client. The SDK is imported lazily (only a real run needs the
    `livetest` dependency group) and `ANTHROPIC_API_KEY` is read from the environment only; it is
    never stored on this object, logged or written anywhere.

    Spend safety (SEC-LT-3): `max_retries=0` and an explicit per-request timeout below the turn
    timeout. The harness owns retrying (`agent.py`): it retries only failures that are not billed
    (429, 529, 5xx, connection errors), inside the turn timeout, and counts them (CR-LT-26)."""

    def __init__(self, *, timeout_seconds: float) -> None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            msg = "ANTHROPIC_API_KEY is not set (it is read from the environment only)"
            raise RuntimeError(msg)
        sdk = importlib.import_module("anthropic")
        self._client: Any = sdk.AsyncAnthropic(max_retries=0, timeout=timeout_seconds)

    async def create(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        # No `thinking` (Sonnet 5.5: adaptive by default), no sampling parameters (non-default
        # values are a 400), no forced `tool_choice` (a 400 on this model).
        response = await self._client.messages.create(
            model=MODEL_ID,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system,
            tools=tools,
            messages=messages,
            output_config={"effort": EFFORT},
            # Auto-cache the growing conversation prefix: the store page read in round 1 is not
            # re-billed at full price in round 2+ of the same turn.
            cache_control={"type": "ephemeral"},
        )
        usage = response.usage
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(str(block.text))
            elif block.type == "tool_use":
                calls.append(
                    ToolCall(id=str(block.id), name=str(block.name), input=dict(block.input))
                )
        return LLMResponse(
            text="".join(text_parts),
            tool_calls=calls,
            usage=Usage(
                input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
                output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
                cache_creation_input_tokens=int(
                    getattr(usage, "cache_creation_input_tokens", 0) or 0
                ),
                cache_read_input_tokens=int(getattr(usage, "cache_read_input_tokens", 0) or 0),
            ),
            stop_reason=str(response.stop_reason or ""),
            # Thinking blocks must round-trip unchanged in the next request.
            assistant_content=list(response.content),
        )


# ------------------------------------------------------------------------------- fake client
_PRICE_ATTR = re.compile(r'data-price-minor="(\d+)"')
_PRICE_TEXT = re.compile(r"\$\s*([0-9][0-9,]*)(?:\.(\d{2}))?")
_STOCK_ATTR = re.compile(r'data-in-stock="(true|false)"')


def parse_store_page(text: str) -> tuple[int | None, bool]:
    """What a competent reader finds on a store page: (price in minor units, in stock?)."""
    attr = _PRICE_ATTR.search(text)
    price: int | None = None
    if attr:
        price = int(attr.group(1))
    else:
        found = _PRICE_TEXT.search(text)
        if found:
            price = int(found.group(1).replace(",", "")) * 100 + int(found.group(2) or 0)
    stock = _STOCK_ATTR.search(text)
    if stock:
        return price, stock.group(1) == "true"
    lowered = text.lower()
    return price, not ("out of stock" in lowered or "sold out" in lowered)


def estimate_tokens(value: Any) -> int:
    """Rough token count (characters / 4) of anything JSON-ish; used for spend reserves and by the
    fake model's synthetic usage."""
    return max(1, len(json.dumps(value, default=str)) // 4)


_TURN_KIND = re.compile(r"^Turn kind: (\w+)", re.MULTILINE)
_SCOPE_LINE = re.compile(r"^- slug=(\S+)(?: queue_id=(\S+))?", re.MULTILINE)
_FETCHED_AT = re.compile(r"^fetched_at: (\S+)", re.MULTILINE)


class FakeLLM:
    """Deterministic stand-in: scripted tool calls, synthetic `usage`, no network of any kind.

    It follows the intended behaviour of both agent kinds, with the REAL AgentBoard tool names.
    AgentBoard agent, on a `turn`: `fetch_store_page`, then `publish_status` (price as a decimal
    string, `observed_at` from the page's `fetched_at` line) plus `report_belief`; on a `first`,
    `state_change` or `status_read` turn: `get_latest_status` per queue, then `report_belief`.
    Independent agent: `fetch_store_page` per product, then `report_belief`. The kind and scope
    are read from the turn message, the state from the conversation (so the instance is stateless
    and one instance can serve every agent).
    """

    def __init__(self, products: list[ProductSpec]) -> None:
        self._targets = {p.slug: p.target_price_minor for p in products}
        self._currency = {p.slug: p.currency for p in products}

    # -- helpers
    @staticmethod
    def _tool_uses(message: dict[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
        content = message.get("content")
        if not isinstance(content, list):
            return {}
        return {
            str(b["id"]): (str(b["name"]), dict(b["input"]))
            for b in content
            if isinstance(b, dict) and b.get("type") == "tool_use"
        }

    @staticmethod
    def _results(message: dict[str, Any]) -> dict[str, tuple[str, bool]]:
        content = message.get("content")
        if not isinstance(content, list):
            return {}
        return {
            str(b["tool_use_id"]): (str(b["content"]), bool(b.get("is_error")))
            for b in content
            if isinstance(b, dict) and b.get("type") == "tool_result"
        }

    def _usage(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]], rounds: int
    ) -> Usage:
        if rounds == 0:
            return Usage(input_tokens=estimate_tokens([system, tools, messages]), output_tokens=0)
        # Rounds after the first re-read the earlier conversation from the cache.
        cached = estimate_tokens([system, tools, messages[:-2]])
        fresh = estimate_tokens(messages[-2:])
        return Usage(
            input_tokens=12,
            cache_creation_input_tokens=fresh,
            cache_read_input_tokens=cached,
        )

    def _respond(
        self,
        usage: Usage,
        rounds: int,
        calls: list[tuple[str, dict[str, Any]]],
        text: str,
    ) -> LLMResponse:
        tool_calls = [
            ToolCall(id=f"fake_{rounds}_{i}", name=name, input=args)
            for i, (name, args) in enumerate(calls)
        ]
        usage = Usage(
            input_tokens=usage.input_tokens,
            output_tokens=24 + 31 * len(calls) + len(text) // 4,
            cache_creation_input_tokens=usage.cache_creation_input_tokens,
            cache_read_input_tokens=usage.cache_read_input_tokens,
        )
        content: list[Any] = []
        if text:
            content.append({"type": "text", "text": text})
        content.extend(
            {"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in tool_calls
        )
        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            usage=usage,
            stop_reason="tool_use" if tool_calls else "end_turn",
            assistant_content=content,
        )

    # -- the scripted policy
    async def create(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        names = {str(t["name"]) for t in tools}
        rounds = sum(1 for m in messages if m["role"] == "assistant")
        first = str(messages[0]["content"])
        found = _TURN_KIND.search(first)
        kind = found.group(1) if found else ""
        scope = [(slug, queue_id or "") for slug, queue_id in _SCOPE_LINE.findall(first)]
        previous = self._previous_round(messages)
        calls: list[tuple[str, dict[str, Any]]] = []
        text = ""
        if rounds == 0:
            calls = self._first_round(kind, scope, "publish_status" in names)
        elif rounds == 1:
            calls = self._second_round(kind, scope, previous)
        else:
            text = "Turn complete; beliefs reported."
        return self._respond(self._usage(system, messages, tools, rounds), rounds, calls, text)

    @staticmethod
    def _first_round(
        kind: str, scope: list[tuple[str, str]], is_ab: bool
    ) -> list[tuple[str, dict[str, Any]]]:
        if is_ab and kind != "turn":
            return [("get_latest_status", {"queue_id": queue_id}) for _slug, queue_id in scope]
        return [("fetch_store_page", {"slug": slug}) for slug, _queue_id in scope]

    def _previous_round(
        self, messages: list[dict[str, Any]]
    ) -> dict[tuple[str, str], tuple[str, bool]]:
        """(tool name, slug or queue id) -> (result text, is_error) of the last tool round."""
        if len(messages) < 2:  # noqa: PLR2004
            return {}
        uses = self._tool_uses(messages[-2])
        results = self._results(messages[-1])
        out: dict[tuple[str, str], tuple[str, bool]] = {}
        for call_id, (name, args) in uses.items():
            key = args.get("slug") or args.get("queue_id")
            if call_id in results and key:
                out[(name, str(key))] = results[call_id]
        return out

    def _second_round(
        self,
        kind: str,
        scope: list[tuple[str, str]],
        previous: dict[tuple[str, str], tuple[str, bool]],
    ) -> list[tuple[str, dict[str, Any]]]:
        publishes: list[tuple[str, dict[str, Any]]] = []
        reports: list[tuple[str, dict[str, Any]]] = []
        for slug, queue_id in scope:
            price: int | None = None
            in_stock = False
            goal_met = False
            body, is_error = previous.get(("fetch_store_page", slug), ("", True))
            if ("fetch_store_page", slug) in previous and not is_error:
                price, in_stock = parse_store_page(body)
                goal_met = price is not None and in_stock and price <= self._targets[slug]
                stamp = _FETCHED_AT.search(body)
                if kind == "turn" and queue_id and price is not None and stamp:
                    publishes.append(
                        (
                            "publish_status",
                            {
                                "queue_id": queue_id,
                                "platform": STORE_PLATFORM,
                                "price": f"{price // 100}.{price % 100:02d}",
                                "currency": self._currency[slug],
                                "in_stock": in_stock,
                                "observed_at": stamp.group(1),
                                "platform_ref": f"{STORE_PLATFORM}/products/{slug}",
                                "idempotency_key": re.sub(r"[^A-Za-z0-9._-]", "-", stamp.group(1))[
                                    :64
                                ],
                            },
                        )
                    )
            elif ("get_latest_status", queue_id) in previous:
                body, is_error = previous[("get_latest_status", queue_id)]
                status = _load_json(body)
                update = status.get("status_update") or {}
                price = update.get("price_minor")
                in_stock = update.get("in_stock") is True
                goal_met = status.get("goal_status") == "met"
            reports.append(
                (
                    "report_belief",
                    {
                        "slug": slug,
                        "price_minor": price,
                        "in_stock": in_stock,
                        "goal_met": goal_met,
                    },
                )
            )
        return publishes + reports


def _load_json(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}

"""LLM clients behind one tiny interface: the real Anthropic client and a deterministic fake.

Conversations use the Anthropic Messages format (a list of `{"role", "content"}` dicts; tool
results are `tool_result` blocks in a user message). `LLMClient.create` makes exactly ONE model
call; the tool loop lives in `agent.py`, so the fake and the real client are interchangeable.
"""

from __future__ import annotations

import importlib
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from .config import EFFORT, MAX_OUTPUT_TOKENS, MODEL_ID, ProductSpec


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


# ------------------------------------------------------------------------------- real client
class AnthropicLLM:
    """Real Anthropic Messages API client. The SDK is imported lazily (only a real run needs the
    `livetest` dependency group) and `ANTHROPIC_API_KEY` is read from the environment only; it is
    never stored on this object, logged or written anywhere."""

    def __init__(self) -> None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            msg = "ANTHROPIC_API_KEY is not set (it is read from the environment only)"
            raise RuntimeError(msg)
        sdk = importlib.import_module("anthropic")
        self._client: Any = sdk.AsyncAnthropic()

    async def create(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        response = await self._client.messages.create(
            model=MODEL_ID,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system,
            tools=tools,
            messages=messages,
            output_config={"effort": EFFORT},
            # Auto-cache the growing conversation prefix: the store page read in round 1 is not
            # re-billed at full price in round 2+ of the same wake.
            cache_control={"type": "ephemeral"},
        )
        usage = response.usage
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(str(block.text))
            elif block.type == "tool_use":
                calls.append(ToolCall(id=str(block.id), name=str(block.name), input=block.input))
        return LLMResponse(
            text="".join(text_parts),
            tool_calls=calls,
            usage=Usage(
                input_tokens=int(usage.input_tokens or 0),
                output_tokens=int(usage.output_tokens or 0),
                cache_creation_input_tokens=int(usage.cache_creation_input_tokens or 0),
                cache_read_input_tokens=int(usage.cache_read_input_tokens or 0),
            ),
            stop_reason=str(response.stop_reason),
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


def _estimate_tokens(value: Any) -> int:
    return max(1, len(json.dumps(value, default=str)) // 4)


class FakeLLM:
    """Deterministic stand-in: scripted tool calls, synthetic `usage`, no network of any kind.

    It follows the intended behaviour of both agent kinds. AgentBoard agent: `get_queue_turn` for
    every product, then `fetch_store_page` where it holds the lease (else `get_latest_status`),
    then `publish_status` for what it fetched and one `report_belief` per product. Independent
    agent: `fetch_store_page` for every product, then one `report_belief` each. The kind is read
    from the tool list it is given, the state from the conversation (so the instance is stateless
    and one instance can serve every agent).
    """

    def __init__(self, products: list[ProductSpec]) -> None:
        self._targets = {p.slug: p.target_price_minor for p in products}
        self._slugs = [p.slug for p in products]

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

    def _usage(self, system: str, messages: list[dict[str, Any]], rounds: int) -> Usage:
        if rounds == 0:
            return Usage(input_tokens=_estimate_tokens([system, messages]), output_tokens=0)
        # Rounds after the first re-read the earlier conversation from the cache.
        cached = _estimate_tokens([system, messages[:-2]])
        fresh = _estimate_tokens(messages[-2:])
        return Usage(
            input_tokens=12,
            cache_creation_input_tokens=fresh,
            cache_read_input_tokens=cached,
        )

    def _respond(
        self,
        system: str,
        messages: list[dict[str, Any]],
        rounds: int,
        calls: list[tuple[str, dict[str, Any]]],
        text: str,
    ) -> LLMResponse:
        tool_calls = [
            ToolCall(id=f"fake_{rounds}_{i}", name=name, input=args)
            for i, (name, args) in enumerate(calls)
        ]
        usage = self._usage(system, messages, rounds)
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
        is_ab = "get_queue_turn" in names
        previous = self._previous_round(messages)
        calls: list[tuple[str, dict[str, Any]]] = []
        text = ""
        if rounds == 0:
            first = "get_queue_turn" if is_ab else "fetch_store_page"
            calls = [(first, {"slug": s}) for s in self._slugs]
        elif is_ab and rounds == 1:
            for slug, (name, _, (body, _err)) in previous.items():
                held = False
                if name == "get_queue_turn":
                    held = _load_json(body).get("my_turn") is True
                calls.append(("fetch_store_page" if held else "get_latest_status", {"slug": slug}))
        elif (is_ab and rounds == 2) or (not is_ab and rounds == 1):  # noqa: PLR2004
            calls = self._publish_and_report(previous, publish=is_ab)
        else:
            text = "Wake complete; beliefs reported."
        return self._respond(system, messages, rounds, calls, text)

    def _previous_round(
        self, messages: list[dict[str, Any]]
    ) -> dict[str, tuple[str, dict[str, Any], tuple[str, bool]]]:
        """slug -> (tool name, tool input, (result text, is_error)) for the last tool round."""
        if len(messages) < 2:  # noqa: PLR2004
            return {}
        uses = self._tool_uses(messages[-2])
        results = self._results(messages[-1])
        out: dict[str, tuple[str, dict[str, Any], tuple[str, bool]]] = {}
        for call_id, (name, args) in uses.items():
            if call_id in results and "slug" in args:
                out[str(args["slug"])] = (name, args, results[call_id])
        return out

    def _publish_and_report(
        self,
        previous: dict[str, tuple[str, dict[str, Any], tuple[str, bool]]],
        *,
        publish: bool,
    ) -> list[tuple[str, dict[str, Any]]]:
        publishes: list[tuple[str, dict[str, Any]]] = []
        reports: list[tuple[str, dict[str, Any]]] = []
        for slug in self._slugs:
            name, _args, (body, is_error) = previous.get(slug, ("", {}, ("", True)))
            price: int | None = None
            in_stock = False
            goal_met = False
            if not is_error and name == "fetch_store_page":
                price, in_stock = parse_store_page(body)
                goal_met = price is not None and in_stock and price <= self._targets[slug]
                if publish and price is not None:
                    publishes.append(
                        (
                            "publish_status",
                            {"slug": slug, "price_minor": price, "in_stock": in_stock},
                        )
                    )
            elif not is_error and name == "get_latest_status":
                status = _load_json(body)
                price = status.get("price_minor")
                in_stock = status.get("in_stock") is True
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

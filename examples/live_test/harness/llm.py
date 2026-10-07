"""LLM clients behind one tiny interface: the real Gemini client and a deterministic fake.

The conversation the harness keeps (`agent.py`) is a list of `{"role", "content"}` dicts: `user`
messages hold text or `tool_result` blocks (`tool_use_id`, `name`, `content`, `is_error`), the
assistant turn holds `LLMResponse.assistant_content` unchanged. `LLMClient.create` makes exactly
ONE model call; the tool loop lives in `agent.py`, so the fake and the real client are
interchangeable and a future provider only needs a new client (DESIGN section 9).

`GeminiLLM` talks to `config.MODEL_ID` through `google-genai`
(`client.aio.models.generate_content`). SDK names verified against google-genai 2.26.0: the
`usage_metadata` fields are `prompt_token_count` (cached tokens included),
`cached_content_token_count`, `candidates_token_count`, `thoughts_token_count`,
`tool_use_prompt_token_count` and `total_token_count`.
"""

from __future__ import annotations

import asyncio
import copy
import importlib
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from .config import (
    API_KEY_ENV,
    GEMINI_BASE_URL,
    MAX_OUTPUT_TOKENS,
    MODEL_ID,
    STORE_PLATFORM,
    THINKING_LEVEL,
    ProductSpec,
)


@dataclass(frozen=True, slots=True)
class Usage:
    """The API usage the test records (all counts in tokens).

    Gemini mapping (DESIGN 9.4): `input_tokens` = fresh prompt (prompt minus cached),
    `cache_read_input_tokens` = cached prompt, `output_tokens` = generated, `thinking_tokens` =
    thoughts (billed like output), `cache_creation_input_tokens` is always 0 (implicit caching has
    no write charge; kept so every file keeps one schema). `reported_total` / `reported_prompt`
    are the API's own totals, kept to check the sums (`usage_mismatch`)."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    thinking_tokens: int = 0
    tool_use_prompt_tokens: int = 0
    reported_prompt: int | None = None
    reported_total: int | None = None

    @property
    def prompt_tokens_total(self) -> int:
        """All prompt tokens the model processed (fresh + cached)."""
        return self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens

    @property
    def total_tokens(self) -> int:
        """The API's total when it gave one, else the sum of the parts."""
        if self.reported_total is not None:
            return self.reported_total
        return self.computed_total

    @property
    def computed_total(self) -> int:
        return (
            self.prompt_tokens_total
            + self.output_tokens
            + self.thinking_tokens
            + self.tool_use_prompt_tokens
        )

    @property
    def mismatch(self) -> bool:
        """The API's `total_token_count` differs from the sum of its categories."""
        return self.reported_total is not None and self.reported_total != self.computed_total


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
    #: Normalised: `tool_use | end_turn | max_tokens | refusal | malformed_function_call`.
    stop_reason: str
    #: Appended verbatim to the conversation as the assistant turn (the SDK's `Content` object for
    #: the real client, so thought signatures round-trip unchanged; plain dicts for the fake).
    assistant_content: list[Any] = field(default_factory=list)
    #: The provider's own finish reason (`STOP`, `MAX_TOKENS`, `SAFETY`, ...).
    finish_reason: str = ""
    #: Thought-summary text, when the API returns any (for the activity log only).
    thoughts: str = ""


class LLMClient(Protocol):
    async def create(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse: ...


# ------------------------------------------------------------------------------- error kinds
def timeout_types() -> tuple[type[BaseException], ...]:
    """A request that may have reached the API and run: billed, usage unknown."""
    return (TimeoutError, asyncio.TimeoutError, httpx.TimeoutException)


def connection_types() -> tuple[type[BaseException], ...]:
    """Transport failures (the request failed, not billed)."""
    return (ConnectionError, httpx.TransportError)


def http_status(exc: BaseException) -> int | None:
    """HTTP status of an API error: `status_code` (generic) or `code` (`google.genai.errors`)."""
    for attr in ("status_code", "code"):
        status = getattr(exc, attr, None)
        if isinstance(status, int) and not isinstance(status, bool):
            return status
    return None


def is_transient(exc: BaseException, fatal: frozenset[int]) -> bool:
    """429, 5xx or a connection error: not billed, not a systematic failure."""
    status = http_status(exc)
    if status is not None:
        return status not in fatal and (status == 429 or status >= 500)  # noqa: PLR2004
    return isinstance(exc, connection_types()) and not isinstance(exc, timeout_types())


def is_retryable(exc: BaseException, retryable: frozenset[int]) -> bool:
    """Worth ONE retry: 429 / 503 or a connection error (500, 504 and the rest fail the turn)."""
    status = http_status(exc)
    if status is not None:
        return status in retryable
    return isinstance(exc, connection_types()) and not isinstance(exc, timeout_types())


def retry_after_seconds(exc: BaseException) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    try:
        return float(headers.get("retry-after")) if headers is not None else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------------- schemas
_DROPPED_KEYS = frozenset({"title", "default"})
_MAX_REF_DEPTH = 20


def simplify_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """The documented fallback transformation (DESIGN 9.3), applied identically to every
    declaration when `--schema-fallback` is set: inline `$defs`/`$ref`, drop `title` and
    `default`; `anyOf`, `enum`, `format`, bounds are kept. (A *property* named `title` is a
    property, not an annotation, and is kept.)"""
    defs = schema.get("$defs") or {}

    def walk(node: Any, depth: int = 0) -> Any:
        if isinstance(node, list):
            return [walk(item, depth) for item in node]
        if not isinstance(node, dict):
            return node
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/") and depth < _MAX_REF_DEPTH:
            target = defs.get(ref.removeprefix("#/$defs/"))
            if isinstance(target, dict):
                return walk(target, depth + 1)
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in {"$defs", "$ref"} or key in _DROPPED_KEYS:
                continue
            if key == "properties" and isinstance(value, dict):
                out[key] = {name: walk(sub, depth) for name, sub in value.items()}
            else:
                out[key] = walk(value, depth)
        return out

    return walk(copy.deepcopy(schema))  # type: ignore[no-any-return]


# ------------------------------------------------------------------------------- real client
_REFUSAL_FINISHES = frozenset(
    {"SAFETY", "RECITATION", "LANGUAGE", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "OTHER"}
)


def _normalise(value: Any) -> Any:
    """Integral floats from the API (`8999.0`) become ints, recursively (CR-LT-40): the tools take
    integer arguments and AgentBoard validates them strictly."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _normalise(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalise(v) for v in value]
    return value


def _count(value: Any) -> int:
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else 0


class GeminiLLM:
    """Real Gemini client (`google-genai`, `client.aio.models.generate_content`). The SDK is
    imported lazily (only a real run needs the `livetest` dependency group) and the key is read
    from `GEMINI_API_KEY` only; it is never stored on this object, logged or written anywhere.

    Spend safety (SEC-LT-3): SDK retries off (`HttpRetryOptions(attempts=1)`), an explicit request
    timeout below the turn timeout, a private `httpx` client with `trust_env=False` (no
    environment proxy, and the SDK then never picks aiohttp). The harness owns retrying
    (`agent.py`): only failures that are not billed, once, inside the turn timeout.

    Request: `system_instruction`, one `Tool` of `FunctionDeclaration`s whose
    `parameters_json_schema` is the MCP `inputSchema` verbatim (`schema_fallback` applies
    `simplify_schema` instead), automatic function calling disabled (the harness dispatches and
    records every call), `thinking_level` low, `max_output_tokens` 16000, no sampling parameters.
    """

    def __init__(
        self,
        *,
        timeout_seconds: float,
        schema_fallback: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        key = os.environ.get(API_KEY_ENV)
        if not key:
            msg = f"{API_KEY_ENV} is not set (it is read from the environment only)"
            raise RuntimeError(msg)
        genai = importlib.import_module("google.genai")
        self._types: Any = importlib.import_module("google.genai.types")
        types = self._types
        self._schema_fallback = schema_fallback
        self._http = httpx.AsyncClient(
            transport=transport, timeout=timeout_seconds, trust_env=False
        )
        self._client: Any = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(
                base_url=GEMINI_BASE_URL,
                timeout=int(timeout_seconds * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),
                httpx_async_client=self._http,
            ),
        )

    async def aclose(self) -> None:
        await self._client.aio.aclose()
        await self._http.aclose()

    # -- request
    def _declaration(self, tool: dict[str, Any]) -> Any:
        schema = tool["input_schema"]
        return self._types.FunctionDeclaration(
            name=tool["name"],
            description=tool.get("description", ""),
            parameters_json_schema=simplify_schema(schema) if self._schema_fallback else schema,
        )

    @staticmethod
    def _response_payload(text: str, is_error: bool) -> dict[str, Any]:
        """`FunctionResponse.response` must be a dict: `{"result": <parsed JSON or text>}`, or
        `{"error": ...}` for a failed call (the same wrapper for both arms)."""
        try:
            value: Any = json.loads(text)
        except ValueError:
            value = text
        if is_error:
            error = value.get("error", value) if isinstance(value, dict) else value
            return {"error": error}
        return {"result": value}

    def _contents(self, messages: list[dict[str, Any]]) -> list[Any]:
        types = self._types
        contents: list[Any] = []
        for message in messages:
            raw = message["content"]
            role = "model" if message["role"] == "assistant" else "user"
            if isinstance(raw, str):
                contents.append(types.Content(role=role, parts=[types.Part(text=raw)]))
                continue
            if raw and isinstance(raw[0], types.Content):
                contents.append(raw[0])  # the model's own turn, thought signatures and all
                continue
            parts: list[Any] = []
            for block in raw:  # plain dict blocks: tool results in call order, or text
                if block.get("type") == "tool_result":
                    parts.append(
                        types.Part.from_function_response(
                            name=block["name"],
                            response=self._response_payload(
                                str(block["content"]), bool(block.get("is_error"))
                            ),
                        )
                    )
                elif block.get("type") == "text":
                    parts.append(types.Part(text=str(block["text"])))
                elif block.get("type") == "tool_use":
                    parts.append(
                        types.Part(
                            function_call=types.FunctionCall(
                                name=block["name"], args=dict(block["input"])
                            )
                        )
                    )
            contents.append(types.Content(role=role, parts=parts))
        return contents

    async def create(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        types = self._types
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=[self._declaration(t) for t in tools])]
            if tools
            else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level=THINKING_LEVEL),
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        response = await self._client.aio.models.generate_content(
            model=MODEL_ID, contents=self._contents(messages), config=config
        )
        return self._parse(response)

    # -- response
    @staticmethod
    def _usage(meta: Any) -> Usage:
        prompt = _count(getattr(meta, "prompt_token_count", 0))
        cached = _count(getattr(meta, "cached_content_token_count", 0))
        total = getattr(meta, "total_token_count", None)
        return Usage(
            input_tokens=max(prompt - cached, 0),
            output_tokens=_count(getattr(meta, "candidates_token_count", 0)),
            cache_creation_input_tokens=0,
            cache_read_input_tokens=cached,
            thinking_tokens=_count(getattr(meta, "thoughts_token_count", 0)),
            tool_use_prompt_tokens=_count(getattr(meta, "tool_use_prompt_token_count", 0)),
            reported_prompt=prompt,
            reported_total=_count(total) if total is not None else None,
        )

    def _parse(self, response: Any) -> LLMResponse:
        usage = self._usage(getattr(response, "usage_metadata", None))
        candidates = getattr(response, "candidates", None) or []
        if not candidates:  # the prompt itself was blocked: nothing to append to the history
            return LLMResponse("", [], usage, "refusal", [], "PROMPT_BLOCKED")
        candidate = candidates[0]
        finish = getattr(getattr(candidate, "finish_reason", None), "name", None) or str(
            getattr(candidate, "finish_reason", "") or ""
        )
        content = getattr(candidate, "content", None)
        text_parts: list[str] = []
        thought_parts: list[str] = []
        calls: list[ToolCall] = []
        for part in getattr(content, "parts", None) or []:
            call = getattr(part, "function_call", None)
            if call is not None and getattr(call, "name", None):
                calls.append(
                    ToolCall(
                        id=str(getattr(call, "id", None) or f"fc_{len(calls)}"),
                        name=str(call.name),
                        input=_normalise(dict(call.args or {})),
                    )
                )
            elif getattr(part, "text", None) and not getattr(part, "thought", None):
                text_parts.append(str(part.text))
            elif getattr(part, "text", None):
                thought_parts.append(str(part.text))
        if finish == "MAX_TOKENS":
            stop = "max_tokens"
        elif finish == "MALFORMED_FUNCTION_CALL":
            stop, calls = "malformed_function_call", []
        elif finish in _REFUSAL_FINISHES:
            stop = "refusal"
        else:
            stop = "tool_use" if calls else "end_turn"
        return LLMResponse(
            text="".join(text_parts),
            tool_calls=calls,
            usage=usage,
            stop_reason=stop,
            # the model's own Content, appended unchanged (thought signatures)
            assistant_content=[content] if content is not None else [],
            finish_reason=finish,
            thoughts=" ".join(thought_parts),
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
        return Usage(input_tokens=12 + fresh, cache_read_input_tokens=cached)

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
        output = 24 + 31 * len(calls) + len(text) // 4
        thinking = 16  # synthetic: every call "thinks" a little (billed like output)
        usage = Usage(
            input_tokens=usage.input_tokens,
            output_tokens=output,
            cache_read_input_tokens=usage.cache_read_input_tokens,
            thinking_tokens=thinking,
            reported_total=usage.input_tokens + usage.cache_read_input_tokens + output + thinking,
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
            finish_reason="STOP",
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

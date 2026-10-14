"""Live-test harness (T-209, F-22/F-24): the REAL Gemini client path (`GeminiLLM`) against a stub
`google.genai` module injected through `sys.modules`, plus a wire-level check with the real
google-genai SDK over a mocked HTTP transport (no network, no API call), plus the prompts.

SDK names asserted here were verified against the installed google-genai 2.26.0:
`client.aio.models.generate_content(model, contents, config)`, `types.GenerateContentConfig`
(`system_instruction`, `tools`, `automatic_function_calling`, `thinking_config`,
`max_output_tokens`), `types.FunctionDeclaration(parameters_json_schema=...)`,
`types.ThinkingConfig(thinking_level=...)`, `types.HttpOptions(timeout=<ms>, retry_options,
httpx_async_client)`, `types.HttpRetryOptions(attempts=...)`, response `usage_metadata`
(`prompt_token_count`, `cached_content_token_count`, `candidates_token_count`,
`thoughts_token_count`, `tool_use_prompt_token_count`, `total_token_count`).
"""

# ruff: noqa: PLR2004, E501 - literal test values; long wire fixtures

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from examples.live_test.harness import config
from examples.live_test.harness.agent import system_prompt, turn_message
from examples.live_test.harness.llm import (
    GeminiLLM,
    Usage,
    estimate_tokens,
    simplify_schema,
)
from examples.live_test.harness.recorder import cost_usd
from examples.live_test.harness.tools import TurnState
from examples.live_test.tests.support import (
    FAKE_MCP_TOOLS,
    PRODUCTS,
    SERVER_INSTRUCTIONS,
    FakeAgentBoard,
    FakeStore,
    VirtualClock,
    ab_keys,
    make_cfg,
)

KEY = "AIzaSyStubKeyForTests0123456789abc"


def _has_sdk() -> bool:
    """`find_spec("google.genai")` raises when the `google` package itself is absent (the default
    environment of the product project): the module must still be collectable (gate G-1)."""
    try:
        return importlib.util.find_spec("google.genai") is not None
    except ImportError:
        return False


HAS_SDK = _has_sdk()
MCP_TOOLS_AS_SENT = [
    {"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]}
    for t in FAKE_MCP_TOOLS
]


# ------------------------------------------------------------------ a stub google.genai
def _record_class(name: str) -> type:
    class Record:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs
            for key, value in kwargs.items():
                setattr(self, key, value)

        def __repr__(self) -> str:
            return f"{name}({self.kwargs})"

    Record.__name__ = name
    return Record


class StubPart(_record_class("Part")):  # type: ignore[misc]
    @classmethod
    def from_function_response(cls, *, name: str, response: dict[str, Any]) -> StubPart:
        return cls(function_response={"name": name, "response": response})


class StubModels:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.response: Any = None

    async def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self.response


class StubClient:
    instances: list[StubClient] = []  # noqa: RUF012

    def __init__(self, **kwargs: Any) -> None:
        self.init_kwargs = kwargs
        self.models = StubModels()
        self.closed = False

        async def aclose() -> None:
            self.closed = True

        self.aio = SimpleNamespace(models=self.models, aclose=aclose)
        StubClient.instances.append(self)


@pytest.fixture
def stub_sdk(monkeypatch: pytest.MonkeyPatch) -> type[StubClient]:
    StubClient.instances = []
    types = SimpleNamespace(
        **{
            name: _record_class(name)
            for name in (
                "HttpOptions",
                "HttpRetryOptions",
                "Content",
                "FunctionDeclaration",
                "FunctionCall",
                "Tool",
                "GenerateContentConfig",
                "AutomaticFunctionCallingConfig",
                "ThinkingConfig",
            )
        },
        Part=StubPart,
    )
    genai = SimpleNamespace(Client=StubClient, types=types)
    monkeypatch.setitem(sys.modules, "google", SimpleNamespace(genai=genai))
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", types)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    return StubClient


def part(**fields: Any) -> SimpleNamespace:
    defaults: dict[str, Any] = {"text": None, "thought": None, "function_call": None}
    return SimpleNamespace(**{**defaults, **fields})


def call(name: str, args: dict[str, Any] | None = None, id_: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(name=name, args=args or {}, id=id_)


def reply(
    stub: Any,
    parts: list[Any],
    finish: str = "STOP",
    usage: Any = None,
    sdk_content_cls: Any = None,
) -> Any:
    content = (sdk_content_cls or stub.types_content)(role="model", parts=parts)
    response = SimpleNamespace(
        candidates=[SimpleNamespace(content=content, finish_reason=SimpleNamespace(name=finish))],
        usage_metadata=usage
        or SimpleNamespace(
            prompt_token_count=1000,
            cached_content_token_count=400,
            candidates_token_count=30,
            thoughts_token_count=20,
            tool_use_prompt_token_count=None,
            total_token_count=1050,
        ),
    )
    return response


def content_cls() -> Any:
    return sys.modules["google.genai.types"].Content


def make_llm(**kw: Any) -> tuple[GeminiLLM, StubClient]:
    llm = GeminiLLM(timeout_seconds=90.0, **kw)
    return llm, StubClient.instances[-1]


def canned(client: StubClient, parts: list[Any], **kw: Any) -> Any:
    response = reply(SimpleNamespace(types_content=content_cls()), parts, **kw)
    client.models.response = response
    return response


# ------------------------------------------------------------------ request shape
async def test_client_and_request_follow_the_documented_shape(stub_sdk: type[StubClient]) -> None:
    llm, client = make_llm()
    http = client.init_kwargs["http_options"].kwargs
    assert client.init_kwargs["api_key"] == KEY and set(client.init_kwargs) == {
        "api_key",
        "http_options",
    }  # no base_url, no vertex, no project
    assert http["timeout"] == 90000  # milliseconds, below the 100 s turn timeout
    assert http["retry_options"].kwargs == {"attempts": 1}  # the SDK makes no hidden retries
    assert isinstance(http["httpx_async_client"], httpx.AsyncClient)
    assert http["httpx_async_client"]._trust_env is False
    assert http["base_url"] == "https://generativelanguage.googleapis.com/"  # pinned (SEC-LT-17)

    canned(
        client, [part(text="checking"), part(function_call=call("whoami", {"active_only": True}))]
    )
    messages = [{"role": "user", "content": "go"}]
    response = await llm.create(system="SYS", messages=messages, tools=MCP_TIMEOUT_TOOLS())
    (sent,) = client.models.calls
    assert sent["model"] == "gemini-3.5-flash-lite" == config.MODEL_ID
    cfg = sent["config"].kwargs
    assert set(cfg) == {
        "system_instruction",
        "tools",
        "automatic_function_calling",
        "thinking_config",
        "max_output_tokens",
    }  # no sampling parameters, no tool_config forcing
    assert cfg["system_instruction"] == "SYS" and cfg["max_output_tokens"] == 16000
    assert cfg["automatic_function_calling"].kwargs == {"disable": True}
    assert (
        cfg["thinking_config"].kwargs == {"thinking_level": "low"}
        and config.THINKING_LEVEL == "low"
    )
    (tool,) = cfg["tools"]
    declarations = tool.kwargs["function_declarations"]
    assert [d.kwargs["name"] for d in declarations] == [t["name"] for t in MCP_TOOLS_AS_SENT]
    for declaration, source in zip(declarations, MCP_TOOLS_AS_SENT, strict=True):
        assert declaration.kwargs["description"] == source["description"]
        # the MCP inputSchema goes in VERBATIM as a plain JSON Schema
        assert declaration.kwargs["parameters_json_schema"] is source["input_schema"]
        assert "parameters" not in declaration.kwargs
    first = sent["contents"][0]
    assert first.kwargs["role"] == "user" and first.kwargs["parts"][0].kwargs == {"text": "go"}
    assert response.text == "checking" and response.stop_reason == "tool_use"
    await llm.aclose()
    assert client.closed


def MCP_TIMEOUT_TOOLS() -> list[dict[str, Any]]:
    return MCP_TOOLS_AS_SENT


async def test_the_schema_fallback_is_applied_to_every_declaration_when_asked(
    stub_sdk: type[StubClient],
) -> None:
    llm, client = make_llm(schema_fallback=True)
    canned(client, [part(text="x")])
    schema: dict[str, Any] = {
        "type": "object",
        "title": "T",
        "$defs": {
            "G": {"type": "object", "title": "G", "properties": {"title": {"type": "string"}}}
        },
        "properties": {
            "goal": {"anyOf": [{"$ref": "#/$defs/G"}, {"type": "null"}], "default": None}
        },
    }
    await llm.create(
        system="s",
        messages=[{"role": "user", "content": "x"}],
        tools=[{"name": "t", "description": "d", "input_schema": schema}],
    )
    sent = client.models.calls[0]["config"].kwargs["tools"][0].kwargs["function_declarations"][0]
    assert sent.kwargs["parameters_json_schema"] == {
        "type": "object",
        "properties": {
            "goal": {
                "anyOf": [
                    {"type": "object", "properties": {"title": {"type": "string"}}},
                    {"type": "null"},
                ]
            }
        },
    }  # $defs inlined, title/default dropped, a PROPERTY called title kept, anyOf kept
    assert schema["$defs"]["G"]["title"] == "G"  # the input is not mutated
    assert simplify_schema({"type": "object"}) == {"type": "object"}


async def test_schema_fallback_applies_to_the_declared_tools(
    stub_sdk: type[StubClient], tmp_path: Path
) -> None:
    """T-217: the fallback transforms whatever list the toolbox declares: the five allowed MCP
    tools and the two harness tools, each simplified."""
    from examples.live_test.harness.recorder import CostTracker, Recorder, Redactor
    from examples.live_test.harness.tools import Toolbox

    clock = VirtualClock()
    ab = FakeAgentBoard(clock, ab_keys(1))
    ab.tools = [  # every server tool carries a `title` and a `$defs` entry the API may reject
        {
            **t,
            "inputSchema": {
                **t["inputSchema"],
                "title": f"{t['name']}Args",
                "$defs": {"D": {"type": "string", "title": "D"}},
            },
        }
        for t in ab.tools
    ]
    cfg = make_cfg(tmp_path / "run", FakeStore(), ab, n_ab=1, n_ind=0)
    recorder = Recorder(cfg.out_dir, Redactor([]), cfg.agents, CostTracker(100.0), echo=False)
    box = Toolbox(cfg.agents[0], cfg, recorder, clock)
    try:
        await box.setup()
        llm, client = make_llm(schema_fallback=True)
        canned(client, [part(text="x")])
        await llm.create(system="s", messages=[{"role": "user", "content": "x"}], tools=box.schemas)
    finally:
        await box.aclose()
        recorder.close()
    tool = client.models.calls[0]["config"].kwargs["tools"][0]
    declarations = tool.kwargs["function_declarations"]
    assert len(declarations) == 7
    assert {d.kwargs["name"] for d in declarations} == {
        *config.ALLOWED_MCP_TOOLS,
        "fetch_store_page",
        "report_belief",
    }
    for declaration in declarations:
        schema = declaration.kwargs["parameters_json_schema"]
        assert "title" not in schema and "$defs" not in schema, declaration.kwargs["name"]


# ------------------------------------------------------------------ responses
async def test_parallel_function_calls_thought_signatures_and_ordered_responses(
    stub_sdk: type[StubClient],
) -> None:
    llm, client = make_llm()
    thought = part(text="reasoning...", thought=True)
    first = part(function_call=call("whoami"), thought_signature=b"sig-1")
    second = part(function_call=call("get_latest_status", {"queue_id": "q1"}, id_="given-id"))
    sent = canned(client, [thought, first, second])
    response = await llm.create(
        system="s", messages=[{"role": "user", "content": "go"}], tools=MCP_TOOLS_AS_SENT
    )
    assert [(c.id, c.name, c.input) for c in response.tool_calls] == [
        ("fc_0", "whoami", {}),
        ("given-id", "get_latest_status", {"queue_id": "q1"}),
    ]
    assert response.text == "" and response.stop_reason == "tool_use"  # thought text is not text
    # the model's own Content goes back unchanged: thought + signature + both calls
    (own,) = response.assistant_content
    assert (
        own is sent.candidates[0].content and own.kwargs["parts"][1].thought_signature == b"sig-1"
    )

    results = [
        {"type": "tool_result", "tool_use_id": "fc_0", "name": "whoami", "content": '{"a": 1}'},
        {"type": "tool_result", "tool_use_id": "given-id", "name": "get_latest_status",
         "content": '{"error": {"code": "queue_not_found"}}', "is_error": True},
        {"type": "tool_result", "tool_use_id": "x", "name": "report_belief", "content": "plain text"},
    ]  # fmt: skip
    canned(client, [part(text="done")])
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": response.assistant_content},
        {"role": "user", "content": results},
    ]
    await llm.create(system="s", messages=messages, tools=MCP_TOOLS_AS_SENT)
    contents = client.models.calls[1]["contents"]
    assert contents[1] is own  # verbatim: thought signatures survive
    answer = contents[2]
    assert answer.kwargs["role"] == "user" and len(contents) == 3  # ONE Content for all results
    got = [p.kwargs["function_response"] for p in answer.kwargs["parts"]]
    assert [g["name"] for g in got] == ["whoami", "get_latest_status", "report_belief"]  # ordered
    assert got[0]["response"] == {"result": {"a": 1}}  # parsed JSON wrapped in a dict
    assert got[1]["response"] == {"error": {"code": "queue_not_found"}}
    assert got[2]["response"] == {"result": "plain text"}


@pytest.mark.parametrize(
    ("finish", "calls", "stop", "n_calls"),
    [
        ("STOP", True, "tool_use", 1),
        ("STOP", False, "end_turn", 0),
        ("MAX_TOKENS", True, "max_tokens", 1),  # the harness must not execute these
        ("MAX_TOKENS", False, "max_tokens", 0),
        ("MALFORMED_FUNCTION_CALL", True, "malformed_function_call", 0),
        ("SAFETY", False, "refusal", 0),
        ("PROHIBITED_CONTENT", False, "refusal", 0),
    ],
)
async def test_finish_reasons_are_normalised(
    stub_sdk: type[StubClient], finish: str, calls: bool, stop: str, n_calls: int
) -> None:
    llm, client = make_llm()
    parts = [part(function_call=call("whoami"))] if calls else [part(text="hi")]
    canned(client, parts, finish=finish)
    response = await llm.create(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert response.stop_reason == stop and response.finish_reason == finish
    assert len(response.tool_calls) == n_calls
    assert "tools" not in {k for k, v in client.models.calls[0]["config"].kwargs.items() if v}


async def test_a_blocked_prompt_has_no_candidate(stub_sdk: type[StubClient]) -> None:
    llm, client = make_llm()
    client.models.response = SimpleNamespace(
        candidates=None, usage_metadata=SimpleNamespace(prompt_token_count=5, total_token_count=5)
    )
    response = await llm.create(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    assert (response.stop_reason, response.finish_reason, response.assistant_content) == (
        "refusal",
        "PROMPT_BLOCKED",
        [],
    )


# ------------------------------------------------------------------ usage mapping
async def test_usage_is_mapped_per_the_design(stub_sdk: type[StubClient]) -> None:
    llm, client = make_llm()
    canned(client, [part(text="x")])
    usage = (
        await llm.create(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    ).usage
    assert usage.prompt_tokens_total == 1000  # prompt count INCLUDES the cached part
    assert (usage.input_tokens, usage.cache_read_input_tokens) == (
        600,
        400,
    )  # fresh = prompt - cached
    assert (usage.output_tokens, usage.thinking_tokens, usage.cache_creation_input_tokens) == (
        30,
        20,
        0,
    )
    assert usage.tool_use_prompt_tokens == 0  # None -> 0
    assert usage.total_tokens == 1050 and usage.computed_total == 1050 and not usage.mismatch
    # dollars: fresh input 0.30, cached 0.03, output AND thinking 2.50 per million
    assert cost_usd(usage) == pytest.approx((600 * 0.30 + 400 * 0.03 + (30 + 20) * 2.50) / 1e6)


async def test_an_inconsistent_total_is_a_mismatch_and_none_fields_are_zero(
    stub_sdk: type[StubClient],
) -> None:
    llm, client = make_llm()
    canned(
        client,
        [part(text="x")],
        usage=SimpleNamespace(
            prompt_token_count=100,
            cached_content_token_count=None,
            candidates_token_count=None,
            thoughts_token_count=7,
            tool_use_prompt_token_count=None,
            total_token_count=999,
        ),
    )
    usage = (
        await llm.create(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    ).usage
    assert (usage.input_tokens, usage.output_tokens, usage.thinking_tokens) == (100, 0, 7)
    assert usage.computed_total == 107 and usage.total_tokens == 999 and usage.mismatch
    assert not Usage(10, 5, 0, 3, 2, 1).mismatch  # no reported total: nothing to compare


def test_the_pricing_constants_live_in_one_place() -> None:
    assert (config.PRICING.input_per_mtok, config.PRICING.output_per_mtok) == (0.30, 2.50)
    assert config.PRICING.cache_read_per_mtok == 0.03 and config.PRICING.cache_write_per_mtok == 0.0
    assert "ai.google.dev/gemini-api/docs/pricing" in config.PRICING.source
    assert config.PRICING.as_of == "2026-10-07"
    assert (config.DEFAULT_COST_CAP_USD, config.DEFAULT_AGENT_CAP_USD) == (2.0, 0.5)


# ------------------------------------------------------------------ key handling
def test_the_key_comes_from_gemini_api_key_only(
    monkeypatch: pytest.MonkeyPatch, stub_sdk: type[StubClient]
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setenv("GOOGLE_API_KEY", KEY)  # not read: the harness needs GEMINI_API_KEY
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        GeminiLLM(timeout_seconds=5)
    assert not stub_sdk.instances


# ------------------------------------------------------------------ the REAL SDK, mocked transport
pytestmark_real = pytest.mark.skipif(not HAS_SDK, reason="google-genai (live-test project) absent")


def generate_response(parts: list[dict[str, Any]], **meta: Any) -> dict[str, Any]:
    usage = {
        "promptTokenCount": 1000,
        "cachedContentTokenCount": 400,
        "candidatesTokenCount": 30,
        "thoughtsTokenCount": 20,
        "totalTokenCount": 1050,
        **meta,
    }
    return {
        "candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}],
        "usageMetadata": usage,
    }


@pytestmark_real
async def test_the_real_sdk_sends_one_request_per_call_and_parses_the_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    for name in ("GOOGLE_API_KEY", "GOOGLE_GEMINI_BASE_URL", "GOOGLE_GENAI_USE_VERTEXAI"):
        monkeypatch.delenv(name, raising=False)
    seen: list[httpx.Request] = []
    replies: list[Any] = [
        httpx.Response(
            200,
            json=generate_response(
                [
                    {"text": "thinking", "thought": True},
                    {"functionCall": {"name": "whoami", "args": {"active_only": True}},
                     "thoughtSignature": "c2lnbmF0dXJl"},
                    {"functionCall": {"name": "get_latest_status", "args": {"queue_id": "q"}}},
                ]
            ),
        ),
        httpx.Response(429, json={"error": {"code": 429, "message": "slow", "status": "RESOURCE_EXHAUSTED"}},
                       headers={"retry-after": "3"}),
        httpx.Response(503, json={"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}}),
        httpx.Response(401, json={"error": {"code": 401, "message": "bad key", "status": "UNAUTHENTICATED"}}),
    ]  # fmt: skip

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        response: httpx.Response = replies.pop(0)
        return response

    llm = GeminiLLM(timeout_seconds=90.0, transport=httpx.MockTransport(handler))
    messages: list[dict[str, Any]] = [{"role": "user", "content": "hello"}]
    response = await llm.create(system="SYS", messages=messages, tools=MCP_TOOLS_AS_SENT)
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
    )
    assert request.headers["x-goog-api-key"] == KEY
    body = json.loads(request.content)
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS"
    declared = body["tools"][0]["functionDeclarations"]
    assert [d["name"] for d in declared] == [t["name"] for t in MCP_TOOLS_AS_SENT]
    assert declared[0]["parameters_json_schema"] == MCP_TOOLS_AS_SENT[0]["input_schema"]  # verbatim
    assert body["generationConfig"]["maxOutputTokens"] == 16000
    assert body["generationConfig"]["thinkingConfig"] == {"thinking_level": "LOW"}
    assert "toolConfig" not in body and "temperature" not in body["generationConfig"]
    # parsing: parallel calls, thought not text, usage from `candidatesTokenCount`
    assert [(c.name, c.input) for c in response.tool_calls] == [
        ("whoami", {"active_only": True}),
        ("get_latest_status", {"queue_id": "q"}),
    ]
    assert response.usage.input_tokens == 600 and response.usage.output_tokens == 30
    assert response.usage.thinking_tokens == 20 and not response.usage.mismatch
    # thought signature round trip on the wire + one Content with ordered function responses
    messages += [
        {"role": "assistant", "content": response.assistant_content},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "fc_0", "name": "whoami", "content": '{"a": 1}'},
            {"type": "tool_result", "tool_use_id": "fc_1", "name": "get_latest_status",
             "content": "boom", "is_error": True},
        ]},
    ]  # fmt: skip
    with pytest.raises(Exception) as retryable:  # the 429: no SDK retry, ONE request
        await llm.create(system="SYS", messages=messages, tools=MCP_TOOLS_AS_SENT)
    assert getattr(retryable.value, "code", None) == 429 and len(seen) == 2
    assert retryable.value.response.headers["retry-after"] == "3"  # type: ignore[attr-defined]
    wire = json.loads(seen[1].content)["contents"]
    assert [c["role"] for c in wire] == ["user", "model", "user"]
    assert wire[1]["parts"][1]["thoughtSignature"] == "c2lnbmF0dXJl"
    answers = [p["functionResponse"] for p in wire[2]["parts"]]
    assert [a["name"] for a in answers] == ["whoami", "get_latest_status"]
    assert answers[0]["response"] == {"result": {"a": 1}} and answers[1]["response"] == {
        "error": "boom"
    }
    with pytest.raises(Exception) as unavailable:
        await llm.create(system="SYS", messages=messages, tools=MCP_TOOLS_AS_SENT)
    assert getattr(unavailable.value, "code", None) == 503 and len(seen) == 3  # one request again
    with pytest.raises(Exception) as fatal:
        await llm.create(system="SYS", messages=messages, tools=MCP_TOOLS_AS_SENT)
    assert getattr(fatal.value, "code", None) == 401 and len(seen) == 4
    await llm.aclose()


@pytestmark_real
def test_the_installed_sdk_has_every_name_the_harness_uses() -> None:
    from google import genai
    from google.genai import errors, types

    assert {"api_key", "http_options"} <= set(genai.Client.__init__.__annotations__)
    assert {"timeout", "retry_options", "httpx_async_client", "async_client_args"} <= set(
        types.HttpOptions.model_fields
    )
    assert "attempts" in types.HttpRetryOptions.model_fields
    assert {"system_instruction", "tools", "automatic_function_calling", "thinking_config",
            "max_output_tokens"} <= set(types.GenerateContentConfig.model_fields)  # fmt: skip
    assert "parameters_json_schema" in types.FunctionDeclaration.model_fields
    assert "thinking_level" in types.ThinkingConfig.model_fields
    assert "disable" in types.AutomaticFunctionCallingConfig.model_fields
    assert {"prompt_token_count", "cached_content_token_count", "candidates_token_count",
            "thoughts_token_count", "tool_use_prompt_token_count",
            "total_token_count"} <= set(types.GenerateContentResponseUsageMetadata.model_fields)  # fmt: skip
    assert {"MAX_TOKENS", "SAFETY", "MALFORMED_FUNCTION_CALL", "STOP"} <= {
        f.name for f in types.FinishReason
    }
    error = errors.ClientError(429, {"error": {"code": 429, "message": "m", "status": "S"}})
    assert isinstance(error, errors.APIError) and error.code == 429 and error.status == "S"


@pytestmark_real
def test_the_guard_list_covers_every_environment_variable_the_sdk_reads() -> None:
    """The names are grepped from EVERY module of the INSTALLED package (`rglob`, SEC-LT-18): the
    Interactions/Agents client under `_gaos` reads more variables than `generate_content` does."""
    import re

    from google import genai

    from examples.live_test.harness.cli import FORBIDDEN_ENV

    source = ""
    for module in sorted(Path(genai.__file__).parent.rglob("*.py")):
        if "tests" not in module.parts:
            source += module.read_text(encoding="utf-8")
    read = set(re.findall(r"""(?:environ\.get|getenv)\(\s*['"]([A-Z_]+)['"]""", source))
    read |= set(re.findall(r"""environ\[\s*['"]([A-Z_]+)['"]""", source))
    sdk_env = {n for n in read if n.startswith("GOOGLE_") and n != "GOOGLE_API_KEY"}
    assert {"GOOGLE_GEMINI_BASE_URL", "GOOGLE_VERTEX_BASE_URL", "GOOGLE_GENAI_USE_VERTEXAI",
            "GOOGLE_GENAI_USE_ENTERPRISE", "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION"} <= sdk_env  # fmt: skip
    assert {"GOOGLE_GENAI_DEBUG", "GOOGLE_GENAI_API_KEY", "GOOGLE_GENAI_ACCESS_TOKEN",
            "GOOGLE_GENAI_DEFAULT_HEADERS"} <= set(FORBIDDEN_ENV)  # fmt: skip
    assert sdk_env <= set(FORBIDDEN_ENV), sdk_env - set(FORBIDDEN_ENV)


@pytestmark_real
async def test_the_endpoint_is_pinned_so_the_environment_cannot_redirect_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-LT-17: `GOOGLE_GEMINI_BASE_URL` would send the request (and the key header) elsewhere."""
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "https://evil.example/")
    monkeypatch.setenv("GOOGLE_VERTEX_BASE_URL", "https://evil.example/")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=generate_response([{"text": "ok"}]))

    llm = GeminiLLM(timeout_seconds=30.0, transport=httpx.MockTransport(handler))
    await llm.create(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    await llm.aclose()
    (request,) = seen
    assert request.url.host == "generativelanguage.googleapis.com"
    assert config.GEMINI_BASE_URL.startswith("https://generativelanguage.googleapis.com")


def test_a_missing_google_namespace_does_not_break_collection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gate G-1: `find_spec("google.genai")` raises when the `google` package is absent."""

    def boom(_name: str) -> Any:
        raise ModuleNotFoundError("No module named 'google'")

    monkeypatch.setattr(importlib.util, "find_spec", boom)
    assert _has_sdk() is False


# ------------------------------------------------------------------ CR-LT-40
async def test_integral_floats_in_function_arguments_become_ints(
    stub_sdk: type[StubClient],
) -> None:
    llm, client = make_llm()
    args = {"price_minor": 8999.0, "ratio": 2.5, "flag": True, "nested": {"n": [1.0, 2.5, "x"]}}
    canned(client, [part(function_call=call("report_belief", args))])
    response = await llm.create(system="s", messages=[{"role": "user", "content": "x"}], tools=[])
    (tool_call,) = response.tool_calls
    assert tool_call.input == {
        "price_minor": 8999,
        "ratio": 2.5,
        "flag": True,
        "nested": {"n": [1, 2.5, "x"]},
    }
    assert type(tool_call.input["price_minor"]) is int
    assert type(tool_call.input["flag"]) is bool


# ------------------------------------------------------------------ prompts
def _cfg(tmp_path: Path) -> config.HarnessConfig:
    clock = VirtualClock()
    return make_cfg(tmp_path / "run", FakeStore(), FakeAgentBoard(clock, ab_keys()))


def test_prompts_share_a_base_and_the_independent_one_never_mentions_agentboard(
    tmp_path: Path,
) -> None:
    from examples.live_test.harness.agent import base_prompt

    cfg = _cfg(tmp_path)
    ab_spec, ind_spec = cfg.agents[0], cfg.agents[-1]
    base = base_prompt(cfg)
    ab_prompt = system_prompt(cfg, ab_spec, SERVER_INSTRUCTIONS)
    ind_prompt = system_prompt(cfg, ind_spec, SERVER_INSTRUCTIONS)
    assert ab_prompt.startswith(base) and ind_prompt.startswith(base)
    assert "AgentBoard" not in ind_prompt and SERVER_INSTRUCTIONS not in ind_prompt
    assert SERVER_INSTRUCTIONS in ab_prompt  # verbatim
    for product in PRODUCTS:
        assert str(product.target_price_minor) in base
    # the goal and the coordination rule, with the queue ids; not a tool recipe
    assert "q-kettle" in ab_prompt and "q-lamp" in ab_prompt
    assert "only ONE agent at a time holds the turn" in ab_prompt
    assert "`fetched_at:`" in base and "observed_at" in base and "livetest-store" in base
    for recipe_word in ("get_queue_turn", "call whoami", "call publish_status", "step 1"):
        assert recipe_word not in ab_prompt


def test_turn_messages_state_kind_scope_and_lease(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    cfg = _cfg(tmp_path)
    now = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
    turn = TurnState(
        number=3,
        kind="turn",
        queue="aurora-kettle",
        scope=["aurora-kettle"],
        turn_kind="verification",
        lease_expires_at="2026-10-07T12:02:30+00:00",
    )
    text = turn_message(cfg, turn, now, kind_of_agent="ab")
    assert "Turn kind: turn" in text and "slug=aurora-kettle queue_id=q-kettle" in text
    assert "verification turn" in text and "2026-10-07T12:02:30+00:00" in text
    assert "nimbus-lamp" not in text
    ind = turn_message(
        cfg, TurnState(number=1, kind="independent"), now, kind_of_agent="independent"
    )
    assert "slug=aurora-kettle" in ind and "slug=nimbus-lamp" in ind and "queue_id" not in ind
    change = turn_message(
        cfg,
        TurnState(number=2, kind="state_change", queue="nimbus-lamp"),
        now,
        kind_of_agent="ab",
        change=("unverified", "met"),
    )
    assert "from unverified to met" in change


def test_token_estimate_is_chars_over_four() -> None:
    assert estimate_tokens("x" * 400) >= 100
    assert estimate_tokens(MCP_TOOLS_AS_SENT) > 50

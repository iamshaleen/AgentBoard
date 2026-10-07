"""Live-test harness (T-205, F-10): the REAL Anthropic client path against a stub `anthropic`
module injected through `sys.modules` (no network, no API call), plus the prompts.

The asserted request shape follows the claude-api skill facts for `claude-sonnet-5-5`:
`output_config={"effort": ...}` (effort lives inside `output_config`), top-level
`cache_control={"type": "ephemeral"}` (automatic caching), no `thinking` (omitted = adaptive), no
sampling parameters (non-default values are a 400), no forced `tool_choice` (a 400), and
`max_retries=0` plus an explicit timeout so no billed call hides inside the SDK.
"""

# ruff: noqa: PLR2004 - literal test values are the point of these assertions

from __future__ import annotations

import importlib.util
import inspect
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest
from examples.live_test.harness import config
from examples.live_test.harness.agent import system_prompt, turn_message
from examples.live_test.harness.llm import AnthropicLLM, estimate_tokens
from examples.live_test.harness.tools import TurnState

from tests.livetest_harness_support import (
    FAKE_MCP_TOOLS,
    PRODUCTS,
    SERVER_INSTRUCTIONS,
    FakeAgentBoard,
    FakeStore,
    VirtualClock,
    ab_keys,
    make_cfg,
)

KEY = "sk-ant-api03-stub-key-for-tests"


class StubMessages:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self.response


class StubClient:
    instances: ClassVar[list[StubClient]] = []

    def __init__(self, **kwargs: Any) -> None:
        self.init_kwargs = kwargs
        self.messages = StubMessages(None)
        StubClient.instances.append(self)


@pytest.fixture
def stub_sdk(monkeypatch: pytest.MonkeyPatch) -> type[StubClient]:
    StubClient.instances = []
    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(AsyncAnthropic=StubClient))
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    return StubClient


def block(kind: str, **fields: Any) -> SimpleNamespace:
    return SimpleNamespace(type=kind, **fields)


MCP_TOOLS_AS_SENT = [
    {"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]}
    for t in FAKE_MCP_TOOLS
]


async def test_the_real_client_sends_the_documented_request(stub_sdk: type[StubClient]) -> None:
    llm = AnthropicLLM(timeout_seconds=90.0)
    client = stub_sdk.instances[0]
    assert client.init_kwargs == {"max_retries": 0, "timeout": 90.0}  # no key, no SDK retries
    thinking = block("thinking", thinking="", signature="sig")
    text = block("text", text="checking")
    tool = block("tool_use", id="toolu_1", name="fetch_store_page", input={"slug": "aurora-kettle"})
    client.messages.response = SimpleNamespace(
        content=[thinking, text, tool],
        usage=SimpleNamespace(
            input_tokens=11,
            output_tokens=22,
            cache_creation_input_tokens=None,  # the API may send null
            cache_read_input_tokens=44,
        ),
        stop_reason="tool_use",
    )
    messages = [{"role": "user", "content": "go"}]
    response = await llm.create(system="SYS", messages=messages, tools=MCP_TOOLS_AS_SENT)
    (sent,) = client.messages.calls
    assert sent == {
        "model": "claude-sonnet-5-5",
        "max_tokens": 16000,
        "system": "SYS",
        "tools": MCP_TOOLS_AS_SENT,
        "messages": messages,
        "output_config": {"effort": "medium"},
        "cache_control": {"type": "ephemeral"},
    }
    assert not {"thinking", "temperature", "top_p", "top_k", "tool_choice"} & set(sent)
    assert response.text == "checking" and response.stop_reason == "tool_use"
    assert [(c.id, c.name, c.input) for c in response.tool_calls] == [
        ("toolu_1", "fetch_store_page", {"slug": "aurora-kettle"})
    ]
    assert (
        response.usage.input_tokens,
        response.usage.output_tokens,
        response.usage.cache_creation_input_tokens,  # None -> 0
        response.usage.cache_read_input_tokens,
    ) == (11, 22, 0, 44)
    # the thinking block round-trips unchanged into the next request
    assert response.assistant_content == [thinking, text, tool]
    assert response.assistant_content[0] is thinking


async def test_missing_usage_and_stop_reason_do_not_crash_the_client(
    stub_sdk: type[StubClient],
) -> None:
    llm = AnthropicLLM(timeout_seconds=5)
    stub_sdk.instances[0].messages.response = SimpleNamespace(
        content=[], usage=SimpleNamespace(), stop_reason=None
    )
    response = await llm.create(system="s", messages=[], tools=[])
    assert response.stop_reason == "" and response.usage.input_tokens == 0
    assert response.tool_calls == [] and response.assistant_content == []


def test_the_real_client_needs_the_key_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        AnthropicLLM(timeout_seconds=5)


@pytest.mark.skipif(importlib.util.find_spec("anthropic") is None, reason="livetest group absent")
def test_the_installed_sdk_accepts_the_parameters_the_harness_sends() -> None:
    """No network: only the signatures of the pinned SDK are inspected."""
    import anthropic

    init = inspect.signature(anthropic.AsyncAnthropic.__init__).parameters
    assert {"max_retries", "timeout"} <= set(init)
    create = inspect.signature(anthropic.AsyncAnthropic(api_key="x").messages.create).parameters
    assert {
        "model",
        "max_tokens",
        "system",
        "tools",
        "messages",
        "output_config",
        "cache_control",
    } <= set(create)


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

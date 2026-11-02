"""Real SDK ProtoJSON/ASGI interoperability and direct credential boundary."""

# ruff: noqa: F811, PLR2004, PLR0915
from __future__ import annotations

import logging
from typing import Any
from uuid import uuid4

import pytest
from a2a.client.transports.jsonrpc import JsonRpcTransport
from a2a.types import GetTaskRequest, SendMessageRequest
from google.protobuf.json_format import MessageToDict, ParseDict

from agents_collective.a2a.card import public_card
from agents_collective.logging import JsonFormatter, RedactingFilter
from tests_collective.test_a2a_service import exchange, request, response  # noqa: F401
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401


async def test_official_transport_roundtrip(exchange: Any) -> None:
    x = exchange
    async with x.w.h.browser() as a, x.w.h.browser() as b:
        for client, key in [(a, x.keys[0]), (b, x.keys[1])]:
            client.headers.update({"Authorization": "Bearer " + key, "A2A-Version": "1.0"})
        sender = JsonRpcTransport(
            a, public_card(x.w.h.settings), x.w.h.settings.public_base_url + "/a2a/v1"
        )
        recipient = JsonRpcTransport(
            b, public_card(x.w.h.settings), x.w.h.settings.public_base_url + "/a2a/v1"
        )
        req = request(x)
        assert ParseDict(MessageToDict(req), SendMessageRequest()) == req
        sent = await sender.send_message(req)
        completed = await recipient.send_message(response(x, sent.task))
        assert completed.task.artifacts[0].parts[0].text == "Actual stored reply"
        got = await sender.get_task(
            GetTaskRequest(tenant=x.tenant, id=sent.task.id, history_length=0)
        )
        assert not got.history
        assert got.status.message.parts[0].text == "Actual stored reply"
        card = await a.get("/.well-known/agent-card.json")
        assert card.status_code == 200 and x.bid not in card.text and x.w.aid not in card.text
        extended = await a.post(
            "/a2a/v1",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "GetExtendedAgentCard",
                "params": {"tenant": x.tenant},
            },
        )
        assert extended.status_code == 200 and x.bid in extended.text
        assert x.w.family not in extended.text and x.keys[0] not in extended.text


@pytest.mark.parametrize("method", ["SendMessage", "GetExtendedAgentCard"])
async def test_pre_auth_limits_precede_verification(
    exchange: Any, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    import agents_collective.a2a.handler as module

    x = exchange
    calls = []

    async def forbidden(*args: Any, **kwargs: Any) -> Any:
        calls.append(True)
        raise AssertionError("verifier reached after preauth throttle")

    monkeypatch.setattr(module, "verify_api_key_in_transaction", forbidden)
    x.w.h.settings.rl_api_auth_per_minute = 2
    headers = {"Authorization": "Bearer malformed", "A2A-Version": "1.0"}
    for _ in range(2):
        result = await x.w.b.post(
            "/a2a/v1",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": {}},
        )
        assert result.status_code == 401
    result = await x.w.b.post(
        "/a2a/v1",
        headers={"Authorization": "Bearer " + x.keys[0], "A2A-Version": "1.0"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": {"tenant": x.tenant}},
    )
    assert result.status_code == 429 and not calls


@pytest.mark.parametrize("case", ["oauth", "unknown", "secret", "duplicate", "query", "unbound"])
async def test_direct_rejections_do_not_echo(exchange: Any, case: str) -> None:
    from agents_collective.auth.api_keys import issue_api_key

    x = exchange
    params = MessageToDict(request(x))
    headers: Any = {"Authorization": "Bearer " + x.keys[0], "A2A-Version": "1.0"}
    target = "/a2a/v1"
    if case == "oauth":
        headers["Authorization"] = "Bearer " + x.w.pair["access_token"]
    if case == "unknown":
        params["unknown_private"] = "unsafe arbitrary input"
    if case == "secret":
        params["message"]["parts"][0]["text"] = x.keys[0]
    if case == "duplicate":
        headers = [
            ("Authorization", "Bearer " + x.keys[0]),
            ("Authorization", "Bearer " + x.keys[1]),
            ("A2A-Version", "1.0"),
        ]
    if case == "query":
        target += "?access_token=unsafe-arbitrary-input"
    if case == "unbound":
        key = await issue_api_key(x.w.h.factory, x.w.h.settings, x.w.actor.user_id, "Unbound")
        headers["Authorization"] = "Bearer " + key.full_key
    result = await x.w.b.post(
        target,
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": params},
    )
    assert result.status_code >= 400 or "error" in result.json()
    assert x.keys[0] not in result.text and "unsafe arbitrary input" not in result.text


def test_sdk_debug_logging_drops_arbitrary_body_and_exception() -> None:
    marker = "arbitrary-private-transcript"
    record = logging.LogRecord(
        "a2a.server.routes.jsonrpc_dispatcher",
        logging.DEBUG,
        "",
        0,
        "Request body: %s",
        (marker,),
        (ValueError, ValueError(marker), None),
    )
    record.private_extra = marker
    assert RedactingFilter().filter(record)
    assert marker not in JsonFormatter().format(record)
    assert not record.exc_info


@pytest.mark.parametrize("method", ["SendStreamingMessage", "SubscribeToTask"])
async def test_streaming_explicitly_unsupported(exchange: Any, method: str) -> None:
    x = exchange
    params = (
        MessageToDict(request(x))
        if method == "SendStreamingMessage"
        else {"tenant": x.tenant, "id": str(uuid4())}
    )
    result = await x.w.b.post(
        "/a2a/v1",
        headers={"Authorization": "Bearer " + x.keys[0], "A2A-Version": "1.0"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )
    assert result.status_code == 200 and result.json()["error"]["code"] == -32004
    assert "text/event-stream" not in result.headers["content-type"]


def test_public_card_required_fields() -> None:
    from a2a.utils.proto_utils import validate_proto_required_fields

    from agents_collective.config import CollectiveSettings

    validate_proto_required_fields(public_card(CollectiveSettings(_env_file=None)))

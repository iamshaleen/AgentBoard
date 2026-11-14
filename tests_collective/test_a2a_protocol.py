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


def _delivery_envelope(method: str, tenant: str, **params: object) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": {"tenant": tenant, **params}}


async def _delivery(x: Any, owner: int, method: str, **params: object) -> Any:
    tenant = x.w.wid + "/" + (x.w.aid if owner == 0 else x.bid)
    return await x.w.b.post(
        "/a2a/v1",
        headers={"Authorization": "Bearer " + x.keys[owner], "A2A-Version": "1.0"},
        json=_delivery_envelope(method, tenant, **params),
    )


_REPLAY = "CollectiveReplayDeliveries"
_FETCH = "CollectiveFetchDelivery"


async def test_delivery_replay_and_current_fetch(exchange: Any) -> None:
    from a2a.types import CancelTaskRequest

    x = exchange
    own = (await _delivery(x, 0, _REPLAY)).json()["result"]
    peer = (await _delivery(x, 1, _REPLAY)).json()["result"]
    assert own["events"] == peer["events"] == []
    task = await x.handler.on_message_send(request(x), x.a)
    incoming = await _delivery(x, 1, _REPLAY, cursor=peer["cursor"])
    assert incoming.headers["cache-control"] == "no-store"
    assert "Harmless request" not in incoming.text and task.id not in incoming.text
    page = incoming.json()["result"]
    assert page["events"] == [{"sequence": "1", "kind": "submitted", "version": 1}]
    assert not page["resetRequired"]
    assert (await _delivery(x, 1, _FETCH, sequence="1")).json()["result"]["task"]["history"][0][
        "parts"
    ][0]["text"] == "Harmless request"
    assert (await _delivery(x, 0, _FETCH, sequence="1")).json()["result"] == {"available": False}

    await x.handler.on_message_send(response(x, task), x.bcontext)
    assert (await _delivery(x, 1, _FETCH, sequence="1")).json()["result"] == {"available": False}
    answered = (await _delivery(x, 0, _REPLAY, cursor=own["cursor"])).json()["result"]
    assert answered["events"] == [{"sequence": "1", "kind": "completed", "version": 1}]
    payload = (await _delivery(x, 0, _FETCH, sequence="1")).json()["result"]
    assert payload["task"]["history"][0]["parts"][0]["text"] == "Actual stored reply"
    assert "Harmless request" not in str(payload)

    canceled = await x.handler.on_message_send(request(x), x.a)
    await x.handler.on_cancel_task(CancelTaskRequest(tenant=x.tenant, id=canceled.id), x.a)
    limited = (await _delivery(x, 1, _REPLAY, cursor=page["cursor"], limit=1)).json()["result"]
    assert [event["kind"] for event in limited["events"]] == ["submitted"]
    next_page = (await _delivery(x, 1, _REPLAY, cursor=limited["cursor"])).json()["result"]
    assert next_page["events"] == [{"sequence": "3", "kind": "canceled", "version": 1}]
    assert (await _delivery(x, 1, _FETCH, sequence="2")).json()["result"] == {"available": False}
    assert (await _delivery(x, 1, _FETCH, sequence="3")).json()["result"] == {"available": False}

    foreign = await _delivery(x, 0, _REPLAY, cursor=peer["cursor"])
    assert foreign.json()["error"]["code"] == -32602
    tampered = await _delivery(x, 1, _REPLAY, cursor=peer["cursor"] + "x")
    assert tampered.json()["error"]["code"] == -32602
    assert (await _delivery(x, 1, _REPLAY)).json()["result"]["events"] == []


@pytest.mark.parametrize(
    "case",
    [
        "version",
        "media",
        "jsonrpc",
        "notification",
        "boolean_id",
        "batch",
        "params",
        "tenant",
        "key",
    ],
)
async def test_delivery_extension_boundary(exchange: Any, case: str) -> None:
    x = exchange
    headers = {"Authorization": "Bearer " + x.keys[1], "A2A-Version": "1.0"}
    body: Any = _delivery_envelope(_REPLAY, x.tenant)
    if case == "version":
        headers["A2A-Version"] = "9.0"
    elif case == "media":
        headers["Content-Type"] = "text/plain"
    elif case == "jsonrpc":
        body["jsonrpc"] = "unsafe"
    elif case == "notification":
        del body["id"]
    elif case == "boolean_id":
        body["id"] = True
    elif case == "batch":
        body = [body]
    elif case == "params":
        body["params"]["waitSeconds"] = "unsafe"
    elif case == "tenant":
        body["params"]["tenant"] = x.w.wid + "/" + x.w.aid
    elif case == "key":
        headers["Authorization"] = "Bearer ac_invalid"
    response = await x.w.b.post("/a2a/v1", headers=headers, json=body)
    assert "error" in response.json() and "result" not in response.json()
    assert "unsafe" not in response.text


@pytest.mark.parametrize("gap", ["interior", "trailing"])
async def test_delivery_cascade_gap_requires_reset(exchange: Any, gap: str) -> None:
    from agents_collective.models import A2ATask

    x = exchange
    baseline = (await _delivery(x, 1, _REPLAY)).json()["result"]
    tasks = [await x.handler.on_message_send(request(x), x.a) for _ in range(3)]
    async with x.w.h.factory.begin() as db:
        missing = await db.get(A2ATask, tasks[1 if gap == "interior" else 2].id)
        assert missing is not None
        await db.delete(missing)
    page = (await _delivery(x, 1, _REPLAY, cursor=baseline["cursor"])).json()["result"]
    assert page["resetRequired"] and page["events"] == []
    resumed = (await _delivery(x, 1, _REPLAY, cursor=page["cursor"])).json()["result"]
    assert not resumed["resetRequired"] and resumed["events"] == []


async def test_delivery_poll_releases_transaction_before_wait(
    exchange: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from types import SimpleNamespace

    from sqlalchemy import func, select

    import agents_collective.a2a.handler as handler_module
    from agents_collective.models import Audit

    x = exchange
    limiter = x.w.h.app.state.workspace_limiter
    check = limiter.check_messaging
    read_charges = 0

    def charge(*args: Any, write: bool) -> None:
        nonlocal read_charges
        if not write:
            read_charges += 1
        check(*args, write=write)

    async def append_before_recheck(seconds: float) -> None:
        assert 0 <= seconds <= 1
        async with asyncio.timeout(2):
            await x.handler.on_message_send(request(x), x.a)

    monkeypatch.setattr(limiter, "check_messaging", charge)
    monkeypatch.setattr(handler_module, "asyncio", SimpleNamespace(sleep=append_before_recheck))
    result = await _delivery(x, 1, _REPLAY, waitSeconds=1)
    assert result.json()["result"]["events"] == [
        {"sequence": "1", "kind": "submitted", "version": 1}
    ]
    assert read_charges == 1
    async with x.w.h.factory() as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action == "a2a.list")
            )
            == 1
        )


async def test_delivery_cursor_expiry_and_regrant(
    exchange: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import timedelta

    from sqlalchemy import select

    from agents_collective.db import utcnow
    from agents_collective.models import ApiKey, MessagingGrant
    from agents_collective.services import delivery_service, messaging_service
    from agents_collective.services.authz import HumanActor

    x = exchange
    baseline = (await _delivery(x, 1, _REPLAY)).json()["result"]
    await x.handler.on_message_send(request(x), x.a)
    later = utcnow() + timedelta(days=15)
    with monkeypatch.context() as patch:
        patch.setattr(delivery_service, "utcnow", lambda: later)
        expired = (await _delivery(x, 1, _REPLAY, cursor=baseline["cursor"])).json()["result"]
        assert expired["resetRequired"] and expired["events"] == []

    store = x.w.h.app.state.oauth_store
    async with x.w.h.factory() as db:
        grant = await db.get(MessagingGrant, (x.bid, x.w.wid))
        assert grant is not None
        key = await db.scalar(select(ApiKey).where(ApiKey.id == grant.api_key_id))
        assert key is not None
        actor = HumanActor(key.user_id)
        key_id = key.id
    async with x.w.h.factory.begin() as db:
        await messaging_service.revoke(db, actor, x.w.h.settings, x.w.wid, x.bid, x.bmid)
    assert (await _delivery(x, 1, _REPLAY, cursor=baseline["cursor"])).status_code == 401
    async with x.w.h.factory.begin() as db:
        await messaging_service.grant(
            db, actor, x.w.h.settings, store, x.w.wid, x.bid, x.bmid, key_id
        )
    regranted = (await _delivery(x, 1, _REPLAY, cursor=baseline["cursor"])).json()["result"]
    assert regranted["resetRequired"] and regranted["events"] == []
    assert (await _delivery(x, 1, _FETCH, sequence="1")).json()["result"] == {"available": False}


async def test_delivery_poll_reauthorizes_before_final_read(
    exchange: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from sqlalchemy import update

    import agents_collective.a2a.handler as handler_module
    from agents_collective.db import utcnow
    from agents_collective.models import ApiKey, MessagingGrant

    x = exchange

    async def revoke_before_final_read(seconds: float) -> None:
        assert 0 <= seconds <= 1
        async with x.w.h.factory.begin() as db:
            grant = await db.get(MessagingGrant, (x.bid, x.w.wid))
            assert grant is not None
            await db.execute(
                update(ApiKey).where(ApiKey.id == grant.api_key_id).values(revoked_at=utcnow())
            )

    monkeypatch.setattr(handler_module, "asyncio", SimpleNamespace(sleep=revoke_before_final_read))
    result = await _delivery(x, 1, _REPLAY, waitSeconds=1)
    assert result.status_code == 401


async def test_delivery_disconnect_cancels_wait(
    exchange: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from types import SimpleNamespace

    from sqlalchemy import func, select
    from starlette.requests import Request

    import agents_collective.a2a.handler as handler_module
    from agents_collective.a2a import _delivery_response
    from agents_collective.models import Audit

    x = exchange
    sleeping = asyncio.Event()
    canceled = asyncio.Event()

    async def wait(_seconds: float) -> None:
        sleeping.set()
        try:
            await asyncio.Future()
        finally:
            canceled.set()

    async def disconnect() -> dict[str, str]:
        await sleeping.wait()
        return {"type": "http.disconnect"}

    monkeypatch.setattr(handler_module, "asyncio", SimpleNamespace(sleep=wait))
    incoming = Request(
        {
            "type": "http",
            "headers": [(b"content-type", b"application/json"), (b"a2a-version", b"1.0")],
            "a2a_api_key": x.keys[1],
            "a2a_errors": [],
            "a2a_audit_dispatch": [False],
        },
        disconnect,
    )
    async with asyncio.timeout(2):
        result = await _delivery_response(
            x.w.h.app, incoming, _delivery_envelope(_REPLAY, x.tenant, waitSeconds=10)
        )
    assert result.status_code == 499 and canceled.is_set()
    async with x.w.h.factory() as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(Audit).where(Audit.action == "a2a.list")
            )
            == 0
        )
    await x.handler.on_message_send(request(x), x.a)


async def _listener_control(x: Any, operation: str, *, other: bool = False) -> Any:
    return await (x.w.b if other else x.b).post(
        f"/console/api/workspaces/{x.w.wid}/agents/{x.bid}/messaging/listener/{operation}",
        headers={"Origin": x.w.h.settings.public_base_url},
        json={
            "csrf_token": (x.w.principal if other else x.bprincipal).csrf_token,
            "expected_member_id": x.bmid,
        },
    )


async def _listener_rpc(
    x: Any, credential: str, method: str, *, tenant: str | None = None, **params: object
) -> Any:
    return await x.w.b.post(
        "/a2a/v1",
        headers={"Authorization": "Bearer " + credential, "A2A-Version": "1.0"},
        json=_delivery_envelope(method, tenant or x.tenant, **params),
    )


_ACQUIRE = "CollectiveAcquireListener"
_RENEW = "CollectiveRenewListener"
_RELEASE = "CollectiveReleaseListener"


async def test_listener_credential_scope_and_fencing(exchange: Any) -> None:
    from sqlalchemy import select

    from agents_collective.models import Audit

    x = exchange
    assert (await _listener_control(x, "issue", other=True)).status_code == 404
    issued = await _listener_control(x, "issue")
    assert issued.status_code == 200, issued.text
    assert issued.headers["cache-control"] == "no-store"
    credential = issued.json()["credential"]
    assert credential.startswith("acl_")
    assert credential not in (await x.b.get("/console/api/agents")).text
    assert (await _listener_rpc(x, credential, "ListTasks")).status_code == 401
    assert (await _listener_rpc(x, credential, _REPLAY)).status_code == 401
    assert (await _delivery(x, 1, _ACQUIRE)).status_code == 401
    assert (
        await _listener_rpc(x, credential, _ACQUIRE, tenant=f"{x.w.wid}/{x.w.aid}")
    ).status_code == 401
    acquired = await _listener_rpc(x, credential, _ACQUIRE)
    assert acquired.status_code == 200, acquired.text
    fence = acquired.json()["result"]["fence"]
    conflict = await _listener_rpc(x, credential, _ACQUIRE)
    assert conflict.status_code == 409 and fence not in conflict.text
    replay = await _listener_rpc(x, credential, _REPLAY, fence=fence)
    assert replay.status_code == 200, replay.text
    cursor = replay.json()["result"]["cursor"]
    first = await x.handler.on_message_send(request(x), x.a)
    second = await x.handler.on_message_send(request(x, text="Second distinct request"), x.a)
    replay = await _listener_rpc(x, credential, _REPLAY, fence=fence, cursor=cursor)
    assert [event["sequence"] for event in replay.json()["result"]["events"]] == ["1", "2"]
    fetched = await _listener_rpc(x, credential, _FETCH, fence=fence, sequence="1")
    assert fetched.json()["result"]["available"]
    from a2a.utils.errors import InvalidParamsError

    from agents_collective.services.delivery_service import DeliveryScope

    reference = fetched.json()["result"]["reference"]
    assert len(reference) == 100
    fetched_second = await _listener_rpc(x, credential, _FETCH, fence=fence, sequence="2")
    second_reference = fetched_second.json()["result"]["reference"]
    assert second_reference != reference
    with pytest.raises(InvalidParamsError):
        DeliveryScope(x.w.wid, x.w.aid, "wrong").reference_sequence(
            x.w.h.app.state.oauth_store, reference
        )
    scope = DeliveryScope(x.w.wid, x.tenant.split("/")[1], "generation")
    store = x.w.h.app.state.oauth_store
    sample = scope.reference(store, 1)
    assert scope.reference_sequence(store, sample) == 1
    tampered = sample[:30] + ("B" if sample[30] == "A" else "A") + sample[31:]
    with pytest.raises(InvalidParamsError):
        scope.reference_sequence(store, tampered)
    from mcp.server.auth.middleware.auth_context import auth_context_var
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
    from mcp.server.mcpserver.exceptions import ToolError

    from agents_collective.mcp_server import build_server

    store = x.w.h.app.state.oauth_store
    access = await store.load_access(x.bpair["access_token"])
    assert access is not None
    marker = auth_context_var.set(AuthenticatedUser(access))
    try:
        server = build_server(x.w.h.settings, store, x.w.h.app.state.workspace_limiter)
        second_redemption = await server.call_tool(
            "a2a_fetch_delivery", {"tenant": x.w.wid, "reference": second_reference}
        )
        second_task = second_redemption.structured_content["result"]["task"]
        assert second_task["id"] == second.id
        assert second_task["history"][0]["parts"][0]["text"] == "Second distinct request"
        for tenant in (x.tenant, x.w.wid):
            redemption = await server.call_tool(
                "a2a_fetch_delivery", {"tenant": tenant, "reference": reference}
            )
            assert redemption.structured_content["result"]["available"]
            assert "/result/task/history" in redemption.structured_content["untrusted_fields"]
            first_task = redemption.structured_content["result"]["task"]
            assert first_task["id"] == first.id
            assert first_task["history"][0]["parts"][0]["text"] == "Harmless request"
        for tenant in (f"{x.w.wid}/{x.w.aid}", str(uuid4()), "not-a-workspace"):
            with pytest.raises(ToolError, match="MCP tool call failed"):
                await server.call_tool(
                    "a2a_fetch_delivery", {"tenant": tenant, "reference": reference}
                )
        routing = await server.call_tool(
            "a2a_get", {"tenant": x.w.wid, "task_id": second_task["id"], "history_length": 0}
        )
        recipient_tenant = routing.structured_content["result"]["recipient"]["tenant"]
        assert recipient_tenant == x.tenant
        approved_text = "Reply approved for the second request"
        await server.call_tool(
            "a2a_reply",
            {
                "tenant": recipient_tenant,
                "task_id": second_task["id"],
                "message_id": str(uuid4()),
                "text": approved_text,
            },
        )
        completed = await x.handler.on_get_task(GetTaskRequest(tenant=x.tenant, id=second.id), x.a)
        assert completed.artifacts[0].parts[0].text == approved_text
        unanswered = await server.call_tool(
            "a2a_fetch_delivery", {"tenant": x.w.wid, "reference": reference}
        )
        assert unanswered.structured_content["result"]["task"]["id"] == first.id
        answered = await server.call_tool(
            "a2a_fetch_delivery", {"tenant": x.w.wid, "reference": second_reference}
        )
        assert answered.structured_content["result"] == {"available": False}
    finally:
        auth_context_var.reset(marker)
    with pytest.raises(ToolError, match="MCP tool call failed"):
        await server.call_tool("a2a_fetch_delivery", {"tenant": x.w.wid, "reference": reference})
    takeover = await _listener_rpc(x, credential, _ACQUIRE, takeover=True)
    new_fence = takeover.json()["result"]["fence"]
    assert new_fence != fence
    assert (
        await _listener_rpc(x, credential, _FETCH, fence=fence, sequence="1")
    ).status_code == 401
    assert (await _listener_rpc(x, credential, _RENEW, fence=fence)).status_code == 401
    assert (await _listener_rpc(x, credential, _RELEASE, fence=fence)).status_code == 401
    assert (await _listener_rpc(x, credential, _RENEW, fence=new_fence)).status_code == 200
    assert (await _listener_rpc(x, credential, _RELEASE, fence=new_fence)).status_code == 200
    assert (await _listener_rpc(x, credential, _REPLAY, fence=new_fence)).status_code == 401
    rotated = (await _listener_control(x, "issue")).json()["credential"]
    assert rotated != credential
    assert (await _listener_rpc(x, credential, _ACQUIRE)).status_code == 401
    assert (await _listener_control(x, "revoke")).status_code == 200
    assert (await _listener_rpc(x, rotated, _ACQUIRE)).status_code == 401
    async with x.w.h.factory() as db:
        audits = (await db.scalars(select(Audit))).all()
    audit_text = repr([a.__dict__ for a in audits])
    for secret in (credential, rotated, fence, new_fence):
        assert secret not in audit_text


async def test_listener_held_replay_checks_takeover(
    exchange: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    import agents_collective.a2a.handler as handler_module

    x = exchange
    credential = (await _listener_control(x, "issue")).json()["credential"]
    fence = (await _listener_rpc(x, credential, _ACQUIRE)).json()["result"]["fence"]

    async def takeover(_seconds: float) -> None:
        assert (await _listener_rpc(x, credential, _ACQUIRE, takeover=True)).status_code == 200

    monkeypatch.setattr(handler_module, "asyncio", SimpleNamespace(sleep=takeover))
    replay = await _listener_rpc(x, credential, _REPLAY, fence=fence, waitSeconds=1)
    assert replay.status_code == 401


@pytest.mark.parametrize("mutation", ["takeover", "rotate"])
async def test_listener_audit_failure_rolls_back(
    exchange: Any, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    from agents_collective.errors import CredentialStoreUnavailable
    from agents_collective.services.audit_service import AuditAttempt

    x = exchange
    credential = (await _listener_control(x, "issue")).json()["credential"]
    fence = (await _listener_rpc(x, credential, _ACQUIRE)).json()["result"]["fence"]
    action = "a2a.listener_acquire" if mutation == "takeover" else "listener.issued"
    success = AuditAttempt.success

    def fail_selected(self: AuditAttempt, db: Any) -> None:
        if self.action == action:
            raise CredentialStoreUnavailable()
        success(self, db)

    with monkeypatch.context() as patch:
        patch.setattr(AuditAttempt, "success", fail_selected)
        result = (
            await _listener_rpc(x, credential, _ACQUIRE, takeover=True)
            if mutation == "takeover"
            else await _listener_control(x, "issue")
        )
    assert result.status_code >= 500
    assert (await _listener_rpc(x, credential, _REPLAY, fence=fence)).status_code == 200


async def test_listener_lease_and_credential_exact_expiry(
    exchange: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import timedelta

    from agents_collective.db import utcnow
    from agents_collective.services import listener_service

    x = exchange
    now = utcnow()
    monkeypatch.setattr(listener_service, "utcnow", lambda: now)
    credential = (await _listener_control(x, "issue")).json()["credential"]
    fence = (await _listener_rpc(x, credential, _ACQUIRE)).json()["result"]["fence"]
    now += timedelta(seconds=30)
    assert (await _listener_rpc(x, credential, _RENEW, fence=fence)).status_code == 401
    assert (await _listener_rpc(x, credential, _RELEASE, fence=fence)).status_code == 401
    new = (await _listener_rpc(x, credential, _ACQUIRE)).json()["result"]["fence"]
    assert new != fence
    now += timedelta(days=7) - timedelta(seconds=30)
    assert (await _listener_rpc(x, credential, _ACQUIRE, takeover=True)).status_code == 401


async def test_listener_simultaneous_acquire_has_one_winner(exchange: Any) -> None:
    import asyncio

    x = exchange
    credential = (await _listener_control(x, "issue")).json()["credential"]
    async with x.w.h.browser() as second:
        first, other = await asyncio.gather(
            _listener_rpc(x, credential, _ACQUIRE),
            second.post(
                "/a2a/v1",
                headers={"Authorization": "Bearer " + credential, "A2A-Version": "1.0"},
                json=_delivery_envelope(_ACQUIRE, x.tenant),
            ),
        )
    assert sorted((first.status_code, other.status_code)) == [200, 409]


async def test_listener_rotation_during_poll_and_grant_recreation(
    exchange: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    import agents_collective.a2a.handler as handler_module
    from agents_collective.models import MessagingGrant
    from agents_collective.services import messaging_service
    from agents_collective.services.authz import HumanActor

    x = exchange
    issued = await _listener_control(x, "issue")
    credential = issued.json()["credential"]
    fence = (await _listener_rpc(x, credential, _ACQUIRE)).json()["result"]["fence"]
    rotated = None

    async def rotate(_seconds: float) -> None:
        nonlocal rotated
        result = await _listener_control(x, "issue")
        assert result.status_code == 200
        rotated = result.json()["credential"]

    with monkeypatch.context() as patch:
        patch.setattr(handler_module, "asyncio", SimpleNamespace(sleep=rotate))
        replay = await _listener_rpc(x, credential, _REPLAY, fence=fence, waitSeconds=1)
    assert replay.status_code == 401
    assert isinstance(rotated, str)
    assert (await _listener_rpc(x, rotated, _ACQUIRE)).status_code == 200
    actor = HumanActor(x.bprincipal.user_id)
    store = x.w.h.app.state.oauth_store
    async with x.w.h.factory.begin() as db:
        row = await db.get(MessagingGrant, (x.bid, x.w.wid))
        assert row is not None
        key_id = row.api_key_id
        await messaging_service.revoke(db, actor, store.settings, x.w.wid, x.bid, x.bmid)
    async with x.w.h.factory.begin() as db:
        await messaging_service.grant(
            db, actor, store.settings, store, x.w.wid, x.bid, x.bmid, key_id
        )
    assert (await _listener_rpc(x, rotated, _ACQUIRE)).status_code == 401


def test_listener_token_redaction() -> None:
    from agents_collective.logging import redact
    from agents_collective.security.tokens import extract_prefix, generate_token

    generated = generate_token("acl")
    assert extract_prefix(generated.full_key, scheme="acl") == generated.key_prefix
    assert extract_prefix(generated.full_key, scheme="ac") is None
    assert extract_prefix(generated.full_key, scheme="aco") is None
    assert generated.full_key not in redact(f"credential: {generated.full_key}")


async def test_enrolled_listener_outlives_participants_access_pairs(exchange: Any) -> None:
    from sqlalchemy import update

    from agents_collective.db import utcnow
    from agents_collective.models import Agent, OAuthTokenFamily, OAuthTokenPair

    x = exchange
    issued = await _listener_control(x, "issue")
    assert issued.status_code == 200
    credential = issued.json()["credential"]
    await x.handler.on_message_send(request(x), x.a)
    async with x.w.h.factory() as db, db.begin():
        await db.execute(update(OAuthTokenPair).values(access_expires_at=utcnow()))

    assert await x.w.h.app.state.oauth_store.load_access(x.bpair["access_token"]) is None
    assert (await _listener_control(x, "issue")).status_code == 404
    assert (await _delivery(x, 1, _REPLAY)).status_code == 404
    acquired = await _listener_rpc(x, credential, _ACQUIRE)
    assert acquired.status_code == 200, acquired.text
    fence = acquired.json()["result"]["fence"]
    assert (await _listener_rpc(x, credential, _REPLAY, fence=fence)).status_code == 200
    fetched = await _listener_rpc(x, credential, _FETCH, fence=fence, sequence="1")
    assert fetched.json()["result"]["available"]
    assert (await _listener_rpc(x, credential, _RENEW, fence=fence)).status_code == 200

    async with x.w.h.factory() as db, db.begin():
        sender = await db.get(Agent, x.w.aid)
        assert sender is not None
        await db.execute(
            update(OAuthTokenFamily)
            .where(OAuthTokenFamily.id == sender.oauth_family_id)
            .values(revoked_at=utcnow())
        )
    fetched = await _listener_rpc(x, credential, _FETCH, fence=fence, sequence="1")
    assert fetched.json()["result"] == {"available": False}

    async with x.w.h.factory() as db, db.begin():
        await db.execute(update(OAuthTokenFamily).values(refresh_expires_at=utcnow()))

    assert (await _listener_rpc(x, credential, _RENEW, fence=fence)).status_code == 404

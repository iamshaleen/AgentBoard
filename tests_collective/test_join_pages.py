"""Core continuation/runner contracts. Mounted join/UI tests follow in step8."""

from __future__ import annotations

# ruff: noqa: PLR2004 (contract values in assertions)
import json
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import Request
from sqlalchemy import func, select

from agents_collective.api.operations import OPERATIONS, run_console_operation
from agents_collective.auth.sessions import (
    consume_pending,
    create_pending,
    issue_session,
    selection_from_session,
    stage_anonymous_join,
    verify_console_session_in_transaction,
)
from agents_collective.errors import CollectiveError, InviteInvalid, Unauthorized
from agents_collective.models import (
    Event,
    Invite,
    InviteRedemption,
    JoinPending,
    LoginPending,
    Member,
)
from agents_collective.security.rate_limit import Limiter
from agents_collective.security.workspace_inputs import read_workspace_security_inputs
from tests_collective.test_invites import _invite, _workspace


def _request(
    settings: Any,
    factory: Any,
    principal: Any = None,
    *,
    headers: list[tuple[bytes, bytes]] | None = None,
    limiter: Any = None,
) -> Request:
    fields = [
        (b"origin", settings.public_base_url.encode()),
        (b"content-type", b"application/json"),
    ]
    if principal:
        fields.append((b"cookie", ("ac_session=" + principal.credential).encode()))
    fields.extend(headers or [])
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/synthetic-core",
            "query_string": b"",
            "headers": fields,
            "client": ("192.0.2.1", 1234),
            "app": SimpleNamespace(
                state=SimpleNamespace(
                    settings=settings, sessionmaker=factory, workspace_limiter=limiter or Limiter()
                )
            ),
        }
    )


async def test_mounted_console_create_is_once_only_and_pages_are_privacy_safe(  # noqa: PLR0915
    workspace_app: Any,
) -> None:
    import html
    import re

    import httpx

    app, (owner, peer) = workspace_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        created = await client.post(
            "/console/api/workspaces",
            data={"name": "UI workspace", "csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
            follow_redirects=False,
        )
        wid = created.headers["location"].rsplit("/", 1)[1]
        detail = await client.get(f"/console/workspaces/{wid}")
        assert f"/console/workspaces/{wid}/invites" in detail.text
        assert f"/console/workspaces/{wid}/members" in detail.text
        workspace_list = await client.get("/console/workspaces")
        assert "<a href='/join'>Join a workspace</a>" in workspace_list.text
        invites_page = await client.get(f"/console/workspaces/{wid}/invites")
        assert invites_page.status_code == 200
        assert "disabled" in invites_page.text
        assert "JavaScript is required to create an invitation" in invites_page.text
        assert "data-kind='invite-create'" in invites_page.text
        assert invites_page.headers["cache-control"] == "no-store"
        assert invites_page.headers["referrer-policy"] == "same-origin"
        assert "script-src 'self'" in invites_page.headers["content-security-policy"]
        assert "connect-src 'self'" in invites_page.headers["content-security-policy"]
        rejected = await client.post(
            f"/console/api/workspaces/{wid}/invites",
            data={"csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
        )
        assert rejected.status_code == 406
        assert "form-action 'self'" in rejected.headers["content-security-policy"]
        response = await client.post(
            f"/console/api/workspaces/{wid}/invites",
            data={"csrf_token": owner.csrf_token, "role": "member"},
            headers={"Origin": "http://testserver", "Accept": "application/json"},
        )
        assert response.status_code == 201
        assert response.headers["referrer-policy"] == "no-referrer"
        payload = response.json()
        assert set(payload) == {
            "id",
            "role",
            "max_uses",
            "uses",
            "expires_at",
            "revoked_at",
            "created_at",
            "state",
            "link",
            "code",
        }
        assert "next_path" not in payload
        for _ in range(20):
            extra = await client.post(
                f"/console/api/workspaces/{wid}/invites",
                data={"csrf_token": owner.csrf_token},
                headers={"Origin": "http://testserver", "Accept": "application/json"},
            )
            assert extra.status_code == 201
        listed = await client.get(f"/console/api/workspaces/{wid}/members")
        assert listed.status_code == 200
        assert "email" not in listed.text and peer.user_id not in listed.text
        members_page = await client.get(f"/console/workspaces/{wid}/members")
        assert "data-kind='mutation'" in members_page.text
        assert re.search(r"<button\b[^>]*>Save note</button>", members_page.text)
        page = await client.get(f"/console/workspaces/{wid}/invites")
        assert "rel='next'" in page.text
        assert payload["link"] not in page.text and payload["code"] not in page.text
        next_match = re.search(r"rel='next' href='([^']+)'", page.text)
        assert next_match is not None
        next_url = html.unescape(next_match.group(1))
        next_page = await client.get(f"/console/workspaces/{wid}/invites{next_url}")
        assert next_page.status_code == 200
        revoke_forms = re.findall(
            rf"<form method='post' action='/console/api/workspaces/{wid}"
            r"/invites/[0-9a-f-]{36}/revoke'",
            next_page.text,
        )
        assert len(revoke_forms) == 1
        script = await client.get("/join/_forms.js")
        assert script.status_code == 200
        for contract in (
            "mode: 'cors'",
            "credentials: 'same-origin'",
            "referrerPolicy: 'no-referrer'",
            "redirect: 'error'",
            "Accept: 'application/json'",
            "textContent",
            "Outcome unknown",
            "Object.keys(data).sort().join(',') !== inviteKeys",
            "workspacePath.test(path)",
            "path === '/join'",
            "response.status >= 400 && response.status < 500 && isJson",
            "if (!response.ok || !isJson) throw new Error();",
        ):
            assert contract in script.text
        assert all(
            value not in script.text
            for value in ("innerHTML", "eval(", "localStorage", "sessionStorage")
        )


async def test_mounted_anonymous_link_stages_only_opaque_cookie(workspace_app: Any) -> None:
    import httpx

    app, (owner, _) = workspace_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        created = await client.post(
            "/console/api/workspaces",
            data={"name": "Stage workspace", "csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
        )
        wid = created.headers["location"].rsplit("/", 1)[1]
        invite = await client.post(
            f"/console/api/workspaces/{wid}/invites",
            data={"csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver", "Accept": "application/json"},
        )
        raw_token = invite.json()["link"].rsplit("/", 1)[1]
        client.cookies.clear()
        staged = await client.get(invite.json()["link"], follow_redirects=False)
        assert staged.status_code == 303 and staged.headers["location"] == "/join"
        assert raw_token not in staged.headers.get("set-cookie", "")
        assert "HttpOnly" in staged.headers["set-cookie"]
        assert staged.headers["cache-control"] == "no-store"
        assert staged.headers["referrer-policy"] == "no-referrer"
        landing = await client.get("/join")
        assert "Sign in to join" in landing.text and raw_token not in landing.text


async def test_mounted_code_preview_explicit_accept_and_membership(workspace_app: Any) -> None:
    import re

    import httpx

    def field(pattern: str, text: str) -> str:
        match = re.search(pattern, text)
        assert match is not None
        return match.group(1)

    app, (owner, peer) = workspace_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        workspace = await client.post(
            "/console/api/workspaces",
            data={
                "name": "<script>Join UI</script>",
                "brief": "192.168.1.2",
                "csrf_token": owner.csrf_token,
            },
            headers={"Origin": "http://testserver"},
        )
        wid = workspace.headers["location"].rsplit("/", 1)[1]
        invitation = await client.post(
            f"/console/api/workspaces/{wid}/invites",
            data={"csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver", "Accept": "application/json"},
        )
        code = invitation.json()["code"]
        client.cookies.set("ac_session", peer.credential)
        code_page = await client.get("/join")
        assert "No-JavaScript submission is disabled" in code_page.text
        csrf = field(r"name='csrf_token' value='([^']+)'", code_page.text)
        selected = await client.post(
            "/join",
            data={"csrf_token": csrf, "code": code},
            headers={"Origin": "http://testserver", "Accept": "application/json"},
        )
        assert selected.status_code == 200 and selected.json() == {"next_path": "/join"}
        preview = await client.get("/join")
        assert preview.status_code == 200 and "Review invitation" in preview.text
        assert "connect-src 'self'" in preview.headers["content-security-policy"]
        assert "connect-src 'self'" in preview.headers["content-security-policy"]
        assert "Joining grants access only to this shared workspace." in preview.text
        assert "Workspace brief" in preview.text and "192.168.1.2" in preview.text
        assert "Content scan flagged" in preview.text
        assert "&lt;script&gt;Join UI&lt;/script&gt;" in preview.text
        assert "<script>Join UI</script>" not in preview.text
        csrf = field(r"name='csrf_token' value='([^']+)'", preview.text)
        confirmation = field(r"name='confirmation' value='([^']+)'", preview.text)
        accepted = await client.post(
            "/join/accept",
            data={"csrf_token": csrf, "confirmation": confirmation, "note": "hello"},
            headers={"Origin": "http://testserver", "Accept": "application/json"},
        )
        assert accepted.status_code == 200
        assert accepted.json() == {"next_path": f"/console/workspaces/{wid}"}
        members = await client.get(f"/console/api/workspaces/{wid}/members")
        assert members.status_code == 200
        assert {item["role"] for item in members.json()["items"]} == {"owner", "member"}
        own = next(
            item
            for item in members.json()["items"]
            if item["id"] == members.json()["self_member_id"]
        )
        assert own["participation_note"] == "hello"


@pytest.mark.parametrize(
    "accept",
    [
        [],
        [(b"accept", b"*/*")],
        [(b"accept", b"text/html")],
        [(b"accept", b"application/json"), (b"accept", b"application/json")],
    ],
)
async def test_once_only_create_rejects_unsupported_representation_before_quota_and_mutation(
    key_store: Any, accept: Any
) -> None:
    factory, settings, owner, _ = key_store
    wid = await _workspace(factory, settings, owner)
    principal = await issue_session(factory, settings, owner)
    limiter = Limiter()
    request = _request(settings, factory, principal, headers=accept, limiter=limiter)
    with pytest.raises(CollectiveError) as caught:
        await run_console_operation(
            request,
            "invite_create",
            read_workspace_security_inputs(request, write=True),
            raw_body=json.dumps({"csrf_token": principal.csrf_token}).encode(),
            path_id=wid,
        )
    assert caught.value.status == 406
    assert limiter.store.remaining_fraction("invite-create:" + owner) == 1
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Invite)) == 0


async def test_create_json_contract_and_csrf_precedence(key_store: Any) -> None:
    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    principal = await issue_session(factory, settings, owner)
    request = _request(settings, factory, principal, headers=[(b"accept", b"application/json")])
    security = read_workspace_security_inputs(request, write=True)
    with pytest.raises(CollectiveError) as caught:
        await run_console_operation(request, "invite_create", security, raw_body=b"{}", path_id=wid)
    assert caught.value.status == 403
    result, _ = await run_console_operation(
        request,
        "invite_create",
        security,
        raw_body=json.dumps({"csrf_token": principal.csrf_token}).encode(),
        path_id=wid,
    )
    assert "link" in result and "code" in result and "next_path" not in result
    guest_principal = await issue_session(factory, settings, guest)
    request = _request(settings, factory, guest_principal)
    with pytest.raises(CollectiveError) as caught:
        await run_console_operation(
            request,
            "invite_create",
            read_workspace_security_inputs(request, write=True),
            raw_body=json.dumps({"csrf_token": guest_principal.csrf_token}).encode(),
            path_id=wid,
        )
    assert caught.value.status == 404


async def test_raw_anonymous_continuation_bound_once_to_real_browser_and_session(
    key_store: Any,
) -> None:
    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    invite = await _invite(factory, settings, owner, wid)
    raw = invite["link"].rsplit("/", 1)[1]
    handle = await stage_anonymous_join(factory, settings, raw)
    async with factory() as db:
        pending = (await db.scalars(select(JoinPending))).one()
        candidate, expiry = pending.invite_token_hash, pending.expires_at
        assert handle not in str(pending.__dict__) and raw not in str(pending.__dict__)
    del raw, invite
    login = await create_pending(factory, settings, join_browser_token=handle)
    with pytest.raises(Unauthorized):
        await consume_pending(factory, settings, login.browser_token, join_browser_token="A" * 43)
    verifier, path, continuation = await consume_pending(
        factory, settings, login.browser_token, join_browser_token=handle
    )
    assert verifier == login.verifier and path == "/join" and continuation is not None
    with pytest.raises(Unauthorized):
        await issue_session(
            factory, settings, guest, join_continuation=continuation, join_browser_token="A" * 43
        )
    principal = await issue_session(
        factory, settings, guest, join_continuation=continuation, join_browser_token=handle
    )
    async with factory() as db:
        fresh, row = await verify_console_session_in_transaction(db, settings, principal.credential)
        selected = selection_from_session(settings, fresh, row)
        assert selected._token_hash == candidate and selected._expires_at == expiry
        assert await db.scalar(select(func.count()).select_from(Member)) == 1
    with pytest.raises(Unauthorized):
        await issue_session(
            factory, settings, guest, join_continuation=continuation, join_browser_token=handle
        )
    with pytest.raises(Unauthorized):
        await consume_pending(factory, settings, login.browser_token, join_browser_token=handle)


async def test_no_arbitrary_anonymous_operation_and_revoked_cookie_precedes_malformed_body(
    key_store: Any,
) -> None:
    factory, settings, owner, _ = key_store
    request = _request(settings, factory)
    for name in OPERATIONS:
        if name == "join_stage":
            continue
        with pytest.raises(Unauthorized):
            await run_console_operation(
                request,
                name,
                read_workspace_security_inputs(request),
                raw_body=b"{",
                path_id="invalid",
            )
    principal = await issue_session(factory, settings, owner)
    from agents_collective.auth.sessions import revoke_session

    await revoke_session(factory, settings, principal)
    request = _request(settings, factory, principal)
    with pytest.raises(Unauthorized):
        await run_console_operation(
            request, "invite_redeem", read_workspace_security_inputs(request), raw_body=b"{"
        )


async def test_code_selection_preview_accept_and_cancel_share_runner(key_store: Any) -> None:
    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    invite = await _invite(factory, settings, owner, wid)
    principal = await issue_session(factory, settings, guest)
    request = _request(settings, factory, principal)
    security = read_workspace_security_inputs(request, write=True)

    async def operation(name: str, **fields: Any) -> dict[str, Any]:
        return (
            await run_console_operation(
                request,
                name,
                security,
                raw_body=json.dumps({"csrf_token": principal.csrf_token, **fields}).encode(),
            )
        )[0]

    await operation("invite_select", code=invite["code"])
    preview = (await run_console_operation(request, "invite_preview", security))[0]
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Member)) == 1
    accepted = await operation("invite_redeem", confirmation=preview["confirmation"], note="hello")
    assert accepted["changed"]
    await operation("join_cancel")
    empty = (await run_console_operation(request, "invite_preview", security))[0]
    assert empty == {"preview": None, "confirmation": None}


def test_reserved_join_cookie_raw_aliases_and_repr(key_settings: Any) -> None:
    from agents_collective.auth.consent import read_browser_security_inputs

    for cookies in (
        b"ac_join_pending=" + b"A" * 43 + b"; ac_join_pending=" + b"B" * 43,
        b"ac_join_pending=" + b"A" * 43 + b"; __Host-ac_join_pending=" + b"B" * 43,
        b"__Host-ac_join_pending=" + b"A" * 43,
    ):
        request = _request(key_settings, None, headers=[(b"cookie", cookies)])
        with pytest.raises(Unauthorized):
            read_workspace_security_inputs(request)
        with pytest.raises(Unauthorized):
            read_browser_security_inputs(request)
    request = _request(key_settings, None, headers=[(b"cookie", b"ac_join_pending=" + b"A" * 43)])
    assert "A" * 43 not in repr(read_workspace_security_inputs(request))


@pytest.mark.parametrize("stale_oauth_cookie", [False, True])
@pytest.mark.parametrize("selection", ["link", "code", "late-cookie"])
async def test_synthetic_google_callback_clean_join_and_no_auto_join(  # noqa: PLR0915 (ordered mounted journey and durable state)
    key_app: Any, stale_oauth_cookie: bool, selection: str
) -> None:
    import re

    import httpx

    app, (owner, guest) = key_app
    factory, settings = app.state.sessionmaker, app.state.settings
    wid = await _workspace(factory, settings, owner.user_id)
    invite = await _invite(factory, settings, owner.user_id, wid)
    handle = (
        await stage_anonymous_join(factory, settings, invite["link"].rsplit("/", 1)[1])
        if selection == "link"
        else None
    )

    class SyntheticAuth:
        def authorize_url(self, verifier: str) -> str:
            return "https://provider.example/authorize"

        async def exchange_code(self, code: str, verifier: str) -> str:
            return "synthetic-access"

        async def get_user(self, token: str) -> dict[str, Any]:
            return {
                "issuer": settings.supabase_url + "/auth/v1",
                "id": guest.user_id,
                "email": None,
                "display_name": "Guest",
            }

    app.state.supabase_auth = SyntheticAuth()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        if handle:
            client.cookies.set("ac_join_pending", handle)
        if stale_oauth_cookie:
            client.cookies.set("ac_oauth_browser", "A" * 43)
            client.cookies.set("ac_oauth_browser_stamp", "0." + "A" * 43)
        landing = await client.get("/join")
        assert "href='/login?join=1'" in landing.text
        page = await client.get("/login?join=1")
        assert page.headers["referrer-policy"] == "no-referrer" and "Sign out" not in page.text
        start_path = re.search(r"href='(/auth/google[^']+)'", page.text)
        assert start_path is not None
        start = await client.get(start_path.group(1))
        assert start.status_code == 302
        async with factory() as db:
            pending = (await db.scalars(select(LoginPending))).one()
            assert pending.return_path == "/join" and pending.oauth_pending_id is None
            assert (pending.join_pending_id is not None) == (selection == "link")
            assert await db.scalar(select(func.count()).select_from(JoinPending)) == (
                selection == "link"
            )
            before_events = await db.scalar(select(func.count()).select_from(Event))
        if selection == "late-cookie":
            late = await stage_anonymous_join(factory, settings, invite["link"].rsplit("/", 1)[1])
            client.cookies.set("ac_join_pending", late)
        callback = await client.get("/auth/callback?code=synthetic")
        assert callback.status_code == 303 and callback.headers["location"] == "/join"
        if selection == "link":
            assert any(
                "ac_join_pending=" in value and "Max-Age=0" in value
                for value in callback.headers.get_list("set-cookie")
            )
        credential = client.cookies.get("ac_session")
        async with factory() as db:
            principal, session = await verify_console_session_in_transaction(
                db, settings, credential
            )
            if selection == "link":
                assert selection_from_session(settings, principal, session)
            else:
                assert session.pending_join_token_hash is None
                assert session.pending_join_expires_at is None
            fresh_csrf = principal.csrf_token
        join = await client.get("/join")
        assert join.status_code == 200
        if selection != "link":
            assert "Review invitation" not in join.text
            assert f"name='csrf_token' value='{fresh_csrf}'" in join.text
            assert fresh_csrf != guest.csrf_token
            selected = await client.post(
                "/join",
                data={"csrf_token": fresh_csrf, "code": invite["code"]},
                headers={"Origin": "http://testserver", "Accept": "application/json"},
            )
            assert selected.status_code == 200
            join = await client.get("/join")
        assert "Review invitation" in join.text
        async with factory() as db:
            assert await db.scalar(select(func.count()).select_from(Member)) == 1
            assert await db.scalar(select(func.sum(Invite.uses))) == 0
            assert await db.scalar(select(func.count()).select_from(InviteRedemption)) == 0
            assert await db.scalar(select(func.count()).select_from(Event)) == before_events
        confirmation = re.search(r"name='confirmation' value='([^']+)'", join.text)
        assert confirmation is not None
        accepted = await client.post(
            "/join/accept",
            data={"csrf_token": fresh_csrf, "confirmation": confirmation.group(1)},
            headers={"Origin": "http://testserver", "Accept": "application/json"},
        )
        assert accepted.status_code == 200
        async with factory() as db:
            assert await db.scalar(select(func.count()).select_from(Member)) == 2
            assert await db.scalar(select(func.sum(Invite.uses))) == 1
            assert await db.scalar(select(func.count()).select_from(InviteRedemption)) == 1
            assert await db.scalar(select(func.count()).select_from(Event)) == before_events + 1


async def test_replaced_selection_invalidates_other_tab_confirmation(key_store: Any) -> None:
    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    first, second = (
        await _invite(factory, settings, owner, wid),
        await _invite(factory, settings, owner, wid),
    )
    principal = await issue_session(factory, settings, guest)
    request = _request(settings, factory, principal)
    security = read_workspace_security_inputs(request, write=True)

    async def select_code(code: str) -> None:
        await run_console_operation(
            request,
            "invite_select",
            security,
            raw_body=json.dumps({"csrf_token": principal.csrf_token, "code": code}).encode(),
        )

    await select_code(first["code"])
    old_preview, _ = await run_console_operation(request, "invite_preview", security)
    await select_code(second["code"])
    with pytest.raises(InviteInvalid):
        await run_console_operation(
            request,
            "invite_redeem",
            security,
            raw_body=json.dumps(
                {"csrf_token": principal.csrf_token, "confirmation": old_preview["confirmation"]}
            ).encode(),
        )
    async with factory() as db:
        assert await db.scalar(select(func.sum(Invite.uses))) == 0
        assert await db.scalar(select(func.count()).select_from(Member)) == 1


async def test_join_continuation_capacity_expiry_and_oauth_exclusion(key_store: Any) -> None:
    from datetime import timedelta

    from sqlalchemy import update

    from agents_collective.db import utcnow

    factory, settings, owner, _ = key_store
    wid = await _workspace(factory, settings, owner)
    made = await _invite(factory, settings, owner, wid)
    raw = made["link"].rsplit("/", 1)[1]
    settings = settings.model_copy(update={"login_pending_max": 1})
    handle = await stage_anonymous_join(factory, settings, raw)
    with pytest.raises(CollectiveError) as error:
        await stage_anonymous_join(factory, settings, raw)
    assert error.value.status == 429
    with pytest.raises(Unauthorized):
        await create_pending(
            factory,
            settings,
            join_browser_token=handle,
            oauth_pending_id="foreign",
            oauth_browser_nonce="nonce",
        )
    login = await create_pending(factory, settings, join_browser_token=handle)
    async with factory.begin() as db:
        await db.execute(update(JoinPending).values(expires_at=utcnow() - timedelta(seconds=1)))
    with pytest.raises(Unauthorized):
        await consume_pending(factory, settings, login.browser_token, join_browser_token=handle)


async def test_runner_five_guesses_lock_out_valid_code_until_deadline(
    key_store: Any, monkeypatch: Any
) -> None:
    import time

    from agents_collective.models import Audit

    factory, settings, owner, guest = key_store
    wid = await _workspace(factory, settings, owner)
    made = await _invite(factory, settings, owner, wid)
    principal = await issue_session(factory, settings, guest)
    clock = [time.monotonic()]
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    request = _request(settings, factory, principal, limiter=Limiter())
    security = read_workspace_security_inputs(request, write=True)

    async def choose(code: str) -> Any:
        return await run_console_operation(
            request,
            "invite_select",
            security,
            raw_body=json.dumps({"csrf_token": principal.csrf_token, "code": code}).encode(),
        )

    for _ in range(5):
        with pytest.raises(InviteInvalid):
            await choose("00000-00000")
    with pytest.raises(CollectiveError) as error:
        await choose(made["code"])
    assert error.value.status == 429 and int(error.value.headers["Retry-After"]) >= 899
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(Member)) == 1
        assert await db.scalar(select(func.sum(Invite.uses))) == 0
        assert (
            await db.scalar(
                select(func.count())
                .select_from(Audit)
                .where(Audit.action == "invite_select.refused")
            )
            == 1
        )
    clock[0] += 901
    assert (await choose(made["code"]))[0] == {"changed": True}


@pytest.mark.parametrize("expired", [False, True])
async def test_join_callback_provider_await_survives_committed_cleanup(  # noqa: PLR0915 (ordered mounted journey and durable state)
    workspace_app: Any, monkeypatch: pytest.MonkeyPatch, expired: bool
) -> None:
    # Regression F2: cleanup must retain the consumed proof during provider awaits.
    import asyncio

    import httpx

    from agents_collective.auth import sessions

    app, (owner, guest) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    wid = await _workspace(factory, settings, owner.user_id)
    invite = await _invite(factory, settings, owner.user_id, wid)
    entered, release = asyncio.Event(), asyncio.Event()

    class SyntheticAuth:
        def authorize_url(self, verifier: str) -> str:
            return "https://provider.example/authorize"

        async def exchange_code(self, code: str, verifier: str) -> str:
            entered.set()
            await asyncio.wait_for(release.wait(), 5)
            return "synthetic-access"

        async def get_user(self, token: str) -> dict[str, Any]:
            return {
                "issuer": settings.supabase_url + "/auth/v1",
                "id": guest.user_id,
                "email": None,
                "display_name": "Guest",
            }

    app.state.supabase_auth = SyntheticAuth()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        staged = await client.get(invite["link"])
        assert staged.status_code == 303
        handle = client.cookies.get("ac_join_pending")
        assert (await client.get("/auth/google?join=1")).status_code == 302
        login_token = client.cookies.get("ac_login_pending")
        async with factory() as db:
            login = (await db.scalars(select(LoginPending))).one()
            joined = (await db.scalars(select(JoinPending))).one()
            login_id, join_id = login.id, joined.id
            login_expiry, join_expiry = login.expires_at, joined.expires_at
            candidate = joined.invite_token_hash
            before_events = await db.scalar(select(func.count()).select_from(Event))
        callback_task = asyncio.create_task(client.get("/auth/callback?code=synthetic"))
        try:
            await asyncio.wait_for(entered.wait(), 5)
            if expired:
                monkeypatch.setattr(sessions, "utcnow", lambda: login_expiry)
            async with factory.begin() as db:
                await sessions._lock_admission(db)
                await sessions.cleanup_auth_state(db)
            async with factory() as db:
                retained = await db.get(LoginPending, login_id)
                if expired:
                    assert retained is None
                else:
                    assert retained is not None and retained.consumed_at is not None
                    assert retained.expires_at == login_expiry
                    assert retained.join_pending_id == join_id
                    bound = await db.get(JoinPending, join_id)
                    assert bound is not None and bound.expires_at == join_expiry
                    assert bound.invite_token_hash == candidate
        finally:
            release.set()
            callback = await asyncio.wait_for(callback_task, 10)
        assert callback.status_code == 303
        if expired:
            assert callback.headers["location"] == "/login?error=sign_in_failed"
            assert client.cookies.get("ac_session") is None
        else:
            assert callback.headers["location"] == "/join"
            async with factory() as db:
                principal, row = await verify_console_session_in_transaction(
                    db, settings, client.cookies.get("ac_session")
                )
                selected = selection_from_session(settings, principal, row)
                assert selected._token_hash == candidate and selected._expires_at == join_expiry
            continuation = sessions.JoinContinuation(login_id, join_id)
            with pytest.raises(Unauthorized):
                await issue_session(
                    factory,
                    settings,
                    guest.user_id,
                    join_continuation=continuation,
                    join_browser_token=handle,
                )
            with pytest.raises(Unauthorized):
                await consume_pending(factory, settings, login_token, join_browser_token=handle)
            async with factory.begin() as db:
                await sessions._lock_admission(db)
                await sessions.cleanup_auth_state(db)
            async with factory() as db:
                assert await db.get(LoginPending, login_id) is None
                assert await db.get(JoinPending, join_id) is None
        async with factory() as db:
            assert await db.scalar(select(func.count()).select_from(Member)) == 1
            assert await db.scalar(select(func.sum(Invite.uses))) == 0
            assert await db.scalar(select(func.count()).select_from(InviteRedemption)) == 0
            assert await db.scalar(select(func.count()).select_from(Event)) == before_events


@pytest.mark.parametrize("outcome", ["success", "left", "disabled"])
async def test_mounted_transfer_uses_rendered_member_option_atomically(  # noqa: PLR0915 (ordered mounted journey and durable state)
    workspace_app: Any, outcome: str
) -> None:
    # Regression F3: owners choose a projected member rather than guessing its ID.
    import html
    import re

    import httpx

    from agents_collective.db import utcnow
    from agents_collective.models import Audit, User, Workspace
    from tests_collective.test_invites import _user
    from tests_collective.test_members import _joined

    app, (owner, peer) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    wid = await _workspace(factory, settings, owner.user_id)
    third = await _user(factory, settings)
    target = await _joined(factory, settings, owner.user_id, peer.user_id, wid)
    other = await _joined(factory, settings, owner.user_id, third, wid)
    label = 'Twin <name> & "label"'
    async with factory.begin() as db:
        for uid in (peer.user_id, third):
            user = await db.get(User, uid)
            assert user is not None
            user.display_name = label
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", peer.credential)
        assert "transfer-owner" not in (await client.get(f"/console/workspaces/{wid}/members")).text
        client.cookies.set("ac_session", owner.credential)
        page = await client.get(f"/console/workspaces/{wid}/members")
        form = re.search(r"<form[^>]+action='([^']+/transfer-owner)'[^>]*>(.*?)</form>", page.text)
        assert form is not None
        action, body = html.unescape(form.group(1)), form.group(2)
        select_box = re.search(
            r"<label>New owner <select name='member_id' required>(.*?)</select></label>", body
        )
        assert select_box is not None
        options = re.findall(r"<option value='([^']+)'>(.*?)</option>", select_box.group(1))
        assert {html.unescape(value) for value, _ in options} == {target, other}
        assert all(text == html.escape(label + " · member") for _, text in options)
        assert label not in body
        assert owner.user_id not in body and peer.user_id not in body and third not in body
        assert "<input type='checkbox' data-confirm required> Confirm transfer" in body
        fields = dict(re.findall(r"<input type='hidden' name='([^']+)' value='([^']*)'>", body))
        chosen = next(value for value, _ in options if html.unescape(value) == target)
        fields["member_id"] = html.unescape(chosen)
        async with factory.begin() as db:
            if outcome == "left":
                member = await db.get(Member, target)
                assert member is not None
                member.left_at = utcnow()
            elif outcome == "disabled":
                user = await db.get(User, peer.user_id)
                assert user is not None
                user.disabled_at = utcnow()
        async with factory() as db:
            events = await db.scalar(select(func.count()).select_from(Event))
            audits = await db.scalar(select(func.count()).select_from(Audit))
        response = await client.post(action, data=fields, headers={"Origin": "http://testserver"})
        assert response.status_code == (303 if outcome == "success" else 404)
        async with factory() as db:
            workspace = await db.get(Workspace, wid)
            assert workspace is not None
            assert workspace.owner_user_id == (
                peer.user_id if outcome == "success" else owner.user_id
            )
            rows = (await db.scalars(select(Member).where(Member.workspace_id == wid))).all()
            original = next(row for row in rows if row.user_id == owner.user_id)
            recipient = next(row for row in rows if row.id == target)
            assert original.role == ("admin" if outcome == "success" else "owner")
            assert recipient.role == ("owner" if outcome == "success" else "member")
            assert (
                len(
                    [
                        row
                        for row in rows
                        if row.role == "owner" and row.left_at is None and row.revoked_at is None
                    ]
                )
                == 1
            )
            assert await db.scalar(select(func.count()).select_from(Event)) == events + (
                outcome == "success"
            )
            transfers = list(
                await db.scalars(select(Audit).where(Audit.action == "workspace.owner_transferred"))
            )
            assert len(transfers) == (outcome == "success")
            if outcome == "success":
                assert response.headers["location"] == f"/console/workspaces/{wid}/members"
                assert await db.scalar(select(func.count()).select_from(Audit)) == audits + 1
                event = (
                    await db.scalars(
                        select(Event).where(Event.kind == "workspace.owner_transferred")
                    )
                ).one()
                assert event.workspace_id == wid and event.refs["member_id"] == target
                assert transfers[0].target == target
            else:
                added = (await db.scalars(select(Audit).order_by(Audit.at.desc()).limit(1))).one()
                assert await db.scalar(select(func.count()).select_from(Audit)) == audits + 1
                assert added.action == "workspace_transfer_owner.refused"


async def test_mounted_transfer_empty_candidates_explained_and_disabled(workspace_app: Any) -> None:
    import re

    import httpx

    app, (owner, _) = workspace_app
    wid = await _workspace(app.state.sessionmaker, app.state.settings, owner.user_id)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        page = await client.get(f"/console/workspaces/{wid}/members")
        assert "No other active members are available for ownership transfer." in page.text
        assert re.search(r"<button\b[^>]*\bdisabled\b[^>]*>Transfer ownership</button>", page.text)
        assert "<input name='member_id'" not in page.text
        assert not re.search(r"<option value='[^']+'>", page.text.split("<main", 1)[1])


@pytest.mark.parametrize(
    "fault",
    [
        "invalid-cookie",
        "expired-cookie",
        "missing-callback-cookie",
        "foreign-callback-cookie",
        "expired-callback",
        "duplicate-selector",
        "mixed-selector",
        "arbitrary-return",
    ],
)
async def test_join_login_never_downgrades_supplied_proof_or_accepts_other_selectors(
    workspace_app: Any, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    import httpx

    from agents_collective.auth import sessions
    from agents_collective.models import ConsoleSession

    app, (owner, _) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    wid = await _workspace(factory, settings, owner.user_id)
    invite = await _invite(factory, settings, owner.user_id, wid)
    handle = await stage_anonymous_join(factory, settings, invite["link"].rsplit("/", 1)[1])
    async with factory() as db:
        expiry = (await db.scalars(select(JoinPending.expires_at))).one()
        before_sessions = await db.scalar(select(func.count()).select_from(ConsoleSession))
        before_events = await db.scalar(select(func.count()).select_from(Event))

    class NoProviderCalls:
        def authorize_url(self, verifier: str) -> str:
            return "https://provider.example/authorize"

        async def exchange_code(self, code: str, verifier: str) -> str:
            pytest.fail("invalid join proof reached provider exchange")

    app.state.supabase_auth = NoProviderCalls()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_join_pending", "A" * 43 if fault == "invalid-cookie" else handle)
        if fault == "expired-cookie":
            monkeypatch.setattr(sessions, "utcnow", lambda: expiry)
        path = {
            "duplicate-selector": "/auth/google?join=1&join=1",
            "mixed-selector": "/auth/google?join=1&flow=foreign",
            "arbitrary-return": "/auth/google?join=1&return_to=/elsewhere",
        }.get(fault, "/auth/google?join=1")
        start = await client.get(path)
        if fault in {"missing-callback-cookie", "foreign-callback-cookie", "expired-callback"}:
            assert start.status_code == 302
            if fault == "missing-callback-cookie":
                client.cookies.delete("ac_join_pending")
            elif fault == "foreign-callback-cookie":
                other = await stage_anonymous_join(
                    factory, settings, invite["link"].rsplit("/", 1)[1]
                )
                client.cookies.set("ac_join_pending", other)
            else:
                monkeypatch.setattr(sessions, "utcnow", lambda: expiry)
            callback = await client.get("/auth/callback?code=synthetic")
            assert callback.status_code == 303
            assert callback.headers["location"] == "/login?error=sign_in_failed"
        else:
            assert start.status_code == 401
        assert client.cookies.get("ac_session") is None
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ConsoleSession)) == before_sessions
        assert await db.scalar(select(func.count()).select_from(Member)) == 1
        assert await db.scalar(select(func.sum(Invite.uses))) == 0
        assert await db.scalar(select(func.count()).select_from(Event)) == before_events


@pytest.mark.parametrize("context", ["pending", "nonce", "expiry"])
async def test_return_only_join_rejects_oauth_context(key_store: Any, context: str) -> None:
    from agents_collective.db import utcnow

    factory, settings, _, _ = key_store
    contexts: dict[str, dict[str, Any]] = {
        "pending": {"oauth_pending_id": "foreign"},
        "nonce": {"oauth_browser_nonce": "A" * 43},
        "expiry": {"oauth_browser_expires_at": utcnow()},
    }
    with pytest.raises(Unauthorized):
        await create_pending(factory, settings, join_return=True, **contexts[context])
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(LoginPending)) == 0
        assert await db.scalar(select(func.count()).select_from(JoinPending)) == 0


async def _matrix_selection(
    world: Any, client: Any, actor: Any, *, raw_link: bool = False, invite: Any = None
) -> dict[str, str]:
    import re

    from tests_collective.test_isolation_matrix import _policy_post

    chosen = world.invite if invite is None else invite
    if raw_link:
        selected = await client.get(chosen["link"])
        assert selected.status_code == 303 and selected.headers["location"] == "/join"
    else:
        selected = await _policy_post(
            world, client, "/join", {"csrf_token": actor.csrf_token, "code": chosen["code"]}
        )
        assert selected.status_code == 200 and selected.json() == {"next_path": "/join"}
    page = await client.get("/join")
    assert page.status_code == 200 and "Review invitation" in page.text
    fields = dict(re.findall(r"<input type='hidden' name='([^']+)' value='([^']*)'>", page.text))
    assert (
        set(fields) == {"csrf_token", "confirmation"} and fields["csrf_token"] == actor.csrf_token
    )
    return fields


def _matrix_preview_only(before: Any, after: Any, actor: Any, invite_id: str) -> None:
    from tests_collective.test_isolation_matrix import _unchanged_policy

    old = {row["id"]: row for row in before["ac_audit"]}
    current = {row["id"]: row for row in after["ac_audit"]}
    assert all(current.get(key) == row for key, row in old.items())
    additions = [row for row in after["ac_audit"] if row["id"] not in old]
    assert len(additions) == 1
    audit = additions[0]
    assert audit["action"] == "invite.previewed" and audit["target"] == invite_id
    assert audit["actor_user"] == actor.user_id and audit["detail"] is None
    assert audit["actor_agent"] is None and audit["ip_net"] is None
    after = {**after, "ac_audit": before["ac_audit"]}
    _unchanged_policy(before, after)


def _matrix_selection_only(before: Any, after: Any, actor: Any, *, cleared: bool = False) -> None:
    from tests_collective.test_isolation_matrix import _unchanged_policy

    old = {row["id"]: row for row in before["ac_console_sessions"]}
    assert {row["id"] for row in after["ac_console_sessions"]} == set(old)
    for row in after["ac_console_sessions"]:
        if row["user_id"] == actor.user_id:
            assert (row["pending_join_token_hash"] is None) == cleared
            assert (row["pending_join_expires_at"] is None) == cleared
            assert old[row["id"]] == {
                **row,
                "pending_join_token_hash": old[row["id"]]["pending_join_token_hash"],
                "pending_join_expires_at": old[row["id"]]["pending_join_expires_at"],
            }
        else:
            assert row == old[row["id"]]
    _unchanged_policy(before, {**after, "ac_console_sessions": before["ac_console_sessions"]})


_JOIN_POLICY_CASES = [
    (role, "active") for role in ("owner", "admin", "member", "viewer", "outsider")
] + [
    ("member", state)
    for state in (
        "left",
        "revoked",
        "archived",
        "deleting",
        "expired-invite",
        "revoked-invite",
        "exhausted-invite",
    )
]


@pytest.mark.parametrize("raw_link", [False, True])
@pytest.mark.parametrize("role,state", _JOIN_POLICY_CASES)
async def test_mounted_join_policy_selection_preview_and_explicit_redeem(  # noqa: PLR0912, PLR0915 (ordered policy journey)
    workspace_app: Any, raw_link: bool, role: str, state: str
) -> None:
    from datetime import timedelta

    import httpx

    from agents_collective.auth.sessions import issue_session
    from agents_collective.db import utcnow
    from agents_collective.models import Workspace
    from tests_collective.test_isolation_matrix import (
        _policy_actor,
        _policy_post,
        _policy_snapshot,
        _policy_world,
        _unchanged_policy,
    )

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    actor = (
        (await issue_session(world.factory, world.settings, world.users["foreign"]))
        if role == "outsider"
        else await _policy_actor(world, role, state if state in {"left", "revoked"} else "active")
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", actor.credential)
        # Select through the real mounted caller, then verify its only effect before preview.
        before = await _policy_snapshot(world)
        if raw_link:
            selected = await client.get(world.invite["link"])
            assert selected.status_code == 303 and selected.headers["location"] == "/join"
        else:
            selected = await _policy_post(
                world,
                client,
                "/join",
                {"csrf_token": actor.csrf_token, "code": world.invite["code"]},
            )
            assert selected.status_code == 200
        selected_state = await _policy_snapshot(world)
        _matrix_selection_only(before, selected_state, actor)
        expected_hash = next(
            row["token_hash"] for row in before["ac_invites"] if row["id"] == world.invite["id"]
        )
        assert all(
            row["pending_join_token_hash"] == expected_hash
            for row in selected_state["ac_console_sessions"]
            if row["user_id"] == actor.user_id
        )
        import re

        preview = await client.get("/join")
        assert preview.status_code == 200
        _matrix_preview_only(
            selected_state, await _policy_snapshot(world), actor, world.invite["id"]
        )
        fields = dict(
            re.findall(r"<input type='hidden' name='([^']+)' value='([^']*)'>", preview.text)
        )
        assert set(fields) == {"csrf_token", "confirmation"}
        for value in (
            *world.users.values(),
            world.foreign,
            world.mids["foreign"],
            world.invite["code"],
            world.invite["link"],
        ):
            assert value not in preview.text
        if state in {"archived", "deleting"} or state.endswith("-invite"):
            async with world.factory.begin() as db:
                if state in {"archived", "deleting"}:
                    workspace = await db.get(Workspace, world.wid)
                    assert workspace is not None
                    workspace.state = state
                else:
                    invite = await db.get(Invite, world.invite["id"])
                    assert invite is not None
                    if state == "expired-invite":
                        invite.expires_at = utcnow() - timedelta(seconds=1)
                    elif state == "revoked-invite":
                        invite.revoked_at = utcnow()
                    else:
                        invite.uses = invite.max_uses
            before = await _policy_snapshot(world)
            preview = await client.get("/join")
            assert preview.status_code == 404
            _unchanged_policy(
                before,
                await _policy_snapshot(world),
                ("invite_preview", "invite_invalid", actor.user_id),
            )
            before = await _policy_snapshot(world)
            denied = await _policy_post(world, client, "/join/accept", fields)
            assert denied.status_code == 404
            _unchanged_policy(
                before,
                await _policy_snapshot(world),
                ("invite_redeem", "invite_invalid", actor.user_id),
            )
            # Terminal candidates can be staged, but that does not restore preview authority.
            if raw_link:
                assert (await client.get(world.invite["link"])).status_code == 303
            else:
                assert (
                    await _policy_post(
                        world,
                        client,
                        "/join",
                        {"csrf_token": actor.csrf_token, "code": world.invite["code"]},
                    )
                ).status_code == 200
            assert (await client.get("/join")).status_code == 404
            return
        before = await _policy_snapshot(world)
        accepted = await _policy_post(
            world, client, "/join/accept", {**fields, "note": "New joining note"}
        )
        assert accepted.status_code == 200 and accepted.json() == {
            "next_path": f"/console/workspaces/{world.wid}"
        }
        after = await _policy_snapshot(world)
        if role != "outsider" and state == "active":
            _unchanged_policy(
                before, after
            )  # Already active roles/notes/use/history are never overwritten.
        else:
            assert len(after["ac_members"]) == len(before["ac_members"]) + 1
            assert len(after["ac_invite_redemptions"]) == len(before["ac_invite_redemptions"]) + 1
            assert (
                sum(row["uses"] for row in after["ac_invites"])
                == sum(row["uses"] for row in before["ac_invites"]) + 1
            )
            assert len(after["ac_events"]) == len(before["ac_events"]) + 1
            assert after["ac_events"][-1]["kind"] == "member.joined"
            assert len(after["ac_audit"]) == len(before["ac_audit"]) + 1
            old = {row["id"]: row for row in before["ac_members"]}
            assert all(row == old[row["id"]] for row in after["ac_members"] if row["id"] in old)
            new = next(row for row in after["ac_members"] if row["id"] not in old)
            assert (
                new["user_id"] == actor.user_id
                and new["role"] == "member"
                and new["participation_note"] == "New joining note"
            )
            assert after["ac_console_sessions"] == before["ac_console_sessions"]
        if role != "outsider" and state == "active":
            prior_ids = {row["id"] for row in before["ac_audit"]}
            [unchanged] = [row for row in after["ac_audit"] if row["id"] not in prior_ids]
            assert unchanged["action"] == "invite.redeemed" and unchanged["outcome"] == "no_change"
            assert (
                unchanged["workspace_id"] == world.wid and unchanged["actor_user"] == actor.user_id
            )
        replay = await _policy_post(
            world, client, "/join/accept", {**fields, "note": "Ignored replay note"}
        )
        assert replay.status_code == 200
        replay_snapshot = await _policy_snapshot(world)
        _unchanged_policy(after, replay_snapshot)
        prior_ids = {row["id"] for row in after["ac_audit"]}
        [attempt] = [row for row in replay_snapshot["ac_audit"] if row["id"] not in prior_ids]
        expected = "no_change" if role != "outsider" and state == "active" else "replay"
        assert attempt["action"] == "invite.redeemed" and attempt["outcome"] == expected
        assert attempt["workspace_id"] == world.wid


@pytest.mark.parametrize(
    "role,state",
    [(role, "active") for role in ("owner", "admin", "member", "viewer", "outsider")]
    + [("member", state) for state in ("left", "revoked", "archived", "deleting")],
)
async def test_mounted_cancel_clears_only_own_selection_for_any_admitted_human(
    workspace_app: Any, role: str, state: str
) -> None:
    import httpx

    from agents_collective.auth.sessions import issue_session
    from tests_collective.test_isolation_matrix import (
        _policy_actor,
        _policy_post,
        _policy_snapshot,
        _policy_world,
        _unchanged_policy,
    )

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    actor = (
        (await issue_session(world.factory, world.settings, world.users["foreign"]))
        if role == "outsider"
        else await _policy_actor(world, role)
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        for principal in (world.owner, world.peer, actor):
            client.cookies.set("ac_session", principal.credential)
            assert (
                await _policy_post(
                    world,
                    client,
                    "/join",
                    {"csrf_token": principal.csrf_token, "code": world.invite["code"]},
                )
            ).status_code == 200
        if role != "outsider":
            await _policy_actor(world, role, state)
        client.cookies.set("ac_session", actor.credential)
        before = await _policy_snapshot(world)
        response = await _policy_post(
            world, client, "/join/cancel", {"csrf_token": actor.csrf_token}
        )
        assert response.status_code == 200 and response.json() == {"next_path": "/join"}
        after = await _policy_snapshot(world)
        _matrix_selection_only(before, after, actor, cleared=True)
        assert (
            await _policy_post(world, client, "/join/cancel", {"csrf_token": actor.csrf_token})
        ).status_code == 200
        _unchanged_policy(after, await _policy_snapshot(world))


async def test_original_mounted_leave_m1_rejoin_m2_and_identical_http_replay(
    workspace_app: Any,
) -> None:
    import re

    import httpx

    from agents_collective.auth.sessions import issue_session
    from tests_collective.test_isolation_matrix import (
        _policy_post,
        _policy_snapshot,
        _policy_world,
        _unchanged_policy,
    )

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    actor = await issue_session(world.factory, world.settings, world.users["foreign"])
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", actor.credential)
        first = await _matrix_selection(world, client, actor)
        assert (await _policy_post(world, client, "/join/accept", first)).status_code == 200
        members = await client.get(f"/console/workspaces/{world.wid}/members")
        leave_form = re.search(r"<form[^>]+action='([^']+/leave)'[^>]*>(.*?)</form>", members.text)
        assert leave_form is not None
        fields = dict(
            re.findall(r"<input type='hidden' name='([^']+)' value='([^']*)'>", leave_form.group(2))
        )
        assert set(fields) == {"csrf_token", "expected_member_id"}
        m1 = fields["expected_member_id"]
        original = client.build_request(
            "POST",
            leave_form.group(1),
            data=fields,
            headers={"Origin": world.settings.public_base_url, "Accept": "text/html"},
        )
        saved_body, saved_headers = original.content, list(original.headers.multi_items())
        assert (await client.send(original)).status_code == 303
        after_leave = await _policy_snapshot(world)
        assert len([row for row in after_leave["ac_events"] if row["kind"] == "member.left"]) == 1
        client.cookies.set("ac_session", world.owner.credential)
        created = await _policy_post(
            world,
            client,
            f"/console/api/workspaces/{world.wid}/invites",
            {"csrf_token": world.owner.csrf_token},
        )
        assert created.status_code == 201
        second_invite = created.json()
        client.cookies.set("ac_session", actor.credential)
        second = await _matrix_selection(world, client, actor, invite=second_invite)
        assert (await _policy_post(world, client, "/join/accept", second)).status_code == 200
        after_rejoin = await _policy_snapshot(world)
        active = [
            row
            for row in after_rejoin["ac_members"]
            if row["user_id"] == actor.user_id
            and row["workspace_id"] == world.wid
            and row["left_at"] is None
            and row["revoked_at"] is None
        ]
        assert len(active) == 1 and active[0]["id"] != m1
        m2 = active[0]["id"]
        assert (
            len(
                [
                    row
                    for row in after_rejoin["ac_invite_redemptions"]
                    if row["member_id"] in {m1, m2}
                ]
            )
            == 2
        )
        assert sum(row["uses"] for row in after_rejoin["ac_invites"]) == 2
        identical = httpx.Request(
            original.method, original.url, headers=saved_headers, content=saved_body
        )
        replay = await client.send(identical)
        assert replay.status_code == 303 and replay.headers["location"] == "/console/workspaces"
        assert (
            replay.request.content == saved_body
            and list(replay.request.headers.multi_items()) == saved_headers
        )
        _unchanged_policy(after_rejoin, await _policy_snapshot(world))
        # Even with fresh original-invite confirmation, its left M1 redemption cannot resurrect.
        old_fields = await _matrix_selection(world, client, actor)
        before = await _policy_snapshot(world)
        rejected = await _policy_post(world, client, "/join/accept", old_fields)
        assert rejected.status_code == 404
        _unchanged_policy(
            before,
            await _policy_snapshot(world),
            ("invite_redeem", "invite_invalid", actor.user_id),
        )


@pytest.mark.parametrize("terminal", ["expired", "exhausted", "revoked", "member-revoked"])
async def test_mounted_redemption_replay_keeps_exact_membership_history(
    workspace_app: Any, terminal: str
) -> None:
    from datetime import timedelta

    import httpx

    from agents_collective.auth.sessions import issue_session
    from agents_collective.db import utcnow
    from tests_collective.test_isolation_matrix import (
        _policy_post,
        _policy_snapshot,
        _policy_world,
        _unchanged_policy,
    )

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    actor = await issue_session(world.factory, world.settings, world.users["foreign"])
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", actor.credential)
        fields = await _matrix_selection(world, client, actor)
        assert (await _policy_post(world, client, "/join/accept", fields)).status_code == 200
        if terminal == "member-revoked":
            joined = await _policy_snapshot(world)
            mid = next(
                row["member_id"]
                for row in joined["ac_invite_redemptions"]
                if row["user_id"] == actor.user_id
            )
            client.cookies.set("ac_session", world.owner.credential)
            assert (
                await _policy_post(
                    world,
                    client,
                    f"/console/api/workspaces/{world.wid}/members/{mid}/revoke",
                    {"csrf_token": world.owner.csrf_token},
                )
            ).status_code == 200
            client.cookies.set("ac_session", actor.credential)
        else:
            async with world.factory.begin() as db:
                invite = await db.get(Invite, world.invite["id"])
                assert invite is not None
                if terminal == "expired":
                    invite.expires_at = utcnow() - timedelta(seconds=1)
                elif terminal == "exhausted":
                    invite.uses = invite.max_uses
                else:
                    invite.revoked_at = utcnow()
        before = await _policy_snapshot(world)
        replay = await _policy_post(world, client, "/join/accept", fields)
        assert replay.status_code == (404 if terminal == "member-revoked" else 200)
        _unchanged_policy(
            before,
            await _policy_snapshot(world),
            ("invite_redeem", "invite_invalid", actor.user_id)
            if terminal == "member-revoked"
            else None,
        )
        if terminal == "member-revoked":
            after_refusal = await _policy_snapshot(world)
            old_member = next(row for row in after_refusal["ac_members"] if row["id"] == mid)
            client.cookies.set("ac_session", world.owner.credential)
            made = await _policy_post(
                world,
                client,
                f"/console/api/workspaces/{world.wid}/invites",
                {"csrf_token": world.owner.csrf_token},
            )
            assert made.status_code == 201
            client.cookies.set("ac_session", actor.credential)
            new_fields = await _matrix_selection(world, client, actor, invite=made.json())
            assert (
                await _policy_post(world, client, "/join/accept", new_fields)
            ).status_code == 200
            rejoined = await _policy_snapshot(world)
            assert next(row for row in rejoined["ac_members"] if row["id"] == mid) == old_member
            active = [
                row
                for row in rejoined["ac_members"]
                if row["user_id"] == actor.user_id
                and row["workspace_id"] == world.wid
                and row["left_at"] is None
                and row["revoked_at"] is None
            ]
            assert len(active) == 1 and active[0]["id"] != mid
            assert (
                len(rejoined["ac_invite_redemptions"])
                == len(after_refusal["ac_invite_redemptions"]) + 1
            )
            assert (
                sum(row["uses"] for row in rejoined["ac_invites"])
                == sum(row["uses"] for row in after_refusal["ac_invites"]) + 1
            )
            # Fresh original proof still refers to the revoked redemption, never the new member.
            original_fields = await _matrix_selection(world, client, actor)
            before = await _policy_snapshot(world)
            assert (
                await _policy_post(world, client, "/join/accept", original_fields)
            ).status_code == 404
            _unchanged_policy(
                before,
                await _policy_snapshot(world),
                ("invite_redeem", "invite_invalid", actor.user_id),
            )


@pytest.mark.parametrize(
    "fault", ["bad-code", "forged-tag", "other-session-tag", "expired-selection"]
)
async def test_mounted_invalid_join_proof_never_mutates_domain_or_selection(
    workspace_app: Any, fault: str
) -> None:
    from datetime import timedelta

    import httpx

    from agents_collective.db import utcnow
    from agents_collective.models import ConsoleSession
    from tests_collective.test_isolation_matrix import (
        _policy_post,
        _policy_snapshot,
        _policy_world,
        _unchanged_policy,
    )

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", world.owner.credential)
        fields = await _matrix_selection(world, client, world.owner)
        actor = world.owner
        if fault == "other-session-tag":
            client.cookies.set("ac_session", world.peer.credential)
            peer_fields = await _matrix_selection(world, client, world.peer)
            fields["csrf_token"] = peer_fields["csrf_token"]
            actor = world.peer
        elif fault == "forged-tag":
            fields["confirmation"] = "A" * 43
        elif fault == "expired-selection":
            async with world.factory.begin() as db:
                row = (
                    await db.scalars(
                        select(ConsoleSession).where(ConsoleSession.user_id == actor.user_id)
                    )
                ).one()
                row.pending_join_expires_at = utcnow() - timedelta(seconds=1)
        path = "/join" if fault == "bad-code" else "/join/accept"
        body = (
            {"csrf_token": actor.csrf_token, "code": "00000-00000"}
            if fault == "bad-code"
            else fields
        )
        before = await _policy_snapshot(world)
        response = await _policy_post(world, client, path, body)
        assert response.status_code == 404
        operation = "invite_select" if fault == "bad-code" else "invite_redeem"
        _unchanged_policy(
            before, await _policy_snapshot(world), (operation, "invite_invalid", actor.user_id)
        )


@pytest.mark.parametrize("fault", ["audit", "precommit"])
async def test_anonymous_stage_audit_failure_rolls_back_replacement(
    workspace_app: Any,
    monkeypatch: pytest.MonkeyPatch,
    fault: str,
) -> None:
    import httpx
    from sqlalchemy import event

    from agents_collective.auth.sessions import join_cookie_name
    from agents_collective.errors import CredentialStoreUnavailable
    from agents_collective.models import Audit
    from agents_collective.services.audit_service import AuditAttempt
    from tests_collective.test_invites import _invite, _workspace

    app, (owner, _) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    wid = await _workspace(factory, settings, owner.user_id)
    invite = await _invite(factory, settings, owner.user_id, wid)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=settings.public_base_url,
    ) as client:
        initial = await client.get(invite["link"])
        assert initial.status_code == 303
        handle = client.cookies.get(join_cookie_name(settings))
        async with factory() as db:
            old = (await db.scalars(select(JoinPending))).one()
            old_id = old.id
        original = AuditAttempt.success
        fired = False

        def fail(audit: AuditAttempt, db: Any) -> None:
            nonlocal fired
            if audit.action == "join.staged" and not fired:
                fired = True
                if fault == "audit":
                    raise CredentialStoreUnavailable()

                def reject(connection: Any) -> None:
                    event.remove(connection, "commit", reject)
                    raise CredentialStoreUnavailable()

                event.listen(db.sync_session.connection(), "commit", reject)
            original(audit, db)

        with monkeypatch.context() as patch:
            patch.setattr(AuditAttempt, "success", fail)
            response = await client.get(invite["link"])
        assert fired and response.status_code == 503
        assert "set-cookie" not in response.headers
        assert client.cookies.get(join_cookie_name(settings)) == handle
        async with factory() as db:
            pending = (await db.scalars(select(JoinPending))).one()
            assert pending.id == old_id and pending.consumed_at is None
            outcomes = await db.scalars(select(Audit.outcome).where(Audit.action == "join.staged"))
            assert sorted(outcomes) == ["failed", "success"]
        assert (await client.get(invite["link"])).status_code == 303
        async with factory() as db:
            assert (await db.get(JoinPending, old_id)).consumed_at is not None

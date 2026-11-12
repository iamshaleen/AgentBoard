"""Workspace console HTTP behavior with isolated synthetic identities."""

# ruff: noqa: PLR2004
from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import update

from agents_collective.auth.api_keys import issue_api_key
from agents_collective.db import utcnow
from agents_collective.models import Member, User
from agents_collective.models.auth import ConsoleSession
from agents_collective.security.tokens import hash_token
from tests_collective.test_oauth_consent import http_flow  # noqa: F401 (shared synthetic fixture)


async def test_console_workspace_json_form_and_bearer_isolation(workspace_app: Any) -> None:
    app, (owner, peer) = workspace_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        created = await client.post(
            "/console/api/workspaces",
            json={
                "name": "<script>safe</script>",
                "brief": "shared notes",
                "csrf_token": owner.csrf_token,
            },
            headers={"Origin": "http://testserver"},
        )
        assert created.status_code == 201
        body = created.json()
        assert set(body) == {
            "id",
            "name",
            "brief",
            "brief_version",
            "state",
            "role",
            "secret_scan",
            "created_at",
            "untrusted_fields",
        }
        assert body["untrusted_fields"] == ["/name", "/brief"]
        detail = await client.get(f"/console/api/workspaces/{body["id"]}")
        assert detail.status_code == 200 and detail.json()["role"] == "owner"
        assert set((await client.get("/console/api/workspaces")).json()) == {
            "items",
            "next_cursor",
            "untrusted_fields",
        }
        api_key = await issue_api_key(
            app.state.sessionmaker, app.state.settings, peer.user_id, "peer"
        )
        with_bearer = await client.get(
            "/console/api/workspaces", headers={"Authorization": f"Bearer {api_key.full_key}"}
        )
        assert with_bearer.json()["items"][0]["id"] == body["id"]
        client.cookies.clear()
        bearer_only = await client.get(
            "/console/api/workspaces", headers={"Authorization": f"Bearer {api_key.full_key}"}
        )
        assert bearer_only.status_code == 401
        client.cookies.set("ac_session", owner.credential)
        form = await client.post(
            "/console/api/workspaces",
            data={"name": "Form workspace", "csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
            follow_redirects=False,
        )
        assert form.status_code == 303
        assert form.headers["location"].startswith("/console/workspaces/")
        page = await client.get("/console/workspaces/" + body["id"])
        assert "&lt;script&gt;safe&lt;/script&gt;" in page.text
        assert "<script>safe</script>" not in page.text
        assert page.headers["cache-control"] == "no-store"
        assert (await client.get("/v1/workspaces")).status_code == 404


async def test_authorized_peer_dto_omits_owner_identity(workspace_app: Any) -> None:
    app, (owner, peer) = workspace_app
    async with app.state.sessionmaker.begin() as db:
        owner_user = await db.get(User, owner.user_id)
        peer_user = await db.get(User, peer.user_id)
        owner_user.email = "owner-private@example.test"
        owner_user.display_name = "Owner Private"
        peer_user.email = "peer-private@example.test"
        peer_user.display_name = "Peer Private"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        created = await client.post(
            "/console/api/workspaces",
            json={"name": "Shared", "csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
        )
        workspace_id = created.json()["id"]
    async with app.state.sessionmaker.begin() as db:
        db.add(
            Member(id="peer-member", workspace_id=workspace_id, user_id=peer.user_id, role="viewer")
        )
    from sqlalchemy import select

    from agents_collective.models import Identity

    async with app.state.sessionmaker() as db:
        provider_ids = list(await db.scalars(select(Identity.subject)))
    contents = [created.text]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        for principal, role in ((owner, "owner"), (peer, "viewer")):
            client.cookies.set("ac_session", principal.credential)
            detail = await client.get(f"/console/api/workspaces/{workspace_id}")
            assert detail.status_code == 200 and detail.json()["role"] == role
            contents.append(detail.text)
            for path in (
                f"/console/workspaces/{workspace_id}",
                "/console/api/workspaces",
                "/console/workspaces",
            ):
                result = await client.get(path)
                assert result.status_code == 200
                contents.append(result.text)
    for content in contents:
        for identity in (
            owner.user_id,
            peer.user_id,
            *provider_ids,
            "owner-private@example.test",
            "Owner Private",
            "peer-private@example.test",
            "Peer Private",
        ):
            assert identity not in content


async def test_invalid_csrf_and_unknown_domain_field_do_not_create(workspace_app: Any) -> None:
    app, (owner, _peer) = workspace_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        response = await client.post(
            "/console/api/workspaces",
            json={"name": "Valid", "extra": "x", "csrf_token": "wrong"},
            headers={"Origin": "http://testserver"},
        )
    assert response.status_code == 403


async def test_revoked_cookie_precedes_malformed_bounded_body(workspace_app: Any) -> None:
    app, (owner, _peer) = workspace_app
    async with app.state.sessionmaker.begin() as db:
        await db.execute(
            update(ConsoleSession)
            .where(
                ConsoleSession.token_hash
                == hash_token(
                    owner.credential,
                    pepper=app.state.settings.token_pepper.get_secret_value(),
                )
            )
            .values(revoked_at=utcnow())
        )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        response = await client.post(
            "/console/api/workspaces",
            content=b"{ malformed",
            headers={"Origin": "http://testserver", "Content-Type": "application/json"},
        )
    assert response.status_code == 401


async def test_forbidden_csrf_header_rejected_even_with_valid_body(workspace_app: Any) -> None:
    app, (owner, _peer) = workspace_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        response = await client.post(
            "/console/api/workspaces",
            json={"name": "Valid", "csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver", "X-CSRF-Token": owner.csrf_token},
        )
    assert response.status_code == 403


async def _counts(app: Any) -> tuple[int, ...]:
    from sqlalchemy import func, select

    from agents_collective.models import Audit, Event, Workspace

    async with app.state.sessionmaker() as db:
        return tuple(
            [
                int(
                    await db.scalar(
                        select(func.count())
                        .select_from(model)
                        .where(Audit.outcome.is_(None) | (Audit.outcome == "success"))
                        if model is Audit
                        else select(func.count()).select_from(model)
                    )
                    or 0
                )
                for model in (Workspace, Member, Audit, Event)
            ]
        )


async def test_raw_scanner_and_all_credential_schemes_no_writes(workspace_app: Any) -> None:
    from agents_collective.security.tokens import SCHEMES

    app, (owner, _) = workspace_app
    before = await _counts(app)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        for raw in ["sk-" + "a" * 20 + "\u0301", *(s + "_abcdefgh_" + "a" * 43 for s in SCHEMES)]:
            for form in (False, True):
                # Reset only the test-owned limiter so every credential reaches the scanner.
                from agents_collective.security.rate_limit import Limiter

                app.state.workspace_limiter = Limiter()
                values = {"name": "Scanner", "brief": raw, "csrf_token": owner.csrf_token}
                wire: dict[str, Any] = {"data": values} if form else {"json": values}
                response = await client.post(
                    "/console/api/workspaces",
                    **wire,
                    headers={"Origin": "http://testserver"},
                )
                assert response.status_code == 422
                assert response.json()["error"]["code"] == "secret_detected"
                assert raw not in response.text
                assert await _counts(app) == before


async def test_native_pagination_follow_and_noncanonical_paths(workspace_app: Any) -> None:
    import html
    import re

    app, (owner, _) = workspace_app
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        ids = []
        for name in ("<first>", "Second"):
            result = await client.post(
                "/console/api/workspaces",
                json={"name": name, "csrf_token": owner.csrf_token},
                headers={"Origin": "http://testserver"},
            )
            ids.append(result.json()["id"])
        page = await client.get("/console/workspaces?limit=1")
        link = re.search(r"rel='next' href='([^']+)'", page.text)
        assert link is not None and "&amp;limit=1" in link[1]
        second = await client.get(html.unescape(link[1]))
        assert second.status_code == 200 and "rel='next'" not in second.text
        assert ids[0] in page.text + second.text and ids[1] in page.text + second.text
        assert "<first>" not in page.text + second.text
        for prefix in ("/console/api/workspaces/", "/console/workspaces/"):
            assert (await client.get(prefix + ids[0])).status_code == 200
            for value in (ids[0].upper(), ids[0].replace("-", ""), "malformed"):
                response = await client.get(prefix + value)
                assert response.status_code == 404 and value not in response.text
        for value, status in (
            ("9" * 5000, 400),
            ("1", 200),
            ("20", 200),
            ("50", 200),
            ("0", 400),
            ("51", 400),
            ("no", 400),
        ):
            assert (
                await client.get("/console/api/workspaces", params={"limit": value})
            ).status_code == status


async def test_strict_envelopes_csrf_and_precedence_no_writes(workspace_app: Any) -> None:
    import json
    from urllib.parse import urlencode

    app, (owner, peer) = workspace_app
    before = await _counts(app)
    cases = [
        (b"{", 422),
        (b"[]", 422),
        (b"null", 422),
        (b"\xff", 422),
        (b'{"name":"a","name":"a"}', 422),
        (b'{"x":{"x":1,"x":1}}', 422),
        (b'{"name":NaN}', 422),
        (b'{"name":"x","csrf_token":"a","csrf_token":"a"}', 422),
    ]
    for data in (
        {},
        {"name": None},
        {"name": 2},
        {"name": "x", "brief": None},
        {"name": "x", "extra": 1},
    ):
        cases.append((json.dumps({**data, "csrf_token": owner.csrf_token}).encode(), 422))
    for token in (None, "", 7, peer.csrf_token):
        cases.append((json.dumps({"name": None, "extra": "x", "csrf_token": token}).encode(), 403))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        for raw, status in cases:
            result = await client.post(
                "/console/api/workspaces",
                content=raw,
                headers={"Content-Type": "application/json", "Origin": "http://testserver"},
            )
            assert result.status_code == status
        for raw in (
            b"name=x&name=x",
            b"name=%XX",
            b"name=%FF",
            b"name=x&csrf_token=a&csrf_token=a",
            b"name=x&bad",
            b"&".join([b"a=b"] * 33),
        ):
            result = await client.post(
                "/console/api/workspaces",
                content=raw,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": "http://testserver",
                },
            )
            assert result.status_code == 422
        for origin in (None, "http://wrong.test"):
            result = await client.post(
                "/console/api/workspaces",
                json={"name": "x", "csrf_token": owner.csrf_token},
                headers={} if origin is None else {"Origin": origin},
            )
            assert result.status_code == 403
        for media in ("application/json;charset=UTF-8", " Application/JSON ; CHARSET = utf-8 "):
            result = await client.post(
                "/console/api/workspaces",
                content=json.dumps({"name": "Charset", "csrf_token": owner.csrf_token}),
                headers={"Content-Type": media, "Origin": "http://testserver"},
            )
            assert result.status_code == 201
        # All denials left the four tables untouched; only the two positive controls wrote.
        after = await _counts(app)
        assert after == tuple(n + 2 for n in before)
        raw = urlencode({"name": "x", "csrf_token": owner.csrf_token}).encode()
        result = await client.post(
            "/console/api/workspaces?csrf_token=ignored",
            content=raw,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Origin": "http://testserver",
            },
        )
        assert result.status_code == 400 and await _counts(app) == after


async def test_raw_asgi_rejections_do_not_touch_body_db_or_user_buckets(
    workspace_app: Any, monkeypatch: Any
) -> None:
    app, (owner, _) = workspace_app
    from agents_collective.security.rate_limit import Limiter

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("raw rejection touched protected stage")

    monkeypatch.setattr(app.state, "sessionmaker", forbidden)
    monkeypatch.setattr(Limiter, "check_workspace_read", forbidden)
    monkeypatch.setattr(Limiter, "check_workspace_create", forbidden)
    session = owner.credential.encode()
    cases: list[tuple[str, list[tuple[bytes, bytes]], int]] = []
    for env in ("dev", "prod"):
        expected = b"ac_session" if env == "dev" else b"__Host-ac_session"
        wrong = b"__Host-ac_session" if env == "dev" else b"ac_session"
        base = [(b"cookie", expected + b"=" + session)]
        for other in (session, b"acs_abcdefgh_" + b"a" * 43):
            cases.extend(
                (env, fields, 401)
                for fields in (
                    [(b"cookie", expected + b"=" + session + b"; " + expected + b"=" + other)],
                    [*base, (b"cookie", expected + b"=" + other)],
                    [*base, (b"cookie", wrong + b"=" + other)],
                )
            )
        cases.append((env, [(b"cookie", wrong + b"=" + session)], 401))
        for reserved in (b"ac_login_pending", b"ac_oauth_browser", b"ac_oauth_browser_stamp"):
            cases.append(
                (env, [*base, (b"cookie", reserved + b"=x; __Host-" + reserved + b"=x")], 401)
            )
        for raw in (
            b"ordinary=has space",
            b'ordinary="quoted"',
            b"ordinary=a\\b",
            b"ordinary=a,b",
            b"bad name=x",
            b"noequals",
            b"ac_login_pending=",
            b"ac_login_pending=" + b"x" * 257,
            b"x=" + b"x" * 8193,
            b"\xff=x",
            b"x=\t",
            b";".join([b"x=y"] * 33),
        ):
            cases.append((env, [*base, (b"cookie", raw)], 401))
        cases.append((env, [(b"cookie", b"x=y")] * 5, 401))
        for origins in (
            [b"http://testserver\t"],
            [b"http://test\tserver"],
            [b""],
            [b"null"],
            [b"http://a.test http://b.test"],
            [b"http://a.test,http://b.test"],
            [b"http://a.test"] * 2,
            [b"x" * 257],
            [b"http://\xff.test"],
        ):
            cases.append((env, base + [(b"origin", raw) for raw in origins], 403))
        for media in (
            [b"application/json\x00"],
            [b"application/json"] * 2,
            [b"application/json,text/plain"],
            [b"x" * 129],
            [b"\xff"],
        ):
            cases.append((env, base + [(b"content-type", raw) for raw in media], 422))
        for header in (b"x-csrf-token", b"x-xsrf-token", b"csrf-token"):
            cases.append((env, [*base, (header, b"")], 403))
        # Ordered mixed failures: cookie > origin > content type > forbidden source.
        cases.extend(
            (env, fields, status)
            for fields, status in (
                ([(b"cookie", b"bad"), (b"origin", b""), (b"content-type", b"\x00")], 401),
                (
                    [*base, (b"origin", b""), (b"content-type", b"\x00"), (b"x-csrf-token", b"")],
                    403,
                ),
                ([*base, (b"content-type", b"\x00"), (b"x-csrf-token", b"")], 422),
            )
        )
    for env, headers, status in cases:
        app.state.settings = app.state.settings.model_copy(update={"env": env})
        app.state.workspace_limiter = Limiter()
        messages: list[dict[str, Any]] = []

        async def receive() -> dict[str, Any]:
            raise AssertionError("raw rejection read body")

        async def send(message: dict[str, Any], output: list[Any] = messages) -> None:
            output.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/console/api/workspaces",
            "raw_path": b"/console/api/workspaces",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"testserver"), *headers],
            "client": ("127.0.0.1", 1234),
            "server": ("testserver", 80),
        }
        await app(scope, receive, send)
        start = next(m for m in messages if m["type"] == "http.response.start")
        assert start["status"] == status
        response_headers = dict(start["headers"])
        assert response_headers[b"cache-control"] == b"no-store"
        assert b"content-security-policy" in response_headers
        assert b"x-request-id" in response_headers
        body = b"".join(m.get("body", b"") for m in messages)
        assert session not in body and b"acs_abcdefgh_" not in body


async def test_stream_caps_delayed_receive_and_revocation_interval(
    workspace_app: Any, monkeypatch: Any
) -> None:
    import json

    from sqlalchemy import event

    from agents_collective.auth.sessions import revoke_session

    app, (owner, _) = workspace_app
    before = await _counts(app)
    collecting = False
    statements = []

    def observe(*args: Any) -> None:
        assert not collecting, "database work while awaiting client body"
        statements.append(1)

    event.listen(app.state.engine.sync_engine, "before_cursor_execute", observe)
    original = app.state.sessionmaker

    def sessionmaker(*args: Any, **kwargs: Any) -> Any:
        assert not collecting, "session opened while receiving body"
        return original(*args, **kwargs)

    monkeypatch.setattr(app.state, "sessionmaker", sessionmaker)

    async def request(
        chunks: list[bytes], length: bytes | None = None, revoke: bool = False
    ) -> int:
        nonlocal collecting
        from agents_collective.security.rate_limit import Limiter

        app.state.workspace_limiter = Limiter()
        messages: list[dict[str, Any]] = []
        iterator = iter(enumerate(chunks))

        async def receive() -> dict[str, Any]:
            nonlocal collecting
            import asyncio

            index, chunk = next(iterator)
            collecting = True
            await asyncio.sleep(0)
            collecting = index < len(chunks) - 1
            if revoke and index == len(chunks) - 1:
                await revoke_session(original, app.state.settings, owner)
            return {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}

        async def send(message: dict[str, Any], output: list[Any] = messages) -> None:
            output.append(message)

        headers = [
            (b"host", b"testserver"),
            (b"cookie", b"ac_session=" + owner.credential.encode()),
            (b"origin", b"http://testserver"),
            (b"content-type", b"application/json"),
        ]
        if length is not None:
            headers.append((b"content-length", length))
        collecting = True
        await app(
            {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "POST",
                "scheme": "http",
                "path": "/console/api/workspaces",
                "raw_path": b"/console/api/workspaces",
                "query_string": b"",
                "root_path": "",
                "headers": headers,
                "client": ("127.0.0.1", 1234),
                "server": ("testserver", 80),
            },
            receive,
            send,
        )
        collecting = False
        return int(next(m["status"] for m in messages if m["type"] == "http.response.start"))

    try:
        for length in (None, b"1"):
            statements.clear()
            assert await request([b"x" * 16384, b"x" * 16385], length) == 413
            assert statements == []
        raw = json.dumps({"name": "Never written", "csrf_token": owner.csrf_token}).encode()
        assert await request([raw[:5], raw[5:]], revoke=True) == 401
        after = await _counts(app)
        assert after == (before[0], before[1], before[2] + 1, before[3])
    finally:
        event.remove(app.state.engine.sync_engine, "before_cursor_execute", observe)


async def test_operation_authority_matrix(workspace_app: Any) -> None:
    from datetime import timedelta

    from sqlalchemy import select

    from agents_collective.api.operations import OPERATIONS
    from agents_collective.models import Identity
    from agents_collective.security.rate_limit import Limiter

    app, (owner, _) = workspace_app
    before = await _counts(app)
    matrix = set()
    async with app.state.sessionmaker() as db:
        session = (
            await db.scalars(select(ConsoleSession).where(ConsoleSession.user_id == owner.user_id))
        ).one()
        session_id, expiry = session.id, session.expires_at
        identity = (
            await db.scalars(select(Identity).where(Identity.user_id == owner.user_id))
        ).one()
        identity_id, issuer, provider, subject = (
            identity.id,
            identity.issuer,
            identity.provider,
            identity.subject,
        )
    for state in (
        "none",
        "forged",
        "expired",
        "revoked",
        "disabled",
        "unadmitted",
        "issuer",
        "provider",
        "subject",
        "bearer",
    ):
        async with app.state.sessionmaker.begin() as db:
            await db.execute(
                update(ConsoleSession)
                .where(ConsoleSession.id == session_id)
                .values(
                    expires_at=utcnow() - timedelta(seconds=1) if state == "expired" else expiry,
                    revoked_at=utcnow() if state == "revoked" else None,
                )
            )
            await db.execute(
                update(User)
                .where(User.id == owner.user_id)
                .values(disabled_at=utcnow() if state == "disabled" else None)
            )
            await db.execute(
                update(Identity)
                .where(Identity.id == identity_id)
                .values(
                    issuer="https://wrong.test/auth/v1" if state == "issuer" else issuer,
                    provider="other" if state == "provider" else provider,
                    subject="not-uuid" if state == "subject" else subject,
                )
            )
        original_settings = app.state.settings
        if state == "unadmitted":
            app.state.settings = original_settings.model_copy(
                update={"allowed_principals": ["https://wrong.test/no"]}
            )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            if state not in ("none", "bearer"):
                client.cookies.set(
                    "ac_session",
                    "acs_abcdefgh_" + "a" * 43 if state == "forged" else owner.credential,
                )
            headers = (
                {"Authorization": "Bearer synthetic-upstream-JWT"} if state == "bearer" else {}
            )
            for operation, method, path in (
                ("erasure_confirm", "GET", "/console/privacy/erasure"),
                ("erasure_accept", "POST", "/console/privacy/erasure"),
                (
                    "erasure_status",
                    "GET",
                    "/console/privacy/erasure/00000000-0000-0000-0000-000000000000/status",
                ),
                ("privacy_page", "GET", "/console/privacy"),
                ("privacy_export_create", "POST", "/console/privacy/exports"),
                (
                    "privacy_export_download",
                    "GET",
                    "/console/privacy/exports/00000000-0000-0000-0000-000000000000",
                ),
                (
                    "task_redact_review_feedback",
                    "POST",
                    "/console/workspaces/00000000-0000-0000-0000-000000000000/tasks/"
                    "00000000-0000-0000-0000-000000000000/review-feedback/redact",
                ),
                ("task_grant_list", "GET", "/console/api/task-grants"),
                (
                    "task_list",
                    "GET",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/tasks",
                ),
                (
                    "task_get",
                    "GET",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/tasks/00000000-0000-0000-0000-000000000000",
                ),
                (
                    "task_create",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/tasks",
                ),
                *[
                    (
                        "task_" + action,
                        "POST",
                        "/console/api/workspaces/00000000-0000-0000-0000-000000000000/tasks/00000000-0000-0000-0000-000000000000/"
                        + action,
                    )
                    for action in ("claim", "release", "cancel", "submit", "review")
                ],
                *[
                    (
                        "task_" + action,
                        "POST",
                        "/console/api/workspaces/00000000-0000-0000-0000-000000000000/agents/00000000-0000-0000-0000-000000000000/tasks/"
                        + action,
                    )
                    for action in ("grant", "revoke")
                ],
                ("connection_list", "GET", "/console/api/agent-connections"),
                ("agent_list", "GET", "/console/api/agents"),
                ("agent_register", "POST", "/console/api/agents"),
                (
                    "agent_disable",
                    "POST",
                    "/console/api/agents/00000000-0000-0000-0000-000000000000/disable",
                ),
                (
                    "agent_grant",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/agents/00000000-0000-0000-0000-000000000000/grant",
                ),
                (
                    "agent_revoke_grant",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/agents/00000000-0000-0000-0000-000000000000/revoke",
                ),
                (
                    "messaging_grant",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/agents/00000000-0000-0000-0000-000000000000/messaging/grant",
                ),
                (
                    "messaging_revoke",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/agents/00000000-0000-0000-0000-000000000000/messaging/revoke",
                ),
                ("workspace_create", "POST", "/console/api/workspaces"),
                ("workspace_list", "GET", "/console/api/workspaces"),
                (
                    "workspace_get",
                    "GET",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000",
                ),
                (
                    "invite_create",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/invites",
                ),
                (
                    "invite_list",
                    "GET",
                    "/console/workspaces/00000000-0000-0000-0000-000000000000/invites",
                ),
                (
                    "invite_revoke",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/invites/00000000-0000-0000-0000-000000000000/revoke",
                ),
                ("invite_preview", "GET", "/join"),
                ("invite_select", "POST", "/join"),
                ("invite_redeem", "POST", "/join/accept"),
                ("join_stage", "GET", "/join/aci_invalid"),
                ("join_cancel", "POST", "/join/cancel"),
                (
                    "member_list",
                    "GET",
                    "/console/workspaces/00000000-0000-0000-0000-000000000000/members",
                ),
                (
                    "member_note",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/members/me/note",
                ),
                (
                    "member_set_role",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/members/00000000-0000-0000-0000-000000000000/role",
                ),
                (
                    "member_revoke",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/members/00000000-0000-0000-0000-000000000000/revoke",
                ),
                (
                    "workspace_leave",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/leave",
                ),
                (
                    "workspace_transfer_owner",
                    "POST",
                    "/console/api/workspaces/00000000-0000-0000-0000-000000000000/transfer-owner",
                ),
            ):
                app.state.workspace_limiter = Limiter()
                wire: dict[str, Any] = {"content": b"{malformed"} if method == "POST" else {}
                response = await client.request(
                    method,
                    path,
                    headers=headers,
                    **wire,
                )
                denied = state in ("unadmitted", "issuer", "provider", "subject")
                if operation == "erasure_status":
                    expected = 401  # Status uses a distinct capability, absent in this matrix.
                elif operation == "join_stage":
                    expected = 403 if denied else (404 if state in ("none", "bearer") else 401)
                elif operation in {"invite_list", "member_list"}:
                    expected = 403 if denied else 303
                elif operation == "invite_preview":
                    expected = 403 if denied else (200 if state in ("none", "bearer") else 303)
                else:
                    expected = 403 if denied else 401
                assert response.status_code == expected, (state, operation, response.text)
                matrix.add(operation)
                after = await _counts(app)
                assert after[0] == before[0] and after[1] == before[1] and after[3] == before[3]
        app.state.settings = original_settings
    assert matrix == set(OPERATIONS) - {
        "workspace_delete",
        "task_delete",
        "agent_delete",
        "workspace_history",
        "task_history",
        "deleted_history",
        "deleted_task_history",
    }
    # Lifecycle routes use the same cookie boundary and are exercised in test_lifecycle.


async def test_http_membership_states_projection_and_cursor(  # noqa: PLR0915
    workspace_app: Any,
) -> None:
    import base64
    import json
    import uuid

    from agents_collective.models import Workspace
    from agents_collective.services.authz import HumanActor
    from agents_collective.services.workspace_service import create

    app, (owner, peer) = workspace_app
    ids = []
    for _ in range(3):
        async with app.state.sessionmaker() as db:
            await db.begin()
            ids.append(
                (await create(db, HumanActor(owner.user_id), app.state.settings, "Visible"))["id"]
            )
    ids.sort()
    async with app.state.sessionmaker.begin() as db:
        db.add(Member(id="peer-matrix", workspace_id=ids[0], user_id=peer.user_id, role="viewer"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", peer.credential)
        unknown = (await client.get("/console/api/workspaces/" + str(uuid.uuid4()))).json()
        foreign = (await client.get("/console/api/workspaces/" + ids[1])).json()
        unknown["error"].pop("request_id", None)
        foreign["error"].pop("request_id", None)
        assert unknown == foreign
        for role in ("viewer", "member", "admin", "owner"):
            # Owner uniqueness is retained: demote existing owner before testing peer ownership.
            async with app.state.sessionmaker.begin() as db:
                await db.execute(
                    update(Member)
                    .where(Member.workspace_id == ids[0], Member.user_id == owner.user_id)
                    .values(role="admin")
                )
                await db.execute(
                    update(Member)
                    .where(Member.id == "peer-matrix")
                    .values(role=role, left_at=None, revoked_at=None)
                )
            for state in ("active", "archived", "deleting"):
                async with app.state.sessionmaker.begin() as db:
                    await db.execute(
                        update(Workspace).where(Workspace.id == ids[0]).values(state=state)
                    )
                response = await client.get("/console/api/workspaces/" + ids[0])
                assert response.status_code == (404 if state == "deleting" else 200)
                page = (await client.get("/console/api/workspaces")).json()
                assert len(page["items"]) == (0 if state == "deleting" else 1)
                assert page["next_cursor"] is None
                if page["items"]:
                    assert set(page["items"][0]) == {
                        "id",
                        "name",
                        "state",
                        "role",
                        "secret_scan",
                        "created_at",
                    }
                    assert page["untrusted_fields"] == ["/items/0/name"]
                    assert response.json()["role"] == role
            async with app.state.sessionmaker.begin() as db:
                await db.execute(
                    update(Workspace).where(Workspace.id == ids[0]).values(state="active")
                )
        for terminal in ("left_at", "revoked_at"):
            async with app.state.sessionmaker.begin() as db:
                await db.execute(
                    update(Member)
                    .where(Member.id == "peer-matrix")
                    .values(left_at=None, revoked_at=None)
                )
                await db.execute(
                    update(Member).where(Member.id == "peer-matrix").values(**{terminal: utcnow()})
                )
            assert (await client.get("/console/api/workspaces/" + ids[0])).status_code == 404
            assert (await client.get("/console/api/workspaces")).json() == {
                "items": [],
                "next_cursor": None,
                "untrusted_fields": [],
            }
        client.cookies.set("ac_session", owner.credential)
        page = (await client.get("/console/api/workspaces?limit=1")).json()
        cursor = page["next_cursor"]
        payload = base64.urlsafe_b64decode(cursor.split(".")[0] + "==")
        assert list(json.loads(payload)) == ["v", "last_id", "limit"]
        assert owner.user_id.encode() not in payload and peer.user_id.encode() not in payload
        for bad, limit in (
            (cursor + "=", 1),
            ("!" + cursor, 1),
            (cursor[:-1] + ("A" if cursor[-1] != "A" else "B"), 1),
            (cursor, 2),
        ):
            assert (
                await client.get("/console/api/workspaces", params={"cursor": bad, "limit": limit})
            ).status_code == 400
        async with app.state.sessionmaker.begin() as db:
            await db.execute(
                update(Member)
                .where(Member.workspace_id == ids[1], Member.user_id == owner.user_id)
                .values(revoked_at=utcnow())
            )
        page = (
            await client.get("/console/api/workspaces", params={"cursor": cursor, "limit": 1})
        ).json()
        assert [item["id"] for item in page["items"]] == [ids[2]]
        client.cookies.set("ac_session", peer.credential)
        assert (
            await client.get("/console/api/workspaces", params={"cursor": cursor, "limit": 1})
        ).status_code == 400


def test_registry_routes_and_matrix_policy_parity() -> None:
    import ast
    from pathlib import Path

    from fastapi.routing import APIRoute

    from agents_collective.api.console_agents import router as agents_router
    from agents_collective.api.console_erasure import router as erasure_router
    from agents_collective.api.console_members import router as members_router
    from agents_collective.api.console_privacy import router as privacy_router
    from agents_collective.api.console_tasks import router as tasks_router
    from agents_collective.api.console_workspaces import router
    from agents_collective.api.join import router as join_router
    from agents_collective.api.operations import OPERATIONS

    assert {
        key: (spec.policy, spec.min_role, spec.mutation, spec.rate_action)
        for key, spec in OPERATIONS.items()
    } == {
        **{
            name: ("stored human owner", None, True, "delete")
            for name in ("workspace_delete", "task_delete", "agent_delete")
        },
        **{
            name: ("scoped human audit history", None, False, "read")
            for name in (
                "workspace_history",
                "task_history",
                "deleted_history",
                "deleted_task_history",
            )
        },
        "task_list": ("task permission", "viewer", False, "read"),
        "task_get": ("task permission", "viewer", False, "read"),
        **{
            name: ("task permission and action ownership", "member", True, "task-write")
            for name in ("task_create", "task_claim", "task_release", "task_cancel", "task_submit")
        },
        "task_review": ("independent console reviewer", "member", True, "task-write"),
        "task_redact_review_feedback": ("review author", "member", True, "task-write"),
        "privacy_page": ("recent interactive human session", None, False, "read"),
        "erasure_confirm": ("recent interactive human session", None, False, "read"),
        "erasure_accept": ("recent interactive human session", None, True, "read"),
        "erasure_status": ("one-request capability", None, False, "read"),
        "privacy_export_create": ("recent interactive human session", None, True, "read"),
        "privacy_export_download": ("recent interactive human session", None, False, "read"),
        "task_grant": ("own membership", "viewer", True, "agent-configure"),
        "task_revoke": ("owned stored task grant", None, True, "agent-revoke"),
        "task_grant_list": ("owned account", None, False, "agent-control-read"),
        "connection_list": ("owned account", None, False, "agent-control-read"),
        "agent_list": ("owned account", None, False, "agent-control-read"),
        "agent_register": ("owned account", None, True, "agent-configure"),
        "agent_disable": ("owned account", None, True, "agent-revoke"),
        "agent_grant": ("own membership", "viewer", True, "agent-configure"),
        "agent_revoke_grant": ("owned stored grant", None, True, "agent-revoke"),
        "messaging_grant": ("own membership", "member", True, "agent-configure"),
        "messaging_revoke": ("owned stored grant", None, True, "agent-revoke"),
        "workspace_create": ("admitted-human provision", None, True, "create"),
        "workspace_list": ("membership-filtered read", None, False, "read"),
        "workspace_get": ("membership", "viewer", False, "read"),
        "invite_create": ("membership", "admin", True, "invite-create"),
        "invite_list": ("membership", "admin", False, "read"),
        "invite_revoke": ("membership", "admin", True, "read"),
        "invite_preview": ("admitted-human invite proof", None, False, "invite-preview"),
        "invite_select": ("admitted-human candidate selection", None, True, "invite-preview"),
        "invite_redeem": ("admitted-human invite proof", None, True, "invite-guess"),
        "join_stage": ("bounded raw-link GET staging only", None, False, "invite-preview"),
        "join_cancel": ("admitted-human selection only", None, True, "read"),
        "member_list": ("membership", "viewer", False, "read"),
        "member_note": ("membership", "viewer", True, "read"),
        "member_set_role": ("membership", "admin", True, "read"),
        "member_revoke": ("membership", "admin", True, "read"),
        "workspace_leave": ("exact own membership or left-row replay", None, True, "read"),
        "workspace_transfer_owner": (
            "membership after sorted User preflight",
            "owner",
            True,
            "read",
        ),
    }
    assert {
        (route.path, tuple(sorted(route.methods or set())))
        for route in [
            *router.routes,
            *members_router.routes,
            *join_router.routes,
            *agents_router.routes,
            *tasks_router.routes,
            *privacy_router.routes,
            *erasure_router.routes,
        ]
        if isinstance(route, APIRoute)
    } == {
        ("/console/workspaces/{workspace_id}/delete", ("POST",)),
        ("/console/workspaces/{workspace_id}/tasks/{task_id}/delete", ("POST",)),
        ("/console/privacy", ("GET",)),
        ("/console/privacy/erasure", ("GET",)),
        ("/console/privacy/erasure", ("POST",)),
        ("/console/privacy/erasure/{request_id}/status", ("GET",)),
        ("/console/privacy/exports", ("POST",)),
        ("/console/privacy/exports/{export_id}", ("GET",)),
        ("/console/workspaces/{workspace_id}/tasks/{task_id}/review-feedback/redact", ("POST",)),
        ("/console/agents/{agent_id}/delete", ("POST",)),
        ("/console/workspaces/{workspace_id}/history", ("GET",)),
        ("/console/workspaces/{workspace_id}/tasks/{task_id}/history", ("GET",)),
        ("/console/workspaces/{workspace_id}/deleted-history", ("GET",)),
        ("/console/workspaces/{workspace_id}/deleted-history/{task_id}", ("GET",)),
        ("/console/api/task-grants", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/tasks/grant", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/tasks/revoke", ("POST",)),
        ("/console/workspaces/{workspace_id}/tasks", ("GET",)),
        ("/console/workspaces/{workspace_id}/tasks/{task_id}", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/tasks", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/tasks", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/claim", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/release", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/cancel", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/submit", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/tasks/{task_id}/review", ("POST",)),
        ("/console/agents", ("GET",)),
        ("/console/api/agents", ("GET",)),
        ("/console/api/agent-connections", ("GET",)),
        ("/console/api/agents", ("POST",)),
        ("/console/api/agents/{agent_id}/disable", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/grant", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/revoke", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/messaging/grant", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/agents/{agent_id}/messaging/revoke", ("POST",)),
        ("/console/workspaces", ("GET",)),
        ("/console/workspaces/{workspace_id}", ("GET",)),
        ("/console/api/workspaces", ("GET",)),
        ("/console/api/workspaces", ("POST",)),
        ("/console/api/workspaces/{workspace_id}", ("GET",)),
        ("/console/workspaces/{workspace_id}/invites", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/invites", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/invites/{invite_id}/revoke", ("POST",)),
        ("/console/workspaces/{workspace_id}/members", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/members", ("GET",)),
        ("/console/api/workspaces/{workspace_id}/members/{member_id}/role", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/members/{member_id}/revoke", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/members/me/note", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/leave", ("POST",)),
        ("/console/api/workspaces/{workspace_id}/transfer-owner", ("POST",)),
        ("/join/_forms.js", ("GET",)),
        ("/console/_workspace-restore.js", ("GET",)),
        ("/join", ("GET",)),
        ("/join", ("POST",)),
        ("/join/accept", ("POST",)),
        ("/join/cancel", ("POST",)),
        ("/join/{aci_token}", ("GET",)),
    }
    registered_all = set()
    for source in (
        "src/agents_collective/api/console_workspaces.py",
        "src/agents_collective/api/console_agents.py",
        "src/agents_collective/api/console_tasks.py",
        "src/agents_collective/api/console_privacy.py",
        "src/agents_collective/api/console_erasure.py",
        "src/agents_collective/api/console_members.py",
        "src/agents_collective/api/join.py",
    ):
        tree = ast.parse(Path(source).read_text())
        direct = {
            node.args[1].value
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "run_console_operation"
            and len(node.args) > 1
            and isinstance(node.args[1], ast.Constant)
        }
        routed = {
            node.args[1].value
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in {"_run", "_mutate", "_history_page"}
            and len(node.args) > 1
            and isinstance(node.args[1], ast.Constant)
        }
        registered_all.update(direct | routed)
    assert registered_all == set(OPERATIONS)


async def test_real_http_rate_order_and_protected_saturation(
    workspace_app: Any, monkeypatch: Any
) -> None:
    from agents_collective.security.buckets import InMemoryBucketStore
    from agents_collective.security.rate_limit import Limiter

    app, (owner, _) = workspace_app
    before = await _counts(app)
    # A deterministic clock tests fixed capacities without depending on machine speed.
    from types import SimpleNamespace

    monkeypatch.setattr(
        "agents_collective.security.rate_limit.time", SimpleNamespace(monotonic=lambda: 1000.0)
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # IP admission wins over absent cookie, raw ambiguity and malformed body.
        for _ in range(60):
            assert (await client.post("/console/api/workspaces", content=b"{")).status_code == 401
        denied = await client.post(
            "/console/api/workspaces", content=b"{", headers={"X-CSRF-Token": ""}
        )
        assert denied.status_code == 429 and int(denied.headers["retry-after"]) > 0
        client.cookies.set("ac_session", owner.credential)
        app.state.workspace_limiter = Limiter()
        for index in range(120):
            # Distinct client nets via request transport do not alter user identity.
            app.state.workspace_limiter.store._buckets.pop("workspace-auth:127.0.0.1", None)
            result = await client.get("/console/api/workspaces")
            assert result.status_code == 200, index
        app.state.workspace_limiter.store._buckets.pop("workspace-auth:127.0.0.1", None)
        result = await client.post(
            "/console/api/workspaces", content=b"{", headers={"Content-Type": "application/json"}
        )
        assert result.status_code == 429
        app.state.workspace_limiter = Limiter()
        for _ in range(10):
            # Scanner denial spends a create token, without any domain mutation.
            result = await client.post(
                "/console/api/workspaces",
                json={"name": "x", "brief": "sk-" + "a" * 24, "csrf_token": owner.csrf_token},
                headers={"Origin": "http://testserver"},
            )
            assert result.status_code == 422
        result = await client.post(
            "/console/api/workspaces",
            json={"name": "No slot", "csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
        )
        assert result.status_code == 429 and int(result.headers["retry-after"]) > 0
        after_reads = (before[0], before[1], before[2] + 120, before[3])
        assert await _counts(app) == after_reads
        # A protected create bucket cannot be evicted by arbitrary read-key churn.
        store = InMemoryBucketStore(max_buckets=1)
        limiter = Limiter(store)
        for _ in range(10):
            limiter.check_workspace_create(owner.user_id)
        app.state.workspace_limiter = limiter
        result = await client.post(
            "/console/api/workspaces",
            json={"name": "No eviction", "csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
        )
        assert result.status_code == 429 and await _counts(app) == after_reads


async def test_missing_cookie_and_ip_denial_never_read_body(
    workspace_app: Any, monkeypatch: Any
) -> None:
    import agents_collective.api.console_workspaces as routes
    from agents_collective.security.buckets import RateLimitExceeded
    from agents_collective.security.rate_limit import Limiter

    app, _ = workspace_app

    async def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("denied request consumed body")

    monkeypatch.setattr(routes, "_body", forbidden)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        assert (await client.post("/console/api/workspaces", content=b"{")).status_code == 401

        def rate(*args: Any, **kwargs: Any) -> None:
            raise RateLimitExceeded(1)

        monkeypatch.setattr(Limiter, "check_workspace_auth", rate)
        assert (await client.post("/console/api/workspaces", content=b"{")).status_code == 429


@pytest.mark.parametrize("disable", [False, True])
async def test_inflight_authority_serializes_revoke_or_disable(  # noqa: PLR0915
    workspace_app: Any, monkeypatch: Any, disable: bool
) -> None:
    import asyncio

    from sqlalchemy import event, text

    from agents_collective.api import operations
    from agents_collective.auth.sessions import revoke_session

    app, (owner, _) = workspace_app
    verified, release, mutation_started = asyncio.Event(), asyncio.Event(), asyncio.Event()
    from agents_collective.auth.sessions import verify_console_session_in_transaction

    original = verify_console_session_in_transaction
    pids: dict[str, int] = {}
    pg = app.state.engine.dialect.name == "postgresql"

    async def verify(*args: Any, **kwargs: Any) -> Any:
        result = await original(*args, **kwargs)
        if pg:
            pids["reader"] = int(await args[0].scalar(text("select pg_backend_pid()")))
        verified.set()
        await asyncio.wait_for(release.wait(), 5)
        return result

    monkeypatch.setattr(operations, "verify_console_session_in_transaction", verify)

    def observe(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        if not pg and verified.is_set() and statement.upper() == "BEGIN IMMEDIATE":
            mutation_started.set()
        if (
            disable and "ac_users" in statement.lower() and statement.lower().startswith("update")
        ) or (not disable and "ac_auth_admission" in statement.lower() and verified.is_set()):
            mutation_started.set()

    event.listen(app.state.engine.sync_engine, "before_cursor_execute", observe)

    async def change() -> None:
        if disable:
            async with app.state.sessionmaker.begin() as db:
                if pg:
                    pids["writer"] = int(await db.scalar(text("select pg_backend_pid()")))
                await db.execute(
                    update(User).where(User.id == owner.user_id).values(disabled_at=utcnow())
                )
        else:
            await revoke_session(app.state.sessionmaker, app.state.settings, owner)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        client.cookies.set("ac_session", owner.credential)
        request = asyncio.create_task(client.get("/console/api/workspaces"))
        mutation = None
        try:
            await asyncio.wait_for(verified.wait(), 5)
            mutation = asyncio.create_task(change())
            if pg:
                async with app.state.engine.connect() as probe:
                    async with asyncio.timeout(5):
                        while True:
                            blocked = await probe.scalar(
                                text(
                                    "select exists (select 1 from pg_stat_activity "
                                    "where :pid = any(pg_blocking_pids(pid)))"
                                ),
                                {"pid": pids["reader"]},
                            )
                            if blocked:
                                break
                            await asyncio.sleep(0.01)
            else:
                import sqlite3

                await asyncio.wait_for(mutation_started.wait(), 5)
                # Confirm the reader's real lock while the actual revoke/disable waits.
                probe = sqlite3.connect(app.state.engine.url.database, timeout=0)
                try:
                    with pytest.raises(sqlite3.OperationalError, match="locked"):
                        probe.execute("BEGIN IMMEDIATE")
                finally:
                    probe.close()
            assert not mutation.done()
            release.set()
            assert (await asyncio.wait_for(request, 5)).status_code == 200
            await asyncio.wait_for(mutation, 5)
            monkeypatch.setattr(operations, "verify_console_session_in_transaction", original)
            assert (await client.get("/console/api/workspaces")).status_code == 401
        finally:
            release.set()
            for task in (request, mutation):
                if task is not None and not task.done():
                    task.cancel()
            await asyncio.gather(
                *(t for t in (request, mutation) if t is not None), return_exceptions=True
            )
            event.remove(app.state.engine.sync_engine, "before_cursor_execute", observe)


async def test_workspace_surface_and_html_auth_redirects(workspace_app: Any) -> None:
    from fastapi.routing import APIRoute

    from agents_collective.api.console_agents import router as agents_router
    from agents_collective.api.console_members import router as members_router
    from agents_collective.api.console_tasks import router as tasks_router
    from agents_collective.api.console_workspaces import router
    from agents_collective.api.join import router as join_router

    app, (owner, _) = workspace_app
    declared = {
        (route.path, method)
        for route in [
            *router.routes,
            *members_router.routes,
            *join_router.routes,
            *agents_router.routes,
            *tasks_router.routes,
        ]
        if isinstance(route, APIRoute)
        for method in route.methods or set()
        if "workspaces" in route.path
    }
    actual = {
        (path, method.upper())
        for path, methods in app.openapi()["paths"].items()
        if "workspaces" in path
        for method in methods
    }
    assert actual == declared
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        for path in ("/console/workspaces", "/console/workspaces/not-a-uuid"):
            result = await client.get(path)
            assert result.status_code == 303 and result.headers["location"] == "/login"
            assert result.headers["cache-control"] == "no-store"
        client.cookies.set("ac_session", "acs_abcdefgh_" + "a" * 43)
        assert (await client.get("/console/workspaces")).status_code == 303
        client.cookies.set("ac_session", owner.credential)
        before = await _counts(app)
        for field, value in (("name", ""), ("name", "x" * 81), ("brief", "é" * 4097)):
            result = await client.post(
                "/console/api/workspaces",
                json={"name": "Valid", field: value, "csrf_token": owner.csrf_token},
                headers={"Origin": "http://testserver"},
            )
            assert result.status_code == 422 and await _counts(app) == before
        result = await client.post(
            "/console/api/workspaces",
            json={"name": "Warning", "brief": "192.168.1.2", "csrf_token": owner.csrf_token},
            headers={"Origin": "http://testserver"},
        )
        assert result.status_code == 201 and result.json()["secret_scan"] == "suspected"  # noqa: S105
        for path in ("/console/workspaces", "/console/workspaces/" + result.json()["id"]):
            page = await client.get(path)
            assert page.status_code == 200 and "Content scan flagged" in page.text
            assert page.headers["cache-control"] == "no-store"
            assert "script-src 'self'" in page.headers["content-security-policy"]
            assert "<script src='/console/_workspace-restore.js' defer></script>" in page.text
        script = await client.get("/console/_workspace-restore.js")
        assert script.status_code == 200
        assert script.headers["content-type"].startswith("application/javascript")
        assert script.headers["x-content-type-options"] == "nosniff"


async def test_real_api_key_and_oauth_bearers_cannot_mutate_any_console_domain(  # noqa: PLR0915 (credential verification and mounted authority)
    http_flow: Any,  # noqa: F811 (imported shared fixture)
) -> None:
    # F4: independently valid credentials never stand in for a human cookie.
    import re

    from agents_collective.auth.api_keys import verify_api_key
    from agents_collective.auth.oauth_tokens import OAuthTokenStore
    from agents_collective.auth.sessions import issue_session
    from agents_collective.security.tokens import verify_token
    from tests_collective.test_invites import _user
    from tests_collective.test_isolation_matrix import (
        _MUTATION_ROLES,
        _policy_post,
        _policy_request,
        _policy_snapshot,
        _policy_world,
        _unchanged_policy,
    )
    from tests_collective.test_oauth_authorization_codes import issued

    h = http_flow
    store = OAuthTokenStore(h.factory, h.settings)
    oauth = await store.exchange_code(**await issued(h))
    verified = await store.load_access(oauth.access_token)
    assert verified is not None and verified.subject is not None
    assert verified.resource == h.settings.public_base_url + "/mcp" and verified.scopes == [
        "collective"
    ]
    owner = await issue_session(h.factory, h.settings, verified.subject)
    peer = await issue_session(h.factory, h.settings, await _user(h.factory, h.settings))
    world = await _policy_world(h.app, owner, peer)
    key = await issue_api_key(h.factory, h.settings, owner.user_id, "Matrix key")
    assert (await verify_api_key(h.factory, h.settings, key.full_key)).user_id == owner.user_id
    async with h.browser() as browser:
        browser.cookies.set("ac_session", owner.credential)
        path, body = _policy_request(world, "invite_select", owner)
        assert (await _policy_post(world, browser, path, body)).status_code == 200
        preview = await browser.get("/join")
        tag = re.search(r"name='confirmation' value='([^']+)'", preview.text)
        assert tag is not None
    mutations = (*_MUTATION_ROLES, "invite_select", "invite_redeem", "join_cancel")
    for credential in (key.full_key, oauth.access_token):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=h.app),
            base_url=h.settings.public_base_url,
            headers={"Authorization": "Bearer " + credential},
        ) as client:
            for operation in mutations:
                path, body = _policy_request(world, operation, owner, confirmation=tag.group(1))
                before = await _policy_snapshot(world)
                response = await _policy_post(world, client, path, body)
                assert "cookie" not in response.request.headers
                assert response.status_code == 401, operation
                refusal = (
                    (operation, "unauthorized", None)
                    if operation in {"invite_select", "invite_redeem", "join_cancel"}
                    else None
                )
                _unchanged_policy(before, await _policy_snapshot(world), refusal)
            # Raw-link staging stays anonymous; even a valid bearer grants no preview or membership.
            before = await _policy_snapshot(world)
            staged = await client.get(world.invite["link"])
            assert staged.status_code == 303 and staged.headers["location"] == "/join"
            after = await _policy_snapshot(world)
            assert len(after["ac_join_pending"]) == len(before["ac_join_pending"]) + 1
            new = next(
                row
                for row in after["ac_join_pending"]
                if row["id"] not in {old["id"] for old in before["ac_join_pending"]}
            )
            handle = client.cookies.get("ac_join_pending")
            assert handle is not None
            assert verify_token(
                handle,
                stored_hash=new["browser_token_hash"],
                pepper=h.settings.token_pepper.get_secret_value(),
            )
            assert new["consumed_at"] is None
            assert new["invite_token_hash"] == next(
                row["token_hash"] for row in before["ac_invites"] if row["id"] == world.invite["id"]
            )
            after["ac_join_pending"] = before["ac_join_pending"]
            _unchanged_policy(before, after)
            assert "Sign in to join" in (await client.get("/join")).text
            # A member cookie keeps member authority even alongside an owner's valid bearer.
            client.cookies.set("ac_session", peer.credential)
            path, body = _policy_request(world, "invite_create", peer)
            before = await _policy_snapshot(world)
            refused = await _policy_post(world, client, path, body)
            assert refused.status_code == 403
            _unchanged_policy(
                before,
                await _policy_snapshot(world),
                ("invite_create", "forbidden_role", peer.user_id),
            )
    assert (await verify_api_key(h.factory, h.settings, key.full_key)).user_id == owner.user_id
    assert await store.load_access(oauth.access_token) is not None


@pytest.mark.parametrize(
    "fault", ["bad-csrf-foreign", "revoked-malformed", "oversize-revoked", "valid-foreign"]
)
async def test_mounted_policy_error_precedence_preserves_exact_domain(
    workspace_app: Any, fault: str
) -> None:
    from sqlalchemy import select

    from tests_collective.test_isolation_matrix import (
        _policy_post,
        _policy_snapshot,
        _policy_world,
        _unchanged_policy,
    )

    world = await _policy_world(workspace_app[0], *workspace_app[1])
    path = f"/console/api/workspaces/{world.wid}/members/{world.mids['foreign']}/role"
    body = {"csrf_token": world.owner.csrf_token, "role": "viewer"}
    if fault in {"revoked-malformed", "oversize-revoked"}:
        async with world.factory.begin() as db:
            row = (
                await db.scalars(
                    select(ConsoleSession).where(ConsoleSession.user_id == world.owner.user_id)
                )
            ).one()
            row.revoked_at = utcnow()
    elif fault == "bad-csrf-foreign":
        body["csrf_token"] = "invalid"  # noqa: S105 (intentional synthetic CSRF failure)
    before = await _policy_snapshot(world)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url=world.settings.public_base_url
    ) as client:
        client.cookies.set("ac_session", world.owner.credential)
        if fault in {"revoked-malformed", "oversize-revoked"}:
            response = await client.post(
                path,
                content=b"{" if fault == "revoked-malformed" else b"x" * 32769,
                headers={
                    "Content-Type": "application/json",
                    "Origin": world.settings.public_base_url,
                },
            )
        else:
            response = await _policy_post(world, client, path, body)
    expected = {
        "bad-csrf-foreign": (403, "csrf_failed"),
        "revoked-malformed": (401, "unauthorized"),
        "oversize-revoked": (413, "payload_too_large"),
        "valid-foreign": (404, "workspace_not_found"),
    }[fault]
    assert response.status_code == expected[0]
    refusal = (
        None
        if fault == "oversize-revoked"
        else (
            "member_set_role",
            expected[1],
            None if fault == "revoked-malformed" else world.owner.user_id,
        )
    )
    _unchanged_policy(before, await _policy_snapshot(world), refusal)

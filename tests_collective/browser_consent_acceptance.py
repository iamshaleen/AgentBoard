"""Opt-in real Chromium consent navigation; never collected by ordinary pytest.

Only the upstream provider is fake. Local identity, cookies, consent, PKCE,
code exchange and MCP run through create_app and its owned lifespan.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import socket
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import ExitStack, asynccontextmanager, contextmanager
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlsplit

import httpx
import httpx2
import uvicorn
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import func, select
from starlette.responses import StreamingResponse

from agents_collective.app import create_app
from agents_collective.auth.supabase import SupabaseAuthClient
from agents_collective.config import CollectiveSettings
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models import OAuthAuthorizationCode, OAuthConsent, OAuthTokenFamily

# ruff: noqa: PLR2004, PLR0915 (explicit isolated browser-flow fixture and protocol assertions)


def require(ok: object, stage: str) -> None:
    if not ok:
        raise RuntimeError(stage)


class Completion(HTMLParser):
    def __init__(self, body: str) -> None:
        super().__init__()
        self.meta: list[str] = []
        self.anchor: list[str] = []
        self.feed(body)
        require(
            len(self.meta) == len(self.anchor) == 1 and self.meta == self.anchor, "completion_dom"
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        require(tag in {"html", "head", "meta", "body", "p", "a"}, "completion_tag")
        values = dict(attrs)
        require(
            len(values) == len(attrs) and not any(k.startswith("on") for k in values),
            "completion_attributes",
        )
        if tag == "meta" and values.get("http-equiv") == "refresh":
            content = values.get("content") or ""
            require(content.startswith('0;url="') and content.endswith('"'), "refresh_grammar")
            target = content[len('0;url="') : -1]
            require('"' not in target, "refresh_quote")
            self.meta.append(target)
        elif tag == "a":
            require(set(values) == {"href"}, "completion_anchor")
            self.anchor.append(values.get("href") or "")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def listener(host: str = "127.0.0.1") -> socket.socket:
    sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET)
    try:
        sock.bind((host, 0))
        sock.listen()
        sock.setblocking(False)
        return sock
    except BaseException:
        sock.close()
        raise


@asynccontextmanager
async def serving(app: FastAPI, sock: socket.socket) -> AsyncIterator[None]:
    class FixtureServer(uvicorn.Server):
        @contextmanager
        def capture_signals(self) -> Iterator[None]:
            yield

    server = FixtureServer(uvicorn.Config(app, log_config=None, access_log=False, lifespan="on"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        for _ in range(500):
            if task.done():
                await task
                raise RuntimeError("fixture_startup_failed")
            if server.started:
                break
            await asyncio.sleep(0.01)
        require(server.started, "fixture_startup_timeout")
        yield
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(asyncio.shield(task), 10)
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            sock.close()


class Browser:
    def __init__(self, binary: Path, chromium: Path, root: Path) -> None:
        self.binary = binary
        self.root = root
        self.env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
        for name in ("state", "gstack", "tmp"):
            (root / name).mkdir(mode=0o700, parents=True)
        self.env.update(
            BROWSE_STATE_FILE=str(root / "state/browse.json"),
            GSTACK_STATE_ROOT=str(root / "gstack"),
            GSTACK_CHROMIUM_PATH=str(chromium),
            GSTACK_PAIR_AGENT="off",
            TMPDIR=str(root / "tmp"),
        )

    async def command(self, *args: str, checked: bool = True) -> str:
        child = await asyncio.create_subprocess_exec(
            str(self.binary),
            *args,
            cwd=self.root,
            env=self.env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, _ = await asyncio.wait_for(child.communicate(), 40)
        except BaseException:
            if child.returncode is None:
                child.terminate()
            await child.communicate()
            raise
        require(not checked or child.returncode == 0, "browser_command_failed")
        return out.decode()

    async def close(self) -> None:
        if (self.root / "state/browse.json").exists():
            await self.command("stop", checked=False)


async def whoami(origin: str, token: str) -> bool:
    async with (
        httpx2.AsyncClient(
            headers={"Authorization": "Bearer " + token},
            trust_env=False,
            follow_redirects=False,
        ) as client,
        streamable_http_client(origin + "/mcp", http_client=client) as (r, w),
        ClientSession(r, w) as session,
    ):
        await session.initialize()
        require([t.name for t in (await session.list_tools()).tools] == ["whoami"], "tools")
        result = await session.call_tool("whoami", {})
        return (
            not result.is_error
            and result.structured_content is not None
            and (result.structured_content.get("scope") == "collective")
        )


async def run_case(
    binary: Path,
    chromium: Path,
    root: Path,
    decision: str,
    host: str,
    adversarial: bool,
    progress: dict[str, Any],
) -> dict[str, Any]:
    root.mkdir(mode=0o700)
    with ExitStack() as owned:
        sockets = tuple(owned.enter_context(listener(h)) for h in ("127.0.0.1", "127.0.0.1", host))
        return await _run_case(
            binary, chromium, root, decision, host, sockets, adversarial, progress
        )


async def _run_case(
    binary: Path,
    chromium: Path,
    root: Path,
    decision: str,
    host: str,
    sockets: tuple[socket.socket, ...],
    adversarial: bool,
    progress: dict[str, Any],
) -> dict[str, Any]:
    app_sock, provider_sock, callback_sock = sockets
    origin = "http://127.0.0.1:" + str(app_sock.getsockname()[1])
    provider_origin = "http://127.0.0.1:" + str(provider_sock.getsockname()[1])
    callback_origin = (
        "http://" + ("[::1]" if ":" in host else host) + ":" + str(callback_sock.getsockname()[1])
    )
    callback_path = "/callback/a'b%22c&d/%22/%27/%2F" if adversarial else "/callback"
    callback_query = (
        "fixed=synthetic&dup=&dup=two&quoted=%22%27%26" if adversarial else "fixed=synthetic"
    )
    callback_uri = callback_origin + callback_path + "?" + callback_query
    state = "<&>\"'state" if adversarial else secrets.token_urlsafe(32)
    codes: dict[str, str] = {}
    callback: dict[str, list[str]] = {}
    observed: dict[str, Any] = {
        "decision_post_200": False,
        "decision_post_count": 0,
        "consent_get_count": 0,
        "document_csp_count": 0,
        "callback_count": 0,
        "callback_checks": [],
        "other_requests": 0,
        "favicon_requests": 0,
        "callback_checks_all_pass": True,
        "completion_dom_exact": False,
    }
    blocked_posts = 0
    static_csp = "default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    upstream_exchanges = 0
    user = {
        "id": "00000000-0000-4000-8000-000000000001",
        "email": "browser@example.test",
        "email_confirmed_at": "2026-01-01T00:00:00Z",
        "is_anonymous": False,
        "app_metadata": {"provider": "google"},
        "user_metadata": {"full_name": "Synthetic"},
        "identities": [{"provider": "google"}],
    }

    def upstream(request: httpx.Request) -> httpx.Response:
        nonlocal upstream_exchanges
        if request.url.path == "/auth/v1/token":
            values = json.loads(request.content)
            challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(values["code_verifier"].encode()).digest())
                .decode()
                .rstrip("=")
            )
            require(codes.pop(values["auth_code"], None) == challenge, "upstream_pkce")
            upstream_exchanges += 1
            return httpx.Response(
                200,
                json={
                    "access_token": "synthetic-upstream-access",
                    "refresh_token": "synthetic-refresh",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "user": user,
                },
            )
        require(request.url.path == "/auth/v1/user", "upstream_route")
        require(
            request.headers["authorization"] == "Bearer synthetic-upstream-access", "upstream_user"
        )
        return httpx.Response(200, json=user)

    class Provider(SupabaseAuthClient):
        def authorize_url(self, verifier: str) -> str:
            # Only the fake upstream's destination changes; retain the actual PKCE request.
            return provider_origin + "/authorize?" + urlsplit(super().authorize_url(verifier)).query

    provider = FastAPI()

    @provider.get("/authorize")
    async def fake_authorize(request: Request) -> Response:
        require(
            request.query_params["redirect_to"] == origin + "/auth/callback", "upstream_callback"
        )
        require(request.query_params["code_challenge_method"] == "s256", "upstream_method")
        code = secrets.token_urlsafe(32)
        codes[code] = request.query_params["code_challenge"]
        return RedirectResponse(
            origin + "/auth/callback?" + urlencode({"code": code}), status_code=303
        )

    @provider.post("/unrelated")
    async def unrelated_form() -> Response:
        nonlocal blocked_posts
        blocked_posts += 1
        return Response(status_code=200)

    receiver = FastAPI()

    @receiver.get("/{rest:path}")
    async def receive(request: Request) -> Response:
        raw_path = request.scope["raw_path"].decode("ascii")
        parsed = urlsplit(callback_uri)
        if raw_path == parsed.path:
            observed["callback_count"] += 1
            values = parse_qs(request.url.query, keep_blank_values=True)
            expected = parse_qsl(parsed.query, keep_blank_values=True)
            code = values.get("code", [])
            decision_values = (
                [("code", code[0])]
                if decision == "approve" and len(code) == 1
                else [("error", "access_denied"), ("error_description", "Authorization denied.")]
            )
            checks = {
                "raw_path_exact": raw_path == parsed.path,
                "decoded_path_exact": unquote(raw_path) == unquote(callback_path),
                "query_state_exact": parse_qsl(request.url.query, keep_blank_values=True)
                == expected + decision_values + [("state", state)],
                "host_exact": request.headers.get("host") == urlsplit(callback_origin).netloc,
                "callback_referrer_absent": "referer" not in request.headers,
            }
            observed["callback_checks_all_pass"] &= all(checks.values())
            if len(observed["callback_checks"]) < 4:
                observed["callback_checks"].append(checks)
            else:
                observed["callback_checks_all_pass"] = False
            if not callback:
                callback.update(values)
        elif raw_path == "/favicon.ico" and not request.url.query:
            observed["favicon_requests"] += 1
            observed["favicon_referrer_present"] = "referer" in request.headers
        else:
            observed["other_requests"] += 1
        return Response(status_code=200, headers={"Cache-Control": "no-store"})

    settings = CollectiveSettings(
        _env_file=None,
        _env_prefix="H_SYNTHETIC_UNUSED_",
        database_url="sqlite+aiosqlite:///" + str(root / "fixture.db"),
        public_base_url=origin,
        allowed_hosts=["127.0.0.1"],
        supabase_url="https://aaaaaaaaaaaaaaaaaaaa.supabase.co",
        supabase_publishable_key="sb_publishable_synthetic",
        token_pepper="synthetic-" * 8,
        secret_enc_key=[Fernet.generate_key().decode()],
    )
    app = create_app(settings)
    browser: Browser | None = None
    try:
        await app.state.supabase_auth.close()
        app.state.supabase_auth = Provider(settings, transport=httpx.MockTransport(upstream))
        await upgrade_to_head_async(app.state.engine)

        @app.middleware("http")
        async def observe(
            request: Request, call_next: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            response = await call_next(request)
            if request.url.path == "/oauth/consent":
                if request.method == "POST":
                    observed["decision_post_count"] += 1
                    observed["decision_post_200"] = response.status_code == 200
                    observed["completion_headers_preserved"] = (
                        response.headers.get("cache-control") == "no-store"
                        and response.headers.get("referrer-policy") == "no-referrer"
                        and response.headers.getlist("content-security-policy") == [static_csp]
                        and "location" not in response.headers
                        and "refresh" not in response.headers
                    )
                    stream = cast(StreamingResponse, response)
                    original = stream.body_iterator

                    async def capture() -> AsyncIterator[bytes]:
                        body = bytearray()
                        async for chunk in original:
                            raw = chunk.encode() if isinstance(chunk, str) else bytes(chunk)
                            require(len(body) + len(raw) <= 65536, "completion_bound")
                            body.extend(raw)
                            yield raw
                        if response.status_code == 200:
                            doc = Completion(body.decode())
                            target = urlsplit(doc.anchor[0])
                            expected = urlsplit(callback_uri)
                            observed["completion_dom_exact"] = (
                                target.scheme,
                                target.netloc,
                                target.path,
                            ) == (expected.scheme, expected.netloc, expected.path) and parse_qs(
                                target.query, keep_blank_values=True
                            ).get("state") == [state]

                    stream.body_iterator = capture()
                elif response.status_code == 200:
                    observed["consent_get_count"] += 1
                    observed["document_csp_count"] = len(
                        response.headers.getlist("content-security-policy")
                    )
                    observed["document_headers_preserved"] = (
                        response.headers.get("content-security-policy") == static_csp
                        and response.headers.get("cache-control") == "no-store"
                        and response.headers.get("referrer-policy") == "same-origin"
                    )
            return response

        browser = Browser(binary, chromium, root / "browser")
        verifier = secrets.token_urlsafe(48)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        async with (
            serving(provider, provider_sock),
            serving(receiver, callback_sock),
            serving(app, app_sock),
            httpx.AsyncClient(base_url=origin, trust_env=False, follow_redirects=False) as client,
        ):
            progress["active_stage"] = "registration"
            registration = await client.post(
                "/register",
                json={
                    "client_name": "Synthetic browser acceptance",
                    "application_type": "native",
                    "token_endpoint_auth_method": "none",
                    "redirect_uris": [callback_uri],
                    "scope": "collective",
                    "grant_types": ["authorization_code", "refresh_token"],
                },
            )
            progress["registration_status"] = registration.status_code
            observed["registration_status"] = registration.status_code
            require(registration.status_code == 201, "registration")
            client_id = registration.json()["client_id"]
            callback_uri = registration.json()["redirect_uris"][0]
            authorization = (
                origin
                + "/authorize?"
                + urlencode(
                    {
                        "client_id": client_id,
                        "response_type": "code",
                        "redirect_uri": callback_uri,
                        "code_challenge": challenge,
                        "code_challenge_method": "S256",
                        "scope": "collective",
                        "resource": origin + "/mcp",
                        "state": state,
                    }
                )
            )
            progress["active_stage"] = "browser_launch"
            await browser.command("newtab", authorization, "--json")
            progress["browser_started"] = True
            progress["browser_status"] = "INCOMPLETE"
            progress["active_stage"] = "bootstrap_login_consent"
            await browser.command("click", "button")
            await browser.command("click", "a[href^='/auth/google']")
            await browser.command("wait", "button[value='approve']")
            negative_document = observed["consent_get_count"]
            progress["active_stage"] = "unrelated_form_negative"
            await browser.command(
                "js",
                "document.querySelector('form').action="
                + json.dumps(provider_origin + "/unrelated"),
            )
            await browser.command("console", "--clear")
            await browser.command("click", "button[value='" + decision + "']", checked=False)
            negative_console = await browser.command("console", "--errors")
            observed["unrelated_form_blocked"] = (
                blocked_posts == 0
                and observed["decision_post_count"] == 0
                and not callback
                and "form-action" in negative_console
                and ("violat" in negative_console.lower() or "refused" in negative_console.lower())
            )
            require(observed["unrelated_form_blocked"], "unrelated_form_policy")
            # Use a new document after the blocked-submit control.
            progress["active_stage"] = "fresh_decision_document"
            await browser.command("reload")
            await browser.command("wait", "button[value='approve']")
            observed["negative_document_number"] = negative_document
            observed["success_document_number"] = observed["consent_get_count"]
            observed["fresh_document_after_negative"] = (
                observed["consent_get_count"] == negative_document + 1
            )
            require(observed["fresh_document_after_negative"], "fresh_document_required")
            progress["active_stage"] = "decision_callback"
            await browser.command("console", "--clear")
            await browser.command("click", "button[value='" + decision + "']", checked=False)
            for _ in range(100):
                if callback:
                    break
                await asyncio.sleep(0.02)
            console = await browser.command("console", "--errors")
            violation = "form-action" in console and (
                "violat" in console.lower() or "refused" in console.lower()
            )
            observed.update(
                callback_received=bool(callback),
                fresh_form_action_violation=violation,
                fresh_policy_violation=any(
                    marker in console.lower()
                    for marker in ("violat", "refused", "content security policy")
                ),
                upstream_pkce_exchange=upstream_exchanges == 1,
            )
            if callback:
                require(
                    callback.get("state") == [state] and callback.get("fixed") == ["synthetic"],
                    "callback_binding",
                )
                if decision == "approve":
                    progress["active_stage"] = "code_exchange_whoami"
                    token = await client.post(
                        "/token",
                        data={
                            "grant_type": "authorization_code",
                            "client_id": client_id,
                            "code": callback["code"][0],
                            "code_verifier": verifier,
                            "redirect_uri": callback_uri,
                            "resource": origin + "/mcp",
                        },
                    )
                    require(token.status_code == 200, "code_exchange")
                    observed["code_exchange_whoami"] = await whoami(
                        origin, token.json()["access_token"]
                    )
                else:
                    require(
                        callback.get("error") == ["access_denied"] and "code" not in callback,
                        "denial",
                    )
                    async with app.state.sessionmaker() as db:
                        observed["deny_no_grants"] = all(
                            [
                                not await db.scalar(select(func.count()).select_from(model))
                                for model in (
                                    OAuthConsent,
                                    OAuthAuthorizationCode,
                                    OAuthTokenFamily,
                                )
                            ]
                        )
            progress["active_stage"] = "nonconsent_headers"
            for path in ("/login", "/healthz", "/mcp"):
                response = await client.get(path)
                require(
                    callback_origin not in response.headers.get("content-security-policy", ""),
                    "nonconsent_policy",
                )
            observed["nonconsent_policy_unchanged"] = True
            observed["decision"] = decision
            observed["encoding"] = "adversarial" if adversarial else "core"
            if adversarial:
                observed["literal_path_quote_registration"] = "NOT_APPLICABLE_NONCANONICAL_RAW_DCR"
                observed["canonical_escaped_path_tested"] = True
            observed["callback_family"] = "ipv6" if ":" in host else "ipv4"
            return observed
    finally:
        if browser is not None:
            await browser.close()
        for sock in (app_sock, provider_sock, callback_sock):
            sock.close()
        await app.state.supabase_auth.close()
        await app.state.engine.dispose()
        codes.clear()
        callback.clear()


def case_passed(result: dict[str, Any]) -> bool:
    r = result
    return (
        r["callback_received"]
        and r["callback_count"] == 1
        and len(r["callback_checks"]) == 1
        and r["callback_checks_all_pass"]
        and r["other_requests"] == 0
        and not r["fresh_form_action_violation"]
        and not r["fresh_policy_violation"]
        and r["document_csp_count"] == 1
        and r["decision_post_200"]
        and r["decision_post_count"] == 1
        and r["completion_headers_preserved"]
        and r["completion_dom_exact"]
        and r["document_headers_preserved"]
        and r["upstream_pkce_exchange"]
        and r["unrelated_form_blocked"]
        and r["fresh_document_after_negative"]
        and r.get("code_exchange_whoami", r.get("deny_no_grants", False))
    )


async def run_acceptance(args: argparse.Namespace, receipt: dict[str, Any]) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    receipt["cases"] = results
    for adversarial in (False, True):
        for host in ("127.0.0.1", "::1"):
            for decision in ("approve", "deny"):
                name = (
                    ("adversarial-" if adversarial else "core-")
                    + host.replace(":", "v")
                    + "-"
                    + decision
                )
                receipt["active_case"] = name
                receipt["active_stage"] = "fixture_setup"
                result = await run_case(
                    args.browser_executable,
                    args.chromium_executable,
                    args.artifact_dir / name,
                    decision,
                    host,
                    adversarial,
                    receipt,
                )
                result["case_status"] = "PASS" if case_passed(result) else "FAILED"
                results.append(result)
                receipt["last_completed_case"] = name
                receipt["browser_status"] = "INCOMPLETE"
                receipt.pop("active_case")
                receipt.pop("active_stage")
                if result["case_status"] == "FAILED":
                    receipt.update(failed_case=name, failed_stage="case_assertions")
                # Preserve completed observations even if a later case aborts.
                (args.artifact_dir / "evidence.json").write_text(
                    json.dumps(receipt, indent=2) + "\n"
                )
                if result["case_status"] == "FAILED":
                    return {"browser_status": "INCOMPLETE"}
    return {
        "browser_status": "PASS"
        if len(results) == 8 and all(case_passed(r) for r in results)
        else "INCOMPLETE"
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", type=Path, required=True)
    parser.add_argument("--chromium-executable", type=Path, required=True)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    require(
        args.artifact_dir.is_absolute()
        and args.artifact_dir.parent.resolve() == Path("/private/tmp"),
        "private_artifact_root",
    )
    args.artifact_dir.mkdir(mode=0o700, exist_ok=False)
    logging.disable(logging.CRITICAL)
    source = Path(__file__).resolve().parents[1] / "src/agents_collective/auth/consent.py"
    before = digest(source)
    receipt: dict[str, Any] = {"browser_status": "NOT_RUN", "source_before_sha256": before}
    try:
        require(
            all(
                p.is_file() and os.access(p, os.X_OK)
                for p in (
                    args.browser_executable,
                    args.chromium_executable,
                )
            ),
            "existing_browser_required",
        )
        receipt.update(asyncio.run(run_acceptance(args, receipt)))
    except BaseException as error:
        receipt["failure_class"] = type(error).__name__
        if receipt.get("cases") or receipt.get("browser_started"):
            receipt["browser_status"] = "INCOMPLETE"
        if "active_case" in receipt:
            receipt["failed_case"] = receipt.pop("active_case")
        if "active_stage" in receipt:
            receipt["failed_stage"] = receipt.pop("active_stage")
        # Only fixed stage labels produced here may escape; no third-party error text.
        if (
            "failed_stage" not in receipt
            and isinstance(error, RuntimeError)
            and str(error)
            in {
                "registration",
                "fixture_startup_failed",
                "fixture_startup_timeout",
                "browser_command_failed",
                "upstream_pkce",
                "code_exchange",
                "callback_binding",
            }
        ):
            receipt["failed_stage"] = str(error)
    receipt["source_sha256"] = digest(source)
    receipt["source_unchanged"] = before == receipt["source_sha256"]
    receipt["runner_sha256"] = digest(Path(__file__))
    (args.artifact_dir / "evidence.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt))
    return 0 if receipt["browser_status"] == "PASS" and receipt["source_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

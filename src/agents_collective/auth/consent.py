"""Unmounted explicit browser consent; no production mount or token endpoint.

Locks: admission -> client -> pending -> session -> owner. Plaintext results
leave only after transaction exit and session close have both succeeded.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from mcp.server.auth.provider import AuthorizeError
from sqlalchemy import and_, case, delete, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agents_collective.auth.authorization import (
    OAuthAuthorizationRequests,
    OAuthAuthorizationStoreUnavailable,
    _canonical_256,
    _hash,
    _stored_client,
)
from agents_collective.auth.sessions import (
    ConsolePrincipal,
    _lock_admission,
    validate_consent_continuation,
    verify_console_session_in_transaction,
)
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.errors import CollectiveError, Unauthorized
from agents_collective.models import (
    ConsoleSession,
    Identity,
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthConsent,
    OAuthPendingAuthorization,
    OAuthTokenFamily,
)
from agents_collective.security.csrf import require_csrf
from agents_collective.security.tokens import extract_prefix, hash_token, verify_token

_MAX_COOKIE_FIELDS = 4
_MAX_COOKIE_BYTES = 8192
_MAX_SECURITY_VALUE = 256
_ASCII_VISIBLE_START = 33
_ASCII_VISIBLE_END = 126
_ASCII_CONTROL_END = 32
_MAX_COOKIE_PAIRS = 32
_MAX_STAMP_BYTES = 64
_GLOBAL_CAP = 1000
_OWNER_CLIENT_CAP = 20
_CALLBACK_QUERY_FIELDS = 2

consent_router = APIRouter()
_SECURITY_NAMES = (
    "ac_session",
    "ac_login_pending",
    "ac_oauth_browser",
    "ac_oauth_browser_stamp",
    "ac_join_pending",
)
_COOKIE_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+\Z")
_STAMP = re.compile(r"(0|[1-9][0-9]{0,19})\.([A-Za-z0-9_-]{43})\Z")
_RESERVED = frozenset({"code", "state", "error", "error_description"})
_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; form-action 'self'; " "frame-ancestors 'none'; base-uri 'none'"
    ),
}


def _completion_target(uri: str, state: str | None, code: str | None) -> str:
    # Quote only the refresh grammar delimiter; keep stored redirect binding unchanged.
    parts = urlsplit(uri)
    return _redirect(urlunsplit(parts._replace(path=parts.path.replace('"', "%22"))), state, code)


def _completion_html(target: str) -> str:
    refresh = html.escape('0;url="' + target + '"', quote=True)
    link = html.escape(target, quote=True)
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta http-equiv="refresh" content="' + refresh + '"></head><body>'
        '<p>Return to your client.</p><a href="' + link + '">Continue</a></body></html>'
    )


@dataclass(frozen=True, slots=True, repr=False)
class BrowserSecurityInputs:
    cookies: dict[str, str]
    origin: str | None


def read_browser_security_inputs(request: Request) -> BrowserSecurityInputs:  # noqa: PLR0912 (ordered raw-cookie policy)
    """Reject raw ambiguity before Starlette's lossy cookie/header dictionaries."""
    fields = [v for k, v in request.scope["headers"] if k.lower() == b"cookie"]
    origins = [v for k, v in request.scope["headers"] if k.lower() == b"origin"]
    if (
        len(fields) > _MAX_COOKIE_FIELDS
        or sum(map(len, fields)) > _MAX_COOKIE_BYTES
        or len(origins) > 1
    ):
        raise Unauthorized()
    origin = None
    if origins:
        if (
            not origins[0]
            or len(origins[0]) > _MAX_SECURITY_VALUE
            or any(c < _ASCII_VISIBLE_START or c > _ASCII_VISIBLE_END for c in origins[0])
        ):
            raise Unauthorized()
        origin = origins[0].decode("ascii")
    cookies: dict[str, str] = {}
    security_seen: set[str] = set()
    pairs = 0
    for field in fields:
        if any(c < _ASCII_CONTROL_END or c > _ASCII_VISIBLE_END for c in field):
            raise Unauthorized()
        for piece in field.decode("ascii").split(";"):
            pairs += 1
            if pairs > _MAX_COOKIE_PAIRS:
                raise Unauthorized()
            name, sep, value = piece.strip().partition("=")
            if not sep or not _COOKIE_NAME.fullmatch(name) or any(c in value for c in '\\"; ,'):
                raise Unauthorized()
            canonical = name.removeprefix("__Host-")
            if canonical in _SECURITY_NAMES:
                if canonical in security_seen or not value or len(value) > _MAX_SECURITY_VALUE:
                    raise Unauthorized()
                security_seen.add(canonical)
                if canonical == "ac_join_pending" and name != _name(
                    request.app.state.settings, canonical
                ):
                    raise Unauthorized()
                if canonical in (
                    "ac_oauth_browser",
                    "ac_login_pending",
                    "ac_join_pending",
                ) and not _canonical_256(value):
                    raise Unauthorized()
                if canonical == "ac_session" and not extract_prefix(value, scheme="acs"):
                    raise Unauthorized()
            cookies[name] = value
    return BrowserSecurityInputs(cookies, origin)


def _name(settings: CollectiveSettings, name: str) -> str:
    return ("__Host-" if settings.env == "prod" else "") + name


def _uuid(value: str) -> str:
    try:
        if str(UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise Unauthorized()


async def _form(request: Request, keys: set[str]) -> dict[str, str]:
    from agents_collective.auth.authorization_http import strict_urlencoded

    if (
        request.headers.get("content-type", "").split(";", 1)[0].lower()
        != "application/x-www-form-urlencoded"
    ):
        raise Unauthorized()
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > _MAX_COOKIE_BYTES:
            raise Unauthorized()
    try:
        result = strict_urlencoded(bytes(raw))
    except AuthorizeError:
        raise Unauthorized() from None
    if set(result) != keys:
        raise Unauthorized()
    return result


def _local_failure(status: int = 400) -> Response:
    return HTMLResponse(
        "Consent flow unavailable. Start a fresh authorization request.",
        status_code=status,
        headers={**_HEADERS, "Referrer-Policy": "no-referrer"},
    )


def _safe_redirect(uri: str) -> None:
    if _RESERVED.intersection(
        key for key, _ in parse_qsl(urlsplit(uri).query, keep_blank_values=True)
    ):
        raise Unauthorized()


def _redirect(uri: str, state: str | None, code: str | None) -> str:
    _safe_redirect(uri)
    parts = urlsplit(uri)
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    pairs += (
        [("code", code)]
        if code is not None
        else [("error", "access_denied"), ("error_description", "Authorization denied.")]
    )
    if state is not None:
        pairs.append(("state", state))
    return urlunsplit(parts._replace(query=urlencode(pairs)))


async def verify_browser_in_transaction(
    db: AsyncSession,
    settings: CollectiveSettings,
    credential: str | None,
) -> tuple[ConsolePrincipal, ConsoleSession]:
    principal, session = await verify_console_session_in_transaction(db, settings, credential)
    identities = (
        await db.scalars(select(Identity).where(Identity.user_id == principal.user_id))
    ).all()
    if not identities or (
        settings.allowed_principals
        and not any(f"{i.issuer}/{i.subject}" in settings.allowed_principals for i in identities)
    ):
        raise Unauthorized()
    return principal, session


class OAuthConsentFlow:
    def __init__(
        self, sessionmaker: async_sessionmaker[AsyncSession], settings: CollectiveSettings
    ) -> None:
        self.factory = sessionmaker
        self.settings = settings
        self.requests = OAuthAuthorizationRequests(sessionmaker, settings)

    def _hash_nonce(self, nonce: str) -> str:
        return hash_token(nonce, pepper=self.settings.token_pepper.get_secret_value())

    def _mac(self, domain: str, message: str) -> str:
        digest = hmac.new(
            self.settings.token_pepper.get_secret_value().encode(),
            (domain + ":" + message).encode(),
            hashlib.sha256,
        ).digest()
        return base64.urlsafe_b64encode(digest).decode().rstrip("=")

    def security_inputs(self, request: Request) -> BrowserSecurityInputs:
        return read_browser_security_inputs(request)

    def nonce(self, inputs: BrowserSecurityInputs) -> str:
        nonce = inputs.cookies.get(_name(self.settings, "ac_oauth_browser"))
        stamp = inputs.cookies.get(_name(self.settings, "ac_oauth_browser_stamp"))
        match = _STAMP.fullmatch(stamp or "")
        if not _canonical_256(nonce) or not match or len(stamp or "") > _MAX_STAMP_BYTES:
            raise Unauthorized()
        if nonce is None:
            raise Unauthorized()
        issued = int(match[1])
        now = utcnow().timestamp()
        if not issued <= now < issued + 300 or not hmac.compare_digest(
            match[2], self._mac("collective:browser-stamp:v1", match[1] + ":" + nonce)
        ):
            raise Unauthorized()
        return nonce

    def nonce_expires_at(self, inputs: BrowserSecurityInputs) -> datetime:
        self.nonce(inputs)
        stamp = inputs.cookies[_name(self.settings, "ac_oauth_browser_stamp")]
        return datetime.fromtimestamp(int(stamp.split(".", 1)[0]) + 300, UTC)

    async def validate_login_return(self, return_path: str, inputs: BrowserSecurityInputs) -> None:
        if return_path.startswith("/oauth/consent?flow="):
            async with self.factory() as db, db.begin():
                await _lock_admission(db)
                await self._pending(
                    db, return_path.removeprefix("/oauth/consent?flow="), self.nonce(inputs)
                )
                self.nonce(inputs)

    def require_origin(self, request: Request, inputs: BrowserSecurityInputs) -> None:
        if (
            inputs.origin != self.settings.public_base_url
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            raise Unauthorized()

    async def _pending(self, db: AsyncSession, flow: str, nonce: str) -> OAuthPendingAuthorization:
        # Admission already held. Resolve client id without locking pending first.
        client_id = await db.scalar(
            select(OAuthPendingAuthorization.client_id).where(
                OAuthPendingAuthorization.id == _uuid(flow)
            )
        )
        client = await _stored_client(
            db,
            await db.scalar(
                select(OAuthClient).where(OAuthClient.client_id == client_id).with_for_update()
            ),
        )
        if client is None:
            raise Unauthorized()
        row = await validate_consent_continuation(db, self.settings, flow, nonce)
        if self.requests._restore(client, row) is None:
            raise Unauthorized()
        _safe_redirect(row.redirect_uri)
        _completion_html(_completion_target(row.redirect_uri, row.state, None))
        return row

    async def _pin(
        self,
        db: AsyncSession,
        row: OAuthPendingAuthorization,
        inputs: BrowserSecurityInputs,
        *,
        pin: bool,
    ) -> ConsolePrincipal:
        principal, session = await verify_browser_in_transaction(
            db, self.settings, inputs.cookies.get(_name(self.settings, "ac_session"))
        )
        if row.console_session_id is None and row.owner_user_id is None and pin:
            row.console_session_id, row.owner_user_id = session.id, principal.user_id
        if row.console_session_id != session.id or row.owner_user_id != principal.user_id:
            raise Unauthorized()
        return principal

    async def approve(
        self, request: Request, inputs: BrowserSecurityInputs, form: dict[str, str]
    ) -> str:
        self.require_origin(request, inputs)
        nonce = self.nonce(inputs)
        if form["decision"] not in ("approve", "deny"):
            raise Unauthorized()
        failed = False
        result: str | None = None
        completion: str | None = None
        try:
            async with self.factory() as db, db.begin():
                await _lock_admission(db)
                row = await self._pending(db, form["flow"], nonce)
                principal = await self._pin(db, row, inputs, pin=False)
                require_csrf(
                    form["csrf_token"],
                    principal.csrf_hash,
                    principal.credential,
                    inputs.origin,
                    self.settings,
                )
                # Recheck after all potentially blocking locks.
                now = utcnow()
                self.nonce(inputs)
                if row.expires_at <= now:
                    raise Unauthorized()
                code = secrets.token_urlsafe(32) if form["decision"] == "approve" else None
                result = _completion_target(row.redirect_uri, row.state, code)
                completion = _completion_html(result)
                target = row.id
                if code is not None:
                    await self.cleanup_terminal_in_transaction(
                        db, now, row.owner_user_id or "", row.client_id
                    )
                    # Cleanup may itself wait on required rows. Recheck after it,
                    # rather than spending an earlier validity timestamp on issuance.
                    principal = await self._pin(db, row, inputs, pin=False)
                    now = utcnow()
                    self.nonce(inputs)
                    if row.expires_at <= now:
                        raise Unauthorized()
                    for model in (OAuthAuthorizationCode, OAuthConsent):
                        total = await db.scalar(select(func.count()).select_from(model)) or 0
                        owned = (
                            await db.scalar(
                                select(func.count())
                                .select_from(model)
                                .where(
                                    model.owner_user_id == principal.user_id,
                                    model.client_id == row.client_id,
                                )
                            )
                            or 0
                        )
                        if total >= _GLOBAL_CAP or owned >= _OWNER_CLIENT_CAP:
                            raise Unauthorized()
                    target = str(uuid4())
                    expiry = now + timedelta(seconds=60)
                    db.add(
                        OAuthConsent(
                            id=target,
                            owner_user_id=principal.user_id,
                            client_id=row.client_id,
                            console_session_id=row.console_session_id,
                            originating_session_id=row.console_session_id,
                            resource=row.resource,
                            scope=row.scope,
                            approved_at=now,
                            issuance_expires_at=expiry,
                            lifecycle="issued",
                        )
                    )
                    await db.flush()
                    db.add(
                        OAuthAuthorizationCode(
                            id=str(uuid4()),
                            code_hash=self._hash_nonce(code),
                            consent_id=target,
                            client_id=row.client_id,
                            owner_user_id=principal.user_id,
                            console_session_id=row.console_session_id,
                            redirect_uri=row.redirect_uri,
                            redirect_uri_provided_explicitly=row.redirect_uri_provided_explicitly,
                            resource=row.resource,
                            scope=row.scope,
                            code_challenge=row.code_challenge,
                            created_at=now,
                            expires_at=expiry,
                        )
                    )
                from agents_collective.services.audit_service import AuditAttempt

                action = "oauth.consent_approved" if code else "oauth.consent_denied"
                AuditAttempt(action, "console", actor_user=principal.user_id).add(
                    db,
                    action,
                    target,
                    outcome="success" if code else "denied",
                )
                await db.delete(row)
                await db.flush()
        except (Unauthorized, CollectiveError):
            raise
        except Exception:
            failed = True
        if failed or result is None or completion is None:
            raise OAuthAuthorizationStoreUnavailable()
        request.state._collective_consent_completion = completion
        return result

    @staticmethod
    async def cleanup_terminal_in_transaction(
        db: AsyncSession, now: datetime, owner: str, client: str
    ) -> tuple[int, int]:
        """Caller holds admission. At most50 codes and50 distinct consents, target first."""
        code_eligible = or_(
            OAuthAuthorizationCode.expires_at <= now,
            OAuthAuthorizationCode.consumed_at.is_not(None),
        )
        codes: list[str] = []
        for target, limit in ((True, 20), (False, 50)):
            query = select(OAuthAuthorizationCode.id).where(code_eligible)
            if target:
                query = query.where(
                    OAuthAuthorizationCode.owner_user_id == owner,
                    OAuthAuthorizationCode.client_id == client,
                )
            if codes:
                query = query.where(OAuthAuthorizationCode.id.not_in(codes))
            codes += list(
                (
                    await db.scalars(
                        query.order_by(
                            OAuthAuthorizationCode.expires_at, OAuthAuthorizationCode.id
                        ).limit(min(limit, 50 - len(codes)))
                    )
                ).all()
            )
        if codes:
            await db.execute(
                delete(OAuthAuthorizationCode).where(OAuthAuthorizationCode.id.in_(codes))
            )
        c = OAuthConsent
        live = exists(
            select(OAuthAuthorizationCode.id).where(
                OAuthAuthorizationCode.consent_id == c.id,
                OAuthAuthorizationCode.expires_at > now,
                OAuthAuthorizationCode.consumed_at.is_(None),
            )
        )
        issued = and_(
            c.lifecycle == "issued", c.issuance_expires_at <= now, c.activated_at.is_(None)
        )
        terminal = and_(
            c.lifecycle.in_(("abandoned", "revoked")),
            c.terminal_at <= now - timedelta(seconds=300),
            or_(
                c.activated_at.is_(None),
                and_(
                    c.ownership_released_at.is_not(None),
                    c.ownership_released_at <= now - timedelta(seconds=300),
                ),
            ),
        )
        processed: list[str] = []
        for target, limit in ((True, 20), (False, 50)):
            consent_query = select(c).where(
                ~live,
                ~exists(select(OAuthTokenFamily.id).where(OAuthTokenFamily.consent_id == c.id)),
                or_(issued, terminal),
            )
            if target:
                consent_query = consent_query.where(c.owner_user_id == owner, c.client_id == client)
            if processed:
                consent_query = consent_query.where(c.id.not_in(processed))
            rows = (
                await db.scalars(
                    consent_query.order_by(
                        case((c.lifecycle == "issued", c.issuance_expires_at), else_=c.terminal_at),
                        c.id,
                    )
                    .limit(min(limit, 50 - len(processed)))
                    .with_for_update()
                )
            ).all()
            for row in rows:
                processed.append(row.id)
                if row.lifecycle == "issued":
                    row.lifecycle = "abandoned"
                    row.terminal_at = row.issuance_expires_at
                cutoff = max(
                    row.terminal_at or now, row.ownership_released_at or row.terminal_at or now
                ) + timedelta(seconds=300)
                if now >= cutoff and (
                    row.activated_at is None or row.ownership_released_at is not None
                ):
                    await db.delete(row)
            await db.flush()
        return len(codes), len(processed)


def _flow(request: Request) -> OAuthConsentFlow:
    flow = getattr(request.app.state, "oauth_consent_flow", None)
    if not isinstance(flow, OAuthConsentFlow):
        raise Unauthorized()
    return flow


async def bootstrap_consent(
    request: Request, flow: OAuthConsentFlow, inputs: BrowserSecurityInputs, handle: str
) -> Response:
    if not _canonical_256(handle) or await flow.requests.load(handle) is None:
        raise Unauthorized()
    pair = [
        inputs.cookies.get(_name(flow.settings, n))
        for n in ("ac_oauth_browser", "ac_oauth_browser_stamp")
    ]
    fresh = pair == [None, None]
    nonce = secrets.token_urlsafe(32) if fresh else flow.nonce(inputs)
    async with flow.factory() as db, db.begin():
        row = await db.scalar(
            select(OAuthPendingAuthorization).where(
                OAuthPendingAuthorization.handle_hash == _hash(handle)
            )
        )
        if (
            row is None
            or row.expires_at <= utcnow()
            or (
                row.browser_nonce_hash is not None
                and (
                    fresh
                    or not verify_token(
                        nonce,
                        stored_hash=row.browser_nonce_hash,
                        pepper=flow.settings.token_pepper.get_secret_value(),
                    )
                )
            )
        ):
            raise Unauthorized()
        _completion_html(_completion_target(row.redirect_uri, row.state, None))
    if not fresh:
        flow.nonce(inputs)
    bootstrap = flow._mac("collective:bootstrap:v1", handle + ":" + nonce)
    response = HTMLResponse(
        "<form method='post' action='/oauth/consent/continue'>"
        + f"<input type='hidden' name='pending' value='{html.escape(handle)}'>"
        f"<input type='hidden' name='bootstrap' value='{bootstrap}'>"
        "<button>Continue</button></form>",
        headers=_HEADERS,
    )
    if fresh:
        issued = str(int(utcnow().timestamp()))
        stamp = issued + "." + flow._mac("collective:browser-stamp:v1", issued + ":" + nonce)
        for name, value in (("ac_oauth_browser", nonce), ("ac_oauth_browser_stamp", stamp)):
            response.set_cookie(
                _name(flow.settings, name),
                value,
                max_age=300,
                secure=flow.settings.env == "prod",
                httponly=True,
                samesite="lax",
                path="/",
            )
    return response


@consent_router.post("/oauth/consent/continue")
async def continue_consent(request: Request) -> Response:
    try:
        flow = _flow(request)
        inputs = read_browser_security_inputs(request)
        flow.require_origin(request, inputs)
        nonce = flow.nonce(inputs)
        form = await _form(request, {"pending", "bootstrap"})
        handle = form["pending"]
        if (
            not _canonical_256(handle)
            or not _canonical_256(form["bootstrap"])
            or not hmac.compare_digest(
                form["bootstrap"], flow._mac("collective:bootstrap:v1", handle + ":" + nonce)
            )
        ):
            raise Unauthorized()
        async with flow.factory() as db, db.begin():
            await _lock_admission(db)
            row = await db.scalar(
                select(OAuthPendingAuthorization)
                .where(OAuthPendingAuthorization.handle_hash == _hash(handle))
                .with_for_update()
            )
            flow.nonce(inputs)
            if row is None or row.expires_at <= utcnow():
                raise Unauthorized()
            _completion_html(_completion_target(row.redirect_uri, row.state, None))
            if row.browser_nonce_hash is None:
                result = await db.execute(
                    update(OAuthPendingAuthorization)
                    .where(
                        OAuthPendingAuthorization.id == row.id,
                        OAuthPendingAuthorization.browser_nonce_hash.is_(None),
                    )
                    .values(browser_nonce_hash=flow._hash_nonce(nonce))
                )
                if result.rowcount != 1:  # type: ignore[attr-defined]
                    raise Unauthorized()
            elif not verify_token(
                nonce,
                stored_hash=row.browser_nonce_hash,
                pepper=flow.settings.token_pepper.get_secret_value(),
            ):
                raise Unauthorized()
            locator = row.id
        return RedirectResponse("/oauth/consent?flow=" + locator, status_code=303, headers=_HEADERS)
    except CollectiveError:
        return _local_failure()
    except Exception:  # noqa: S110 (never log capability-bearing exceptions)
        pass
    return _local_failure(503)


async def show_consent(
    request: Request, flow: OAuthConsentFlow, inputs: BrowserSecurityInputs, locator: str
) -> Response:
    nonce = flow.nonce(inputs)
    async with flow.factory() as db, db.begin():
        await _lock_admission(db)
        row = await flow._pending(db, locator, nonce)
        if not inputs.cookies.get(_name(flow.settings, "ac_session")):
            if row.console_session_id is not None:
                raise Unauthorized()
            body = f"<a href='/auth/google?flow={row.id}'>Continue with Google</a>"
        else:
            principal = await flow._pin(db, row, inputs, pin=True)
            client = await _stored_client(db, await db.get(OAuthClient, row.client_id))
            if client is None:
                raise Unauthorized()
            label = html.escape(client.client_name or client.client_id)
            account = html.escape(principal.email or principal.display_name or principal.user_id)
            uri = html.escape(row.redirect_uri)
            resource = html.escape(row.resource)
            destination = urlsplit(row.redirect_uri)
            loopback = ""
            if destination.hostname == "localhost" and destination.scheme == "http":
                loopback = (
                    "<p>Warning: This app will receive the authorization "
                    "response on your device.</p>"
                )
            elif destination.hostname in ("127.0.0.1", "::1"):
                loopback = "<p>Warning: literal loopback redirect.</p>"
            csrf = html.escape(principal.csrf_token)
            body = (
                f"<h1>Authorize untrusted client: {label}</h1><p>Account: {account}</p>"
                f"<p>Redirect: {uri}</p><p>Resource: {resource}</p>"
                f"<p>Scope: collective</p>{loopback}"
                "<form method='post' action='/oauth/consent'>"
                f"<input type='hidden' name='flow' value='{row.id}'>"
                f"<input type='hidden' name='csrf_token' value='{csrf}'>"
                "<button name='decision' value='approve'>Approve</button>"
                "<button name='decision' value='deny'>Deny</button></form>"
            )
        if row.expires_at <= utcnow():
            raise Unauthorized()
        flow.nonce(inputs)
    return HTMLResponse(body, headers=_HEADERS)


@consent_router.get("/oauth/consent")
async def consent_page(request: Request) -> Response:
    try:
        flow = _flow(request)
        inputs = read_browser_security_inputs(request)
        pairs = list(request.query_params.multi_items())
        if ("authenticated", "1") in pairs and len(pairs) == _CALLBACK_QUERY_FIELDS:
            pairs.remove(("authenticated", "1"))
        if len(pairs) != 1:
            raise Unauthorized()
        key, value = pairs[0]
        if key == "pending":
            return await bootstrap_consent(request, flow, inputs, value)
        if key == "flow":
            return await show_consent(request, flow, inputs, _uuid(value))
        raise Unauthorized()
    except CollectiveError:
        return _local_failure()
    except Exception:  # noqa: S110 (never log capability-bearing exceptions)
        pass
    return _local_failure(503)


@consent_router.post("/oauth/consent")
async def decide_consent(request: Request) -> Response:
    try:
        flow = _flow(request)
        inputs = read_browser_security_inputs(request)
        form = await _form(request, {"flow", "csrf_token", "decision"})
        await flow.approve(request, inputs, form)
        request.state.collective_audited = True
        return HTMLResponse(
            request.state._collective_consent_completion,
            status_code=200,
            headers={**_HEADERS, "Referrer-Policy": "no-referrer"},
        )
    except CollectiveError:
        return _local_failure()
    except Exception:  # noqa: S110 (never log capability-bearing exceptions)
        pass
    return _local_failure(503)

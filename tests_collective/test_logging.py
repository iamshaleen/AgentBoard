"""Log redaction vectors (plan section 4.13a, P1.10). Each test emits through the real pipeline."""

# ruff: noqa: S105, S106  (fake secret values used to check redaction; not credentials)

from __future__ import annotations

import io
import json
import logging

import pytest

from agents_collective.logging import (
    JsonFormatter,
    RedactingFilter,
    RequestIdFilter,
    configure_logging,
    redact,
)

_LOGGER_NAME = "agents_collective.test_logging"


def _emit(message: str, **extra: object) -> str:
    """Log `message` with `extra` fields through the handler chain and return the JSON line."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestIdFilter())
    handler.addFilter(RedactingFilter())
    logger = logging.getLogger(_LOGGER_NAME)
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.DEBUG)
    try:
        logger.info(message, extra=extra)
    finally:
        logger.removeHandler(handler)
    return stream.getvalue()


def _token(prefix: str) -> str:
    return f"{prefix}_abcdefgh_" + "Q" * 24


def test_redacts_ac_key() -> None:
    out = _emit(f"key {_token('ac')} used")
    assert _token("ac") not in out
    assert "[REDACTED]" in out


def test_redacts_aco() -> None:
    out = _emit(f"token {_token('aco')}")
    assert _token("aco") not in out


def test_redacts_acr() -> None:
    out = _emit(f"refresh {_token('acr')}")
    assert _token("acr") not in out


def test_redacts_acs() -> None:
    out = _emit(f"session {_token('acs')}")
    assert _token("acs") not in out


def test_redacts_aci() -> None:
    out = _emit(f"invite {_token('aci')}")
    assert _token("aci") not in out


def test_redacts_invite_code_field() -> None:
    out = _emit("invite opened", code="ABCDE-FGHJK")
    assert "ABCDE-FGHJK" not in out
    out_alt = _emit("invite opened", invite_code="ABCDEFGHJK")
    assert "ABCDEFGHJK" not in out_alt


def test_redacts_authorization_header() -> None:
    out = _emit("request Authorization: Bearer SECRETVALUE-123")
    assert "SECRETVALUE-123" not in out
    assert "Authorization: [REDACTED]" in out


def test_callback_access_line_and_sensitive_http_headers_are_redacted() -> None:
    # Exercise the actual uvicorn.access message layout through the configured shared handler.
    stream = _configured_stream()
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1",
        "GET",
        "/auth/callback?code=synthetic-code&state=synthetic-state",
        "1.1",
        302,
    )
    out = stream.getvalue()
    assert "synthetic-code" not in out and "synthetic-state" not in out
    assert "/auth/callback" in out and "[REDACTED]" in out
    extra = _emit(
        "upstream request",
        Cookie="session-secret",
        Authorization="Bearer access-secret",
        apikey="publishable-secret",
        auth_code="oauth-code",
        flow_id="flow-secret",
    )
    for value in (
        "session-secret",
        "access-secret",
        "publishable-secret",
        "oauth-code",
        "flow-secret",
    ):
        assert value not in extra


def test_redacts_callback_exception_and_redirect_location_details() -> None:
    stream = _configured_stream()
    logger = logging.getLogger("httpx")
    logger.warning(
        "response Location: https://supabase.example/callback?code=synthetic-code&"
        "state=synthetic-state; "
        "Cookie: session-secret Authorization: Bearer access-secret "
        "apikey: publishable-secret"
    )
    out = stream.getvalue()
    for value in (
        "synthetic-code",
        "synthetic-state",
        "session-secret",
        "access-secret",
        "publishable-secret",
    ):
        assert value not in out


def test_redacts_fernet_blob() -> None:
    blob = "gAAAAA" + "B" * 50
    out = _emit(f"stored {blob}")
    assert blob not in out


def test_redacts_join_path() -> None:
    token = _token("aci")
    out = _emit(f"GET /join/{token}?x=1")
    assert token not in out
    assert "/join/[REDACTED]" in out


def test_redacts_secret_named_fields() -> None:
    out = _emit(
        "fields",
        token="SECRETVALUE-T",
        client_secret="SECRETVALUE-S",
        password="SECRETVALUE-P",
        code_verifier="SECRETVALUE-V",
    )
    for value in ("SECRETVALUE-T", "SECRETVALUE-S", "SECRETVALUE-P", "SECRETVALUE-V"):
        assert value not in out
    record = json.loads(out)
    assert record["token"] == "[REDACTED]"
    assert record["client_secret"] == "[REDACTED]"


def test_redacts_authorization_field() -> None:
    out = _emit("fields", authorization="Bearer xyz-not-a-collective-token")
    assert "xyz-not-a-collective-token" not in out
    assert json.loads(out)["authorization"] == "[REDACTED]"


def test_redacts_cookie_field() -> None:
    out = _emit("fields", cookie="session=SECRETVALUE-C", **{"set-cookie": "sid=SECRETVALUE-SC"})
    assert "SECRETVALUE-C" not in out
    assert "SECRETVALUE-SC" not in out
    assert json.loads(out)["cookie"] == "[REDACTED]"


def test_redacts_api_key_field() -> None:
    out = _emit("fields", api_key="SECRETVALUE-A", apikey="SECRETVALUE-B")
    assert "SECRETVALUE-A" not in out
    assert "SECRETVALUE-B" not in out
    assert json.loads(out)["api_key"] == "[REDACTED]"


def test_keeps_unrelated_field_names() -> None:
    out = _emit("fields", author="x")
    assert json.loads(out)["author"] == "x"


def test_keeps_ordinary_words() -> None:
    out = _emit("ordinary message about unforgettable things", title="ABCDE-FGHJK")
    record = json.loads(out)
    assert record["message"] == "ordinary message about unforgettable things"
    # Invite-shaped values outside the invite field names are not redacted.
    assert record["title"] == "ABCDE-FGHJK"


def test_nested_containers_are_redacted_recursively() -> None:
    token = "ac_abcdefgh_" + "Z" * 24
    out = _emit(
        "nested",
        payload={"inner": {"token": "SECRETVALUE-N"}, "items": [token, ("plain", "ok")]},
        bag={token},
    )
    assert "SECRETVALUE-N" not in out
    assert token not in out
    assert "plain" in out


def test_redaction_stops_descending_past_the_depth_bound() -> None:
    deep: dict[str, object] = {"leaf": "DEEPVALUE"}
    for _ in range(8):
        deep = {"level": deep}
    out = _emit("deep", payload=deep)
    assert "DEEPVALUE" not in out
    assert "[REDACTED]" in out


class _TokenBearing:
    def __str__(self) -> str:
        return "ac_abcdefgh_" + "Q" * 24


def test_arbitrary_objects_are_redacted_through_their_text() -> None:
    out = _emit("object", thing=_TokenBearing())
    assert "ac_abcdefgh_" not in out


def _configured_stream() -> io.StringIO:
    """Run `configure_logging` and point its shared handler at a fresh in-memory stream."""
    configure_logging()
    stream = io.StringIO()
    handler = logging.getLogger("uvicorn.error").handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)
    return stream


def _raise_with_key(key: str) -> BaseException:
    try:
        raise RuntimeError(f"upstream said {key}")
    except RuntimeError as exc:
        return exc


def test_uvicorn_error_traceback_is_redacted() -> None:
    stream = _configured_stream()
    key = _token("ac")
    exc = _raise_with_key(key)
    logging.getLogger("uvicorn.error").error(
        "Exception in ASGI application", exc_info=(type(exc), exc, exc.__traceback__)
    )
    out = stream.getvalue()
    assert len(out.strip().splitlines()) == 1
    assert key not in out
    assert "[REDACTED]" in out
    assert json.loads(out)["logger"] == "uvicorn.error"


def test_root_logger_records_are_redacted() -> None:
    stream = _configured_stream()
    key = _token("ac")
    exc = _raise_with_key(key)
    logging.getLogger("some.third.party").error(
        "boom %s", key, exc_info=(type(exc), exc, exc.__traceback__)
    )
    out = stream.getvalue()
    assert len(out.strip().splitlines()) == 1
    assert key not in out
    assert "[REDACTED]" in out


def test_exc_info_is_redacted() -> None:
    key = _token("ac")
    exc = _raise_with_key(key)
    record = logging.LogRecord(
        "x", logging.ERROR, __file__, 1, "failed", (), (type(exc), exc, exc.__traceback__)
    )
    payload = json.loads(JsonFormatter().format(record))
    assert key not in payload["exc_info"]
    assert "[REDACTED]" in payload["exc_info"]


def test_stack_info_is_redacted() -> None:
    key = _token("ac")
    record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", (), None)
    record.stack_info = f'File "x.py", line 1, in handler\n    call("{key}")'
    payload = json.loads(JsonFormatter().format(record))
    assert key not in payload["stack_info"]
    assert "[REDACTED]" in payload["stack_info"]


def test_configure_logging_state_is_restored_between_tests_a() -> None:
    """Part 1 of 2 (they run in file order): mutate the global logging state."""
    configure_logging()
    assert logging.getLogger("agents_collective").propagate is False


def test_configure_logging_state_is_restored_between_tests_b() -> None:
    """Part 2 of 2: the `_restore_logging` fixture undid part 1."""
    package_logger = logging.getLogger("agents_collective")
    assert package_logger.propagate is True
    for logger in (logging.getLogger(), package_logger, logging.getLogger("uvicorn.error")):
        assert not any(isinstance(h.formatter, JsonFormatter) for h in logger.handlers)


@pytest.mark.parametrize("render", [str, repr])
@pytest.mark.parametrize("format_string", ["upstream %s", "upstream %r"])
def test_rendered_header_pairs_extras_and_exception_are_secret_free(
    render: object, format_string: str
) -> None:
    headers = [
        (b"Set-Cookie", b"opaque-cookie-fixture"),
        (b"Location", b"https://example.test/private-location-fixture"),
        (b"Authorization", b"Bearer opaque-bearer-fixture"),
        (b"apikey", b"opaque-key-fixture"),
        (b"sEt-cOoKiE", b"second-cookie-fixture"),
    ]
    # Test the formatter as well as its filter: exceptions bypass message filtering.
    text = str(headers) if render is str else repr(dict(headers))
    exc = _raise_with_key(text)
    record = logging.LogRecord(
        "agents_collective.auth",
        logging.ERROR,
        __file__,
        1,
        format_string,
        (text,),
        (type(exc), exc, exc.__traceback__),
    )
    record.stack_info = text
    record.headers = headers
    record.nested = {"headers": dict(headers)}
    record.status_code = 400
    serialized = JsonFormatter().format(record)
    for secret in (
        "opaque-cookie-fixture",
        "private-location-fixture",
        "opaque-bearer-fixture",
        "opaque-key-fixture",
        "second-cookie-fixture",
    ):
        assert secret not in serialized
    assert json.loads(serialized)["status_code"] == 400  # noqa: PLR2004 (HTTP status contract)


def test_status_code_exception_does_not_exempt_secret_strings() -> None:
    output = _emit(
        "upstream_failure", status_code="private-status-fixture", auth_code="private-code-fixture"
    )
    assert "private-status-fixture" not in output and "private-code-fixture" not in output


def test_credential_aliases_and_entire_encoded_route_queries_are_hidden() -> None:
    from agents_collective.security.tokens import CREDENTIAL_QUERY_NAMES

    for name in CREDENTIAL_QUERY_NAMES:
        value = "synthetic-value-for-redaction"
        assert value not in redact(f"https://example.test/path?{name}={value}")
        for path in [
            "/v1/me",
            "/console/keys",
            "/console/api/api-keys",
            "/console/api/api-keys/fixture/revoke",
        ]:
            assert value not in redact(f"{path}?%61pi_key=%ZZ{value}&other={value}")


def test_actual_formatted_sql_exception_chain_never_renders_driver_or_params() -> None:
    import sys

    from sqlalchemy.exc import OperationalError

    marker = "synthetic-driver-hash-" + "f" * 64
    try:
        try:
            raise OperationalError("SELECT :hash", {"hash": marker}, OSError(marker))
        except OperationalError as exc:
            raise RuntimeError("wrapper " + marker) from exc
    except RuntimeError:
        record = logging.LogRecord(
            "test", logging.ERROR, __file__, 1, "failed %s", (marker,), sys.exc_info()
        )
    formatted = JsonFormatter().format(record)
    assert marker not in formatted and "SELECT" not in formatted
    assert "OperationalError" in formatted
    for field in ["full_key", "key_hash", "pepper"]:
        record = logging.LogRecord("test", logging.INFO, __file__, 1, "safe", (), None)
        setattr(record, field, marker)
        assert marker not in JsonFormatter().format(record)


async def test_p2b2d_unexpected_sdk_exception_does_not_log_opaque_inputs() -> None:
    """Actual installed SDK logs inside its catch before a caller can sanitize output."""
    from typing import Any, cast
    from urllib.parse import urlencode

    from mcp.server.auth.handlers.authorize import AuthorizationHandler
    from mcp.server.auth.provider import AuthorizationParams
    from mcp.shared.auth import OAuthClientInformationFull
    from starlette.requests import Request

    from agents_collective.auth.authorization_http import validate_raw_authorization_request
    from agents_collective.auth.client_info import collective_client

    canary = "P2B2D-OPAQUE-SDK-EXCEPTION-CANARY"
    client = collective_client(
        OAuthClientInformationFull.model_validate(
            {
                "client_id": "synthetic-client",
                "token_endpoint_auth_method": "none",
                "application_type": "native",
                "redirect_uris": ["https://client.example/cb"],
            }
        )
    )

    class FaultingAdapter:
        async def get_client(self, _client_id: str) -> OAuthClientInformationFull:
            return client

        async def authorize(
            self, _client: OAuthClientInformationFull, _params: AuthorizationParams
        ) -> str:
            raise RuntimeError(canary)

    query = urlencode(
        {
            "client_id": client.client_id,
            "response_type": "code",
            "code_challenge": "A" * 43,
            "scope": "collective",
        }
    ).encode()
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/authorize",
            "headers": [],
            "query_string": query,
        }
    )
    stream = _configured_stream()
    await validate_raw_authorization_request(request)
    response = await AuthorizationHandler(cast(Any, FaultingAdapter())).handle(request)
    assert response.status_code == 302  # noqa: PLR2004 (SDK's fixed protocol response)
    assert canary not in stream.getvalue()


@pytest.mark.parametrize("context", [None, "trusted-request-123"])
def test_sdk_safe_branches_do_not_render_payload_or_forged_correlation(context: str | None) -> None:
    from agents_collective.logging import set_request_id

    class Hostile:
        def __str__(self) -> str:
            raise AssertionError("SDK payload rendered")

        def __repr__(self) -> str:
            raise AssertionError("SDK payload repr rendered")

    forged = "Q" * 43  # Valid safe-string SHAPE, never trusted provenance.
    record = logging.LogRecord(
        "mcp.server.auth.handlers.authorize",
        logging.ERROR,
        __file__,
        1,
        Hostile(),
        (Hostile(),),
        None,
    )
    cause = RuntimeError("opaque-cause")
    outer = ExceptionGroup("opaque-group", [ValueError("opaque-child"), cause])
    outer.__cause__ = RuntimeError("opaque-context")
    record.exc_info = (ExceptionGroup, outer, None)
    record.exc_text = "opaque-preformatted"
    record.stack_info = "opaque-stack"
    record.message = "opaque-cached-message"
    record.request_id = forged
    record.nested = {"ordinary": Hostile()}
    set_request_id(context)
    try:
        direct = JsonFormatter().format(record)
        assert json.loads(direct)["request_id"] == context
        assert forged not in direct and "opaque-" not in direct
        record.request_id = Hostile()
        assert json.loads(JsonFormatter().format(record))["request_id"] == context
        outputs = [io.StringIO(), io.StringIO()]
        first = logging.StreamHandler(outputs[0])
        first.setFormatter(JsonFormatter())
        first.addFilter(RedactingFilter())
        second = logging.StreamHandler(outputs[1])
        second.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s %(request_id)s"))
        second.addFilter(RedactingFilter())
        for handler in (first, second, first, second):
            handler.handle(record)
        assert record.__dict__["request_id"] == context
        for output in outputs:
            value = output.getvalue()
            assert "OAuth authorization SDK event" in value
            assert "ERROR" in value and "mcp.server.auth.handlers.authorize" in value
            assert forged not in value and "opaque-" not in value
    finally:
        set_request_id(None)


@pytest.mark.parametrize("name", ["ordinary.auth", "mcp.server.auth.handlers.token"])
def test_sdk_normalization_preserves_neighbor_and_ordinary_diagnostics(name: str) -> None:
    error = RuntimeError("ordinary-diagnostic-remains")
    record = logging.LogRecord(
        name, logging.WARNING, __file__, 1, "ordinary-message", (), (RuntimeError, error, None)
    )
    assert RedactingFilter().filter(record)
    formatted = JsonFormatter().format(record)
    assert "ordinary-message" in formatted and "ordinary-diagnostic-remains" in formatted
    assert "RuntimeError" in formatted


@pytest.mark.parametrize("context", ["bad space", "short", "x" * 65, "unicode-é"])
def test_sdk_invalid_trusted_context_is_omitted(context: str) -> None:
    from agents_collective.logging import set_request_id

    record = logging.LogRecord(
        "mcp.server.auth.handlers.authorize", logging.INFO, "", 0, "opaque", (), None
    )
    set_request_id(context)
    try:
        assert json.loads(JsonFormatter().format(record))["request_id"] is None
        assert RedactingFilter().filter(record)
        assert record.__dict__["request_id"] is None
    finally:
        set_request_id(None)


@pytest.mark.parametrize("logger", ["httpx", "uvicorn.access", "uvicorn.error"])
@pytest.mark.parametrize(
    "rendered",
    [
        "/oauth/consent?unknown=PENDINGCANARY",
        "/OAUTH/%63ONSENT%3funknown=PENDINGCANARY",
        "/oauth/consent/continue?unknown=PENDINGCANARY",
        "/authorize?unknown=PENDINGCANARY",
        "/auth/google?unknown=PENDINGCANARY",
        "{'pending': 'PENDINGCANARY'}",
        "PendingLogin(browser_token='PENDINGCANARY')",
        "[(b'Cookie', b'ac_oauth_browser=PENDINGCANARY')]",
    ],
)
def test_managed_http_and_rendered_flow_values_never_leak(logger: str, rendered: str) -> None:
    stream = _configured_stream()
    logging.getLogger(logger).warning(rendered)
    assert "PENDINGCANARY" not in stream.getvalue()


@pytest.mark.parametrize("route", ["/token", "/revoke", "/%74oken", "/%72evoke"])
def test_local_token_route_queries_redacted_at_actual_access_emitter(route: str) -> None:
    stream = _configured_stream()
    logging.getLogger("uvicorn.access").info(
        "%s - %s %s HTTP/%s %s",
        "127.0.0.1",
        "POST",
        route + "?unrecognized=opaque-canary",
        "1.1",
        400,
    )
    assert "opaque-canary" not in stream.getvalue()
    assert "[REDACTED]" in stream.getvalue()


async def test_all_confirmed_sdk_events_normalize_before_rendering() -> None:
    from agents_collective.logging import (
        _SDK_EVENTS,
        JsonFormatter,
        RedactingFilter,
        set_request_id,
    )

    class Opaque:
        def __str__(self) -> str:
            raise AssertionError("must not render attacker object")

        def __repr__(self) -> str:
            raise AssertionError("must not repr attacker object")

    set_request_id("trusted-request-123")
    try:
        for name, events in _SDK_EVENTS.items():
            for pattern, label in events:
                for mode in ("filter", "formatter", "combined"):
                    for forged in ("forged-request-123", Opaque(), 42):
                        cause = OSError("arbitrary-private-sentinel-cause")
                        error = ExceptionGroup("arbitrary-private-sentinel", [cause])
                        error.__cause__ = cause
                        error.__context__ = RuntimeError("arbitrary-private-sentinel-context")
                        record = logging.LogRecord(
                            name,
                            logging.ERROR,
                            "opaque-source",
                            1,
                            pattern,
                            (Opaque(),),
                            (ExceptionGroup, error, None),
                        )
                        record.exc_text = "arbitrary-private-sentinel"
                        record.stack_info = "arbitrary-private-sentinel"
                        record.opaque = Opaque()
                        record.request_id = forged
                        if mode != "formatter":
                            assert RedactingFilter().filter(record)
                            assert record.exc_info is None and record.exc_text is None
                            assert record.stack_info is None and record.args == ()
                            assert "opaque" not in record.__dict__
                            assert record.__dict__["request_id"] == "trusted-request-123"
                        if mode == "filter":
                            rendered = logging.Formatter("%(message)s %(request_id)s").format(
                                record
                            )
                            assert rendered == label + " trusted-request-123"
                        else:
                            value = json.loads(JsonFormatter().format(record))
                            assert value["message"] == label
                            assert value["request_id"] == "trusted-request-123"
                            assert set(value) == {
                                "timestamp",
                                "level",
                                "logger",
                                "message",
                                "request_id",
                            }
                            assert "arbitrary-private-sentinel" not in str(value)
        for name, message in (
            ("mcp.server.mcpserver.server", "Resource safe neighboring message"),
            ("mcp.server.mcpserver.resources.resource_manager", "Listing templates"),
            ("mcp.server.mcpserver.resources.resource_manager", "Getting resource neighbor"),
        ):
            record = logging.LogRecord(name, logging.DEBUG, "", 0, message, (), None)
            record.count = 0
            assert RedactingFilter().filter(record)
            value = json.loads(JsonFormatter().format(record))
            assert value["message"] == message and value["count"] == 0
    finally:
        set_request_id(None)


def test_encoded_join_paths_and_join_context_are_redacted() -> None:
    from agents_collective.logging import redact

    assert "selected" not in redact("/%6a%6f%69%6e/selected")
    assert "abc" not in redact("/join?code=abc")

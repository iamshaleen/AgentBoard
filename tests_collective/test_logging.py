"""Log redaction vectors (plan section 4.13a, P1.10). Each test emits through the real pipeline."""

# ruff: noqa: S105, S106  (fake secret values used to check redaction; not credentials)

from __future__ import annotations

import io
import json
import logging

from agents_collective.logging import (
    JsonFormatter,
    RedactingFilter,
    RequestIdFilter,
    configure_logging,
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

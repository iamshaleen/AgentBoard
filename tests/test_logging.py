"""Tests for `agentboard.logging` (CR-6, DESIGN_ADDENDUM §8, §7.3): structured extras in
the JSON line, redacted tracebacks, and the single shared redaction pattern list."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator
from typing import Any

import pytest

from agentboard.logging import (
    REDACTED,
    JsonFormatter,
    RedactingFilter,
    RequestIdFilter,
    configure_logging,
    redact,
    set_request_id,
)

# Deliberately fake, but shaped like the real thing so the patterns must match them.
API_KEY = "ab_abcdef12_" + "Z9y8X7w6V5u4T3s2R1q0P9o8"  # fake, pattern-shaped
WHSEC = "whsec_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4"  # fake, pattern-shaped
MISSES = 2
SIGNATURE = "v1=" + "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"


@pytest.fixture
def capture() -> Iterator[tuple[logging.Logger, io.StringIO]]:
    """A logger wired exactly like `configure_logging` (filters + JSON formatter)."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestIdFilter())
    handler.addFilter(RedactingFilter())
    logger = logging.getLogger("agentboard.test_logging")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addHandler(handler)
    try:
        yield logger, stream
    finally:
        logger.removeHandler(handler)
        set_request_id(None)


def _line(stream: io.StringIO) -> dict[str, Any]:
    text = stream.getvalue().strip()
    assert text.count("\n") == 0, "one record must be exactly one JSON line"
    parsed: dict[str, Any] = json.loads(text)
    return parsed


def test_extra_fields_in_json(capture: tuple[logging.Logger, io.StringIO]) -> None:
    """CR-6: `extra={...}` fields used to be dropped from every domain event."""
    logger, stream = capture
    set_request_id("req_abc123")
    logger.info(
        "rotation.assigned",
        extra={
            "queue_id": "q1",
            "membership_id": "m1",
            "misses": MISSES,
            "quarantined_until": None,
        },
    )
    line = _line(stream)
    assert line["message"] == "rotation.assigned"
    assert line["queue_id"] == "q1"
    assert line["membership_id"] == "m1"
    assert line["misses"] == MISSES
    assert line["quarantined_until"] is None
    assert line["request_id"] == "req_abc123"
    assert line["level"] == "INFO"
    assert line["logger"] == "agentboard.test_logging"
    assert "timestamp" in line


def test_extras_with_unusual_types_stay_json_and_never_crash(
    capture: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, stream = capture
    logger.info("evt", extra={"ids": ["a", "b"], "nested": {"k": ("x", 1)}, "obj": object})
    line = _line(stream)
    assert line["ids"] == ["a", "b"]
    assert line["nested"] == {"k": ["x", 1]}
    assert isinstance(line["obj"], str)


def test_extra_key_colliding_with_payload_key_does_not_overwrite(
    capture: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, stream = capture
    logger.info("real message", extra={"level": "SPOOFED", "timestamp": "never"})
    line = _line(stream)
    assert line["level"] == "INFO"
    assert line["message"] == "real message"
    assert line["extra_level"] == "SPOOFED"
    assert line["extra_timestamp"] == "never"


def test_traceback_redacted(capture: tuple[logging.Logger, io.StringIO]) -> None:
    """CR-6: `exc_info` was rendered after the redaction filter, so exception messages
    containing keys/URLs reached the log verbatim."""
    logger, stream = capture
    try:
        msg = f"upstream said {API_KEY} and https://user:hunter2@evil.example/hook?token=abc123"
        raise RuntimeError(msg)  # intentionally raising to capture a traceback
    except RuntimeError:
        logger.exception("delivery failed")
    line = _line(stream)
    trace = line["exc_info"]
    assert "RuntimeError" in trace
    assert API_KEY not in trace
    assert "hunter2" not in trace
    assert "token=abc123" not in trace
    assert REDACTED in trace


def test_whsec_signature_userinfo_redacted(capture: tuple[logging.Logger, io.StringIO]) -> None:
    """CR-6: the logger's patterns lacked `whsec_...`, `v1=<hex>` and URL userinfo."""
    logger, stream = capture
    logger.warning(
        "bad hook %s sig=%s at %s?api_key=SECRETVALUE&x=1",
        WHSEC,
        SIGNATURE,
        "https://bob:pw123@hooks.example.com/path",
        extra={"detail": f"key was {API_KEY}", "headers": {"note": f"Bearer {API_KEY}"}},
    )
    raw = stream.getvalue()
    for secret in (WHSEC, SIGNATURE, "pw123", "SECRETVALUE", API_KEY, "A1b2C3d4E5f6G7h8I9j0"):
        assert secret not in raw, secret
    line = json.loads(raw)
    assert "hooks.example.com/path" in line["message"]  # non-secret context is kept
    assert line["detail"] == f"key was {REDACTED}"


def test_secret_looking_field_names_are_redacted_wholesale(
    capture: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, stream = capture
    logger.info(
        "evt",
        extra={
            "api_key": "anything-at-all",
            "webhook_secret": "plain",
            "ctx": {"Authorization": "Basic Zm9vOmJhcg==", "key_prefix": "ab_1234"},
            "key_prefix": "ab_1234",  # a prefix is safe and must stay visible
        },
    )
    line = _line(stream)
    assert line["api_key"] == REDACTED
    assert line["webhook_secret"] == REDACTED
    assert line["ctx"] == {"Authorization": REDACTED, "key_prefix": "ab_1234"}
    assert line["key_prefix"] == "ab_1234"


def test_redact_is_the_single_pattern_list() -> None:
    assert redact("Authorization: Bearer abc.DEF-123") == f"Authorization: Bearer {REDACTED}"
    assert redact(f"{WHSEC}") == REDACTED
    assert redact(f"sig {SIGNATURE}") == f"sig v1={REDACTED}"
    assert redact("postgres://user:pass@db/app") == f"postgres://{REDACTED}@db/app"
    assert redact("https://x/y?a=1&token=t0p&b=2") == f"https://x/y?a=1&token={REDACTED}&b=2"
    assert redact("nothing sensitive here") == "nothing sensitive here"


def test_configure_logging_is_idempotent_and_emits_json(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    root = logging.getLogger()
    saved_handlers, saved_level = list(root.handlers), root.level
    try:
        configure_logging("INFO")
        configure_logging("WARNING")
        assert len(root.handlers) == 1
        assert root.level == logging.WARNING
        logging.getLogger("agentboard.x").warning("evt", extra={"queue_id": "q9"})
        err = capsys.readouterr().err.strip()
        assert json.loads(err)["queue_id"] == "q9"
    finally:
        for handler in list(root.handlers):
            root.removeHandler(handler)
        for handler in saved_handlers:
            root.addHandler(handler)
        root.setLevel(saved_level)


def test_counters_named_like_secrets_are_kept_but_real_tokens_are_redacted(
    capture: tuple[logging.Logger, io.StringIO],
) -> None:
    """T-191 (gate-s2 M-2): `email_tokens_pruned: 3` is a count, not a credential."""
    logger, stream = capture
    logger.info(
        "maintenance.cycle",
        extra={
            "email_tokens_pruned": 3,
            "token_count": 7,
            "token": "abv_AAAAAAAA_" + "x" * 43,
            "session_token": "abs_AAAAAAAA_" + "y" * 43,
            "nested": {"tokens_pruned": 2, "reset_token": "abr_BBBBBBBB_" + "z" * 43},
            "link": "https://x.test/ui/#/verify-email?token=abv_CCCCCCCC_" + "w" * 43,
        },
    )
    record = json.loads(stream.getvalue().splitlines()[-1])
    assert record["email_tokens_pruned"] == 3  # noqa: PLR2004
    assert record["token_count"] == 7  # noqa: PLR2004
    assert record["token"] == "[REDACTED]"  # noqa: S105
    assert record["session_token"] == "[REDACTED]"  # noqa: S105
    assert record["nested"] == {"tokens_pruned": 2, "reset_token": "[REDACTED]"}
    assert "abv_" not in record["link"]
    assert "x" * 43 not in stream.getvalue()

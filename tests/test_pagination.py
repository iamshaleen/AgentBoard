"""Tests for `agentboard.pagination` (CR-9, CR-15): one cursor codec, one typed error."""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from agentboard.errors import DomainError, InvalidCursor
from agentboard.pagination import decode_cursor, encode_cursor


def _b64(raw: str) -> str:
    return base64.urlsafe_b64encode(raw.encode()).decode()


def test_round_trip_returns_aware_utc() -> None:
    stamp = datetime(2026, 9, 29, 12, 30, 45, 123456, tzinfo=UTC)
    item_id = str(uuid4())
    decoded_stamp, decoded_id = decode_cursor(encode_cursor(stamp, item_id))
    assert decoded_stamp == stamp
    assert decoded_stamp.utcoffset() == timedelta(0)
    assert decoded_id == item_id


def test_non_utc_and_naive_timestamps_are_normalised() -> None:
    plus530 = timezone(timedelta(hours=5, minutes=30))
    local = datetime(2026, 9, 29, 3, 5, 38, tzinfo=plus530)
    stamp, _ = decode_cursor(encode_cursor(local, "abc"))
    assert stamp == local
    assert stamp.utcoffset() == timedelta(0)
    naive = datetime(2026, 1, 2, 3, 4, 5)  # a naive value is read as UTC
    stamp, _ = decode_cursor(encode_cursor(naive, "abc"))
    assert stamp == naive.replace(tzinfo=UTC)


def test_cursor_is_url_safe_and_opaque() -> None:
    cursor = encode_cursor(datetime(2026, 1, 1, tzinfo=UTC), str(uuid4()))
    assert cursor.isascii()
    assert all(ch.isalnum() or ch in "-_=" for ch in cursor)


def test_padding_is_optional_on_decode() -> None:
    cursor = encode_cursor(datetime(2026, 1, 1, tzinfo=UTC), "abcdefg")
    assert decode_cursor(cursor.rstrip("=")) == decode_cursor(cursor)


BAD_CURSORS = {
    "empty": "",
    "not_base64": "!!!not base64!!!",
    "non_ascii": "café",
    "too_long": "A" * 600,
    "not_utf8": base64.urlsafe_b64encode(b"\xff\xfe\xfd").decode(),
    "no_separator": _b64("2026-01-01T00:00:00+00:00"),
    "empty_id": _b64("2026-01-01T00:00:00+00:00|"),
    "bad_timestamp": _b64("yesterday|abc"),
    "empty_timestamp": _b64("|abc"),
    "id_with_control_chars": _b64("2026-01-01T00:00:00+00:00|a\nb"),
    "id_too_long": _b64("2026-01-01T00:00:00+00:00|" + "a" * 65),
    "id_with_space": _b64("2026-01-01T00:00:00+00:00|a b"),
}


@pytest.mark.parametrize("cursor", list(BAD_CURSORS.values()), ids=list(BAD_CURSORS.keys()))
def test_invalid_cursor_raises_typed_error(cursor: str) -> None:
    """CR-15: the queue/status copies leaked a bare `ValueError` (a 500 or a wrong code)."""
    with pytest.raises(InvalidCursor) as excinfo:
        decode_cursor(cursor)
    err = excinfo.value
    assert isinstance(err, DomainError)
    assert (err.code, err.status_code) == ("invalid_cursor", 400)
    assert not isinstance(err, ValueError)
    assert err.__suppress_context__  # no chained low-level error leaks to callers


def test_error_message_never_echoes_the_cursor() -> None:
    with pytest.raises(InvalidCursor) as excinfo:
        decode_cursor("secretish-garbage")
    assert "secretish-garbage" not in excinfo.value.message

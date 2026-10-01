"""Shared keyset-pagination cursor codec (DESIGN_ADDENDUM §8 CR-9/CR-15).

Every paginated list (queues, status history, memberships, webhook deliveries) orders
by `(timestamp, id)` and pages with an opaque cursor encoding the last row's pair. One
codec, one error: a malformed cursor of any kind raises `errors.InvalidCursor`
(`400 invalid_cursor`) — never a bare `ValueError` and never a 500.
"""

from __future__ import annotations

import base64
import binascii
import re
from datetime import datetime
from typing import Final

from agentboard.db import to_aware_utc
from agentboard.errors import InvalidCursor

__all__ = ["decode_cursor", "encode_cursor"]

#: Upper bound on an accepted cursor (a timestamp + a UUID is ~80 chars).
_MAX_CURSOR_CHARS: Final = 512
_ID_RE: Final = re.compile(r"[A-Za-z0-9._:-]{1,64}")


def encode_cursor(timestamp: datetime, item_id: str) -> str:
    """Encode the `(timestamp, id)` position of the last returned row.

    `timestamp` is normalised to aware UTC so the cursor is timezone-independent.
    """
    raw = f"{to_aware_utc(timestamp).isoformat()}|{item_id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    """Decode a cursor produced by `encode_cursor` into `(aware-UTC timestamp, id)`.

    Raises `errors.InvalidCursor` for anything that is not a well-formed cursor:
    over-long input, non-ASCII, bad base64, non-UTF-8 payload, missing/invalid
    timestamp, or a missing/oddly-shaped id.
    """
    try:
        if not cursor or len(cursor) > _MAX_CURSOR_CHARS or not cursor.isascii():
            raise ValueError("bad cursor size or alphabet")
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
        stamp, _, item_id = raw.partition("|")
        if not _ID_RE.fullmatch(item_id):
            raise ValueError("bad id")
        return to_aware_utc(datetime.fromisoformat(stamp)), item_id
    except (ValueError, UnicodeError, binascii.Error):
        raise InvalidCursor from None

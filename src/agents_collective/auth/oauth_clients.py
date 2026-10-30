"""Lossless public-client SDK conversion. Callers own all storage and transactions."""

from __future__ import annotations

import json
import math
from typing import Any

from mcp.shared.auth import OAuthClientInformationFull

from agents_collective.models.oauth import OAuthClient

_INVALID = "Invalid OAuth client metadata."
_PRIVATE_JWKS_KEYS = frozenset({"d", "p", "q", "dp", "dq", "qi", "oth", "k"})


def _validate_payload(value: Any, *, private_jwks: bool = False) -> Any:
    """Copy exact JSON types without invoking user coercions; reject active cycles."""
    active: set[int] = set()

    def copy(node: Any) -> Any:
        kind = type(node)
        if kind in (type(None), bool, int, str):
            return node
        if kind is float:
            if not math.isfinite(node):
                raise ValueError(_INVALID)
            return node
        if kind not in (list, dict) or id(node) in active:
            raise ValueError(_INVALID)
        active.add(id(node))
        try:
            if kind is list:
                return [copy(child) for child in node]
            result: dict[str, Any] = {}
            for key, child in node.items():
                if type(key) is not str or (private_jwks and key in _PRIVATE_JWKS_KEYS):
                    raise ValueError(_INVALID)
                result[key] = copy(child)
            return result
        finally:
            active.remove(id(node))

    try:
        return copy(value)
    except Exception:  # noqa: S110 (never log payload-bearing conversion failures)
        pass
    # Raising after the handler detaches even SDK/recursion exception context.
    raise ValueError(_INVALID)


def client_to_row(client: OAuthClientInformationFull) -> OAuthClient:
    """Return a detached row only when the full SDK JSON record survives readback."""
    try:
        if (
            type(client.client_id) is not str
            or not client.client_id
            or client.client_secret is not None
        ):
            raise ValueError(_INVALID)
        jwks = _validate_payload(client.jwks, private_jwks=True)
        payload = _validate_payload(
            client.model_copy(update={"jwks": jwks}).model_dump(mode="json")
        )
        client_id = payload.pop("client_id")
        row = OAuthClient(client_id=client_id, client_metadata=payload)
        # This also checks normalization/defaults and finite JSON serialization.
        client_from_row(row)
        return row
    except Exception:  # noqa: S110 (raise outside the handler to detach sensitive context)
        pass
    raise ValueError(_INVALID)


def client_from_row(row: OAuthClient) -> OAuthClientInformationFull:
    """Validate raw stored JSON before SDK parsing; reject normalization or field loss."""
    try:
        if type(row.client_id) is not str or not row.client_id:
            raise ValueError(_INVALID)
        payload = _validate_payload(row.client_metadata)
        if (
            type(payload) is not dict
            or "client_id" in payload
            or payload.get("client_secret") is not None
        ):
            raise ValueError(_INVALID)
        _validate_payload(payload.get("jwks"), private_jwks=True)
        full = {"client_id": row.client_id, **payload}
        expected = json.dumps(full, allow_nan=False, sort_keys=True)
        client = OAuthClientInformationFull.model_validate(full)
        actual = _validate_payload(client.model_dump(mode="json"))
        if json.dumps(actual, allow_nan=False, sort_keys=True) != expected:
            raise ValueError(_INVALID)
        return client
    except Exception:  # noqa: S110 (raise outside the handler to detach sensitive context)
        pass
    raise ValueError(_INVALID)

# Copied from src/agentboard/mcp_server/schema_slim.py at 9f1069e; maintained independently.
# Ledger row M1 (lines 26-75). The module docstring and imports are Collective's own.
"""Lossless slimming of MCP tool input schemas for Agents Collective (plan P1.11, P1-T08).

Rules are applied to schema keywords only, never to property names:
S4 inline `$ref` and drop `$defs`; S1 drop `title`; S2 drop `"default": null`; S3 turn
`anyOf [X, null]` into `X`; S5 drop the referenced definition's `description`; S6 drop
`"additionalProperties": false`. Booleans become `{"type": "string", "enum": ["Y", "N"]}`,
with a boolean default of `"Y"` or `"N"`.
"""

from __future__ import annotations

import copy
from typing import Any

_YN: dict[str, Any] = {"type": "string", "enum": ["Y", "N"]}
_NULL: dict[str, Any] = {"type": "null"}
_SCHEMA_KEYS = frozenset({"items", "additionalProperties", "not"})
_SCHEMA_LIST_KEYS = frozenset({"anyOf", "allOf", "oneOf"})


def slim_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """The slimmed copy of one tool's input schema (`parameters`)."""
    return _schema(copy.deepcopy(schema), schema.get("$defs", {}))


def _schema(node: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    if "$ref" in node:
        name = str(node["$ref"]).rsplit("/", 1)[-1]
        target = {k: v for k, v in defs[name].items() if k != "description"}  # S5
        node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}  # S4
        return _schema(node, defs)
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in ("title", "$defs"):  # S1, S4
            continue
        if key == "additionalProperties" and value is False:  # S6
            continue
        if key == "default":
            if value is None:  # S2
                continue
            out[key] = ("Y" if value else "N") if isinstance(value, bool) else value
            continue
        if key == "type" and value == "boolean":  # Y/N
            out.pop("enum", None)
            out.update(_YN)
            continue
        if key == "properties" and isinstance(value, dict):
            # Property names are data, not keywords: only their schemas are slimmed.
            out[key] = {name: _schema(sub, defs) for name, sub in value.items()}
            continue
        if key in _SCHEMA_KEYS and isinstance(value, dict):
            out[key] = _schema(value, defs)
            continue
        if key in _SCHEMA_LIST_KEYS and isinstance(value, list):
            out[key] = [_schema(sub, defs) if isinstance(sub, dict) else sub for sub in value]
            continue
        out[key] = value
    any_of = out.get("anyOf")
    if isinstance(any_of, list) and _NULL in any_of:  # S3
        rest = [sub for sub in any_of if sub != _NULL]
        if len(rest) == 1:
            out.pop("anyOf")
            out = {**rest[0], **out}
    return out

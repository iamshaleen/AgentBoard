"""Mechanical, lossless slimming of MCP tool input schemas (T-219 plan C.2, rules S1-S6) and the
Y/N rule for booleans (G.6 decision 1).

Applied once per tool at registration (`server.build_server`). The server's validation does not
read this dict (it runs on the pydantic argument model), so the slimmed schema changes what a
model is shown, never what the server accepts.

Rules, applied to schema *keywords* only (a property that happens to be named `title` or `default`
is kept):

* S4 inline `$ref` and drop `$defs`; the pydantic model docstring that lands in a def's
  `description` goes with it (S5).
* S1 drop the `title` keyword.
* S2 drop `"default": null`; other defaults stay.
* S3 `anyOf [X, {"type": "null"}]` becomes `X` (an optional argument is one not in `required`).
* S6 drop `"additionalProperties": false`.
* Y/N: `{"type": "boolean"}` becomes `{"type": "string", "enum": ["Y", "N"]}` and a boolean
  default becomes `"Y"` or `"N"`.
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

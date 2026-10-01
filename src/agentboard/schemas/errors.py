"""The single error envelope shape used by every face (ARCHITECTURE §12.3):

```json
{ "error": { "code": "queue_exists", "message": "...", "details": {...}, "request_id": "req_..." } }
```

`app.py`'s global exception handlers serialise to this shape for any unhandled/mapped
error. Domain code raises the typed exceptions of `agentboard.errors` (CODING_STANDARDS
§4, DESIGN_ADDENDUM §12); transport code translates those, by type, into an `ErrorBody`
with the matching HTTP status + stable `code` — this module only defines the wire
shape, not the exception-to-code mapping.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class ErrorBody(BaseModel):
    """The `error` object inside an `ErrorEnvelope`."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    details: dict[str, Any] | None = None
    request_id: str | None = None


class ErrorEnvelope(BaseModel):
    """Top-level error response body for REST (and the equivalent MCP tool error)."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorBody

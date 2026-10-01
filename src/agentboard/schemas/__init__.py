"""Shared pydantic v2 DTOs used across REST/MCP/HTML (ARCHITECTURE §19).

Enum members live in `agentboard.models.enums` and are reused here/by later WPs so
pydantic validation and the DB `CHECK`/native-enum constraints never drift apart
(S8). This package holds only the DTOs that are genuinely cross-cutting; feature
packages (`api/`, `mcp_server/`, `web/`) define their own request/response models for
endpoint-specific shapes.
"""

from __future__ import annotations

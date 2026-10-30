"""Strict wire schemas and detached workspace response DTOs."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator

from agents_collective.services.untrusted import peer_text

_MAX_NAME_CHARS = 80
_MAX_BRIEF_BYTES = 8192


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: StrictStr
    brief: StrictStr = ""

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("invalid workspace name")
        cleaned = peer_text(value, name=True)
        if not 1 <= len(cleaned) <= _MAX_NAME_CHARS:
            raise ValueError("invalid workspace name")
        return cleaned

    @field_validator("brief", mode="before")
    @classmethod
    def validate_brief(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("invalid workspace brief")
        cleaned = peer_text(value)
        if len(cleaned.encode("utf-8")) > _MAX_BRIEF_BYTES:
            raise ValueError("invalid workspace brief")
        return cleaned


class WorkspaceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    brief: str
    brief_version: int = Field(gt=0)
    state: Literal["active", "archived"]
    role: Literal["owner", "admin", "member", "viewer"]
    secret_scan: Literal["clean", "suspected"]
    created_at: datetime
    untrusted_fields: list[Literal["/name", "/brief"]]


class WorkspaceListItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    state: Literal["active", "archived"]
    role: Literal["owner", "admin", "member", "viewer"]
    secret_scan: Literal["clean", "suspected"]
    created_at: datetime


class WorkspacePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[WorkspaceListItem]
    next_cursor: str | None
    untrusted_fields: list[str]

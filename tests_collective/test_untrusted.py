from __future__ import annotations

import pytest
from pydantic import ValidationError

from agents_collective.api.schemas import WorkspaceCreate
from agents_collective.services.untrusted import peer_text, response_with_markers


def test_peer_text_normalizes_and_removes_controls() -> None:
    assert peer_text("  Cafe\u0301\u200b\x01\nX  ", name=True) == "Café\nX"


def test_workspace_create_enforces_normalized_bounds_and_exact_types() -> None:
    assert WorkspaceCreate.model_validate({"name": "Team"}).brief == ""
    with pytest.raises(ValidationError):
        WorkspaceCreate.model_validate({"name": "Team", "brief": None})
    with pytest.raises(ValidationError):
        WorkspaceCreate.model_validate({"name": "Team", "state": "active"})
    with pytest.raises(ValidationError):
        WorkspaceCreate.model_validate({"name": "\u200b"})


def test_markers_are_explicit() -> None:
    assert response_with_markers({"name": "peer"}) == {
        "name": "peer",
        "untrusted_fields": ["/name", "/brief"],
    }

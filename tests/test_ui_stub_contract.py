"""Stub payloads vs the real v1.1 DTOs (UI_SPEC 7.5); skips until the DTOs expose v1.1."""

from __future__ import annotations

import time
from types import ModuleType

import pytest


def _dtos() -> ModuleType:
    try:
        from agentboard.api import schemas
    except Exception as exc:
        pytest.skip(f"real DTOs not importable yet: {exc}")
    if "verification" not in schemas.StatusOut.model_fields:
        pytest.skip("v1.1 DTOs not landed")
    return schemas


def test_stub_status_matches_dto() -> None:
    schemas = _dtos()
    from tests.test_ui_stub import scenarios

    schemas.StatusOut.model_validate(scenarios.sony_history(time.time())[0])


def test_stub_queue_matches_dto() -> None:
    schemas = _dtos()
    from tests.test_ui_stub import scenarios

    q = scenarios.queue_objs(time.time())["q_sony"]
    q["latest_status"] = None
    schemas.QueueDetailOut.model_validate(q)

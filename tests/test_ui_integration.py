# ruff: noqa: PLR2004  # literal status codes are the expected values
"""Console mounted in the real app (UI_SPEC 6.4 last row); skips until wiring includes it."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentboard.config import get_settings
from agentboard.db import reset_engine_state


def _wired() -> bool:
    try:
        from agentboard import wiring
    except Exception:
        return False
    try:
        import inspect

        return "agentboard.ui" in inspect.getsource(wiring)
    except (OSError, TypeError):
        return False


@pytest.mark.skipif(
    not _wired(), reason="agentboard.wiring does not include the UI router yet (FX-5)"
)
def test_integration_headers_not_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from agentboard.app import create_app

    # Hermetic (T-119): the lifespan creates/opens the database named by DATABASE_URL, so point it
    # at a temp file instead of the default `./agentboard.db` in the working directory.
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'ui-integration.db'}")
    get_settings.cache_clear()
    reset_engine_state()
    try:
        with TestClient(create_app(), follow_redirects=False) as client:
            r = client.get("/ui/")
            assert r.status_code == 200
            assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
            assert "require-trusted-types-for 'script'" in r.headers["content-security-policy"]
            assert r.headers["cache-control"] == "no-cache"
            assert client.get("/v1/me").status_code == 401
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        reset_engine_state()
    assert (tmp_path / "ui-integration.db").exists()  # the temp database was the one used

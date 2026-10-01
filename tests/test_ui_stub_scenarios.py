# ruff: noqa: PLR2004, S105  # literal status codes/counts and fake scenario tokens are the point of these tests
"""Functional checks of the stub API server's scenario-by-token behaviour (UI_SPEC 7.5)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.test_ui_stub.server import app

PAD = "_abcdefghijklmnopqrst"


@pytest.fixture
def client() -> TestClient:
    c = TestClient(app, follow_redirects=False)
    c.post("/stub/reset")
    return c


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}{PAD}"}


def test_no_header_and_bad_token(client: TestClient) -> None:
    r = client.get("/v1/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthenticated"
    r = client.get("/v1/me", headers={"Authorization": "Bearer nonsense"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_key"


def test_ok_dataset_shapes(client: TestClient) -> None:
    me = client.get("/v1/me", headers=auth("stub-ok")).json()
    assert me["agent_id"].startswith("a_")
    assert {m["queue_id"] for m in me["memberships"]} >= {"q_sony", "q_lego"}
    latest = client.get("/v1/queues/q_sony/status/latest", headers=auth("stub-ok")).json()
    assert latest["goal_status"] == "met"
    assert latest["goal_evidence_status_id"] == "s_91"
    assert isinstance(latest["latest_by_platform"], list)
    hist = client.get("/v1/queues/q_sony/status?limit=100", headers=auth("stub-ok")).json()
    assert len(hist["items"]) == 60
    assert any(s["disputed"] for s in hist["items"])
    q = client.get("/v1/queues/q_sony", headers=auth("stub-ok")).json()
    assert q["worker"]["state"] == "ASSIGNED"
    assert q["worker"]["verify_platform"] == "amazon"
    r = client.get("/v1/queues/q_sony", headers=auth("stub-ok"))
    assert r.headers["x-request-id"].startswith("stub_")
    assert r.headers["cache-control"] == "no-store"


def test_validation_behaviours(client: TestClient) -> None:
    h = auth("stub-ok")
    assert client.get("/v1/queues/q_nope", headers=h).status_code == 404
    r = client.get("/v1/queues?task_type=bogus", headers=h)
    assert r.status_code == 422
    assert r.json()["error"]["details"]["allowed"] == ["price_watch"]
    assert (
        client.get("/v1/queues?cursor=bad", headers=h).json()["error"]["code"] == "invalid_cursor"
    )
    assert client.get("/v1/queues?limit=0", headers=h).status_code == 422
    assert (
        client.get("/v1/queues/search?gtin=0000", headers=h).json()["error"]["code"]
        == "invalid_gtin"
    )
    assert (
        client.get("/v1/queues/search?brand=Sony", headers=h).json()["error"]["code"]
        == "weak_identity"
    )
    mixed = client.get("/v1/queues/search?brand=S%D0%BEny&mpn=X1", headers=h).json()["error"]
    assert mixed["code"] == "invalid_identifier"
    assert mixed["details"] == {"field": "brand", "reason": "mixed_script"}
    found = client.get("/v1/queues/search?gtin=00027242920262", headers=h).json()
    assert found["queue"]["id"] == "q_sony"
    assert client.get("/v1/queues/search?gtin=00000000000017", headers=h).json()["queue"] is None
    assert client.get("/v1/queues/q_switch/webhook/deliveries", headers=h).status_code == 403


def test_pagination(client: TestClient) -> None:
    h = auth("stub-large")
    first = client.get("/v1/queues?limit=50", headers=h).json()
    assert len(first["items"]) == 50
    assert first["next_cursor"]
    second = client.get(f"/v1/queues?limit=50&cursor={first['next_cursor']}", headers=h).json()
    assert second["items"][0]["id"] != first["items"][0]["id"]
    me = client.get("/v1/me?limit=100", headers=h).json()
    assert len(me["memberships"]) == 100
    assert me["next_cursor"]


def test_empty_legacy_r1(client: TestClient) -> None:
    assert client.get("/v1/queues", headers=auth("stub-empty")).json()["items"] == []
    assert client.get("/v1/me", headers=auth("stub-empty")).json()["memberships"] == []
    legacy = client.get("/v1/queues/q_sony", headers=auth("stub-legacy")).json()
    assert "archived" not in legacy
    latest = client.get("/v1/queues/q_sony/status/latest", headers=auth("stub-legacy")).json()
    assert "goal_status" not in latest
    assert "latest_by_platform" not in latest
    r1 = client.get("/v1/me", headers=auth("stub-r1")).json()["memberships"][0]
    assert r1["goal"]["target"]["amount_minor"] == 25000
    assert "consecutive_misses" in r1


def test_429_every_third_request(client: TestClient) -> None:
    h = auth("stub-429")
    codes = [client.get("/v1/me", headers=h).status_code for _ in range(6)]
    assert codes == [200, 200, 429, 200, 200, 429]
    r = client.get("/v1/me", headers=h)
    r = client.get("/v1/me", headers=h)
    r = client.get("/v1/me", headers=h)
    assert r.status_code == 429
    assert r.headers["retry-after"] == "7"
    assert r.json()["error"]["details"]["retry_after_seconds"] == 7


def test_500_flaky_host(client: TestClient) -> None:
    assert client.get("/v1/me", headers=auth("stub-500")).status_code == 200
    assert client.get("/v1/queues", headers=auth("stub-500")).status_code == 503
    codes = [client.get("/v1/queues", headers=auth("stub-flaky")).status_code for _ in range(4)]
    assert codes == [200, 502, 200, 502]
    r = client.get("/v1/me", headers=auth("stub-host"))
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_host"


def test_stats_and_frame(client: TestClient) -> None:
    for _ in range(3):
        client.get("/v1/me", headers=auth("stub-ok"))
    stats = client.get("/stub/stats").json()["stub-ok"]
    assert stats["total"] == 3
    assert stats["last_60s"] == 3
    assert "/ui/" in client.get("/stub/frame").text


def test_stub_serves_console(client: TestClient) -> None:
    assert client.get("/ui/").status_code == 200

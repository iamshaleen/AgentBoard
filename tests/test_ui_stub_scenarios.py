# ruff: noqa: PLR2004, S105, S106, S107, E501  # literal status codes/counts and fake scenario tokens are the point of these tests
"""Functional checks of the stub API server's scenario-by-token behaviour (UI_SPEC 7.5)."""

from __future__ import annotations

from typing import Any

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
    assert 'src="/"' in client.get("/stub/frame").text


def test_stub_serves_console(client: TestClient) -> None:
    assert client.get("/").status_code == 200


# ---------------------------------------------------------------------------------------------
# UI_SPEC 10.9: stub-account and stub-consensus
# ---------------------------------------------------------------------------------------------
PASSWORD = "correct horse battery"
SESSION = "stub-account_session_0123456789"


def login(client: TestClient, email: str = "ok@example.test", password: str = PASSWORD) -> Any:
    return client.post("/v1/auth/login", json={"email": email, "password": password})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_account_login_outcomes(client: TestClient) -> None:
    ok = login(client)
    assert ok.status_code == 200
    body = ok.json()
    assert body["session"]["token"] == SESSION
    assert body["email"] == "ok@example.test"
    wrong = login(client, password="wrong")
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "invalid_credentials"
    limited = login(client, "ratelimit@example.test")
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "7"
    assert limited.json()["error"]["details"]["retry_after_seconds"] == 7
    assert client.post("/v1/auth/login", json={"email": 5}).status_code == 422


def test_account_signup_outcomes(client: TestClient) -> None:
    def signup(email: str, password: str = "a very long passphrase", key: bool = True) -> Any:
        return client.post(
            "/v1/auth/signup", json={"email": email, "password": password, "create_api_key": key}
        )

    assert signup("taken@example.test").status_code == 409
    assert signup("taken@example.test").json()["error"]["code"] == "email_taken"
    assert signup("bad").json()["error"]["code"] == "invalid_email"
    weak = signup("w@example.test", "short")
    assert (weak.status_code, weak.json()["error"]["details"]) == (422, {"reason": "too_short"})
    assert signup("x@example.test", "y" * 129).json()["error"]["details"] == {"reason": "too_long"}
    same = signup("same.same@example.test", "same.same@example.test")
    assert same.json()["error"]["details"] == {"reason": "equals_email"}
    assert signup("closed@example.test").status_code == 403
    assert signup("busy@example.test").status_code == 429
    created = signup("new@example.test")
    assert created.status_code == 201
    assert created.headers["cache-control"] == "no-store"
    out = created.json()
    assert out["api_key"]["api_key"].startswith("ab_stubKEY1_")
    assert out["session"]["token"].startswith("stub-account_session_")
    assert signup("nokey.new@example.test", key=False).json()["api_key"] is None


def test_account_session_serves_ok_data_and_user_level_me(client: TestClient) -> None:
    login(client)
    me = client.get("/v1/me", headers=bearer(SESSION)).json()
    assert me["agent"] is None
    assert me["agent_id"] is None
    assert me["email"] == "ok@example.test"
    assert {a["name"] for a in me["agents"]} == {"default", "laptop"}
    held = {m["queue_id"]: (m["holder_agent_name"], m["held_by_me"]) for m in me["memberships"]}
    assert held["q_lego"] == ("laptop", False)
    q = client.get("/v1/queues/q_sony", headers=bearer(SESSION)).json()
    assert q["worker"]["state"] == "ASSIGNED"
    key_me = client.get("/v1/me", headers=bearer("stub-account_key_0123456789abcdef")).json()
    assert key_me["agent"] == {"agent_id": "a_0b7d9c2e4f11", "name": "default"}
    assert {m["queue_id"]: m["held_by_me"] for m in key_me["memberships"]}["q_lego"] is False
    assert (
        client.get("/v1/me", headers=bearer("stub-account_session_dead00000000")).status_code == 401
    )


def test_account_key_create_reveal_rotate_password(client: TestClient) -> None:
    login(client)
    h = bearer(SESSION)
    acct = client.get("/v1/account", headers=h).json()
    assert acct["key"]["viewable"] is True
    assert acct["session"]["created_at"]
    assert acct["sessions_active"] == 1
    assert client.post("/v1/account/key", json={"password": "no"}, headers=h).status_code == 401
    shown = client.post("/v1/account/key/reveal", json={"password": PASSWORD}, headers=h)
    assert shown.status_code == 200
    assert shown.headers["cache-control"] == "no-store"
    key = shown.json()["api_key"]
    assert key.startswith("ab_stubKEY1_")
    after = client.get("/v1/account", headers=h).json()["key"]
    assert after["revealed_at"] != acct["key"]["revealed_at"]
    new = client.post("/v1/account/key", json={"password": PASSWORD}, headers=h).json()
    assert new["api_key"].startswith("ab_stubKEY2_")
    assert new["api_key"] != key
    assert client.get("/v1/account", headers=h).json()["key"]["rotated_at"]
    changed = client.post(
        "/v1/account/password",
        json={"current_password": PASSWORD, "new_password": "another long passphrase"},
        headers=h,
    )
    assert changed.json() == {"ok": True}
    assert login(client).status_code == 401
    assert login(client, password="another long passphrase").status_code == 200


def test_account_nokey_user_and_key_kind_restrictions(client: TestClient) -> None:
    token = login(client, "nokey@example.test").json()["session"]["token"]
    acct = client.get("/v1/account", headers=bearer(token)).json()
    assert acct["key"]["viewable"] is False
    r = client.post("/v1/account/key/reveal", json={"password": PASSWORD}, headers=bearer(token))
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "key_not_viewable"
    assert r.json()["error"]["details"] == {"reason": "not_stored"}
    key_kind = bearer("stub-account_key_0123456789abcdef")
    assert client.get("/v1/account", headers=key_kind).json()["session"] is None
    r = client.post("/v1/account/key", json={"password": PASSWORD}, headers=key_kind)
    assert (r.status_code, r.json()["error"]["code"]) == (403, "session_required")
    assert client.get("/v1/account", headers=auth("stub-ok")).status_code == 404


def test_account_buckets_and_logout(client: TestClient) -> None:
    login(client)
    h = bearer(SESSION)
    for _ in range(4):
        assert (
            client.post("/v1/account/key/reveal", json={"password": "bad"}, headers=h).status_code
            == 401
        )
    limited = client.post("/v1/account/key/reveal", json={"password": PASSWORD}, headers=h)
    assert limited.status_code == 429
    assert limited.json()["error"]["details"]["bucket"] == "password_reentry"
    assert limited.headers["retry-after"] == "7"
    assert client.post("/v1/auth/logout", json={"all": True}, headers=h).json() == {"ok": True}
    assert client.get("/v1/account", headers=h).status_code == 401
    assert (
        client.post(
            "/v1/auth/logout", json={}, headers=bearer("stub-account_key_0123456789ab")
        ).status_code
        == 403
    )


def test_account_stats_record_posts(client: TestClient) -> None:
    login(client)
    routes = client.get("/stub/stats").json()["stub-account"]["routes"]
    assert routes["POST /v1/auth/login"] == 1


CONS = "stub-consensus"


def test_consensus_queue_detail_states(client: TestClient) -> None:
    h = auth(CONS)
    states = {}
    for qid in ("q_sony", "q_pnext", "q_pclosed", "q_new", "q_lego", "q_exp", "q_unk"):
        detail = client.get(f"/v1/queues/{qid}", headers=h).json()
        r = detail["consensus_round"]
        states[qid] = (r["state"], r["active"], r["current_evaluator"] is not None)
        assert [v["position"] for v in r["votes"]] == sorted(v["position"] for v in r["votes"])
        assert r["round_ends_at"]
        assert r["votes_until"]
        assert detail["worker"]["next_assignee"] is not None or qid in (
            "q_new",
            "q_lego",
            "q_exp",
            "q_unk",
        )
    assert states["q_sony"] == ("pending", True, True)
    assert states["q_pnext"] == ("pending", True, False)
    assert states["q_pclosed"] == ("pending", False, False)
    assert states["q_new"] == ("corroborated", False, False)
    assert states["q_lego"] == ("rejected", False, False)
    assert states["q_exp"] == ("expired", False, False)
    assert states["q_unk"][0] == "weird_state"
    sony = client.get("/v1/queues/q_sony", headers=h).json()
    assert sony["consensus_round"]["validators"] == 4
    assert sony["consensus_round"]["required"] == 3
    assert sony["consensus_round"]["agree"] == 1
    assert sum(v["skipped"] for v in sony["consensus_round"]["votes"]) == 1
    assert sony["consensus_round"]["current_evaluator"]["agent_name"] == "owl"
    assert sony["consensus_round"]["next_evaluator"]["agent_name"] == "kite"
    assert sony["worker"]["turn_kind"] == "verification"
    assert sony["worker"]["current_assignee_name"] == "owl"
    assert client.get("/v1/queues/q_cards", headers=h).json()["consensus_round"] is None
    assert client.get("/v1/queues/q_switch", headers=h).json()["consensus_round"] is None


def test_consensus_lists_have_names_but_never_rounds(client: TestClient) -> None:
    items = client.get("/v1/queues?limit=100", headers=auth(CONS)).json()["items"]
    by_id = {q["id"]: q for q in items}
    assert {"q_sony", "q_pnext", "q_pclosed", "q_exp", "q_unk", "q_cards"} <= set(by_id)
    assert all("consensus_round" not in q for q in items)
    assert all("next_assignee" not in q["worker"] for q in items)
    assert by_id["q_sony"]["worker"]["turn_kind"] == "verification"
    assert by_id["q_cards"]["worker"]["turn_kind"] == "regular"
    assert by_id["q_sony"]["worker"]["current_assignee_name"] == "owl"


def test_consensus_status_cards_cover_every_state_and_goal_rejected(client: TestClient) -> None:
    h = auth(CONS)
    cards = client.get("/v1/queues/q_cards/status/latest", headers=h).json()["latest_by_platform"]
    seen = {
        (c["consensus"]["state"], c["consensus"]["decided_by"], c["consensus"]["root_disputed"])
        for c in cards
    }
    assert ("rejected", None, False) in seen
    assert ("corroborated", "inheritance", False) in seen
    assert ("corroborated", "attestation", True) in seen
    assert ("corroborated", "quorum", False) in seen
    assert {c["consensus"]["state"] for c in cards} >= {"pending", "expired", "no_validators"}
    assert any(c["verification"] == "rejected" for c in cards)
    lego = client.get("/v1/queues/q_lego/status/latest", headers=h).json()
    assert (lego["goal_status"], lego["goal_evidence_status_id"]) == ("rejected", "s_l1")
    sony = client.get("/v1/queues/q_sony/status/latest", headers=h).json()
    assert sony["goal_status"] == "unverified"
    assert sony["latest_by_platform"][0]["consensus"]["state"] == "pending"
    exp = client.get("/v1/queues/q_exp/status/latest", headers=h).json()
    assert exp["latest_by_platform"][0]["consensus"]["state"] == "expired"
    hist = client.get("/v1/queues/q_sony/status?limit=100", headers=h).json()["items"]
    assert hist[0]["id"] == "s_91"
    assert len(hist) > 3


def test_consensus_me_has_holders_names_and_real_goal_types(client: TestClient) -> None:
    me = client.get("/v1/me", headers=auth(CONS)).json()
    assert me["agent"]["name"] == "operator-bot"
    held = {m["queue_id"]: m for m in me["memberships"]}
    assert held["q_lego"]["holder_agent_name"] == "laptop"
    assert held["q_lego"]["held_by_me"] is False
    assert held["q_sony"]["goal"]["target"]["amount"] == "250.00"
    assert {m["goal_type"] for m in me["memberships"]} <= {
        "price_at_or_below",
        "any_promo",
        "in_stock",
        "watch_only",
    }
    assert held["q_exp"]["worker"]["is_my_turn"] is True


def test_hostile_scenario_carries_hostile_round_names(client: TestClient) -> None:
    q = client.get("/v1/queues/q_sony", headers=auth("stub-hostile")).json()
    names = [q["consensus_round"]["proposer"]["agent_name"], q["worker"]["current_assignee_name"]]
    names += [v["agent_name"] for v in q["consensus_round"]["votes"]]
    assert any("<script>" in n for n in names)
    assert any("\u202e" in n for n in names)
    # unaffected neighbours keep their v1.1 shapes
    assert (
        "consensus_round"
        not in client.get("/v1/queues/q_switch", headers=auth("stub-hostile")).json()
    )

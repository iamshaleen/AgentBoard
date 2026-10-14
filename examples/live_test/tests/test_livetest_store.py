"""T-196/T-206: the live-test store (pages, operator auth and hardening, change log, run control,
schedule replay, page weight)."""
# ruff: noqa: PLR2004, S105  # literal status codes/prices are the expected values; fake token

from __future__ import annotations

import asyncio
import json
import os
import stat
import subprocess
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from html import escape as html_escape
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from examples.live_test import profile
from examples.live_test.harness.llm import parse_store_page
from examples.live_test.store.app import StoreConfig, create_app
from examples.live_test.store.catalog import BLURBS, PRODUCTS, PRODUCTS_BY_SLUG
from examples.live_test.store.cli import main as cli_main
from examples.live_test.store.operator_auth import (
    MIN_TOKEN_LENGTH,
    TokenFileError,
    is_loopback_host,
    is_loopback_host_header,
    load_or_create_token,
)
from examples.live_test.store.pages import PageBuilder
from examples.live_test.store.schedule import (
    ScheduleEntry,
    ScheduleError,
    load_schedule,
    run_schedule,
)
from examples.live_test.store.state import ProductState, StoreState

TOKEN = "test-operator-token-0123456789-abcdefgh"  # 41 characters >= MIN_TOKEN_LENGTH
AUTH = {"Authorization": f"Bearer {TOKEN}"}
KETTLE = "aurora-kettle"
LAMP = "nimbus-lamp"
BASE = "http://127.0.0.1:8100"  # the Host the operator routes accept
SCHEDULES = Path(__file__).resolve().parents[1] / "schedules"


@pytest.fixture(autouse=True)
def _restore_umask() -> Iterator[None]:
    """`cli.main` sets a private umask for the whole process; do not leak it into other tests."""
    previous = os.umask(0o022)
    os.umask(previous)
    yield
    os.umask(previous)


class FakeClock:
    """A wall clock that advances one second per reading, so log timestamps are ordered."""

    def __init__(self) -> None:
        self._now = datetime(2026, 10, 7, 12, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self._now += timedelta(seconds=1)
        return self._now


def read_log(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def change_log(tmp_path: Path) -> Path:
    return tmp_path / "changes.jsonl"


def make_config(change_log: Path, **overrides: object) -> StoreConfig:
    values: dict[str, object] = {
        "operator_token": TOKEN,
        "change_log": change_log,
        "page_weight_kb": 0,
    }
    values.update(overrides)
    return StoreConfig(**values)  # type: ignore[arg-type]


@pytest.fixture
def client(change_log: Path) -> Iterator[TestClient]:
    app = create_app(make_config(change_log), clock=FakeClock())
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 50000)) as test_client:
        yield test_client


@pytest.fixture
def remote_client(change_log: Path) -> Iterator[TestClient]:
    app = create_app(make_config(change_log), clock=FakeClock())
    with TestClient(app, base_url=BASE, client=("203.0.113.7", 50000)) as test_client:
        yield test_client


# -- catalogue ----------------------------------------------------------------------------


def test_catalog_has_the_two_contract_products() -> None:
    assert [product.slug for product in PRODUCTS] == [KETTLE, LAMP]
    for product in PRODUCTS:
        assert product.currency == "USD"
        assert product.target_price_minor < product.initial_price_minor
        assert product.initial_stock > 0
    assert set(PRODUCTS_BY_SLUG) == {KETTLE, LAMP}


# -- pages --------------------------------------------------------------------------------


def test_json_view_has_the_contract_shape(client: TestClient) -> None:
    response = client.get(f"/products/{KETTLE}.json")
    assert response.status_code == 200
    body = response.json()
    product = PRODUCTS_BY_SLUG[KETTLE]
    assert set(body) == {
        "slug",
        "name",
        "currency",
        "price_minor",
        "stock_count",
        "in_stock",
        "updated_at",
    }
    assert body["slug"] == KETTLE
    assert body["name"] == product.name
    assert body["currency"] == "USD"
    assert body["price_minor"] == product.initial_price_minor
    assert body["stock_count"] == product.initial_stock
    assert body["in_stock"] is True
    assert datetime.fromisoformat(body["updated_at"]).tzinfo is not None


def test_html_page_shows_price_and_stock_as_text(client: TestClient) -> None:
    response = client.get(f"/products/{KETTLE}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    assert "Aurora Smart Kettle" in html
    assert "$89.99" in html
    assert 'data-price-minor="8999"' in html
    assert "In stock (12 available)" in html


def test_pages_reflect_updates_and_out_of_stock(client: TestClient) -> None:
    update = client.post(
        f"/operator/products/{LAMP}", json={"price_minor": 4200, "stock_count": 0}, headers=AUTH
    )
    assert update.status_code == 200
    html = client.get(f"/products/{LAMP}").text
    assert "$42.00" in html
    assert "Out of stock" in html
    assert 'data-in-stock="false"' in html
    body = client.get(f"/products/{LAMP}.json").json()
    assert body["price_minor"] == 4200
    assert body["in_stock"] is False


def test_unknown_product_is_404(client: TestClient) -> None:
    assert client.get("/products/nope").status_code == 404
    assert client.get("/products/nope.json").status_code == 404


def test_product_pages_are_public_and_uncached(remote_client: TestClient) -> None:
    for path in (f"/products/{KETTLE}", f"/products/{KETTLE}.json"):
        response = remote_client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"


# -- operator -----------------------------------------------------------------------------


def test_operator_update_with_good_token(client: TestClient) -> None:
    response = client.post(f"/operator/products/{KETTLE}", json={"price_minor": 6500}, headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    assert body["price_minor"] == 6500
    assert body["stock_count"] == PRODUCTS_BY_SLUG[KETTLE].initial_stock  # untouched
    response = client.post(f"/operator/products/{KETTLE}", json={"stock_count": 3}, headers=AUTH)
    assert response.json()["price_minor"] == 6500
    assert response.json()["stock_count"] == 3
    assert client.get(f"/products/{KETTLE}.json").json()["stock_count"] == 3


def test_operator_missing_token_is_401(client: TestClient, change_log: Path) -> None:
    response = client.post(f"/operator/products/{KETTLE}", json={"price_minor": 1})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 8999
    assert len(read_log(change_log)) == len(PRODUCTS)  # only the init lines


@pytest.mark.parametrize(
    "header",
    ["Bearer wrong", "Bearer ", "Basic " + TOKEN, TOKEN, f"Bearer {TOKEN}x"],
)
def test_operator_wrong_token_is_401(client: TestClient, header: str) -> None:
    response = client.post(
        f"/operator/products/{KETTLE}",
        json={"price_minor": 1},
        headers={"Authorization": header},
    )
    assert response.status_code == 401
    assert TOKEN not in response.text


def test_operator_non_loopback_is_403_even_with_good_token(remote_client: TestClient) -> None:
    response = remote_client.post(
        f"/operator/products/{KETTLE}", json={"price_minor": 1}, headers=AUTH
    )
    assert response.status_code == 403
    assert remote_client.get("/operator").status_code == 403
    assert remote_client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 8999


def test_operator_page_is_a_plain_text_pointer_to_the_json_api(client: TestClient) -> None:
    response = client.get("/operator", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "/operator/products/{slug}" in response.text
    assert "/operator/run/start" in response.text
    assert "<form" not in response.text
    assert TOKEN not in response.text
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert "content-security-policy" not in response.headers  # no HTML, no script, no nonce


def test_operator_page_needs_the_token(client: TestClient) -> None:
    """SEC-LT-9: GET /operator is not an open state page."""
    assert client.get("/operator").status_code == 401
    assert client.get("/operator", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_operator_json_responses_have_hardening_headers(client: TestClient) -> None:
    response = client.post(f"/operator/products/{KETTLE}", json={"price_minor": 6500}, headers=AUTH)
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    "host",
    ["evil.example", "127.0.0.1.evil.example", "localhost.evil.example", "10.0.0.5:8100", ""],
)
def test_operator_refuses_a_non_loopback_host_header(
    change_log: Path, host: str, caplog: pytest.LogCaptureFixture
) -> None:
    """DNS-rebinding guard: even a loopback client with the right token is refused."""
    app = create_app(make_config(change_log), clock=FakeClock())
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:
        headers = {**AUTH, "Host": host}
        for method, path in (
            ("GET", "/operator"),
            ("POST", f"/operator/products/{KETTLE}"),
            ("POST", "/operator/run/start"),
        ):
            response = test_client.request(method, path, headers=headers, json={"price_minor": 1})
            assert response.status_code == 403, (method, path, host)
        assert test_client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 8999
    assert TOKEN not in caplog.text


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "127.0.0.1:8100", "localhost", "LOCALHOST:8100", "[::1]", "[::1]:8100"]
)
def test_loopback_host_headers_are_accepted(host: str) -> None:
    assert is_loopback_host_header(host)


@pytest.mark.parametrize("host", [None, "", "example.com", "testserver", "0.0.0.0", "[::2]:80"])  # noqa: S104
def test_other_host_headers_are_refused(host: str | None) -> None:
    assert not is_loopback_host_header(host)


def test_operator_validation(client: TestClient) -> None:
    url = f"/operator/products/{KETTLE}"
    assert client.post(url, json={}, headers=AUTH).status_code == 422
    assert client.post(url, json={"price_minor": -1}, headers=AUTH).status_code == 422
    assert client.post(url, json={"price_minor": "12"}, headers=AUTH).status_code == 422
    assert client.post(url, json={"colour": "red"}, headers=AUTH).status_code == 422
    assert client.post(url, content=b"not json", headers=AUTH).status_code == 422
    assert client.post(url, content=b"x" * 5000, headers=AUTH).status_code == 413
    assert (
        client.post("/operator/products/nope", json={"price_minor": 1}, headers=AUTH).status_code
        == 404
    )
    assert client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 8999


def test_body_cap_is_enforced_on_content_length_before_reading(client: TestClient) -> None:
    """A declared oversized body is refused without consuming the stream (SEC-LT-9)."""
    seen = 0

    def body() -> Iterator[bytes]:
        nonlocal seen
        for _ in range(64):
            seen += 1024
            yield b"x" * 1024

    # httpx sends a generator with chunked transfer encoding (no Content-Length): the streaming
    # cap must stop it after the limit, not after the 64 KiB.
    response = client.post(f"/operator/products/{KETTLE}", content=body(), headers=AUTH)
    assert response.status_code == 413
    assert seen <= 64 * 1024
    declared = client.post(
        f"/operator/products/{KETTLE}",
        content=b"{}",
        headers={**AUTH, "Content-Length": "999999"},
    )
    assert declared.status_code in (400, 413)  # h11 may reject the mismatch first


def test_run_start_body_cap_and_bad_content_length(client: TestClient) -> None:
    assert client.post("/operator/run/start", content=b"x" * 5000, headers=AUTH).status_code == 413
    # exactly at the cap is still read (and then rejected as invalid JSON, not as too large)
    at_cap = client.post("/operator/run/start", content=b" " * 4096, headers=AUTH)
    assert at_cap.status_code == 200  # whitespace only = an empty body


def test_loopback_detection() -> None:
    assert is_loopback_host("127.0.0.1")
    assert is_loopback_host("::1")
    assert is_loopback_host("::ffff:127.0.0.1")
    assert not is_loopback_host("10.0.0.5")
    assert not is_loopback_host("::ffff:10.0.0.5")
    assert not is_loopback_host("testclient")
    assert not is_loopback_host(None)


# -- operator token file --------------------------------------------------------------------


def test_token_file_is_created_0600_and_reused(tmp_path: Path) -> None:
    path = tmp_path / "secrets" / "operator.token"
    token = load_or_create_token(path)
    assert len(token) >= 32
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert load_or_create_token(path) == token


def test_token_file_errors(tmp_path: Path) -> None:
    empty = tmp_path / "empty.token"
    empty.write_text("\n")
    empty.chmod(0o600)
    with pytest.raises(TokenFileError):
        load_or_create_token(empty)
    with pytest.raises(TokenFileError):
        load_or_create_token(tmp_path)  # a directory


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o660, 0o666, 0o670])
def test_token_file_with_group_or_world_access_is_refused(tmp_path: Path, mode: int) -> None:
    path = tmp_path / "operator.token"
    path.write_text("x" * 40 + "\n")
    path.chmod(mode)
    with pytest.raises(TokenFileError, match="chmod 600") as excinfo:
        load_or_create_token(path)
    assert "x" * 40 not in str(excinfo.value)


def test_short_token_is_refused_long_enough_is_accepted(tmp_path: Path) -> None:
    short = tmp_path / "short.token"
    short.write_text("a" * (MIN_TOKEN_LENGTH - 1) + "\n")
    short.chmod(0o600)
    with pytest.raises(TokenFileError, match="shorter than 32"):
        load_or_create_token(short)
    ok = tmp_path / "ok.token"
    ok.write_text("a" * MIN_TOKEN_LENGTH + "\n")
    ok.chmod(0o600)
    assert load_or_create_token(ok) == "a" * MIN_TOKEN_LENGTH
    assert MIN_TOKEN_LENGTH == 32


def test_cli_refuses_a_loose_or_short_token_file(tmp_path: Path) -> None:
    for name, text, mode in (("loose", "t" * 40, 0o644), ("short", "tiny", 0o600)):
        token_file = tmp_path / name
        token_file.write_text(text + "\n")
        token_file.chmod(mode)
        with pytest.raises(SystemExit) as excinfo:
            cli_main(
                [
                    "--operator-token-file",
                    str(token_file),
                    "--change-log",
                    str(tmp_path / "c.jsonl"),
                ]
            )
        assert excinfo.value.code == 2
    assert not (tmp_path / "c.jsonl").exists()


def test_cli_sets_a_private_umask(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    previous = os.umask(0o022)
    try:
        monkeypatch.setattr("examples.live_test.store.cli.uvicorn.run", lambda *a, **k: None)
        token_file = tmp_path / "t" / "operator.token"
        cli_main(
            ["--operator-token-file", str(token_file), "--change-log", str(tmp_path / "c.jsonl")]
        )
        assert stat.S_IMODE(token_file.stat().st_mode) == 0o600
        assert stat.S_IMODE((tmp_path / "c.jsonl").stat().st_mode) == 0o600
        assert os.umask(0o022) == 0o077
    finally:
        os.umask(previous)


def test_token_never_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    path = tmp_path / "operator.token"
    token = load_or_create_token(path)
    app = create_app(make_config(tmp_path / "c.jsonl", operator_token=token))
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:
        test_client.post(
            f"/operator/products/{KETTLE}",
            json={"price_minor": 5},
            headers={"Authorization": f"Bearer {token}"},
        )
        test_client.post(
            f"/operator/products/{KETTLE}",
            json={"price_minor": 6},
            headers={"Authorization": "Bearer bad"},
        )
    assert token not in caplog.text
    assert "Bearer bad" not in caplog.text


def test_cli_rejects_non_loopback_host(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli_main(
            [
                "--host",
                "0.0.0.0",  # noqa: S104 - the test asserts this is refused
                "--operator-token-file",
                str(tmp_path / "t"),
                "--change-log",
                str(tmp_path / "c"),
            ]
        )
    assert excinfo.value.code == 2
    assert not (tmp_path / "t").exists()


# -- change log -----------------------------------------------------------------------------


def test_change_log_has_init_lines_then_one_line_per_change(
    client: TestClient, change_log: Path
) -> None:
    lines = read_log(change_log)
    assert [(line["slug"], line["source"]) for line in lines] == [
        (KETTLE, "init"),
        (LAMP, "init"),
    ]
    assert lines[0]["price_minor"] == 8999
    assert lines[0]["stock_count"] == 12
    assert lines[0]["in_stock"] is True

    client.post(f"/operator/products/{KETTLE}", json={"price_minor": 6999}, headers=AUTH)
    client.post(f"/operator/products/{LAMP}", json={"stock_count": 0}, headers=AUTH)
    lines = read_log(change_log)
    assert len(lines) == 4
    assert lines[2] == {
        "ts": lines[2]["ts"],
        "slug": KETTLE,
        "price_minor": 6999,
        "stock_count": 12,
        "in_stock": True,
        "source": "operator",
    }
    assert lines[3]["slug"] == LAMP
    assert lines[3]["in_stock"] is False
    assert lines[3]["source"] == "operator"
    stamps = [datetime.fromisoformat(str(line["ts"])) for line in lines]
    assert all(stamp.tzinfo is not None for stamp in stamps)
    assert stamps == sorted(stamps)
    # The JSON view's updated_at is the logged change time.
    assert client.get(f"/products/{KETTLE}.json").json()["updated_at"] == lines[2]["ts"]


def test_no_op_update_is_not_logged(client: TestClient, change_log: Path) -> None:
    response = client.post(f"/operator/products/{KETTLE}", json={"price_minor": 8999}, headers=AUTH)
    assert response.status_code == 200
    assert len(read_log(change_log)) == len(PRODUCTS)


# -- schedule -------------------------------------------------------------------------------


def write_schedule(path: Path, entries: list[dict[str, object]]) -> Path:
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def test_load_schedule_sorts_and_validates(tmp_path: Path) -> None:
    path = write_schedule(
        tmp_path / "s.json",
        [
            {"at_seconds": 30, "slug": LAMP, "stock_count": 0},
            {"at_seconds": 5, "slug": KETTLE, "price_minor": 7000, "stock_count": 2},
        ],
    )
    entries = load_schedule(path, {KETTLE, LAMP})
    assert [entry.at_seconds for entry in entries] == [5, 30]
    assert entries[0].price_minor == 7000


@pytest.mark.parametrize(
    "entries",
    [
        {"at_seconds": 1},  # not a list
        [{"at_seconds": 1, "slug": KETTLE}],  # no change
        [{"at_seconds": -1, "slug": KETTLE, "price_minor": 1}],
        [{"at_seconds": 1, "slug": "nope", "price_minor": 1}],
        [{"at_seconds": 1, "slug": KETTLE, "price_minor": 1, "extra": 1}],
    ],
)
def test_load_schedule_rejects_bad_files(tmp_path: Path, entries: object) -> None:
    path = tmp_path / "s.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    with pytest.raises(ScheduleError):
        load_schedule(path, {KETTLE, LAMP})
    with pytest.raises(ScheduleError):
        load_schedule(tmp_path / "missing.json", {KETTLE, LAMP})


async def test_run_schedule_replays_in_order_without_real_waiting(change_log: Path) -> None:
    state = StoreState(PRODUCTS, change_log, clock=FakeClock())
    now = [1000.0]
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    entries = [
        ScheduleEntry(at_seconds=120, slug=LAMP, stock_count=0),
        ScheduleEntry(at_seconds=60, slug=KETTLE, price_minor=6500),
        ScheduleEntry(at_seconds=60, slug=KETTLE, stock_count=1),
    ]
    started = time.monotonic()
    await run_schedule(state, entries, clock=lambda: now[0], sleep=fake_sleep)
    assert time.monotonic() - started < 0.5
    assert slept == [60, 60]  # t+60 (both kettle entries), then t+120
    assert state.get(KETTLE).price_minor == 6500
    assert state.get(KETTLE).stock_count == 1
    assert state.get(LAMP).in_stock is False
    lines = read_log(change_log)
    assert [line["source"] for line in lines] == [
        "init",
        "init",
        "schedule",
        "schedule",
        "schedule",
    ]
    assert [line["slug"] for line in lines[2:]] == [KETTLE, KETTLE, LAMP]


async def test_run_schedule_applies_late_entries_immediately(change_log: Path) -> None:
    state = StoreState(PRODUCTS, change_log, clock=FakeClock())
    ticks = iter([0.0, 500.0, 500.0])
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    await run_schedule(
        state,
        [ScheduleEntry(at_seconds=10, slug=KETTLE, price_minor=1)],
        clock=lambda: next(ticks),
        sleep=fake_sleep,
    )
    assert slept == []
    assert state.get(KETTLE).price_minor == 1


class ManualClock:
    """A schedule clock the test moves by hand; `sleep` records and advances it."""

    def __init__(self) -> None:
        self.now = 5000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def scheduled_app(change_log: Path, entries: list[ScheduleEntry], manual: ManualClock) -> object:
    config = make_config(change_log, schedule=entries)
    return create_app(config, clock=FakeClock(), schedule_clock=manual, schedule_sleep=manual.sleep)


def wait_for(predicate: object, timeout: float = 2.0) -> bool:
    assert callable(predicate)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_schedule_is_idle_until_run_start(change_log: Path) -> None:
    manual = ManualClock()
    entries = [ScheduleEntry(at_seconds=0, slug=KETTLE, price_minor=6000)]
    app = scheduled_app(change_log, entries, manual)
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:  # type: ignore[arg-type]
        time.sleep(0.3)  # the app is up, the old code would have replayed by now
        assert test_client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 8999
        assert manual.slept == []
        assert [line["source"] for line in read_log(change_log)] == ["init", "init"]

        response = test_client.post("/operator/run/start", headers=AUTH)
        assert response.status_code == 200
        assert wait_for(
            lambda: test_client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 6000
        )
    assert read_log(change_log)[-1]["source"] == "schedule"


def test_run_start_response_resets_state_and_logs_marker_and_resets(change_log: Path) -> None:
    app = create_app(make_config(change_log), clock=FakeClock())
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:
        test_client.post(
            f"/operator/products/{KETTLE}",
            json={"price_minor": 100, "stock_count": 0},
            headers=AUTH,
        )
        test_client.post(f"/operator/products/{LAMP}", json={"stock_count": 9}, headers=AUTH)
        response = test_client.post("/operator/run/start", headers=AUTH)
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"run_id", "started_at"}
        assert body["run_id"]
        started = datetime.fromisoformat(body["started_at"])
        assert started.tzinfo is not None
        for product in PRODUCTS:
            now = test_client.get(f"/products/{product.slug}.json").json()
            assert now["price_minor"] == product.initial_price_minor
            assert now["stock_count"] == product.initial_stock
    lines = read_log(change_log)
    assert [line["source"] for line in lines] == [
        "init",
        "init",
        "operator",
        "operator",
        "run_start",
        "reset",
        "reset",
    ]
    marker = lines[4]
    assert marker == {"ts": body["started_at"], "source": "run_start", "run_id": body["run_id"]}
    resets = lines[5:]
    assert [line["slug"] for line in resets] == [KETTLE, LAMP]
    assert resets[0]["price_minor"] == 8999
    assert resets[0]["stock_count"] == 12
    assert resets[0]["in_stock"] is True
    assert resets[0]["ts"] == marker["ts"]


def test_run_start_accepts_a_caller_run_id_and_rejects_junk(change_log: Path) -> None:
    app = create_app(make_config(change_log), clock=FakeClock())
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:
        ok = test_client.post("/operator/run/start", json={"run_id": "smoke-1"}, headers=AUTH)
        assert ok.json()["run_id"] == "smoke-1"
        assert test_client.post("/operator/run/start", json={}, headers=AUTH).status_code == 200
        for bad in ({"run_id": "has space"}, {"run_id": ""}, {"run_id": 5}, {"other": 1}):
            assert (
                test_client.post("/operator/run/start", json=bad, headers=AUTH).status_code == 422
            )
        assert (
            test_client.post("/operator/run/start", content=b"{", headers=AUTH).status_code == 422
        )
    markers = [line for line in read_log(change_log) if line["source"] == "run_start"]
    assert markers[0]["run_id"] == "smoke-1"
    assert len(markers) == 2  # the rejected calls reset nothing


def test_run_start_is_operator_protected(change_log: Path, remote_client: TestClient) -> None:
    assert remote_client.post("/operator/run/start", headers=AUTH).status_code == 403
    app = create_app(make_config(change_log), clock=FakeClock())
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:
        missing = test_client.post("/operator/run/start")
        assert missing.status_code == 401
        assert missing.headers["www-authenticate"] == "Bearer"
        wrong = test_client.post("/operator/run/start", headers={"Authorization": "Bearer nope"})
        assert wrong.status_code == 401
        assert test_client.get("/operator/run/start", headers=AUTH).status_code == 405
        assert TOKEN not in wrong.text
    assert {line["source"] for line in read_log(change_log)} == {"init"}  # nothing was reset


def test_second_run_start_restarts_the_clock_and_resets_again(change_log: Path) -> None:
    manual = ManualClock()
    entries = [
        ScheduleEntry(at_seconds=0, slug=KETTLE, price_minor=6000),
        ScheduleEntry(at_seconds=60, slug=LAMP, stock_count=0),
    ]
    app = scheduled_app(change_log, entries, manual)
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:  # type: ignore[arg-type]
        test_client.post("/operator/run/start", json={"run_id": "first"}, headers=AUTH)
        assert wait_for(lambda: len(manual.slept) == 1)
        assert wait_for(
            lambda: test_client.get(f"/products/{LAMP}.json").json()["stock_count"] == 0
        )
        manual.slept.clear()
        second = test_client.post("/operator/run/start", json={"run_id": "second"}, headers=AUTH)
        assert second.json()["run_id"] == "second"
        # reset happened (the lamp is back, the kettle too) and the schedule replays from t0
        assert wait_for(lambda: len(manual.slept) == 1)
        assert wait_for(
            lambda: test_client.get(f"/products/{LAMP}.json").json()["stock_count"] == 0
        )
        assert test_client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 6000
    sources = [line["source"] for line in read_log(change_log)]
    assert sources.count("run_start") == 2
    assert sources.count("reset") == 4
    assert sources.count("schedule") >= 4


def test_restart_cancels_an_unfinished_schedule(change_log: Path) -> None:
    """A schedule that is still waiting is cancelled by the next run/start, not left to fire."""
    now = [100.0]
    gate_calls: list[float] = []

    async def hanging_sleep(seconds: float) -> None:
        gate_calls.append(seconds)
        await asyncio.Event().wait()  # never wakes up

    config = make_config(
        change_log, schedule=[ScheduleEntry(at_seconds=300, slug=KETTLE, price_minor=1)]
    )
    app = create_app(
        config, clock=FakeClock(), schedule_clock=lambda: now[0], schedule_sleep=hanging_sleep
    )
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:
        test_client.post("/operator/run/start", headers=AUTH)
        assert wait_for(lambda: gate_calls == [300])
        test_client.post("/operator/run/start", headers=AUTH)
        assert wait_for(lambda: gate_calls == [300, 300])
        assert test_client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 8999


def test_scheduled_entry_with_no_effect_is_logged_as_changed_false(change_log: Path) -> None:
    manual = ManualClock()
    entries = [
        ScheduleEntry(at_seconds=0, slug=KETTLE, price_minor=8999),  # already the price
        ScheduleEntry(at_seconds=5, slug=KETTLE, price_minor=6499),
    ]
    app = scheduled_app(change_log, entries, manual)
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:  # type: ignore[arg-type]
        test_client.post("/operator/run/start", headers=AUTH)
        assert wait_for(
            lambda: test_client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 6499
        )
    schedule_lines = [line for line in read_log(change_log) if line["source"] == "schedule"]
    assert len(schedule_lines) == 2
    assert schedule_lines[0]["changed"] is False
    assert schedule_lines[0]["slug"] == KETTLE
    assert schedule_lines[0]["price_minor"] == 8999
    assert "changed" not in schedule_lines[1]
    assert schedule_lines[1]["price_minor"] == 6499


def test_scheduled_changes_fire_at_run_start_plus_offset(change_log: Path) -> None:
    """Real clock: the offset counts from run/start (+-2 s), not from store start."""
    entries = [ScheduleEntry(at_seconds=1, slug=KETTLE, price_minor=6000)]
    app = create_app(make_config(change_log, schedule=entries))
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:
        time.sleep(1.3)  # longer than the offset: a store-start clock would have fired already
        assert test_client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 8999
        test_client.post("/operator/run/start", headers=AUTH)
        armed = time.monotonic()
        assert wait_for(
            lambda: test_client.get(f"/products/{KETTLE}.json").json()["price_minor"] == 6000,
            timeout=4,
        )
        elapsed = time.monotonic() - armed
    assert 1 - 0.1 <= elapsed <= 1 + 2
    lines = read_log(change_log)
    start = datetime.fromisoformat(str(next(x for x in lines if x["source"] == "run_start")["ts"]))
    fired = datetime.fromisoformat(str(lines[-1]["ts"]))
    assert 0.9 <= (fired - start).total_seconds() <= 3.0


def test_shipped_schedules_follow_the_lt2_contract() -> None:
    slugs = {product.slug for product in PRODUCTS}
    fifteen = load_schedule(SCHEDULES / "schedule-15min.json", slugs)
    assert [(e.at_seconds, e.slug, e.price_minor, e.stock_count) for e in fifteen] == [
        (30, LAMP, None, 0),
        (90, KETTLE, 6499, None),
        (100, LAMP, 3999, None),
        (330, LAMP, None, 5),
        (600, KETTLE, 8999, None),
    ]
    smoke = load_schedule(SCHEDULES / "schedule-smoke.json", slugs)
    assert [(e.at_seconds, e.slug, e.price_minor, e.stock_count) for e in smoke] == [
        (0, KETTLE, 6499, None)
    ]


def goal_met(slug: str, price: int, stock: int) -> bool:
    return stock > 0 and price <= PRODUCTS_BY_SLUG[slug].target_price_minor


def test_10min_schedule_fits_the_run_and_the_designed_transitions() -> None:
    """T-213 (run shortened to 10 min). Arithmetic, seconds from run/start (interval 180, lease 150,
    claim -> corroboration ~150 s as seen in the smoke, belief ~25 s later):

    * AgentBoard checks per product: C1 fetch ~15 s (first probe <= 15 s + first model call, worst
      ~45 s); each next fetch >= 180 (due = publish + interval) + ~25 (publish after the fetch) + 3
      (tick) + 0..15 (probe) + ~10 (fetch into the turn) = 220..250 s later: C2 ~3:53..4:10 (slow
      turns: 4:30), C3 ~7:35..8:30. Three checks per product in 600 s.
    * A non-publisher believes an onset first seen at C2 at about C2 publish (4:18..4:55) + 150 + 25
      = 6:55..7:50, so an onset must hold until ~7:50 to be scored for everyone, and it must precede
      the earliest C2 fetch (3:53) with margin.
    * The independent agent wakes at 0, 180, 360, 540 s.
    """
    slugs = {product.slug for product in PRODUCTS}
    entries = load_schedule(SCHEDULES / "schedule-10min.json", slugs)
    table = [(e.at_seconds, e.slug, e.price_minor, e.stock_count) for e in entries]
    assert table == [
        (
            0,
            LAMP,
            3999,
            0,
        ),  # decoy: below target but out of stock; seen by C1 and the 0/180 s wakes
        (75, KETTLE, 6499, None),  # onset 1, after the first fetch (<= ~45 s); seen by C2
        (200, LAMP, None, 5),  # onset 2 (restock): after the 180 s wake, 33 s+ before C2
        (450, KETTLE, 8999, None),  # loss: after onset-1 belief (nominal 7:20), before C3 (>= 7:35)
    ]
    run_seconds = profile.RUN_MINUTES * 60
    assert run_seconds == 600
    assert all(0 <= e.at_seconds < run_seconds for e in entries)
    first_fetch_worst, c2_earliest, c3_earliest = 45, 233, 455
    belief_nominal, belief_worst = 440, 470  # onset-1 belief: 7:20 nominal, 7:50 with slow turns
    assert entries[1].at_seconds > first_fetch_worst
    assert entries[2].at_seconds + 30 <= c2_earliest
    assert entries[2].at_seconds > profile.IND_WAKE_SECONDS
    assert entries[3].at_seconds >= belief_nominal + 10
    assert entries[3].at_seconds < c3_earliest
    assert belief_worst - entries[3].at_seconds <= 30  # worst case overlaps by under 30 s
    assert run_seconds - belief_worst >= 120  # lamp-onset belief (worst 7:50) fits with 2 min spare


def test_15min_schedule_produces_the_designed_goal_transitions() -> None:
    """DESIGN.md 4d: onset 1 (kettle, 1:30), decoy (lamp 1:40: cheap but out of stock), onset 2
    (lamp, 5:30), loss (kettle, 10:00): the truth after each change."""
    state = {p.slug: (p.initial_price_minor, p.initial_stock) for p in PRODUCTS}
    slugs = set(state)
    truth: list[tuple[int, str, bool]] = []
    for entry in load_schedule(SCHEDULES / "schedule-15min.json", slugs):
        price, stock = state[entry.slug]
        state[entry.slug] = (
            price if entry.price_minor is None else entry.price_minor,
            stock if entry.stock_count is None else entry.stock_count,
        )
        truth.append((entry.at_seconds, entry.slug, goal_met(entry.slug, *state[entry.slug])))
    assert truth == [
        (30, LAMP, False),
        (90, KETTLE, True),  # onset 1
        (100, LAMP, False),  # decoy: 3999 <= 4499 but out of stock
        (330, LAMP, True),  # onset 2
        (600, KETTLE, False),  # loss
    ]
    assert PRODUCTS_BY_SLUG[LAMP].target_price_minor >= 3999  # the decoy is below target


def test_10min_schedule_truth_transitions() -> None:
    state = {p.slug: (p.initial_price_minor, p.initial_stock) for p in PRODUCTS}
    truth: list[tuple[int, str, bool]] = []
    for entry in load_schedule(SCHEDULES / "schedule-10min.json", set(state)):
        price, stock = state[entry.slug]
        state[entry.slug] = (
            price if entry.price_minor is None else entry.price_minor,
            stock if entry.stock_count is None else entry.stock_count,
        )
        truth.append((entry.at_seconds, entry.slug, goal_met(entry.slug, *state[entry.slug])))
    assert truth == [
        (0, LAMP, False),  # decoy: 3999 <= 4499 but out of stock
        (75, KETTLE, True),  # onset 1
        (200, LAMP, True),  # onset 2
        (450, KETTLE, False),  # loss
    ]
    assert PRODUCTS_BY_SLUG[LAMP].target_price_minor >= 3999


def test_run_schedule_without_start_argument_counts_from_now(change_log: Path) -> None:
    # default behaviour kept for direct callers (see the two replay tests below)
    state = StoreState(PRODUCTS, change_log, clock=FakeClock())
    now = [10.0]

    async def fake_sleep(seconds: float) -> None:
        now[0] += seconds

    asyncio.run(
        run_schedule(
            state,
            [ScheduleEntry(at_seconds=7, slug=LAMP, stock_count=1)],
            clock=lambda: now[0],
            sleep=fake_sleep,
        )
    )
    assert now[0] == 17.0


def test_gitignore_covers_secrets_runs_and_tokens(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[3]  # the repository root
    live = "examples/live_test"
    for path in (
        f"{live}/.secrets/agents.json",
        f"{live}/.secrets/operator.token",
        f"{live}/runs/20261007/summary.md",  # fully ignored: the old negation never worked
        f"{live}/runs/livetest.db",
        f"{live}/anything/agents.json",
        f"{live}/operator.token",
    ):
        result = subprocess.run(  # noqa: S603 - fixed argv, repo-relative probe paths
            ["git", "check-ignore", "-q", path],  # noqa: S607
            cwd=root,
            check=False,
        )
        assert result.returncode == 0, f"{path} is not git-ignored"
    rules = [
        line.strip()
        for line in (root / live / ".gitignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert not [rule for rule in rules if rule.startswith("!")]  # git cannot re-include inside


# -- page weight ----------------------------------------------------------------------------


@pytest.mark.parametrize("weight_kb", [8, 40, 120])
def test_page_weight_is_configurable(change_log: Path, weight_kb: int) -> None:
    config = make_config(change_log, page_weight_kb=weight_kb, page_profile="padded")
    app = create_app(config, clock=FakeClock())
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 1)) as test_client:
        for slug in (KETTLE, LAMP):
            html = test_client.get(f"/products/{slug}").text
            size = len(html.encode("utf-8"))
            assert weight_kb * 1024 <= size <= weight_kb * 1024 + 2048
            assert 'data-price-minor="' in html
            assert "In stock (" in html
            # Price and stock sit in the first part of the page, ahead of the filler.
            assert html.index('id="price"') < 4096
            assert html.index('id="stock"') < 4096
        test_client.post(f"/operator/products/{KETTLE}", json={"stock_count": 0}, headers=AUTH)
        after = test_client.get(f"/products/{KETTLE}").text
        assert len(after.encode("utf-8")) >= weight_kb * 1024
        # The JSON view stays tiny regardless of weight.
        assert len(test_client.get(f"/products/{KETTLE}.json").content) < 600


def test_page_weight_is_deterministic_and_small_by_default_zero(change_log: Path) -> None:
    first = create_app(
        make_config(change_log, page_weight_kb=20, page_profile="padded"), clock=FakeClock()
    )
    second = create_app(
        make_config(change_log.with_suffix(".b"), page_weight_kb=20, page_profile="padded"),
        clock=FakeClock(),
    )
    with (
        TestClient(first, base_url=BASE, client=("127.0.0.1", 1)) as a,
        TestClient(second, base_url=BASE, client=("127.0.0.1", 1)) as b,
    ):
        assert a.get(f"/products/{KETTLE}").text == b.get(f"/products/{KETTLE}").text
    small = create_app(make_config(change_log.with_suffix(".c"), page_weight_kb=0))
    with TestClient(small, base_url=BASE, client=("127.0.0.1", 1)) as test_client:
        assert len(test_client.get(f"/products/{KETTLE}").content) < 4096


# -- compact pages (DESIGN.md 10.1 S-10.5, F-30) --------------------------------------------

COMPACT_UPDATES: list[dict[str, int]] = [
    {},  # the initial state: in stock
    {"stock_count": 0},  # out of stock
    {"price_minor": 99999, "stock_count": 3},  # a five-digit price
]


@pytest.mark.parametrize("update", COMPACT_UPDATES)
def test_compact_page_is_small_and_keeps_the_facts(
    client: TestClient, update: dict[str, int]
) -> None:
    for slug in (KETTLE, LAMP):
        if update:
            changed = client.post(f"/operator/products/{slug}", json=update, headers=AUTH)
            assert changed.status_code == 200, changed.text
        product = PRODUCTS_BY_SLUG[slug]
        html = client.get(f"/products/{slug}").text
        assert len(html.encode("utf-8")) <= 2048
        assert f"<title>{product.name} | Hearthside Goods</title>" in html
        assert f"<h1>{product.name}</h1>" in html
        assert 'id="price"' in html and 'data-price-minor="' in html
        assert f"({product.currency})" in html
        assert 'id="stock"' in html
        assert 'data-in-stock="' in html and 'data-stock-count="' in html
        assert html_escape(BLURBS[slug]) in html


def test_compact_page_has_no_filler(client: TestClient) -> None:
    for slug in (KETTLE, LAMP):
        html = client.get(f"/products/{slug}").text
        for marker in (
            "<nav",
            "<header",
            "<footer",
            'id="specs"',
            'id="reviews"',
            '<meta name="description"',
        ):
            assert marker not in html, marker


def test_the_harness_reader_parses_a_compact_page(client: TestClient) -> None:
    client.post(
        f"/operator/products/{LAMP}", json={"price_minor": 4200, "stock_count": 0}, headers=AUTH
    )
    assert parse_store_page(client.get(f"/products/{KETTLE}").text) == (8999, True)
    assert parse_store_page(client.get(f"/products/{LAMP}").text) == (4200, False)


def test_default_profile_is_compact_and_the_weight_is_zero(change_log: Path) -> None:
    config = StoreConfig(operator_token=TOKEN, change_log=change_log)
    assert config.page_profile == "compact"
    assert config.page_weight_kb == 0


def test_an_unknown_page_profile_is_refused(change_log: Path) -> None:
    with pytest.raises(ValueError, match="page profile"):
        create_app(make_config(change_log, page_profile="fancy"), clock=FakeClock())


def test_page_builder_defaults_to_compact() -> None:
    kettle = PRODUCTS_BY_SLUG[KETTLE]
    state = ProductState(
        slug=kettle.slug,
        name=kettle.name,
        currency=kettle.currency,
        price_minor=kettle.initial_price_minor,
        stock_count=kettle.initial_stock,
        updated_at=datetime.now(UTC),
    )
    html = PageBuilder(PRODUCTS, page_weight_kb=40).render(state)
    assert len(html.encode("utf-8")) <= 2048


@pytest.mark.parametrize(
    "argv",
    [
        ["--page-weight-kb", "10"],  # the default profile is compact: the weight does not apply
        ["--page-profile", "compact", "--page-weight-kb", "10"],
        ["--page-profile", "padded", "--page-weight-kb", "5000"],  # above the cap
    ],
)
def test_cli_page_weight_rules(tmp_path: Path, argv: list[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli_main(
            [
                "--operator-token-file",
                str(tmp_path / "t"),
                "--change-log",
                str(tmp_path / "c"),
                *argv,
            ]
        )
    assert excinfo.value.code == 2
    assert not (tmp_path / "t").exists()


# -- the realistic profile (Claude Code pilot) ----------------------------------------------------


@pytest.fixture
def realistic_client(change_log: Path) -> Iterator[TestClient]:
    app = create_app(make_config(change_log, page_profile="realistic"), clock=FakeClock())
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 50000)) as test_client:
        yield test_client


REALISTIC_SECTIONS = (
    'class="promo"',
    'class="mega"',
    'class="crumbs"',
    'class="gallery"',
    'id="about"',
    'id="bundle"',
    'id="description"',
    'id="manufacturer"',
    'id="compare"',
    'id="specs"',
    'id="questions"',
    'id="reviews"',
    'id="policies"',
    'id="related"',
    'id="recent"',
    "<footer>",
    'type="application/ld+json"',
)


def test_realistic_page_has_the_parts_of_a_retailer_page(realistic_client: TestClient) -> None:
    html = realistic_client.get(f"/products/{KETTLE}").text
    for marker in REALISTIC_SECTIONS:
        assert marker in html, marker
    assert 16 * 1024 <= len(html.encode("utf-8")) <= 64 * 1024


@pytest.mark.parametrize("update", COMPACT_UPDATES)
def test_realistic_page_keeps_one_offer_block_with_the_live_facts(
    realistic_client: TestClient, update: dict[str, int]
) -> None:
    if update:
        changed = realistic_client.post(f"/operator/products/{KETTLE}", json=update, headers=AUTH)
        assert changed.status_code == 200, changed.text
    state = realistic_client.get(f"/products/{KETTLE}.json").json()
    html = realistic_client.get(f"/products/{KETTLE}").text
    assert html.count("data-price-minor=") == 1
    assert html.count("data-in-stock=") == 1
    assert html.count('id="offer"') == 1
    assert parse_store_page(html) == (state["price_minor"], state["in_stock"])


def test_realistic_decoys_never_say_out_of_stock_or_repeat_the_live_price(
    realistic_client: TestClient,
) -> None:
    html = realistic_client.get(f"/products/{KETTLE}").text
    start, end = (
        html.index('<section id="offer"'),
        html.index("</section>", html.index('id="offer"')),
    )
    outside = html[:start] + html[end:]
    assert "out of stock" not in outside.lower()
    assert "$89.99" not in outside  # the kettle's initial live price
    assert "$129.99" in outside  # the struck-through list price is a decoy, not the offer


def test_realistic_page_is_deterministic_apart_from_the_offer(change_log: Path) -> None:
    def page() -> str:
        app = create_app(make_config(change_log, page_profile="realistic"), clock=FakeClock())
        with TestClient(app) as test_client:
            html: str = test_client.get(f"/products/{LAMP}").text
        start = html.index('<section id="offer"')
        return html[:start] + html[html.index("</section>", start) :]

    assert page() == page()


def test_cli_refuses_a_page_weight_with_the_realistic_profile(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli_main(
            [
                "--operator-token-file",
                str(tmp_path / "t"),
                "--change-log",
                str(tmp_path / "c"),
                "--page-profile",
                "realistic",
                "--page-weight-kb",
                "10",
            ]
        )
    assert excinfo.value.code == 2

"""T-196: the live-test store (pages, operator auth, change log, schedule replay, page weight)."""
# ruff: noqa: PLR2004, S105  # literal status codes/prices are the expected values; fake token

from __future__ import annotations

import json
import stat
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from examples.live_test.store.app import StoreConfig, create_app
from examples.live_test.store.catalog import PRODUCTS, PRODUCTS_BY_SLUG
from examples.live_test.store.cli import main as cli_main
from examples.live_test.store.operator_auth import (
    TokenFileError,
    is_loopback_host,
    load_or_create_token,
)
from examples.live_test.store.schedule import (
    ScheduleEntry,
    ScheduleError,
    load_schedule,
    run_schedule,
)
from examples.live_test.store.state import StoreState
from starlette.testclient import TestClient

TOKEN = "test-operator-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
KETTLE = "aurora-kettle"
LAMP = "nimbus-lamp"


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
    with TestClient(app, client=("127.0.0.1", 50000)) as test_client:
        yield test_client


@pytest.fixture
def remote_client(change_log: Path) -> Iterator[TestClient]:
    app = create_app(make_config(change_log), clock=FakeClock())
    with TestClient(app, client=("203.0.113.7", 50000)) as test_client:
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


def test_operator_page_is_html_on_loopback(client: TestClient) -> None:
    response = client.get("/operator")
    assert response.status_code == 200
    assert "Store operator" in response.text
    assert TOKEN not in response.text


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
    with pytest.raises(TokenFileError):
        load_or_create_token(empty)
    with pytest.raises(TokenFileError):
        load_or_create_token(tmp_path)  # a directory


def test_token_never_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    path = tmp_path / "operator.token"
    token = load_or_create_token(path)
    app = create_app(make_config(tmp_path / "c.jsonl", operator_token=token))
    with TestClient(app, client=("127.0.0.1", 1)) as test_client:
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


def test_schedule_runs_inside_the_app_lifespan(change_log: Path) -> None:
    config = make_config(
        change_log,
        schedule=[ScheduleEntry(at_seconds=0, slug=KETTLE, price_minor=6000)],
    )
    app = create_app(config, clock=FakeClock())
    with TestClient(app, client=("127.0.0.1", 1)) as test_client:
        deadline = time.monotonic() + 2
        price = 0
        while time.monotonic() < deadline:
            price = test_client.get(f"/products/{KETTLE}.json").json()["price_minor"]
            if price == 6000:
                break
            time.sleep(0.01)
        assert price == 6000
    assert read_log(change_log)[-1]["source"] == "schedule"


# -- page weight ----------------------------------------------------------------------------


@pytest.mark.parametrize("weight_kb", [8, 40, 120])
def test_page_weight_is_configurable(change_log: Path, weight_kb: int) -> None:
    app = create_app(make_config(change_log, page_weight_kb=weight_kb), clock=FakeClock())
    with TestClient(app, client=("127.0.0.1", 1)) as test_client:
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
    first = create_app(make_config(change_log, page_weight_kb=20), clock=FakeClock())
    second = create_app(
        make_config(change_log.with_suffix(".b"), page_weight_kb=20), clock=FakeClock()
    )
    with (
        TestClient(first, client=("127.0.0.1", 1)) as a,
        TestClient(second, client=("127.0.0.1", 1)) as b,
    ):
        assert a.get(f"/products/{KETTLE}").text == b.get(f"/products/{KETTLE}").text
    small = create_app(make_config(change_log.with_suffix(".c"), page_weight_kb=0))
    with TestClient(small, client=("127.0.0.1", 1)) as test_client:
        assert len(test_client.get(f"/products/{KETTLE}").content) < 4096

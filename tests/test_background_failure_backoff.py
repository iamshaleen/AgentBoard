# ruff: noqa: PLR2004  # asserting literal counts and delays is the point of these tests
"""T-132: background loops that fail on every pass log a bounded amount, back off (capped),
report their state through `agentboard.health`, and recover cleanly.

The failing database is simulated with an injected session factory that raises the exact error
class seen in the field (`OperationalError: no such column ...`, a stale schema); no server,
no real waiting: the loops' `asyncio.wait_for` is replaced so the requested delays are recorded
instead of slept.
"""

from __future__ import annotations

import asyncio
import logging
import types
from collections.abc import Callable
from typing import Any, cast

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard import health, maintenance
from agentboard.config import Settings
from agentboard.rotation import tick
from agentboard.webhooks import delivery_worker

PASSES = 120  # spans failures #1, #50 and #100: three "every 50th" traceback moments


def _drift_error() -> OperationalError:
    return OperationalError(
        "SELECT task_queues.id FROM task_queues WHERE task_queues.archived_at IS NULL",
        {},
        Exception("no such column: task_queues.archived_at"),
    )


class _FlakySessionmaker:
    """Stands in for an `async_sessionmaker`: raises the schema error on every
    `async with factory()` while `broken`, else delegates to the real one."""

    def __init__(self, real: async_sessionmaker[AsyncSession]) -> None:
        self.real = real
        self.broken = True
        self.opened = 0

    def __call__(self) -> Any:
        self.opened += 1
        if self.broken:
            return _Raising()
        return self.real()


class _Raising:
    async def __aenter__(self) -> AsyncSession:
        raise _drift_error()

    async def __aexit__(self, *_exc: object) -> None:  # pragma: no cover - never entered
        return None


def _as_sessionmaker(flaky: _FlakySessionmaker) -> async_sessionmaker[AsyncSession]:
    return cast("async_sessionmaker[AsyncSession]", flaky)


class _Sleeper:
    """Replaces `asyncio.wait_for` inside a loop module: records each requested delay, and
    after `limit` waits asks the loop to stop. `on_wait(n)` runs before each wait."""

    def __init__(
        self,
        stop_event: asyncio.Event,
        limit: int,
        on_wait: Callable[[int], None] | None = None,
    ) -> None:
        self.stop_event = stop_event
        self.limit = limit
        self.on_wait = on_wait
        self.delays: list[float] = []

    async def wait_for(self, coro: Any, timeout: float) -> None:  # noqa: ASYNC109
        coro.close()  # never awaited: we are not really waiting
        self.delays.append(timeout)
        if self.on_wait is not None:
            self.on_wait(len(self.delays))
        if len(self.delays) >= self.limit:
            self.stop_event.set()
        await asyncio.sleep(0)
        raise TimeoutError


def _patch_asyncio(monkeypatch: pytest.MonkeyPatch, module: Any, sleeper: _Sleeper) -> None:
    fake = types.SimpleNamespace(**vars(asyncio))
    fake.wait_for = sleeper.wait_for
    monkeypatch.setattr(module, "asyncio", fake)


def _tracebacks(caplog: pytest.LogCaptureFixture, event: str) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage() == event and r.exc_info]


def _events(caplog: pytest.LogCaptureFixture, event: str) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage() == event]


class TestHealthRegistry:
    def test_first_failure_logs_traceback_then_summaries(self) -> None:
        first = health.record_failure("x", RuntimeError("boom"), monotonic_now=0.0)
        second = health.record_failure("x", RuntimeError("boom"), monotonic_now=1.0)
        assert (first.log_traceback, first.consecutive_failures) == (True, 1)
        assert (second.log_traceback, second.consecutive_failures) == (False, 2)

    def test_traceback_again_every_50th_failure(self) -> None:
        flags = [
            health.record_failure("x", RuntimeError(), monotonic_now=float(i)).log_traceback
            for i in range(1, 151)
        ]
        assert [i + 1 for i, flag in enumerate(flags) if flag] == [1, 50, 100, 150]

    def test_traceback_again_after_ten_minutes(self) -> None:
        health.record_failure("x", RuntimeError(), monotonic_now=0.0)
        assert not health.record_failure("x", RuntimeError(), monotonic_now=599.0).log_traceback
        assert health.record_failure("x", RuntimeError(), monotonic_now=600.0).log_traceback
        assert not health.record_failure("x", RuntimeError(), monotonic_now=601.0).log_traceback

    def test_delays_double_from_base_and_stop_at_the_cap(self) -> None:
        delays = [
            health.record_failure("x", RuntimeError(), base_delay=5, max_delay=60).delay_seconds
            for _ in range(8)
        ]
        assert delays == [5, 10, 20, 40, 60, 60, 60, 60]

    def test_a_cap_below_the_base_means_no_backoff(self) -> None:
        delays = [
            health.record_failure("m", RuntimeError(), base_delay=3600, max_delay=60).delay_seconds
            for _ in range(4)
        ]
        assert delays == [3600] * 4

    def test_success_ends_the_streak_and_reports_its_length(self) -> None:
        for _ in range(3):
            health.record_failure("x", RuntimeError(), monotonic_now=0.0)
        assert health.record_success("x") == 3
        assert health.record_success("x") == 0
        # the next streak starts fresh: traceback again, delay back at the base
        again = health.record_failure("x", RuntimeError(), base_delay=2, max_delay=60)
        assert (again.log_traceback, again.delay_seconds, again.consecutive_failures) == (
            True,
            2,
            1,
        )

    def test_status_snapshot_has_no_messages_or_secrets(self) -> None:
        health.record_failure(
            "tick", OperationalError("SELECT secret", {}, Exception("password=x"))
        )
        health.record_success("worker")
        status = health.get_loop_status()
        assert status["tick"]["state"] == "failing"
        assert status["tick"]["consecutive_failures"] == 1
        assert status["tick"]["last_error_class"] == "OperationalError"
        assert status["tick"]["last_error_at"] is not None
        assert status["tick"]["last_success_at"] is None
        assert status["worker"]["state"] == "ok"
        assert status["worker"]["last_error_class"] is None
        assert status["worker"]["last_success_at"] is not None
        assert "secret" not in repr(status) and "password" not in repr(status)

    def test_the_cap_is_a_positive_setting(self, settings_factory: Callable[..., Settings]) -> None:
        assert settings_factory().background_backoff_max_seconds == 60
        assert (
            settings_factory(background_backoff_max_seconds=7).background_backoff_max_seconds == 7
        )
        with pytest.raises(ValidationError):
            settings_factory(background_backoff_max_seconds=0)


class TestRotationTickLoop:
    async def test_failing_ticks_log_boundedly_back_off_and_recover(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.DEBUG)
        settings = settings_factory(rotation_tick_seconds=5)
        flaky = _FlakySessionmaker(db_sessionmaker)
        stop = asyncio.Event()
        seen_status: list[dict[str, Any]] = []

        def on_wait(n: int) -> None:
            if n == PASSES:
                seen_status.append(dict(health.get_loop_status()[tick.LOOP_NAME]))
                flaky.broken = False  # the schema is fixed: the next pass succeeds

        sleeper = _Sleeper(stop, PASSES + 3, on_wait)
        _patch_asyncio(monkeypatch, tick, sleeper)
        await asyncio.wait_for(
            tick._tick_loop(_as_sessionmaker(flaky), settings, stop),
            timeout=30,
        )

        # delays: 5, 10, 20, 40, 60, 60 ... while failing, then the normal 5 s again
        failing_delays = sleeper.delays[:PASSES]
        assert failing_delays[:6] == [5, 10, 20, 40, 60, 60]
        assert set(failing_delays[4:]) == {60}
        assert sleeper.delays[PASSES:] == [5, 5, 5]

        # log volume: a traceback only for failures #1, #50, #100 of each streak
        assert len(_tracebacks(caplog, "rotation.tick_failed")) == 3
        assert len(_events(caplog, "rotation.tick_failed")) == PASSES
        assert len(_tracebacks(caplog, "rotation.param_refresh_failed")) == 3
        total = len([r for r in caplog.records if r.name == "agentboard.rotation.tick"])
        assert total <= 2 * PASSES + 10  # one line per failure per streak, never a flood
        summaries = [r for r in _events(caplog, "rotation.tick_failed") if not r.exc_info]
        assert summaries[0].consecutive_failures == 2  # type: ignore[attr-defined]
        assert summaries[0].error_class == "OperationalError"  # type: ignore[attr-defined]

        # status while failing, then recovered exactly once
        assert seen_status[0]["state"] == "failing"
        assert seen_status[0]["consecutive_failures"] == PASSES
        assert seen_status[0]["last_error_class"] == "OperationalError"
        recovered = _events(caplog, "rotation.tick_recovered")
        assert len(recovered) == 1
        assert recovered[0].failures_before_recovery == PASSES  # type: ignore[attr-defined]
        final = health.get_loop_status()[tick.LOOP_NAME]
        assert final["state"] == "ok"
        assert final["consecutive_failures"] == 0
        assert final["last_success_at"] is not None

    async def test_a_healthy_tick_keeps_its_normal_interval(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        settings = settings_factory(rotation_tick_seconds=5)
        stop = asyncio.Event()
        sleeper = _Sleeper(stop, 4)
        _patch_asyncio(monkeypatch, tick, sleeper)
        await asyncio.wait_for(
            tick._tick_loop(db_sessionmaker, settings, stop),
            timeout=30,
        )
        assert sleeper.delays == [5, 5, 5, 5]
        assert health.get_loop_status()[tick.LOOP_NAME]["state"] == "ok"

    async def test_a_failing_heartbeat_is_reported_but_not_a_tick_failure(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        async def broken_heartbeat(*_a: object, **_k: object) -> None:
            raise _drift_error()

        monkeypatch.setattr(tick, "write_heartbeat", broken_heartbeat)
        settings = settings_factory()
        for _ in range(5):
            await tick.run_tick_once(db_sessionmaker, settings=settings)
        assert len(_events(caplog, "rotation.heartbeat_failed")) == 5
        assert len(_tracebacks(caplog, "rotation.heartbeat_failed")) == 1
        status = health.get_loop_status()
        assert status["rotation_tick.heartbeat"]["state"] == "failing"
        assert "rotation_tick" not in status  # run_tick_once itself never raised


class TestWebhookWorkerLoop:
    async def test_failing_passes_log_boundedly_back_off_and_recover(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.DEBUG)
        settings = settings_factory()
        flaky = _FlakySessionmaker(db_sessionmaker)
        stop = asyncio.Event()
        wake = asyncio.Event()
        seen_status: list[dict[str, Any]] = []

        def on_wait(n: int) -> None:
            if n == PASSES:
                seen_status.append(dict(health.get_loop_status()[delivery_worker.LOOP_NAME]))
                flaky.broken = False

        sleeper = _Sleeper(stop, PASSES + 3, on_wait)
        _patch_asyncio(monkeypatch, delivery_worker, sleeper)
        await asyncio.wait_for(
            delivery_worker._worker_loop(_as_sessionmaker(flaky), settings, 2.0, stop, wake),
            timeout=30,
        )

        assert sleeper.delays[:6] == [2, 4, 8, 16, 32, 60]
        assert set(sleeper.delays[5:PASSES]) == {60}
        assert sleeper.delays[PASSES:] == [2.0, 2.0, 2.0]  # recovered: normal poll interval
        assert len(_events(caplog, "webhook.worker_pass_failed")) == PASSES
        assert len(_tracebacks(caplog, "webhook.worker_pass_failed")) == 3
        assert seen_status[0]["state"] == "failing"
        assert seen_status[0]["consecutive_failures"] == PASSES
        recovered = _events(caplog, "webhook.worker_recovered")
        assert len(recovered) == 1
        assert recovered[0].failures_before_recovery == PASSES  # type: ignore[attr-defined]
        assert health.get_loop_status()[delivery_worker.LOOP_NAME]["state"] == "ok"

    async def test_wake_does_not_defeat_the_backoff_while_failing(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
    ) -> None:
        # Every publish calls `wake()`; while the worker is failing it must not retry at once.
        settings = settings_factory(background_backoff_max_seconds=1)
        flaky = _FlakySessionmaker(db_sessionmaker)
        stop = asyncio.Event()
        wake = asyncio.Event()
        task = asyncio.create_task(
            delivery_worker._worker_loop(_as_sessionmaker(flaky), settings, 0.2, stop, wake)
        )
        try:
            for _ in range(40):  # 0.4 s of wake() spam
                wake.set()
                await asyncio.sleep(0.01)
            # passes at ~0, 0.2, 0.6 (+0.4) ...: nowhere near one per wake
            assert flaky.opened <= 4
        finally:
            stop.set()
            wake.set()
            await asyncio.wait_for(task, timeout=5)


class TestMaintenanceLoop:
    async def test_failing_steps_log_boundedly_and_recover(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.DEBUG)
        settings = settings_factory()
        flaky = _FlakySessionmaker(db_sessionmaker)
        for _ in range(PASSES):
            result = await maintenance.run_once(_as_sessionmaker(flaky), settings=settings)
            assert result.deliveries_pruned == 0
        failed_steps = 4  # prune_deliveries, prune_history, archive_idle_queues, prune_sessions
        assert len(_events(caplog, "maintenance.step_failed")) == PASSES * failed_steps
        assert len(_tracebacks(caplog, "maintenance.step_failed")) == 3 * failed_steps
        status = health.get_loop_status()[maintenance.LOOP_NAME]
        assert (status["state"], status["consecutive_failures"]) == ("failing", PASSES)
        assert status["last_error_class"] == "OperationalError"

        flaky.broken = False
        await maintenance.run_once(_as_sessionmaker(flaky), settings=settings)
        assert len(_events(caplog, "maintenance.recovered")) == 1
        assert health.get_loop_status()[maintenance.LOOP_NAME]["state"] == "ok"

    async def test_a_crashing_pass_keeps_the_normal_interval(
        self,
        db_sessionmaker: async_sessionmaker[AsyncSession],
        settings_factory: Callable[..., Settings],
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        async def crash(*_a: object, **_k: object) -> maintenance.MaintenanceResult:
            raise RuntimeError("pass dies")

        monkeypatch.setattr(maintenance, "run_once", crash)
        settings = settings_factory(maintenance_interval_seconds=1800)
        stop = asyncio.Event()
        sleeper = _Sleeper(stop, 60)
        _patch_asyncio(monkeypatch, maintenance, sleeper)
        await asyncio.wait_for(
            maintenance._loop(db_sessionmaker, settings, stop),
            timeout=30,
        )
        assert set(sleeper.delays) == {1800}  # the cap is the interval: no back-off
        assert len(_events(caplog, "maintenance.pass_failed")) == 60
        assert len(_tracebacks(caplog, "maintenance.pass_failed")) == 2  # failures #1 and #50

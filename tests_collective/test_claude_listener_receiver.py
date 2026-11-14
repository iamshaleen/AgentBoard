"""Offline fixture tests for the isolated Claude wake fixture (no host, network or DB)."""
# Literal expected values are the assertions here, so PLR2004 is not useful in this module.
# ruff: noqa: PLR2004

from __future__ import annotations

import importlib.util
import json
import os
import selectors
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
RECEIVER = _ROOT / "examples/collective_host_probe/claude-collective-wake/scripts/receiver.py"
SYSTEM_PY = Path("/usr/bin/python3")
SID = "sess-abcdef12"
SID_B = "sess-bcdefg23"
SID_C = "sess-cdefgh34"
SID_D = "sess-defghj45"
SENTINEL = "PEER-SENTINEL-7f3a9c"


def _load(path: Path = RECEIVER) -> Any:
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location("receiver_under_test", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


receiver = _load()


def _python_version(path: Path) -> tuple[int, int] | None:
    if not path.exists():
        return None
    proc = subprocess.run(  # noqa: S603
        [str(path), "-B", "-c", "import sys; print(sys.version_info[:2])"],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if proc.returncode != 0:
        return None
    return tuple(int(part) for part in proc.stdout.strip().strip("()").split(",") if part.strip())  # type: ignore[return-value]


def _env(data: Path | None, **extra: str) -> dict[str, str]:
    env = {"PATH": os.environ["PATH"], "AGENTS_COLLECTIVE_WAIT_SECONDS": "3"}
    if data is not None:
        env["CLAUDE_PLUGIN_DATA"] = str(data)
    env.update(extra)
    return env


def run_cli(data: Path, *args: str, interpreter: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603
        [interpreter or sys.executable, "-B", str(RECEIVER), *args],
        env=_env(data),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def hook_start(
    data: Path | None,
    payload: dict,
    *,
    interpreter: str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.Popen:
    proc = subprocess.Popen(  # noqa: S603
        [interpreter or sys.executable, "-B", str(RECEIVER), "hook"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env if env is not None else _env(data),
    )
    assert proc.stdin is not None
    proc.stdin.write(payload_bytes(payload))
    proc.stdin.close()
    return proc


def _finish(proc: subprocess.Popen, timeout: float) -> tuple[bytes, bytes]:
    proc.wait(timeout=timeout)
    out = proc.stdout.read() if proc.stdout is not None else b""
    err = proc.stderr.read() if proc.stderr is not None else b""
    return out, err


def payload_bytes(payload: dict | bytes | str) -> bytes:
    if isinstance(payload, bytes):
        return payload
    if isinstance(payload, str):
        return payload.encode("utf-8")
    return json.dumps(payload).encode("utf-8")


def hook_run(
    data: Path | None,
    payload: dict | bytes | str,
    *,
    interpreter: str | None = None,
    env: dict[str, str] | None = None,
    timeout: float = 30,
) -> tuple[int, bytes, bytes, float]:
    started = time.monotonic()
    proc = subprocess.Popen(  # noqa: S603
        [interpreter or sys.executable, "-B", str(RECEIVER), "hook"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env if env is not None else _env(data),
    )
    out, err = proc.communicate(input=payload_bytes(payload), timeout=timeout)
    return proc.returncode, out, err, time.monotonic() - started


def upe(
    sid: str,
    cwd: Path,
    args: str = "",
    cmd: str = "collective-claude-wake-probe:listen",
    source: str = "plugin",
    prompt: str | None = None,
) -> dict:
    default_prompt = f"/{cmd} {args}".strip()
    return {
        "hook_event_name": "UserPromptExpansion",
        "session_id": sid,
        "cwd": str(cwd),
        "command_name": cmd,
        "command_args": args,
        "command_source": source,
        "prompt": prompt if prompt is not None else default_prompt,
    }


def stop_payload(sid: str, text: str | None = None) -> dict:
    payload: dict = {"hook_event_name": "Stop", "session_id": sid, "stop_hook_active": False}
    if text is not None:
        payload["last_assistant_message"] = text
    return payload


def expansion_text(stdout: bytes) -> str:
    value = json.loads(stdout.decode("utf-8"))
    return value["hookSpecificOutput"]["additionalContext"]


def arm(
    data: Path, cwd: Path, sid: str = SID, args: str = "probe", interpreter: str | None = None
) -> str:
    rc, out, err, _elapsed = hook_run(data, upe(sid, cwd, args), interpreter=interpreter)
    assert rc == 0, err
    text = expansion_text(out)
    assert text.startswith("AGENTS_COLLECTIVE_LISTEN result=armed"), text
    return text


def _store(data: Path, sid: str = SID) -> Any:
    return receiver.SessionStore(data / "wake", sid)


def _mk_store(data: Path, sid: str = SID) -> Any:
    receiver.ensure_store(data, sid)
    return _store(data, sid)


def _journal(data: Path, sid: str = SID) -> list[dict]:
    path = _store(data, sid).journal_path
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _state(data: Path, sid: str = SID) -> dict:
    return json.loads(_store(data, sid).state_path.read_text(encoding="utf-8"))


def _write_spool(store: Any, event_id: str, extra: dict | None = None) -> Path:
    body: dict = {"v": 1, "event_id": event_id}
    if extra:
        body.update(extra)
    path = store.spool / f"{event_id}.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def _emit_cli(data: Path, sid: str = SID, event_id: str | None = None) -> str:
    args = ["fixture-emit", "--data-dir", str(data), "--session", sid]
    if event_id is not None:
        args += ["--id", event_id]
    proc = run_cli(data, *args)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout.strip().split(" ", 1)[1]


def _arm_in_process(store: Any, tokens: list[str] | None = None) -> dict:
    st = store.load()
    result, _fields = receiver.do_listen(store, st, tokens or ["probe"], None, time.time())
    assert result == "armed"
    store.save(st)
    return st


def _event_id() -> str:
    return "evt_" + os.urandom(16).hex()


# ------------------------------------------------------------------ T1


def test_fixture_emit_modes_and_ids(tmp_path: Path) -> None:
    data = tmp_path / "data"
    cwd = tmp_path
    arm(data, cwd)
    spool = data / "wake" / "sessions" / SID / "spool"
    assert stat.S_IMODE(spool.stat().st_mode) == 0o700

    event_id = _emit_cli(data)
    assert receiver.EVENT_ID_RE.fullmatch(event_id)
    assert event_id.startswith("evt_") and len(event_id) == 36
    emitted = spool / f"{event_id}.json"
    assert stat.S_IMODE(emitted.stat().st_mode) == 0o600
    assert emitted.is_file()

    bad = run_cli(data, "fixture-emit", "--data-dir", str(data), "--session", SID, "--id", "../x")
    assert bad.returncode == 1
    assert bad.stdout.strip() == "refused bad_id"

    # Fill the spool to the cap; the next emit must be refused.
    for _ in range(len(list(spool.iterdir())), receiver.MAX_SPOOL):
        _emit_cli(data)
    full = run_cli(data, "fixture-emit", "--data-dir", str(data), "--session", SID)
    assert full.returncode == 1
    assert full.stdout.strip() == "refused spool_full"
    assert not any(p.name.endswith(".tmp") for p in spool.iterdir())


# ------------------------------------------------------------------ T2


def test_persist_before_ack_crash_after_persist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    event_id = _event_id()
    spool_file = _write_spool(store, event_id)

    def boom(self: object, handles: list[str]) -> None:
        raise RuntimeError("simulated crash before ack")

    monkeypatch.setattr(receiver.FixtureSource, "ack", boom)
    with pytest.raises(RuntimeError):
        receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    assert [r["t"] for r in _journal(data)] == ["recv"]
    assert spool_file.exists()
    assert store.load()["pending"] == [event_id]

    monkeypatch.undo()
    st = store.load()
    receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    assert st["counters"]["duplicates"] == 1
    assert list(store.spool.iterdir()) == []
    assert st["pending"] == [event_id]
    assert [r["t"] for r in _journal(data)].count("recv") == 1


def test_persist_crash_between_journal_and_state_save_reconciles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    event_id = _event_id()
    _write_spool(store, event_id)

    real_save = receiver.SessionStore.save
    calls = {"n": 0}

    def failing_save(self: Any, state: dict) -> None:
        calls["n"] += 1
        raise RuntimeError("simulated crash after recv append")

    monkeypatch.setattr(receiver.SessionStore, "save", failing_save)
    with pytest.raises(RuntimeError):
        receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    assert calls["n"] == 1
    assert [r["t"] for r in _journal(data)] == ["recv"]

    monkeypatch.setattr(receiver.SessionStore, "save", real_save)
    restarted = store.load()
    assert restarted["pending"] == [event_id]
    assert restarted["counters"]["received"] == 1
    # A second load must not add the same recv again.
    assert store.load()["pending"] == [event_id]
    assert store.load()["counters"]["received"] == 1


# ------------------------------------------------------------------ T3


def test_persist_failure_leaves_source_unacked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    event_id = _event_id()
    spool_file = _write_spool(store, event_id)

    def failing_journal(self: Any, kind: str, event_id: str, **_kw: Any) -> None:
        raise OSError("simulated journal failure")

    monkeypatch.setattr(receiver.SessionStore, "journal", failing_journal)
    with pytest.raises(OSError):
        receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    assert spool_file.exists()
    assert store.load()["pending"] == []
    assert store.load()["counters"]["received"] == 0


# ------------------------------------------------------------------ T4


def test_duplicate_ids_dispatch_once(tmp_path: Path) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    event_id = _event_id()
    _write_spool(store, event_id)
    receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    store.save(st)
    assert store.spool.exists() and list(store.spool.iterdir()) == []

    _write_spool(store, event_id)  # a fresh duplicate after consumption
    st = store.load()
    receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    assert st["counters"]["duplicates"] == 1
    assert st["pending"] == [event_id]

    first = receiver.claim_next(store, st, st["generation"], "hook", time.time())
    second = receiver.claim_next(store, st, st["generation"], "hook", time.time())
    assert first == event_id
    assert second is None


# ------------------------------------------------------------------ T5


def test_pending_is_bounded_without_loss(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    ids = [_event_id() for _ in range(20)]
    for event_id in ids:
        _write_spool(store, event_id)
    receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    store.save(st)
    assert len(st["pending"]) == receiver.MAX_PENDING
    assert len(list(store.spool.iterdir())) == 4
    assert st["counters"]["deferred"] >= 4

    monkeypatch.setattr(receiver, "COOLDOWN_SECONDS", 0)
    monkeypatch.setattr(receiver, "MAX_WAKES_PER_WINDOW", 1000)
    for _ in range(4):
        receiver.claim_next(store, st, st["generation"], "hook", time.time())
    store.save(st)
    receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    store.save(st)
    assert st["counters"]["received"] == 20
    assert len(set(st["seen"])) == 20
    assert list(store.spool.iterdir()) == []


# ------------------------------------------------------------------ T6


def test_malformed_spool_rejected_without_echo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    sentinel_pad = SENTINEL + "-" + "x" * 600
    (store.spool / "oversize1.json").write_text(
        json.dumps({"v": 1, "event_id": "oversize1", "text": sentinel_pad}), encoding="utf-8"
    )
    (store.spool / "badjson1.json").write_text("{not json " + SENTINEL, encoding="utf-8")
    target = tmp_path / "target.json"
    target.write_text(json.dumps({"v": 1, "event_id": "linked01"}), encoding="utf-8")
    os.symlink(target, store.spool / "linked01.json")
    (store.spool / "mismatch1.json").write_text(
        json.dumps({"v": 1, "event_id": "evt_otherid1", "text": SENTINEL}), encoding="utf-8"
    )
    valid = "evt_validextra1"
    _write_spool(store, valid, {"text": SENTINEL})

    receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    store.save(st)
    assert st["counters"]["rejected"] == 4
    assert st["counters"]["received"] == 1
    assert st["pending"] == [valid]
    assert list(store.spool.iterdir()) == []
    assert target.exists(), "symlink target must not be touched"

    captured = capsys.readouterr()
    assert SENTINEL not in captured.out + captured.err
    for path in data.rglob("*"):
        if path.is_file():
            assert SENTINEL.encode() not in path.read_bytes(), path.name


# ------------------------------------------------------------------ T7


def test_listen_status_stop_via_prompt_expansion(tmp_path: Path) -> None:
    data = tmp_path / "data"
    cwd = tmp_path

    text = arm(data, cwd, SID, "probe")
    assert "surface=hook probe=on" in text
    assert "\ntrigger: " in text

    rc, out, err, _e = hook_run(
        data, upe(SID, cwd, cmd="collective-claude-wake-probe:status", args="")
    )
    assert rc == 0 and err == b""
    assert expansion_text(out).startswith("AGENTS_COLLECTIVE_STATUS state=armed")

    rc, out, _err, _e = hook_run(
        data, upe(SID, cwd, cmd="collective-claude-wake-probe:stop", args="")
    )
    assert rc == 0
    assert expansion_text(out).startswith("AGENTS_COLLECTIVE_STOP result=stopped")

    # Bad arguments: refused, and the token is not echoed.
    rc, out, _err, _e = hook_run(data, upe(SID_B, cwd, "bogus-token"))
    assert rc == 0
    refused = expansion_text(out)
    assert "result=refused reason=bad_args" in refused
    assert "bogus-token" not in refused

    # An unrelated command produces no output.
    rc, out, _err, _e = hook_run(data, upe(SID_B, cwd, cmd="review", args=""))
    assert rc == 0 and out == b""

    # Bare listen from this plugin's command source arms the session.
    rc, out, _err, _e = hook_run(
        data,
        upe(
            SID_C,
            cwd,
            cmd="listen",
            args="",
            source="plugin",
            prompt="/collective-claude-wake-probe:listen",
        ),
    )
    assert rc == 0
    assert expansion_text(out).startswith("AGENTS_COLLECTIVE_LISTEN result=armed")

    # A foreign plugin's bare stop gets no output and changes nothing.
    rc, out, _err, _e = hook_run(
        data,
        upe(SID_C, cwd, cmd="stop", args="", source="plugin", prompt="/other-plugin:stop"),
    )
    assert rc == 0 and out == b""
    assert _state(data, SID_C)["state"] == "armed"


# ------------------------------------------------------------------ T8


def _waiter_flow(data: Path, cwd: Path, interpreter: str | None = None) -> None:
    arm(data, cwd, SID, "probe", interpreter=interpreter)
    env = _env(data)
    waiter = hook_start(data, stop_payload(SID), interpreter=interpreter, env=env)
    try:
        time.sleep(0.5)
        event_id = _emit_cli_with(data, interpreter)
        out, err = _finish(waiter, 20)
    finally:
        if waiter.poll() is None:
            waiter.kill()
            waiter.wait()
    assert waiter.returncode == 2
    assert out == b""
    assert err == f"AGENTS_COLLECTIVE_EVENT {event_id}\n".encode()
    kinds = [r["t"] for r in _journal(data)]
    assert kinds.index("recv") < kinds.index("dispatch")
    assert _state(data)["counters"]["turn_observed"] == 0


def _emit_cli_with(data: Path, interpreter: str | None) -> str:
    proc = run_cli(
        data, "fixture-emit", "--data-dir", str(data), "--session", SID, interpreter=interpreter
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout.strip().split(" ", 1)[1]


def test_stop_waiter_wakes_once_with_fixed_marker(tmp_path: Path) -> None:
    _waiter_flow(tmp_path / "data", tmp_path)


# ------------------------------------------------------------------ T9


def test_rearm_two_events_same_session_no_user_input(tmp_path: Path) -> None:
    data = tmp_path / "data"
    arm(data, tmp_path)

    first = hook_start(data, stop_payload(SID, "turn one"))
    time.sleep(0.5)
    event_a = _emit_cli(data)
    out_a, err_a = _finish(first, 20)
    assert first.returncode == 2 and out_a == b""
    assert err_a == f"AGENTS_COLLECTIVE_EVENT {event_a}\n".encode()

    # Event B waits out the 5 s dispatch cooldown after A, so this waiter needs a longer window.
    second = hook_start(
        data,
        stop_payload(SID, f"done\nAGENTS_COLLECTIVE_TURN {event_a}"),
        env=_env(data, AGENTS_COLLECTIVE_WAIT_SECONDS="12"),
    )
    time.sleep(0.5)
    assert _state(data)["counters"]["turn_observed"] == 1
    event_b = _emit_cli(data)
    out_b, err_b = _finish(second, 20)
    assert second.returncode == 2 and out_b == b""
    assert err_b == f"AGENTS_COLLECTIVE_EVENT {event_b}\n".encode()

    rc, _out, err, _e = hook_run(
        data, stop_payload(SID, f"done\nAGENTS_COLLECTIVE_TURN {event_b}"), timeout=20
    )
    assert rc == 0 and err == b""
    state = _state(data)
    assert state["counters"]["turn_observed"] == 2
    assert state["counters"]["dispatch_attempted"] == 2
    assert state["generation"] >= 3


# ------------------------------------------------------------------ T10


def test_generation_fencing(tmp_path: Path) -> None:
    data = tmp_path / "data"
    arm(data, tmp_path)
    w1 = hook_start(data, stop_payload(SID))
    time.sleep(0.5)
    w2 = hook_start(data, stop_payload(SID))
    started = time.monotonic()
    out1, err1 = _finish(w1, 10)
    assert w1.returncode == 0
    assert out1 == b"" and err1 == b""
    assert time.monotonic() - started < 2.5

    event_id = _emit_cli(data)
    out2, err2 = _finish(w2, 20)
    assert w2.returncode == 2 and out2 == b""
    assert err2 == f"AGENTS_COLLECTIVE_EVENT {event_id}\n".encode()


# ------------------------------------------------------------------ T11


def test_stop_releases_and_blocks_dispatch(tmp_path: Path) -> None:
    data = tmp_path / "data"
    arm(data, tmp_path)
    waiter = hook_start(data, stop_payload(SID))
    time.sleep(0.5)
    proc = run_cli(data, "stop", "--data-dir", str(data), "--session", SID)
    assert "result=stopped" in proc.stdout
    started = time.monotonic()
    out, err = _finish(waiter, 10)
    assert waiter.returncode == 0 and out == b"" and err == b""
    assert time.monotonic() - started < 2.5

    _emit_cli(data)
    rc, out, err, elapsed = hook_run(data, stop_payload(SID))
    assert rc == 0 and out == b"" and err == b""
    assert elapsed < 2.5
    state = _state(data)
    assert state["lease"] is None
    assert state["counters"]["discarded"] >= 0


# ------------------------------------------------------------------ T12


@pytest.mark.parametrize(
    "lease_case",
    ["dead_pid", "mismatched_start", "old_heartbeat", "different_host"],
)
def test_stale_state_never_blocks_fresh_session(tmp_path: Path, lease_case: str) -> None:
    data = tmp_path / "data"
    cwd = tmp_path
    store = _mk_store(data)
    now = time.time()
    lease: dict | None = {
        "pid": os.getpid(),
        "start": receiver.process_start(os.getpid()),
        "gen": 5,
        "via": "Stop",
        "heartbeat_at": now,
        "host_pid": None,
    }
    host_pid_value: int | None = 4242
    if lease_case == "dead_pid":
        lease["pid"] = 999999
    elif lease_case == "mismatched_start":
        lease["start"] = "Mon Jan  1 00:00:00 1990"
        host_pid_value = None
    elif lease_case == "old_heartbeat":
        lease["heartbeat_at"] = now - 60
        host_pid_value = None
    else:
        host_pid_value = 1
    stale = receiver.default_state()
    stale.update(
        {
            "state": "armed",
            "generation": 5,
            "lease": lease,
            "host_pid": host_pid_value,
            "host_start": "Mon Jan  1 00:00:00 1990",
            "pending": [],
        }
    )
    store.state_path.write_text(json.dumps(stale), encoding="utf-8")

    rc, out, err, _e = hook_run(
        data,
        {
            "hook_event_name": "SessionStart",
            "session_id": SID,
            "source": "startup",
            "cwd": str(cwd),
        },
    )
    assert rc == 0 and out == b"" and err == b""
    after = _state(data)
    assert after["state"] == "idle"
    assert after["counters"]["stale_resets"] == 1
    assert after["lease"] is None

    rc, out, _err, _e = hook_run(data, upe(SID, cwd, "probe"))
    assert expansion_text(out).startswith("AGENTS_COLLECTIVE_LISTEN result=armed")
    # A different session is fully independent.
    rc, out, _err, _e = hook_run(data, upe(SID_B, cwd, "probe"))
    assert expansion_text(out).startswith("AGENTS_COLLECTIVE_LISTEN result=armed")
    assert _state(data, SID_B)["counters"]["stale_resets"] == 0


# ------------------------------------------------------------------ T13


def test_waiter_exits_when_host_dies(tmp_path: Path) -> None:
    data = tmp_path / "data"
    arm(data, tmp_path)
    out_file = tmp_path / "waiter.out"
    err_file = tmp_path / "waiter.err"
    payload = json.dumps(stop_payload(SID))
    script = (
        "import subprocess, sys\n"
        f"env = {{'PATH': {os.environ['PATH']!r}, 'CLAUDE_PLUGIN_DATA': {str(data)!r},"
        " 'AGENTS_COLLECTIVE_WAIT_SECONDS': '30'}\n"
        f"with open({str(out_file)!r}, 'wb') as out, open({str(err_file)!r}, 'wb') as err:\n"
        f"    p = subprocess.Popen([sys.executable, '-B', {str(RECEIVER)!r}, 'hook'],"
        " stdin=subprocess.PIPE, stdout=out, stderr=err, env=env)\n"
        f"    p.stdin.write({payload!r}.encode()); p.stdin.close()\n"
        "    print(p.pid, flush=True)\n"
    )
    intermediate = subprocess.run(  # noqa: S603
        [sys.executable, "-B", "-c", script],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert intermediate.returncode == 0, intermediate.stderr
    waiter_pid = int(intermediate.stdout.strip())
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and receiver.pid_alive(waiter_pid):
        time.sleep(0.1)
    assert not receiver.pid_alive(waiter_pid)
    assert out_file.read_bytes() == b""
    assert err_file.read_bytes() == b""


# ------------------------------------------------------------------ T14


def test_ceilings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    for _ in range(3):
        _write_spool(store, _event_id())
    receiver.ingest(store, st, receiver.FixtureSource(store.spool), time.time())
    store.save(st)

    monkeypatch.setattr(receiver, "MAX_WAKES_PER_ARM", 2)
    monkeypatch.setattr(receiver, "COOLDOWN_SECONDS", 0)
    monkeypatch.setattr(receiver, "MAX_WAKES_PER_WINDOW", 1000)
    gen = st["generation"]
    assert receiver.claim_next(store, st, gen, "hook", time.time()) is not None
    assert receiver.claim_next(store, st, gen, "hook", time.time()) is not None
    assert receiver.claim_next(store, st, gen, "hook", time.time()) is None
    assert st["state"] == "stopped"
    assert st["stop_reason"] == "ceiling"
    assert _state(data)["stop_reason"] == "ceiling"

    # Window cap: the second event stays pending.
    data2 = tmp_path / "data2"
    store2 = _mk_store(data2, SID_B)
    st2 = _arm_in_process(store2)
    _write_spool(store2, _event_id())
    _write_spool(store2, _event_id())
    receiver.ingest(store2, st2, receiver.FixtureSource(store2.spool), time.time())
    store2.save(st2)
    monkeypatch.setattr(receiver, "MAX_WAKES_PER_ARM", 20)
    monkeypatch.setattr(receiver, "COOLDOWN_SECONDS", 0)
    monkeypatch.setattr(receiver, "MAX_WAKES_PER_WINDOW", 1)
    gen2 = st2["generation"]
    assert receiver.claim_next(store2, st2, gen2, "hook", time.time()) is not None
    assert receiver.claim_next(store2, st2, gen2, "hook", time.time()) is None
    assert len(st2["pending"]) == 1


# ------------------------------------------------------------------ T15


def test_pre_listen_events_discarded(tmp_path: Path) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    _write_spool(store, _event_id())
    _write_spool(store, _event_id())
    st = store.load()
    result, fields = receiver.do_listen(store, st, ["probe"], None, time.time())
    store.save(st)
    assert result == "armed"
    assert fields["discarded"] == 2
    assert st["counters"]["discarded"] == 2
    assert st["pending"] == []
    assert st["last_event"]["outcome"] == "discarded_before_listen"
    assert receiver.claim_next(store, st, st["generation"], "hook", time.time()) is None
    kinds = [(r["t"], r.get("why")) for r in _journal(data)]
    assert ("discard", "before_listen") in kinds


# ------------------------------------------------------------------ T16


def test_unknown_turn_marker_ignored(tmp_path: Path) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    before = dict(st["counters"])
    changed = receiver.observe_turn(
        store, st, "done\nAGENTS_COLLECTIVE_TURN evt_0123456789abcdef0123456789abcdef", time.time()
    )
    assert changed is False
    assert st["counters"] == before


# ------------------------------------------------------------------ T17


def test_disabled_kill_switch_silences_everything(tmp_path: Path) -> None:
    data = tmp_path / "data"
    arm(data, tmp_path)
    proc = run_cli(data, "disable", "--data-dir", str(data))
    assert proc.returncode == 0
    for payload in (
        upe(SID, tmp_path, "probe"),
        stop_payload(SID),
        {
            "hook_event_name": "SessionStart",
            "session_id": SID,
            "source": "startup",
            "cwd": str(tmp_path),
        },
        {
            "hook_event_name": "PostToolUse",
            "session_id": SID,
            "tool_name": "Bash",
            "tool_input": {"command": "printf collective-wake-probe"},
        },
    ):
        rc, out, err, _e = hook_run(data, payload)
        assert rc == 0 and out == b"" and err == b""
    listen = run_cli(data, "listen", "--data-dir", str(data), "--session", SID, "probe")
    assert listen.stdout == "" and listen.returncode == 0


# ------------------------------------------------------------------ T18


@pytest.mark.parametrize(
    "case",
    [
        "garbage",
        "oversize",
        "missing_data_dir",
        "relative_data_dir",
        "symlinked_wake",
        "invalid_session",
    ],
)
def test_hook_fail_safe(tmp_path: Path, case: str) -> None:
    data = tmp_path / "data"
    arm(data, tmp_path)
    payload: Any = stop_payload(SID)
    env: dict[str, str] | None = None
    if case == "garbage":
        payload = b"\xff not json {"
    elif case == "oversize":
        payload = b"x" * (receiver.MAX_INPUT + 10)
    elif case == "missing_data_dir":
        env = {"PATH": os.environ["PATH"]}
    elif case == "relative_data_dir":
        env = _env(None, CLAUDE_PLUGIN_DATA="relative/dir")
    elif case == "symlinked_wake":
        wake = data / "wake"
        moved = tmp_path / "moved_wake"
        wake.rename(moved)
        os.symlink(moved, wake)
    elif case == "invalid_session":
        payload = stop_payload("bad id with spaces")
    rc, out, err, elapsed = hook_run(data, payload, env=env)
    assert rc == 0
    assert out == b"" and err == b""
    assert elapsed < 2.5


# ------------------------------------------------------------------ T19


def test_probe_evidence(tmp_path: Path) -> None:
    data = tmp_path / "data"
    cwd = tmp_path
    arm(data, cwd, SID, "probe")
    arm(data, cwd, SID_B, "")  # probe off
    arm(data, cwd, SID_C, "probe")

    def post(sid: str, command: str) -> None:
        rc, out, err, _e = hook_run(
            data,
            {
                "hook_event_name": "PostToolUse",
                "session_id": sid,
                "tool_name": "Bash",
                "tool_input": {"command": command},
            },
        )
        assert rc == 0 and out == b"" and err == b""

    post(SID, "printf collective-wake-probe")
    assert _state(data, SID)["probe_ran_at"] is not None

    post(SID_B, "printf collective-wake-probe")
    assert _state(data, SID_B)["probe_ran_at"] is None

    post(SID_C, "ls -la")
    assert _state(data, SID_C)["probe_ran_at"] is None


# ------------------------------------------------------------------ T20


def _channel_handshake(proc: subprocess.Popen, protocol: str) -> dict:
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(
        (
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": protocol,
                        "capabilities": {},
                        "clientInfo": {"name": "t", "version": "0"},
                    },
                }
            )
            + "\n"
        ).encode()
    )
    proc.stdin.flush()
    line = _read_line(proc, 10)
    assert line is not None
    return json.loads(line)["result"]


def _read_line(proc: subprocess.Popen, timeout: float) -> str | None:
    assert proc.stdout is not None
    selector = selectors.DefaultSelector()
    selector.register(proc.stdout, selectors.EVENT_READ)
    try:
        if not selector.select(timeout):
            return None
    finally:
        selector.close()
    line = proc.stdout.readline()
    return line.decode("utf-8") if line else None


def _channel_flow(data: Path, cwd: Path, interpreter: str | None = None) -> None:
    store = _mk_store(data)
    receiver.write_host_file(store, SID, {"pid": os.getpid(), "start": None, "cwd": str(cwd)})
    proc = subprocess.Popen(  # noqa: S603
        [interpreter or sys.executable, "-B", str(RECEIVER), "serve-channel"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_env(data),
    )
    try:
        result = _channel_handshake(proc, "2026-07-28")
        assert result["protocolVersion"] == "2025-11-25"
        assert result["capabilities"] == {"experimental": {"claude/channel": {}}}
        assert "instructions" not in result
        assert proc.stdin is not None
        proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        proc.stdin.flush()

        # Bind and claim: listen on the channel once the server holds its lease.
        rc, out, _err, _e = hook_run(data, upe(SID, cwd, "channel probe"), interpreter=interpreter)
        assert rc == 0
        assert expansion_text(out).startswith("AGENTS_COLLECTIVE_LISTEN result=armed")
        assert "channel_registration=unverified" in expansion_text(out)

        event_id = _emit_cli_with(data, interpreter)
        line = _read_line(proc, 10)
        assert line is not None
        message = json.loads(line)
        assert message["method"] == "notifications/claude/channel"
        assert message["params"] == {
            "content": f"AGENTS_COLLECTIVE_EVENT {event_id}",
            "meta": {"event_id": event_id},
        }

        stop = run_cli(
            data, "stop", "--data-dir", str(data), "--session", SID, interpreter=interpreter
        )
        assert "result=stopped" in stop.stdout
        _emit_cli_with(data, interpreter)
        assert _read_line(proc, 1.5) is None

        proc.stdin.close()
        assert proc.wait(timeout=10) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_channel_server_protocol_and_dispatch(tmp_path: Path) -> None:
    data = tmp_path / "data"
    _channel_flow(data, tmp_path)


def test_channel_server_protocol_echoes_supported_version(tmp_path: Path) -> None:
    data = tmp_path / "data"
    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-B", str(RECEIVER), "serve-channel"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_env(data),
    )
    try:
        result = _channel_handshake(proc, "2025-06-18")
        assert result["protocolVersion"] == "2025-06-18"
        assert result["serverInfo"]["name"] == "agents-collective-events"
    finally:
        assert proc.stdin is not None
        proc.stdin.close()
        proc.wait(timeout=10)


# ------------------------------------------------------------------ T21


def test_channel_listen_refused_when_unbound(tmp_path: Path) -> None:
    data = tmp_path / "data"
    _mk_store(data)
    proc = run_cli(data, "listen", "--data-dir", str(data), "--session", SID, "channel")
    assert proc.returncode == 0
    assert "result=refused reason=channel_unbound" in proc.stdout


# ------------------------------------------------------------------ T22


def test_hook_surface_stop_is_bookkeeping_only_for_channel(tmp_path: Path) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    channel_state = receiver.default_state()
    channel_state.update(
        {"state": "armed", "surface": "channel", "dispatched_unobserved": ["evt_channel0001"]}
    )
    store.state_path.write_text(json.dumps(channel_state), encoding="utf-8")
    rc, out, err, elapsed = hook_run(
        data, stop_payload(SID, "AGENTS_COLLECTIVE_TURN evt_channel0001")
    )
    assert rc == 0 and out == b"" and err == b""
    assert elapsed < 2.5
    state = _state(data)
    assert state["counters"]["turn_observed"] == 1
    assert state["dispatched_unobserved"] == []


# ------------------------------------------------------------------ T23


def test_files_private_and_atomic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    arm(data, tmp_path)
    _emit_cli(data)
    hook_run(data, stop_payload(SID), timeout=20)  # pending event: waiter dispatches, exit 2
    wake = data / "wake"
    for root, dirs, files in os.walk(wake):
        for name in dirs:
            assert stat.S_IMODE(os.stat(os.path.join(root, name)).st_mode) == 0o700, name
        for name in files:
            assert not name.endswith(".tmp"), name
            assert stat.S_IMODE(os.stat(os.path.join(root, name)).st_mode) == 0o600, name

    store = _store(data)
    monkeypatch.setattr(receiver, "JOURNAL_MAX_LINES", 10)
    monkeypatch.setattr(receiver, "JOURNAL_KEEP", 5)
    st = store.load()
    for index in range(12):
        store.journal("dup", f"evt_compact{index:04d}")
    store.save(st)
    assert len(store.journal_path.read_bytes().splitlines()) == 5


# ------------------------------------------------------------------ T24


def test_event_source_interface(tmp_path: Path) -> None:
    store = _mk_store(tmp_path / "data")
    with pytest.raises(NotImplementedError):
        receiver.CollectiveReplaySource().poll(1)
    with pytest.raises(NotImplementedError):
        receiver.CollectiveReplaySource().ack([])
    with pytest.raises(NotImplementedError):
        receiver.make_source("collective", store)
    source = receiver.make_source("fixture", store)
    assert callable(source.poll) and callable(source.ack)


# ------------------------------------------------------------------ T25


def test_prompt_rearm_mode_gate(tmp_path: Path) -> None:
    data = tmp_path / "data"
    cwd = tmp_path
    rc, out, _err, _e = hook_run(data, upe(SID, cwd, "probe"))
    assert rc == 0
    rc, out, err, elapsed = hook_run(
        data, {"hook_event_name": "UserPromptSubmit", "session_id": SID}
    )
    assert rc == 0 and out == b"" and err == b""
    assert elapsed < 2.5
    assert _state(data)["lease"] is None

    # Second session, prompt-rearm: UserPromptSubmit arms the waiter.
    rc, out, _err, _e = hook_run(data, upe(SID_B, cwd, "probe prompt-rearm"))
    assert "rearm=stop+prompt" in expansion_text(out)
    waiter = hook_start(data, {"hook_event_name": "UserPromptSubmit", "session_id": SID_B})
    time.sleep(0.5)
    status = run_cli(data, "status", "--data-dir", str(data), "--session", SID_B)
    assert "via=UserPromptSubmit" in status.stdout
    assert "waiter=alive" in status.stdout
    event_id = _emit_cli(data, SID_B)
    out_w, err_w = _finish(waiter, 20)
    assert waiter.returncode == 2 and out_w == b""
    assert err_w == f"AGENTS_COLLECTIVE_EVENT {event_id}\n".encode()


# ------------------------------------------------------------------ T26


def test_unarmed_sessions_are_inert(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    cwd = tmp_path
    payloads: list[tuple[Any, str | None]] = [
        (
            {
                "hook_event_name": "SessionStart",
                "session_id": SID,
                "source": "startup",
                "cwd": str(cwd),
            },
            None,
        ),
        (
            {
                "hook_event_name": "SessionStart",
                "session_id": SID,
                "source": "resume",
                "cwd": str(cwd),
            },
            None,
        ),
        (stop_payload(SID), None),
        ({"hook_event_name": "UserPromptSubmit", "session_id": SID}, None),
        ({"hook_event_name": "SessionEnd", "session_id": SID}, None),
        (
            {
                "hook_event_name": "PostToolUse",
                "session_id": SID,
                "tool_name": "Bash",
                "tool_input": {"command": "printf collective-wake-probe"},
            },
            None,
        ),
        (upe(SID, cwd, cmd="collective-claude-wake-probe:status", args=""), "state=idle"),
        (upe(SID, cwd, cmd="collective-claude-wake-probe:stop", args=""), "result=not_armed"),
        (upe(SID, cwd, cmd="review", args=""), None),
    ]
    for payload, expected in payloads:
        rc, out, err, _e = hook_run(data, payload)
        assert rc == 0, payload
        assert err == b""
        if expected is None:
            assert out == b""
        else:
            assert expected in expansion_text(out)
    assert os.listdir(data) == []

    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-B", str(RECEIVER), "serve-channel"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_env(data),
    )
    result = _channel_handshake(proc, "2026-07-28")
    assert "instructions" not in result
    assert proc.stdin is not None
    proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
    proc.stdin.flush()
    time.sleep(1.5)
    proc.stdin.close()
    out, err = _finish(proc, 10)
    assert proc.returncode == 0
    assert b"notifications/claude/channel" not in out
    assert err == b""
    assert os.listdir(data) == []


# ------------------------------------------------------------------ T27


def test_ingest_ignores_in_flight_temp_files(tmp_path: Path) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    tmp_spool_a = store.spool / ".emit-x.123.tmp"
    tmp_spool_b = store.spool / "evt_0123456789abcdef.json.tmp"
    tmp_session = store.root / ".emit-evt_0123456789abcdef.1.tmp"
    for path in (tmp_spool_a, tmp_spool_b, tmp_session):
        path.write_text("partial", encoding="utf-8")

    source = receiver.FixtureSource(store.spool)
    receiver.ingest(store, st, source, time.time())
    store.save(st)
    assert tmp_spool_a.exists() and tmp_spool_b.exists() and tmp_session.exists()
    assert st["counters"]["rejected"] == 0
    assert st["counters"]["received"] == 0

    event_id = _emit_cli(data)
    dup = run_cli(data, "fixture-emit", "--data-dir", str(data), "--session", SID, "--id", event_id)
    assert dup.returncode == 1
    assert dup.stdout.strip() == "refused duplicate_pending"
    leftovers = [p for p in store.root.glob(".emit-*.tmp") if p != tmp_session]
    assert leftovers == [], "fixture-emit must not leave its own temp file behind"


# ------------------------------------------------------------------ T28


def _system_python_39() -> bool:
    version = _python_version(SYSTEM_PY)
    return version is not None and (3, 9) <= version < (3, 10)


@pytest.mark.skipif(not _system_python_39(), reason="/usr/bin/python3 is not 3.9 on this machine")
def test_receiver_runs_on_system_python39(tmp_path: Path) -> None:
    data = tmp_path / "data"
    interp = str(SYSTEM_PY)
    help_run = subprocess.run(  # noqa: S603
        [interp, "-B", str(RECEIVER), "--help"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert help_run.returncode == 0
    _waiter_flow(data, tmp_path, interpreter=interp)
    _channel_flow(data, tmp_path, interpreter=interp)


@pytest.mark.parametrize("surface", ["hook", "channel"])
@pytest.mark.parametrize("action", ["stop", "disable"])
def test_control_serializes_final_wake(  # noqa: PLR0915
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, surface: str, action: str
) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    st["surface"] = surface
    store.save(st)
    _write_spool(store, _event_id())
    entered = Event()
    release = Event()
    contending = Event()
    outputs = []
    original_lock = receiver.fcntl.flock

    def checked_lock(fd: int, operation: int) -> None:
        try:
            original_lock(fd, operation)
        except BlockingIOError:
            if operation & receiver.fcntl.LOCK_EX:
                contending.set()
            raise

    def pause_emission(_stream: Any, payload: bytes) -> bool:
        entered.set()
        assert release.wait(5)
        outputs.append(payload)
        return True

    monkeypatch.setattr(receiver.fcntl, "flock", checked_lock)
    monkeypatch.setattr(receiver, "emit_wake", pause_emission)
    server = receiver.ChannelServer(data)
    server.initialized = True
    server.next_bind = float("inf")
    server.store = store

    def dispatch() -> None:
        if surface == "hook":
            receiver.wait_loop(store, st["generation"], os.getpid(), time.monotonic() + 5)
        else:
            server.tick(time.time())

    def control() -> str | int:
        if action == "stop":
            return receiver.op_stop(data, SID, None)
        return receiver.main(["disable", "--data-dir", str(data)])

    with ThreadPoolExecutor(max_workers=2) as pool:
        emitter = pool.submit(dispatch)
        try:
            assert entered.wait(5)
            stopper = pool.submit(control)
            assert contending.wait(1)
            assert not stopper.done()
        finally:
            release.set()
        emitter.result(timeout=5)
        result = stopper.result(timeout=5)
        assert result == 0 or "result=stopped" in result

    _write_spool(store, _event_id())
    server.next_tick = 0
    dispatch()
    assert len(outputs) == 1


@pytest.mark.parametrize("surface", ["hook", "channel"])
def test_disable_enable_requires_fresh_listen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, surface: str
) -> None:
    data = tmp_path / "data"
    store = _mk_store(data)
    st = _arm_in_process(store)
    st["surface"] = surface
    st["pending"] = [_event_id()]
    store.save(st)
    stale = _write_spool(store, _event_id())
    assert receiver.main(["disable", "--data-dir", str(data)]) == 0
    assert receiver.main(["enable", "--data-dir", str(data)]) == 0
    outputs = []
    monkeypatch.setattr(
        receiver, "emit_wake", lambda _stream, payload: outputs.append(payload) or True
    )
    server = receiver.ChannelServer(data)
    server.initialized = True
    server.next_bind = float("inf")
    server.store = store
    if surface == "hook":
        assert receiver.hook_stop(store, "Stop", stop_payload(SID)) == 0
    else:
        server.tick(time.time())
    assert outputs == []
    assert stale.exists()

    host = {"pid": server.host, "start": None, "cwd": str(tmp_path)}
    if surface == "channel":
        # The inactive channel still publishes the heartbeat required to rearm.
        assert receiver.channel_bound(store.load(), server.host, time.time())
    assert "result=armed" in receiver.op_listen(data, SID, [surface], host, None)
    assert not stale.exists()
    assert store.load()["pending"] == []
    fresh = _write_spool(store, _event_id())
    if surface == "hook":
        assert receiver.hook_stop(store, "Stop", stop_payload(SID)) == 2
    else:
        server.next_tick = 0
        server.tick(time.time())
    assert len(outputs) == 1 and fresh.stem.encode() in outputs[0]


def test_wake_write_to_full_pipe_returns_without_buffering() -> None:
    read_fd, write_fd = os.pipe()
    try:
        with os.fdopen(write_fd, "wb") as output:
            os.set_blocking(output.fileno(), False)
            with pytest.raises(BlockingIOError):
                while True:
                    os.write(output.fileno(), b"x" * 512)
            os.set_blocking(output.fileno(), True)
            assert receiver.emit_wake(output, b"wake\n") is False
            assert os.get_blocking(output.fileno())
    finally:
        os.close(read_fd)


@pytest.mark.parametrize("surface", ["hook", "channel"])
@pytest.mark.parametrize(
    "case",
    [
        "eligible",
        "legacy",
        "unavailable",
        "canceled",
        "reset",
        "stale",
        "handoff",
        "conflict",
        "denied",
    ],
)
@pytest.mark.parametrize("installed", [False, True])
def test_live_delivery_fenced_checkpoint(tmp_path, monkeypatch, surface, case, installed):
    import importlib

    if installed and surface != "hook":
        pytest.skip("installed package exposes only Desktop hooks")
    if not installed and case in {"handoff", "conflict", "denied"}:
        pytest.skip("acquire retry is scoped to the installed package")
    path = _ROOT / "plugins/claude-code/scripts/receiver.py" if installed else RECEIVER
    receiver = _load(path) if installed else globals()["receiver"]
    monkeypatch.syspath_prepend(str(path.parent))
    a2a_client = importlib.import_module("listener" if installed else "a2a_client")

    tenant = "00000000-0000-0000-0000-000000000001/00000000-0000-0000-0000-000000000002"
    fence = "00000000-0000-0000-0000-000000000003"
    store = receiver.ensure_store(tmp_path, SID)
    key = store.wake / "listener.key"
    key.write_bytes(b"acl_12345678_" + b"k" * 43)
    key.chmod(0o600)
    calls = []

    class FakeAPI:
        def __init__(self, credential):
            assert credential.startswith("acl_")

        def request(self, method, params, timeout=3):
            calls.append(method)
            assert params["tenant"] == tenant
            if method == "AcquireListener":
                assert "fence" not in params and "takeover" not in params
                if case == "conflict" or (case == "handoff" and len(calls) == 1):
                    raise a2a_client.LeaseConflict("busy")
                if case == "denied":
                    raise a2a_client.Refused("denied")
                return {"fence": fence, "expiresAt": "2099-01-01T00:00:00Z"}
            assert params["fence"] == fence
            if method == "ReplayDeliveries":
                assert params["waitSeconds"] == 0
                return {
                    "cursor": "signed",
                    "resetRequired": case == "reset",
                    "events": []
                    if case == "reset"
                    else [
                        {
                            "sequence": "5",
                            "kind": "canceled" if case == "canceled" else "submitted",
                            "version": 1,
                        }
                    ],
                }
            if method == "FetchDelivery":
                assert params["sequence"] == "5"
                if case == "stale":
                    raise a2a_client.Refused("fence")
                return {
                    "available": case != "unavailable",
                    "task": {"secret": SENTINEL},
                    **({} if case == "legacy" else {"reference": "A" * 98 + "=="}),
                }
            assert method == "ReleaseListener"
            return {}

    monkeypatch.setattr(a2a_client, "A2AClient", FakeAPI)
    state = receiver.default_state()
    state.update(state="armed", surface=surface, arm_id="armed123")
    state["live"] = {"tenant": tenant, "cursor": None, "events": []}
    source = receiver.LiveDelivery()
    with store.lock():
        store.save(state)
        if case in {"handoff", "conflict"}:
            assert source.step(store, state, 0, surface) is None
            assert source.step(store, state, 0, surface) is None
            assert calls == ["AcquireListener"]
            assert store.load()["live"]["cursor"] is None
            source.acquire_after = 0
        if case == "conflict":
            source.acquire_until = -1
        if case in {"reset", "stale", "conflict", "denied"}:
            with pytest.raises((receiver.Refused, a2a_client.Refused)):
                source.step(store, state, 0, surface)
            assert len(store.load()["live"]["events"]) == (1 if case == "stale" else 0)
        else:
            marker = source.step(store, state, 0, surface)
            assert bool(marker) == (case in {"eligible", "legacy", "handoff"})
            assert source.reference == (
                "A" * 98 + "==" if case in {"eligible", "handoff"} else None
            )
            assert store.load()["live"]["events"] == []
            assert store.load()["live"]["cursor"] == "signed"
            assert store.load()["counters"]["dispatch_attempted"] == (
                case in {"eligible", "legacy", "handoff"}
            )
    source.close()
    assert calls[0] == "AcquireListener"
    assert calls[-1] == ("AcquireListener" if case in {"conflict", "denied"} else "ReleaseListener")
    assert SENTINEL not in store.state_path.read_text()
    if store.journal_path.exists():
        assert SENTINEL not in store.journal_path.read_text()


def test_installed_desktop_hook_inert_without_opt_in(tmp_path):
    installed = _ROOT / "plugins/claude-code/scripts/receiver.py"
    env = _env(tmp_path / "data")
    listen = upe(SID, tmp_path, "")
    listen.update(command_name="agents-collective:listen", prompt="/agents-collective:listen")
    for payload in (stop_payload(SID), listen):
        run = subprocess.run(  # noqa: S603
            [sys.executable, str(installed), "hook"],
            input=json.dumps(payload).encode(),
            capture_output=True,
            env=env,
            timeout=5,
            check=False,
        )
        assert (run.returncode, run.stderr) == (0, b"")
        if payload is listen:
            assert b"reason=expected_live" in run.stdout
        else:
            assert run.stdout == b""
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("mode", ["referenced", "legacy", "invalid_workspace"])
def test_installed_desktop_wake_frame(tmp_path, monkeypatch, mode):
    path = _ROOT / "plugins/claude-code/scripts/receiver.py"
    installed = _load(path)
    monkeypatch.syspath_prepend(str(path.parent))
    store = installed.ensure_store(tmp_path, SID)
    state = installed.default_state()
    workspace = "00000000-0000-0000-0000-000000000001"
    agent = "00000000-0000-0000-0000-000000000002"
    tenant = f"{workspace}/{agent}" if mode != "invalid_workspace" else SENTINEL
    state.update(state="armed", live={"tenant": tenant})
    store.save(state)
    monkeypatch.setattr(installed.os, "getppid", lambda: 2)
    monkeypatch.setattr(installed, "pid_alive", lambda _: True)
    outputs = []
    event_id = "evt_" + "1" * 32
    reference = "A" * 98 + "=="
    live = installed.LiveDelivery()
    live.params = {"tenant": tenant}
    live.reference = None if mode == "legacy" else reference
    monkeypatch.setattr(live, "step", lambda *_args: event_id)
    monkeypatch.setattr(installed, "emit_wake", lambda _stream, data: outputs.append(data) or True)

    assert installed._wait_loop(store, 0, 2, float("inf"), live) == 2
    assert len(outputs) == 1 and len(outputs[0]) <= 512
    notice = outputs[0].decode()
    marker = f"AGENTS_COLLECTIVE_EVENT {event_id}"
    if mode == "referenced":
        assert notice.splitlines()[0] == f"{marker} workspace={workspace} reference={reference}"
        assert "a2a_fetch_delivery" in notice
        assert "AGENTS_COLLECTIVE_TURN" in notice
    else:
        assert notice == f"{marker}\n"
    assert agent not in notice and SENTINEL not in notice


@pytest.mark.parametrize("acquire_succeeded", [False, True])
def test_installed_stop_during_handoff(tmp_path, monkeypatch, acquire_succeeded):
    installed = _load(_ROOT / "plugins/claude-code/scripts/receiver.py")
    store = installed.ensure_store(tmp_path, SID)
    state = installed.default_state()
    state.update(state="armed", live={"failed": False})
    store.save(state)
    monkeypatch.setattr(installed.os, "getppid", lambda: 2)
    monkeypatch.setattr(installed, "pid_alive", lambda _: True)
    monkeypatch.syspath_prepend(str(_ROOT / "plugins/claude-code/scripts"))

    calls = []
    emitted = []

    class Handoff:
        def step(self, *_args):
            calls.append("acquire")

        def close(self):
            if acquire_succeeded:
                calls.append("release")

    def stop_between_iterations(_seconds):
        assert "result=stopped" in installed.op_stop(tmp_path, SID, None)

    monkeypatch.setattr(installed, "LiveDelivery", Handoff)
    monkeypatch.setattr(installed.time, "sleep", stop_between_iterations)
    monkeypatch.setattr(installed, "emit_wake", lambda *_args: emitted.append(True))
    assert installed.wait_loop(store, 0, 2, float("inf")) == 0
    assert calls == (["acquire", "release"] if acquire_succeeded else ["acquire"])
    assert not emitted

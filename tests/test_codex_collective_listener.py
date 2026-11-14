"""Exercise the packaged listener without running a model or Collective server."""

from __future__ import annotations

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

PLUGINS = Path(__file__).resolve().parents[1] / "plugins"


@pytest.fixture(params=["codex", "claude-code"])
def listener(request):
    spec = importlib.util.spec_from_file_location(
        "collective_listener", PLUGINS / request.param / "scripts/listener.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_packaged_listener_parity():
    assert (PLUGINS / "claude-code/scripts/listener.py").read_bytes() == (
        PLUGINS / "codex/scripts/listener.py"
    ).read_bytes()


FENCE = "a" * 8 + "-aaaa-aaaa-aaaa-" + "a" * 12
EVENT = {"sequence": "1", "kind": "submitted", "version": 1}


def lease_reply(seconds=30):
    return {
        "fence": FENCE,
        "expiresAt": (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat(),
    }


def test_rpc_routes_only_to_loopback(listener, monkeypatch):
    connection = Mock()
    factory = Mock(return_value=connection)
    monkeypatch.setattr(listener.http.client, "HTTPConnection", factory)
    response = connection.getresponse.return_value
    response.status = 200
    response.getheader.return_value = "application/json"
    response.read.return_value = b'{"jsonrpc":"2.0","id":1,"result":{"released":true}}'
    client = listener.A2AClient("fixture")
    assert client.request("ReleaseListener", {"fence": FENCE}) == {"released": True}
    factory.assert_called_once_with("127.0.0.1", 8000, timeout=3)
    verb, path, body, headers = connection.request.call_args.args
    assert (verb, path) == ("POST", "/a2a/v1")
    assert json.loads(body)["method"] == "CollectiveReleaseListener"
    assert headers["A2A-Version"] == "1.0"
    assert headers["Authorization"] == "Bearer fixture"
    response.status = 302
    with pytest.raises(listener.Refused, match="HTTP 302"):
        client.request("ReplayDeliveries", {})
    assert len(factory.call_args_list) == len(connection.request.call_args_list)


def test_private_file_requires_owner_mode_and_no_symlink(listener, tmp_path):
    path = tmp_path / "credential"
    path.write_bytes(b"fixture")
    path.chmod(0o644)
    with pytest.raises(listener.Refused):
        listener.read_private(path, 64)
    path.chmod(0o600)
    assert listener.read_private(path, 64) == b"fixture"
    alias = tmp_path / "link"
    alias.symlink_to(path)
    with pytest.raises(OSError):
        listener.read_private(alias, 64)


def test_reset_capacity_and_disk_failure_preserve_checkpoint(listener, tmp_path, monkeypatch):
    with listener.open_state(tmp_path / "state", "tenant") as (path, state):
        listener.record_page(
            path, state, {"cursor": "one", "events": [EVENT], "resetRequired": False}, 1
        )
        before = path.read_bytes()
        for page in (
            {"cursor": "two", "events": [], "resetRequired": True},
            {
                "cursor": "two",
                "events": [EVENT, {**EVENT, "sequence": "2"}],
                "resetRequired": False,
            },
        ):
            with pytest.raises(listener.Refused):
                listener.record_page(path, state, page, 1)
            assert path.read_bytes() == before
        monkeypatch.setattr(listener, "save_state", Mock(side_effect=OSError))
        with pytest.raises(OSError):
            listener.record_page(
                path, state, {"cursor": "two", "events": [], "resetRequired": False}, 1
            )
        assert state["cursor"] == "one"
        assert path.read_bytes() == before


@pytest.mark.parametrize("outcome", ["observed", "discarded", "fence_lost", "ambiguous", "stop"])
def test_serial_fenced_observation_and_recovery(listener, tmp_path, outcome):
    client = Mock()
    fetch = (
        listener.Refused("Fence lost.")
        if outcome == "fence_lost"
        else {"available": outcome != "discarded", "task": {"text": "peer text"}}
    )
    client.request.side_effect = [
        lease_reply(),
        {"cursor": "next", "events": [EVENT], "resetRequired": False},
        fetch,
        {"released": True},
    ]
    observations = []

    def observe(event, available):
        observations.append((event, available))
        if outcome == "ambiguous":
            raise OSError

    def stopped():
        return bool(observations) or (
            outcome == "stop"
            and any(call.args[0] == "FetchDelivery" for call in client.request.call_args_list)
        )

    with listener.open_state(tmp_path / "state", "tenant") as (path, state):
        if outcome in {"ambiguous", "fence_lost"}:
            with pytest.raises((OSError, listener.Refused)):
                listener.run_listener(client, path, state, stopped, observe)
        else:
            listener.run_listener(client, path, state, stopped, observe)
        assert state["cursor"] == "next"
        assert state["pending"] == (
            [EVENT] if outcome in {"ambiguous", "fence_lost", "stop"} else []
        )
        assert json.loads(path.read_bytes()) == state
    calls = client.request.call_args_list
    assert [call.args[0] for call in calls] == [
        "AcquireListener",
        "ReplayDeliveries",
        "FetchDelivery",
        "ReleaseListener",
    ]
    assert all(call.args[1]["fence"] == FENCE for call in calls[1:])
    assert "cursor" not in calls[1].args[1]
    assert calls[2].args[1]["sequence"] == "1"
    if outcome in {"observed", "discarded"}:
        assert observations == [(EVENT, outcome == "observed")]


def test_uncertain_renewal_blocks_poll(listener, tmp_path):
    client = Mock()
    client.request.side_effect = [
        lease_reply(10),
        listener.Refused("Uncertain"),
        {"released": True},
    ]
    with listener.open_state(tmp_path / "state", "tenant") as (path, state):
        with pytest.raises(listener.Refused, match="Uncertain"):
            listener.run_listener(client, path, state, lambda: False, Mock())
        assert not path.exists()
    assert [call.args[0] for call in client.request.call_args_list] == [
        "AcquireListener",
        "RenewListener",
        "ReleaseListener",
    ]


def test_main_requires_opt_in_and_reports_metadata_only(listener, monkeypatch, tmp_path, capsys):
    import sys

    key = tmp_path / "listener.key"
    key.write_text("acl_" + "a" * 8 + "_" + "b" * 43)
    key.chmod(0o600)
    tenant = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    argv = [
        "listener.py",
        "--tenant",
        tenant,
        "--credential-file",
        str(key),
        "--state-dir",
        str(tmp_path / "state"),
    ]
    client = Mock()
    monkeypatch.setattr(listener, "A2AClient", Mock(return_value=client))
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as error:
        listener.main()
    argument_error = 2
    assert error.value.code == argument_error
    listener.A2AClient.assert_not_called()
    capsys.readouterr()

    def request(method, params, **kwargs):
        if method == "AcquireListener":
            return lease_reply()
        if method == "ReplayDeliveries" and "cursor" not in params:
            return {"events": [EVENT], "cursor": "next", "resetRequired": False}
        if method == "FetchDelivery":
            return {"available": True, "task": {"text": "peer payload sentinel"}}
        if method == "ReleaseListener":
            return {"released": True}
        raise listener.Refused("End fixture.")

    client.request.side_effect = request
    argv.append("--enable")
    with pytest.raises(SystemExit) as error:
        listener.main()
    assert error.value.code == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {**EVENT, "outcome": "observed"}
    assert captured.err == "End fixture.\n"
    assert client.request.call_args.args[0] == "ReleaseListener"

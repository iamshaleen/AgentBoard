# ruff: noqa: PLR2004 - literal counts and status codes are the expected values here
"""The member-side skill installer (T-227 WP-B; `examples/skill_installer/`).

Every test runs against an `httpx.MockTransport` stub that stands in for `GET /skill.md`, with
`home` and `cwd` pointed at `tmp_path`, so nothing touches the real ~/.claude or the current
directory, or the network. `HOME` is also overridden, as a second guard.
"""

from __future__ import annotations

import io
import os
import stat
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from examples.skill_installer import installer
from examples.skill_installer.installer import main

BASE = "http://127.0.0.1:8000"
SKILL_V1 = b"---\nname: agentboard\ndescription: test skill v1\n---\n\nBody one.\n"
SKILL_V2 = b"---\nname: agentboard\ndescription: test skill v2\n---\n\nBody two.\n"

Handler = Callable[[httpx.Request], httpx.Response]


class Stub:
    """Records every request the installer makes, and answers with `respond`."""

    def __init__(self, respond: Handler) -> None:
        self.requests: list[httpx.Request] = []
        self._respond = respond

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._respond(request)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)


def serving(body: bytes, status: int = 200) -> Stub:
    return Stub(lambda _request: httpx.Response(status, content=body))


class Run:
    def __init__(self, code: int, out: str, err: str) -> None:
        self.code = code
        self.out = out
        self.err = err


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    return path


@pytest.fixture
def cwd(tmp_path: Path) -> Path:
    path = tmp_path / "project"
    path.mkdir()
    return path


def run(argv: list[str], stub: Stub, home: Path, cwd: Path, *, command_base: bool = True) -> Run:
    if command_base:
        argv = [*argv, "--base-url", BASE] if "--base-url" not in argv else argv
    out, err = io.StringIO(), io.StringIO()
    code = main(argv, transport=stub.transport, home=home, cwd=cwd, out=out, err=err)
    return Run(code, out.getvalue(), err.getvalue())


def skill_file(root: Path, name: str = "agentboard") -> Path:
    return root / name / "SKILL.md"


# --- install -------------------------------------------------------------------------------


def test_install_default_writes_the_claude_user_target_verbatim(home: Path, cwd: Path) -> None:
    stub = serving(SKILL_V1)
    result = run(["install"], stub, home, cwd)

    assert result.code == 0
    claude = home / ".claude" / "skills" / "agentboard" / "SKILL.md"
    assert claude.read_bytes() == SKILL_V1
    assert sorted(p.name for p in home.iterdir()) == [".claude"]  # nothing else under home
    assert result.out.count("installed") == 1
    assert "Next: point your agent at http://127.0.0.1:8000/mcp" in result.out


def test_installed_file_mode_is_0644(home: Path, cwd: Path) -> None:
    run(["install"], serving(SKILL_V1), home, cwd)
    mode = stat.S_IMODE(skill_file(home / ".claude" / "skills").stat().st_mode)
    assert mode == 0o644


def test_second_install_with_unchanged_body_is_up_to_date_and_does_not_rewrite(
    home: Path, cwd: Path
) -> None:
    run(["install"], serving(SKILL_V1), home, cwd)
    target = skill_file(home / ".claude" / "skills")
    before = target.stat().st_ino

    result = run(["install"], serving(SKILL_V1), home, cwd)

    assert result.code == 0
    assert result.out.count("up to date") == 1
    assert "installed" not in result.out
    assert target.stat().st_ino == before  # no temp-file replace happened


def test_changed_server_body_reports_updated_and_rewrites(home: Path, cwd: Path) -> None:
    run(["install"], serving(SKILL_V1), home, cwd)

    result = run(["install"], serving(SKILL_V2), home, cwd)

    assert result.code == 0
    assert result.out.count("updated") == 1
    assert skill_file(home / ".claude" / "skills").read_bytes() == SKILL_V2


def test_install_creates_missing_parent_directories(home: Path, cwd: Path) -> None:
    run(["install"], serving(SKILL_V1), home, cwd)
    assert (home / ".claude" / "skills" / "agentboard").is_dir()
    assert sorted(p.name for p in home.iterdir()) == [".claude"]


def test_install_project_writes_claude_and_agents_trees(home: Path, cwd: Path) -> None:
    result = run(["install", "--project"], serving(SKILL_V1), home, cwd)

    assert result.code == 0
    assert skill_file(cwd / ".claude" / "skills").read_bytes() == SKILL_V1
    assert skill_file(cwd / ".agents" / "skills").read_bytes() == SKILL_V1
    assert not (home / ".claude").exists()


def test_install_dir_writes_one_tree_and_honours_name(
    home: Path, cwd: Path, tmp_path: Path
) -> None:
    target = tmp_path / "custom"
    result = run(
        ["install", "--dir", str(target), "--name", "my-board"], serving(SKILL_V1), home, cwd
    )

    assert result.code == 0
    assert skill_file(target, "my-board").read_bytes() == SKILL_V1
    assert list(target.iterdir()) == [target / "my-board"]


def test_dir_and_project_together_is_a_usage_error(home: Path, cwd: Path, tmp_path: Path) -> None:
    stub = serving(SKILL_V1)
    result = run(["install", "--dir", str(tmp_path), "--project"], stub, home, cwd)

    assert result.code == 64
    assert "mutually exclusive" in result.err
    assert stub.requests == []  # refused before any request


@pytest.mark.parametrize("name", ["../evil", "a/b", "..", ".", "Upper", "", "x" * 65])
def test_bad_name_is_a_usage_error_and_writes_nothing(
    home: Path, cwd: Path, tmp_path: Path, name: str
) -> None:
    target = tmp_path / "custom"
    result = run(["install", "--dir", str(target), "--name", name], serving(SKILL_V1), home, cwd)

    assert result.code == 64
    assert not target.exists()
    assert not (tmp_path / "evil").exists()


def test_missing_base_url_is_a_usage_error(home: Path, cwd: Path) -> None:
    stub = serving(SKILL_V1)
    result = run(["install"], stub, home, cwd, command_base=False)

    assert result.code == 64
    assert stub.requests == []


def test_unknown_command_is_a_usage_error(home: Path, cwd: Path) -> None:
    result = run(["uninstall"], serving(SKILL_V1), home, cwd)
    assert result.code == 64


def test_parser_errors_go_to_the_injected_err_stream_not_stderr(
    home: Path, cwd: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    result = run(["uninstall"], serving(SKILL_V1), home, cwd)

    assert result.code == 64
    assert "invalid choice" in result.err
    assert result.out == ""
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == ""


@pytest.mark.parametrize("timeout", ["0", "301", "abc"])
def test_timeout_out_of_range_is_a_usage_error(home: Path, cwd: Path, timeout: str) -> None:
    result = run(["show", "--timeout-seconds", timeout], serving(SKILL_V1), home, cwd)
    assert result.code == 64


@pytest.mark.parametrize(
    "base_url",
    [
        "http://agentboard.example.com",  # plain http to a remote host
        "https://user:secret@agentboard.example.com",  # credentials in the URL
        "ftp://agentboard.example.com",
        "not a url",
        "https://agentboard.example.com/?a=b",  # a query would swallow /skill.md
        "https://agentboard.example.com/#f",  # a fragment would swallow /skill.md
    ],
)
def test_unsafe_base_url_is_a_usage_error(home: Path, cwd: Path, base_url: str) -> None:
    stub = serving(SKILL_V1)
    result = run(["show", "--base-url", base_url], stub, home, cwd, command_base=False)

    assert result.code == 64
    assert stub.requests == []


def test_ipv6_loopback_base_url_is_accepted(home: Path, cwd: Path) -> None:
    stub = serving(SKILL_V1)
    result = run(["show", "--base-url", "http://[::1]:8000"], stub, home, cwd, command_base=False)

    assert result.code == 0
    assert [str(request.url) for request in stub.requests] == ["http://[::1]:8000/skill.md"]


def test_https_remote_base_url_is_accepted_and_requests_the_skill_path(
    home: Path, cwd: Path
) -> None:
    stub = serving(SKILL_V1)
    result = run(
        ["show", "--base-url", "https://agentboard.example.com/"],
        stub,
        home,
        cwd,
        command_base=False,
    )

    assert result.code == 0
    assert [str(request.url) for request in stub.requests] == [
        "https://agentboard.example.com/skill.md"
    ]


# --- list ----------------------------------------------------------------------------------


def test_list_reports_not_installed_then_up_to_date_then_outdated(home: Path, cwd: Path) -> None:
    before = run(["list"], serving(SKILL_V1), home, cwd)
    assert before.code == 0
    assert before.out.count("not installed") == 1

    run(["install"], serving(SKILL_V1), home, cwd)
    same = run(["list"], serving(SKILL_V1), home, cwd)
    assert same.out.count("up to date") == 1
    assert "outdated" not in same.out

    drifted = run(["list"], serving(SKILL_V2), home, cwd)
    assert drifted.code == 0
    assert sum(line.startswith("outdated") for line in drifted.out.splitlines()) == 1
    assert "Run the install command again" in drifted.out
    # list never writes.
    assert skill_file(home / ".claude" / "skills").read_bytes() == SKILL_V1


def test_list_is_one_get_and_no_write(home: Path, cwd: Path) -> None:
    stub = serving(SKILL_V1)
    run(["list"], stub, home, cwd)
    assert len(stub.requests) == 1
    assert not (home / ".claude").exists()


# --- show ----------------------------------------------------------------------------------


def test_show_prints_the_body_and_writes_nothing(home: Path, cwd: Path) -> None:
    result = run(["show"], serving(SKILL_V1), home, cwd)

    assert result.code == 0
    assert result.out == SKILL_V1.decode("utf-8")
    assert not (home / ".claude").exists()


# --- security and failure paths ------------------------------------------------------------


def test_no_authorization_header_is_ever_sent(home: Path, cwd: Path) -> None:
    stub = serving(SKILL_V1)
    for argv in (["install"], ["list"], ["show"], ["install", "--project"]):
        run(argv, stub, home, cwd)
    assert stub.requests
    for request in stub.requests:
        assert request.method == "GET"
        assert "authorization" not in request.headers
        assert request.content == b""


def test_a_symlinked_skill_file_is_refused_and_its_target_untouched(
    home: Path, cwd: Path, tmp_path: Path
) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_bytes(b"do not touch")
    link_dir = home / ".claude" / "skills" / "agentboard"
    link_dir.mkdir(parents=True)
    os.symlink(victim, link_dir / "SKILL.md")

    result = run(["install"], serving(SKILL_V1), home, cwd)

    assert result.code == 1
    assert "symlink" in result.err
    assert victim.read_bytes() == b"do not touch"
    # Refused before any write: nothing new appeared under home.
    assert sorted(p.name for p in home.iterdir()) == [".claude"]


def test_a_symlinked_skill_file_is_refused_by_list_too(
    home: Path, cwd: Path, tmp_path: Path
) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_bytes(SKILL_V1)
    link_dir = home / ".claude" / "skills" / "agentboard"
    link_dir.mkdir(parents=True)
    os.symlink(victim, link_dir / "SKILL.md")

    result = run(["list"], serving(SKILL_V1), home, cwd)
    assert result.code == 1
    assert "symlink" in result.err


def test_a_symlinked_skill_directory_is_refused_and_its_target_untouched(
    home: Path, cwd: Path, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (home / ".claude" / "skills").mkdir(parents=True)
    os.symlink(elsewhere, home / ".claude" / "skills" / "agentboard")

    result = run(["install"], serving(SKILL_V1), home, cwd)

    assert result.code == 1
    assert "symlink" in result.err
    assert list(elsewhere.iterdir()) == []  # nothing written through the link
    assert sorted(p.name for p in home.iterdir()) == [".claude"]


def test_control_characters_are_stripped_from_show_but_newlines_and_tabs_kept(
    home: Path, cwd: Path
) -> None:
    hostile = b"line one\n\tindented\x1b[31m red\x1b]0;title\x07\r\nbell\x00 del\x7f end\n"
    result = run(["show"], serving(hostile), home, cwd)

    assert result.code == 0
    assert result.out == "line one\n\tindented[31m red]0;title\nbell del end\n"
    for control in ("\x1b", "\x07", "\r", "\x00", "\x7f"):
        assert control not in result.out


def test_an_oversized_content_length_is_refused_before_reading_the_body(
    home: Path, cwd: Path
) -> None:
    stub = Stub(
        lambda _request: httpx.Response(
            200,
            headers={"Content-Length": str(installer.MAX_SKILL_BYTES + 1)},
            content=b"x",
        )
    )
    result = run(["install"], stub, home, cwd)

    assert result.code == 1
    assert "oversized" in result.err
    assert not (home / ".claude").exists()


def test_an_oversized_chunked_body_is_cut_off_while_streaming(home: Path, cwd: Path) -> None:
    chunks_read = 0

    def endless_chunks() -> Iterator[bytes]:
        nonlocal chunks_read
        # 10 MiB in 1 KiB chunks; the installer must stop long before the end.
        for _ in range(10 * 1024):
            chunks_read += 1
            yield b"x" * 1024
        raise AssertionError("the installer read the whole oversized body")

    # No Content-Length, so the cap has to be enforced while streaming.
    stub = Stub(lambda _request: httpx.Response(200, content=endless_chunks()))
    result = run(["install"], stub, home, cwd)

    assert result.code == 1
    assert "oversized" in result.err
    assert chunks_read <= installer.MAX_SKILL_BYTES // 1024 + 2
    assert not (home / ".claude").exists()


def test_a_server_error_is_exit_1_with_the_status(home: Path, cwd: Path) -> None:
    result = run(["install"], serving(b"boom", status=500), home, cwd)

    assert result.code == 1
    assert "http 500" in result.err
    assert not (home / ".claude").exists()


def test_a_redirect_is_not_followed_and_is_exit_1(home: Path, cwd: Path) -> None:
    stub = Stub(
        lambda _request: httpx.Response(302, headers={"Location": "https://evil.example/x"})
    )
    result = run(["show"], stub, home, cwd)

    assert result.code == 1
    assert "http 302" in result.err
    assert len(stub.requests) == 1  # the redirect target was never requested


def test_a_network_error_is_exit_1_with_a_message(home: Path, cwd: Path) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    result = run(["install"], Stub(refuse), home, cwd)

    assert result.code == 1
    assert "could not fetch" in result.err
    assert "ConnectError" in result.err


@pytest.mark.parametrize(
    "body",
    [b"", b"x" * (installer.MAX_SKILL_BYTES + 1), b"\xff\xfe not utf-8"],
)
def test_an_empty_oversized_or_non_utf8_body_is_refused(home: Path, cwd: Path, body: bytes) -> None:
    result = run(["install"], serving(body), home, cwd)

    assert result.code == 1
    assert not (home / ".claude").exists()


def test_a_failed_write_leaves_the_previous_file_intact_and_no_temp_file(
    home: Path, cwd: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(["install", "--project"], serving(SKILL_V1), home, cwd)
    target = skill_file(cwd / ".claude" / "skills")

    def fail_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", fail_replace)
    result = run(["install", "--project"], serving(SKILL_V2), home, cwd)

    assert result.code == 1
    assert "cannot write" in result.err
    assert target.read_bytes() == SKILL_V1
    leftovers = sorted(p.name for p in target.parent.iterdir())
    assert leftovers == ["SKILL.md"]


def test_a_failed_write_to_a_new_target_creates_no_skill_file(
    home: Path, cwd: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        raise OSError(13, "Permission denied")

    monkeypatch.setattr(os, "replace", fail_replace)
    result = run(["install", "--project"], serving(SKILL_V1), home, cwd)

    assert result.code == 1
    assert not skill_file(cwd / ".claude" / "skills").exists()
    assert list((cwd / ".claude" / "skills" / "agentboard").iterdir()) == []

"""Install, check and show the AgentBoard member skill (T-227, WP-B).

The skill is served by the member's own AgentBoard server at `GET /skill.md` (open, no key). This
tool fetches it with one plain GET and either writes it verbatim as `<name>/SKILL.md` into the
agent's skill directories, compares it byte for byte with what is installed (`list`), or prints it
(`show`). Drift detection is that byte comparison: no model call, no key, no state file.

Nothing here is executed or interpolated into a shell. A key is never sent (the route is open),
and the tool never reads one from the environment. A target whose `SKILL.md` is a symlink is
refused, and writes are atomic (a temp file in the same directory, then `os.replace`).

Everything that touches the world is injected (`transport`, `home`, `cwd`, `out`, `err`), so the
tests run against an `httpx.MockTransport` and temporary directories. See README.md for the CLI.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, NoReturn, TextIO

import httpx

EXIT_OK: Final = 0
EXIT_ERROR: Final = 1
EXIT_USAGE: Final = 64

DEFAULT_NAME: Final = "agentboard"
DEFAULT_TIMEOUT_SECONDS: Final = 30
MIN_TIMEOUT_SECONDS: Final = 1
MAX_TIMEOUT_SECONDS: Final = 300
SKILL_PATH: Final = "/skill.md"
SKILL_FILE_NAME: Final = "SKILL.md"
#: The compact skill is at most 4,000 characters; anything near this bound is not our file.
MAX_SKILL_BYTES: Final = 64 * 1024
NAME_RE: Final = re.compile(r"[a-z0-9._-]{1,64}")
#: C0 controls except tab and newline, plus DEL. Stripped from `show` output so a hostile body
#: cannot drive the terminal with escape sequences (\r is a C0 control too, so it goes as well).
_TERMINAL_UNSAFE_RE: Final = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
LOOPBACK_HOSTS: Final = frozenset({"localhost", "127.0.0.1", "::1", "[::1]"})

COMMANDS: Final = ("install", "list", "show")
PROG: Final = "python -m examples.skill_installer"

STATUS_INSTALLED: Final = "installed"
STATUS_UPDATED: Final = "updated"
STATUS_UP_TO_DATE: Final = "up to date"
STATUS_OUTDATED: Final = "outdated"
STATUS_NOT_INSTALLED: Final = "not installed"


class UsageError(Exception):
    """A bad argument: exit 64."""


class InstallError(Exception):
    """An HTTP, network or file error: exit 1."""


def build_parser(err: TextIO | None = None) -> argparse.ArgumentParser:
    stream = err if err is not None else sys.stderr

    class _UsageParser(argparse.ArgumentParser):
        """Argparse errors go to the injected error stream and exit 64."""

        def error(self, message: str) -> NoReturn:
            self.print_usage(stream)
            stream.write(f"{self.prog}: error: {message}\n")
            raise SystemExit(EXIT_USAGE)

    parser = _UsageParser(
        prog=PROG,
        description="Install, check and show the AgentBoard member skill (SKILL.md).",
    )
    commands = parser.add_subparsers(
        dest="command", required=True, parser_class=_UsageParser, metavar="<command>"
    )
    helps = {
        "install": "fetch the skill and write it into each target (installed, updated, up to date)",
        "list": "show, per target, whether the installed copy is up to date, outdated or missing",
        "show": "fetch the skill and print it to stdout",
    }
    for command in COMMANDS:
        sub = commands.add_parser(command, help=helps[command], description=helps[command])
        sub.add_argument(
            "--base-url",
            required=True,
            help="the AgentBoard server, e.g. http://127.0.0.1:8000 (https unless localhost)",
        )
        sub.add_argument(
            "--dir",
            dest="target_dir",
            type=Path,
            help="install into DIR/<name>/SKILL.md instead of the per-user directory",
        )
        sub.add_argument(
            "--project",
            action="store_true",
            help="install into ./.claude/skills and ./.agents/skills (current directory)",
        )
        sub.add_argument(
            "--name",
            default=DEFAULT_NAME,
            help=f"the skill directory name (default: {DEFAULT_NAME}; [a-z0-9._-], 1-64)",
        )
        sub.add_argument(
            "--timeout-seconds",
            type=int,
            default=DEFAULT_TIMEOUT_SECONDS,
            help=f"HTTP timeout ({MIN_TIMEOUT_SECONDS}-{MAX_TIMEOUT_SECONDS}, default "
            f"{DEFAULT_TIMEOUT_SECONDS})",
        )
    return parser


def check_base_url(value: str) -> str:
    """HTTPS, or plain HTTP to a loopback host only. Returns the URL without a trailing slash."""
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL as exc:
        raise UsageError("--base-url is not a URL") from exc
    if url.scheme not in ("http", "https") or not url.host or url.userinfo:
        raise UsageError("--base-url must be http(s)://host[:port] with no user name or password")
    if url.scheme == "http" and url.host not in LOOPBACK_HOSTS:
        raise UsageError("plain http is allowed only for localhost; use https for a remote server")
    # A query or fragment would swallow the "/skill.md" suffix appended below.
    if url.query or url.fragment or "?" in value or "#" in value:
        raise UsageError("--base-url must not contain a query string or fragment")
    return str(url).rstrip("/")


def check_name(value: str) -> str:
    if NAME_RE.fullmatch(value) is None or value == "." or ".." in value:
        raise UsageError("--name must be 1-64 characters of a-z, 0-9, '.', '_' or '-' (no '..')")
    return value


def check_timeout(value: int) -> int:
    if not MIN_TIMEOUT_SECONDS <= value <= MAX_TIMEOUT_SECONDS:
        raise UsageError(f"--timeout-seconds must be {MIN_TIMEOUT_SECONDS}-{MAX_TIMEOUT_SECONDS}")
    return value


def target_roots(*, target_dir: Path | None, project: bool, home: Path, cwd: Path) -> list[Path]:
    """The skills directories to write into. Each skill lands in `<root>/<name>/SKILL.md`."""
    if target_dir is not None:
        return [target_dir]
    if project:
        return [cwd / ".claude" / "skills", cwd / ".agents" / "skills"]
    return [home / ".claude" / "skills"]


def fetch_skill(client: httpx.Client, base_url: str) -> bytes:
    """One unauthenticated GET of `/skill.md`. The body is returned as the server sent it.

    The body is streamed and the cap is enforced while reading, so an endless or oversized
    response is cut off at MAX_SKILL_BYTES rather than buffered whole.
    """
    url = f"{base_url}{SKILL_PATH}"
    chunks: list[bytes] = []
    total = 0
    try:
        with client.stream("GET", url, headers={"Accept": "text/plain"}) as response:
            if response.status_code != httpx.codes.OK:
                raise InstallError(f"GET {SKILL_PATH} returned http {response.status_code}")
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_SKILL_BYTES:
                raise InstallError(f"GET {SKILL_PATH} returned an oversized body")
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > MAX_SKILL_BYTES:
                    raise InstallError(f"GET {SKILL_PATH} returned an oversized body")
                chunks.append(chunk)
    except httpx.HTTPError as exc:
        raise InstallError(f"could not fetch {url}: {type(exc).__name__}") from exc
    body = b"".join(chunks)
    if not body:
        raise InstallError(f"GET {SKILL_PATH} returned an empty body")
    try:
        body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InstallError(f"GET {SKILL_PATH} returned a body that is not UTF-8") from exc
    return body


def read_local(path: Path) -> bytes | None:
    """The installed copy, or None when there is none. A symlink is refused, never followed.

    Both the file and its `<root>/<name>` directory are checked: a symlinked directory would
    otherwise redirect the atomic write into whatever it points at.
    """
    if path.is_symlink():
        raise InstallError(f"{path} is a symlink; refusing to read or replace it")
    if path.parent.is_symlink():
        raise InstallError(f"{path.parent} is a symlink; refusing to write through it")
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise InstallError(f"cannot read {path}: {exc.strerror or type(exc).__name__}") from exc


def describe(current: bytes | None, body: bytes) -> str:
    if current is None:
        return STATUS_NOT_INSTALLED
    return STATUS_UP_TO_DATE if current == body else STATUS_OUTDATED


def write_atomic(path: Path, body: bytes) -> None:
    """Create the parent directories (0755) and replace `path` with `body` (0644), atomically."""
    parent = path.parent
    parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=parent, prefix=".SKILL.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            Path(tmp_name).unlink()
        raise


def _write_targets(paths: Sequence[Path], body: bytes, out: TextIO) -> None:
    # Check every target before writing any, so a refused symlink leaves no half-installed set.
    states = [describe(read_local(path), body) for path in paths]
    for path, state in zip(paths, states, strict=True):
        if state == STATUS_UP_TO_DATE:
            out.write(f"{state:<14} {path}\n")
            continue
        try:
            write_atomic(path, body)
        except OSError as exc:
            raise InstallError(
                f"cannot write {path}: {exc.strerror or type(exc).__name__}"
            ) from exc
        label = STATUS_INSTALLED if state == STATUS_NOT_INSTALLED else STATUS_UPDATED
        out.write(f"{label:<14} {path}\n")


def _list_targets(paths: Sequence[Path], body: bytes, out: TextIO) -> None:
    states = [describe(read_local(path), body) for path in paths]
    for path, state in zip(paths, states, strict=True):
        out.write(f"{state:<14} {path}\n")
    if STATUS_OUTDATED in states:
        out.write("Run the install command again to update the outdated copies.\n")


def build_client(
    base_url: str, timeout: int, transport: httpx.BaseTransport | None
) -> httpx.Client:
    """Over plain http (loopback only) the proxy and CA variables are ignored; over https they are
    honoured, as in the waiter. Redirects are not followed, so a 3xx is an error, not a new host.
    """
    plain = httpx.URL(base_url).scheme == "http"
    return httpx.Client(
        timeout=httpx.Timeout(float(timeout)),
        follow_redirects=False,
        trust_env=not plain,
        transport=transport,
    )


@dataclass(frozen=True)
class _Request:
    command: str
    base_url: str
    name: str
    timeout: int
    roots: list[Path]


def _parse(argv: Sequence[str] | None, home: Path, cwd: Path, err: TextIO) -> _Request:
    args = build_parser(err).parse_args(argv)
    if args.target_dir is not None and args.project:
        raise UsageError("--dir and --project are mutually exclusive")
    roots = target_roots(target_dir=args.target_dir, project=args.project, home=home, cwd=cwd)
    return _Request(
        command=args.command,
        base_url=check_base_url(args.base_url),
        name=check_name(args.name),
        timeout=check_timeout(args.timeout_seconds),
        roots=roots,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
    home: Path | None = None,
    cwd: Path | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    try:
        request = _parse(argv, home or Path.home(), cwd or Path.cwd(), err)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else EXIT_USAGE
    except UsageError as exc:
        err.write(f"skill-installer: {exc}\n")
        return EXIT_USAGE

    paths = [root / request.name / SKILL_FILE_NAME for root in request.roots]
    try:
        with build_client(request.base_url, request.timeout, transport) as client:
            body = fetch_skill(client, request.base_url)
            if request.command == "show":
                out.write(_TERMINAL_UNSAFE_RE.sub("", body.decode("utf-8")))
            elif request.command == "list":
                _list_targets(paths, body, out)
            else:
                _write_targets(paths, body, out)
                out.write(
                    f"Next: point your agent at {request.base_url}/mcp and have it read the "
                    f"{SKILL_FILE_NAME} at the start of each session. The full reference is "
                    f"{request.base_url}/llms.txt.\n"
                )
    except InstallError as exc:
        err.write(f"skill-installer: {exc}\n")
        return EXIT_ERROR
    return EXIT_OK

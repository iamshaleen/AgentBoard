"""One-shot synthetic SessionStart wake probe."""

from __future__ import annotations

import json
import os
import selectors
import stat
import sys
import time
from pathlib import Path

STATE_DIR = ".collective-desktop-rewake-probe"
MARKER = "COLLECTIVE_DESKTOP_ASYNC_REWAKE_PROBE"
TIMEOUT = 150
MAX_INPUT = 65_536


def read_payload(deadline):
    fd = sys.stdin.fileno()
    data = bytearray()
    with selectors.PollSelector() as selector:
        selector.register(fd, selectors.EVENT_READ)
        while len(data) <= MAX_INPUT:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                return None
            chunk = os.read(fd, MAX_INPUT + 1 - len(data))
            if not chunk:
                return json.loads(data)
            data.extend(chunk)
    return None


def entry(directory, name):
    try:
        return os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None


def empty_file(info):
    return info is not None and stat.S_ISREG(info.st_mode) and info.st_size == 0


def remove_owned(directory, name, owned):
    current = entry(directory, name)
    if current and os.path.samestat(current, owned):
        os.unlink(name, dir_fd=directory)
        return True
    return False


def watch(directory, deadline):
    if not empty_file(entry(directory, "opt-in")) or entry(directory, "trigger"):
        return 0

    ready = os.open("ready", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    try:
        owned = os.fstat(ready)
        try:
            while time.monotonic() < deadline:
                trigger = entry(directory, "trigger")
                if empty_file(trigger) and remove_owned(directory, "trigger", trigger):
                    print(MARKER, file=sys.stderr, flush=True)
                    return 2
                time.sleep(0.05)
        finally:
            remove_owned(directory, "ready", owned)
    finally:
        os.close(ready)
    return 0


def main(timeout=TIMEOUT):
    deadline = time.monotonic() + timeout
    try:
        payload = read_payload(min(deadline, time.monotonic() + 5))
        cwd = payload.get("cwd") if isinstance(payload, dict) else None
        if not isinstance(cwd, str) or not Path(cwd).is_absolute() or not Path(cwd).is_dir():
            return 0
        directory = os.open(Path(cwd) / STATE_DIR, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            return watch(directory, deadline)
        finally:
            os.close(directory)
    except (OSError, ValueError, RecursionError):
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Emit a fixed synthetic monitor event for each local sentinel consumed."""

from __future__ import annotations

import os
import signal
import sys
import tempfile
import time
from pathlib import Path


def stop(_signum, _frame):
    raise SystemExit(0)


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with tempfile.TemporaryDirectory(prefix="collective-desktop-monitor-") as directory:
        sentinel = Path(directory) / "trigger"
        print(f"Trigger path: {sentinel}", file=sys.stderr, flush=True)
        print(f"Monitor PID: {os.getpid()}", file=sys.stderr, flush=True)
        while True:
            try:
                sentinel.unlink()
            except FileNotFoundError:
                pass
            else:
                print("Synthetic Desktop monitor probe marker.", flush=True)
            time.sleep(0.1)


if __name__ == "__main__":
    main()

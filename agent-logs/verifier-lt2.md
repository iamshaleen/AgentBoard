Model (actually ran): claude-sonnet-5-5

# verifier-lt2, gate T-200 (live-test tooling, no API spend)

- Suites: livetest group 3380 passed / 17 skipped (all `test_rotation_simulation.py`, BL-1 deferred); plain env 3380 / 17; ruff, format, mypy (212 files) clean; `uv lock --check --offline` OK; livetest group `anthropic>=1.11,<2`.
- Dry run: fresh DB, server 8794, store 8100, seed, `--fake-model --minutes 15`; run `20261007T060203Z` completed (first session was cut off by the API limit; the run itself had finished, verified from the run folder; no re-run needed). Evidence under the scratchpad `evidence/` copy; repo `runs/` and `.secrets/` removed after.
- A first guard-test pass accidentally ran a 1-minute fake harness (C2: `ANTHROPIC_BASE_URL` set + `--fake-model` is allowed) which consumed the store schedule; state was reset (server and store killed by PID, DB and agents.json deleted) before the measured run.
- Extra live probe (scratch `probe.py`): Toolbox against the real server: 17 + 2 tools; the 8 mutating tools refused and logged.
- Result: PASS all items; findings L1-L7 in `docs/reviews/gate-livetest.md`.
- graphify: not used (docs/run verification task, no code orientation needed). Graph unchanged (no code edited).
- Processes started and killed by PID: 4526/4533 (server pass 1), 4528/4532 (store pass 1), 4926/4933 (server pass 2), 4928/4932 (store pass 2). Ports 8794/8100 free at the end.

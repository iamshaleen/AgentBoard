Model (actually ran): claude-sonnet-5-5

# verifier-lt2, gate T-200 (live-test tooling, no API spend)

- Suites: livetest group 3380 passed / 17 skipped (all `test_rotation_simulation.py`, BL-1 deferred); plain env 3380 / 17; ruff, format, mypy (212 files) clean; `uv lock --check --offline` OK; livetest group `anthropic>=1.11,<2`.
- Dry run: fresh DB, server 8794, store 8100, seed, `--fake-model --minutes 15`; run `20261007T060203Z` completed (first session was cut off by the API limit; the run itself had finished, verified from the run folder; no re-run needed). Evidence under the scratchpad `evidence/` copy; repo `runs/` and `.secrets/` removed after.
- A first guard-test pass accidentally ran a 1-minute fake harness (C2: `ANTHROPIC_BASE_URL` set + `--fake-model` is allowed) which consumed the store schedule; state was reset (server and store killed by PID, DB and agents.json deleted) before the measured run.
- Extra live probe (scratch `probe.py`): Toolbox against the real server: 17 + 2 tools; the 8 mutating tools refused and logged.
- Result: PASS all items; findings L1-L7 in `docs/reviews/gate-livetest.md`.
- graphify: not used (docs/run verification task, no code orientation needed). Graph unchanged (no code edited).
- Processes started and killed by PID: 4526/4533 (server pass 1), 4528/4532 (store pass 1), 4926/4933 (server pass 2), 4928/4932 (store pass 2). Ports 8794/8100 free at the end.

## Re-run (Gemini), commit d00acf6
- Suite: livetest group 3428 passed / 17 skipped; default env (exact `uv sync --frozen`) FAILS collection at tests/test_livetest_harness_llm.py:51 (`find_spec("google.genai")` -> ModuleNotFoundError: google); 3407 passed with that file ignored (finding G-1).
- ruff/format/mypy clean; lock OK, google-genai>=2.25,<3, 0 "anthropic" in pyproject/uv.lock, httpx <0.29.
- Dry run `20261007T072621Z` (15 min fake) PASS (a)-(h) + Gemini token fields + run.json fields + 5-tool allowlist (12 refused). Guards PASS (16 env refusals, 0 outbound connects, 0 clients). No secrets (incl. AIza) in outputs.
- PIDs started and killed: 18053/18059/18060/18055 (pass 1 server/store), 18153/18159/18155/18160 (dry run). Ports free.
- graphify not used (verification task); no code edited.

## Re-run 2 (isolated), commit 01a4833
- Root exact sync: 3131 passed / 17 skipped, no google/anthropic packages. Live-test project: 309 passed. ruff/format/mypy clean in both. Locks OK; root uv.lock vs 1a4f094 only removals (7 packages), pyproject only the livetest group removed; pip-audit clean for both.
- 5-min fake dry run `20261007T081710Z` PASS; guards 20/20 refused with 0 outbound connects; explicit base_url pinned over GOOGLE_GEMINI_BASE_URL (constructed client inspected).
- PIDs started and killed: 23459/23461/23465/23466 (guard-pass stack), 23620/23622/23626/23627 (dry run). Ports free.
- graphify not used; no code edited.

## Re-run 3 (pacing, 10 min), HEAD c8f22f4
- Root 3131 passed / 17 skipped; live-test project 330 passed; ruff/format/mypy clean both; locks OK.
- 10-min fake run `20261007T090839Z` PASS: wake starts 0/7.5/15/22.5/30 s, pacer waits (111/126 delayed, 270 s total, max 20.9 s, fake instant calls), leases published with 132-146 s left, 4 independent wakes (30/210/390/570 s), store log 0/75/200/450 s, no rate-limits.jsonl. Notes S-1 (ab-4 state_change before first), S-2 (independent cadence anchored to its stagger).
- PIDs started and killed: 29913/29915/29919/29920. Ports free. graphify not used; no code edited.

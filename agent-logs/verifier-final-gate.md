# Verifier: final gate for T-227, T-228, T-229

Mode: gstack /qa-only discipline (report only, no fixes). Graphify not used for the checks (exact commands and grep were specified); no writes to graphify-out/. No commits, branches, or pushes.

| # | Check | Command | Result |
|---|-------|---------|--------|
| 1 | Root suite | `timeout 900 uv run pytest -q` | PASS. 3504 passed, 17 skipped, exit 0 (second run, exit captured: 0). |
| 2 | Live-test suite | `timeout 900 uv run --project examples/live_test pytest -q examples/live_test/tests` | PASS. 186 passed, exit 0. |
| 3 | Ruff | `uv run ruff check .`; `uv run ruff format --check .` | PASS. "All checks passed!"; "214 files already formatted". |
| 4 | Mypy | `uv run mypy src tests examples` | PASS. Exactly the 9 baseline errors: test_claude_code_report.py:170, :701; test_goal_met_exit.py:874; test_mcp_tools.py:1189; test_wait_for_change.py:751, :783, :813; test_money.py:436; test_mcp_agent_view.py:20 (missing jsonschema stubs). No new errors. |
| 5 | Lock files | `uv lock --check`; `uv lock --project examples/live_test --check` | PASS. Both exit 0. |
| 6 | Removed-model grep (PLAN_T229 section 6 item 8) | exact pipeline from docs/PLAN_T229_remove_gemini.md | PASS. No output. |
| 7 | Shell scripts | `bash -n` on run_pilot.sh, run_chaos.sh, lib.sh; `test -x` on run_chaos.sh and run_pilot.sh | PASS. All syntax checks exit 0; both scripts executable. |
| 8 | Secrets and repo hygiene | `git status --short --untracked-files=all`; regex scan of changed and untracked files | PASS with one item to confirm (see below). |
| 9 | Stray processes and port | `ps` filter for pytest/uvicorn/agentboard/run_chaos/claude -p; `lsof -iTCP:8794 -sTCP:LISTEN` | PASS. Both empty. |
| 10 | Skill route smoke | In-process httpx.ASGITransport over create_app(), temp SQLite DATABASE_URL in scratchpad | PASS. GET /skill.md 200 with X-Skill-Version and ETag; GET /llms.txt 200. |

## Check 8 detail

- No key files, oauth tokens, `.secrets/`, raw `chaos-*.jsonl` in `git status --short --untracked-files=all`.
- `agentboard.db` exists at the worktree root but is gitignored (`!!`), so it does not appear in status. Not a failure; noted only.
- Observation outside the requested checks: `examples/live_test/livetest.env` is staged for deletion (`D `). It is tracked in HEAD and holds the server timing profile. Values were not printed. Confirm the deletion is intended.
- Regex `ab_[A-Za-z0-9_-]{16,}` / `Bearer [A-Za-z0-9._~+/=-]{8,}` hits, by location only:
  - tests/test_html_ui.py:150 (also present in HEAD, not added by this change)
  - tests/test_livetest_seed.py:222, :769, :1109 (also present in HEAD, not added by this change)
  - tests/test_skill_md.py:137 (new untracked file; an `Authorization` header literal in a test). This is the one item to confirm. It is a test value, but confirm it is a fake and not a real token before landing.
- No match in the added lines of the uncommitted diff (`git diff HEAD`, `+` lines).

## Overall

All checks 1 to 7, 9 and 10 pass. Check 8 passes on the file-name rule. The one new regex hit (tests/test_skill_md.py:137) needs a human to confirm it is a fake test value. Recommend confirming before the gate is treated as final.

GATE: PASS, conditional on the test_skill_md.py:137 confirmation (check 8).

## Process notes

- Root pytest run twice (217s and 214s); both 3504 passed, 17 skipped.
- Scratch smoke DB and script are in the session scratchpad, not in the repo.
- Temporary outputs written to /tmp/verifier_*.txt (outside the repo).

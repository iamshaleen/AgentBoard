# Verifier: merged tree after origin/main into T-230 (66be813)

- Date: 2026-10-17. Worktree `agentboard-capability-assessment-a3119d`, HEAD `66be813` (merge of `f36d623` into `5a3bba3`; merge base `02a1cc6`).
- Model: Opus 5.5 (`claude-opus-5-5`), verification of finished work. Ran alone.
- gstack: `/qa-only` (report only; functional CLI surface). The caller's fixed log path replaces the skill's `.gstack/qa-reports` output. Its one-time "proactive" onboarding prompt was skipped (sub-agent, no user to ask).
- graphify: one `graphify query "CORE_TOOL_NAMES server/discover open methods mcp_server"`. It pointed at `src/agentboard/mcp_server/server.py` and `tests/test_llms_txt.py`; I used Read/Grep after that. `graphify-out/cache/last_query_stamp` was restored with git, and `git status` shows no `graphify-out` change.
- No source, test, config, lock or docs file was changed. Only this log was written. No commit, push or branch.

## Overall: FAIL (CI gate PASS; the live-test project's own suite has 2 failures that were already on main)

The root CI gate passes in full. The merge itself is clean: every T-230 file is byte-identical to `5a3bba3` except the three auto-merged files, and in those three the merged text is exactly main's text plus T-230's lines. The two red tests come from `origin/main` (`7a92b4b`), not from the merge or from T-230. They fail the same way on an export of `f36d623`. Main's CI does not run that suite.

## 1. CI gate (`.github/workflows/ci.yml`) and the extra checks

| # | Command | Result | Verdict |
|---|---|---|---|
| 1a | `uv sync --frozen` | Checked 62 packages | PASS |
| 1b | `uv run ruff check .` | All checks passed | PASS |
| 1c | `uv run ruff format --check .` | 216 files already formatted | PASS |
| 1d | `uv run mypy src tests examples` | Success: no issues found in 216 source files | PASS |
| 1e | `uv run pytest --cov=agentboard --cov-fail-under=85 -q` | **3519 passed, 17 skipped, 0 failed**, 4 warnings, 386 s; coverage **96.67%** (gate 85%), rc 0 | PASS |
| 1f | `uv lock --check` (root) | Resolved 65 packages, rc 0 | PASS |
| 1g | `uv lock --check --project examples/live_test` | Resolved 46 packages, rc 0; `mcp>=2.3,<3`, lock pins mcp 2.3.0 (both locks) | PASS |
| 1h | `uv export --frozen ... --no-emit-project` + `uvx pip-audit --strict --no-deps --disable-pip` (root, as CI) | No known vulnerabilities found, rc 0 | PASS |
| 1i | same for `examples/live_test` | No known vulnerabilities found, rc 0 | PASS |
| 1j | `uv run --project examples/live_test pytest -q examples/live_test/tests` | **217 passed, 2 failed** (final run; first run 216 passed, 3 failed) | **FAIL** (pre-existing on main) |
| 1k | README pre-deploy audit, `README.md:349` exactly as written | `ERROR ... agentboard: Dependency not found on PyPI`, rc 1 | FAIL (doc defect, older than both sides) |

Root suite vs the pre-merge T-230 run (`agent-logs/verifier-t230.md`: 3515 passed, 17 skipped, 96.67%): +4 passed, coverage unchanged.

### 1j failures

1. `examples/live_test/tests/test_claude_code_chaos.py:533` `test_the_summary_counts_tools_spend_and_warns_over_the_cap`: the assertion `"US$ 0.420 of cap US$ 0.10" in text` fails. Main's `7a92b4b` changed `chaos_report` (`examples/live_test/claude_code/report.py:1496`) to price spend from tokens (`price_agent(...)`) instead of Claude Code's `total_cost_usd`. The fixture `write_run` (`test_claude_code_chaos.py:332`) still passes the cost only as `total_cost_usd`, with no tokens, so spend is 0.000 and the "over the cap" warning is missing too. Main did not update this test. Fails the same way on `f36d623`.
2. `examples/live_test/tests/test_claude_code_contract.py:578` `test_a_turn_session_denies_the_servers_other_tools_so_only_publish_is_loaded`: `ModuleNotFoundError: No module named 'agentboard'`. The line `from agentboard.mcp_server.server import CORE_TOOL_NAMES` was added by main (`7a92b4b`). It breaks the live-test project's own rule, "No file under `examples/live_test/**` imports `agentboard`" (`examples/live_test/pyproject.toml:4-5`). It passes only under the root env, which CI uses for mypy but not for this suite. Fails the same way on `f36d623`.
3. Flaky, once: `test_claude_code_chaos.py::test_call_watchdog_ends_the_session_at_the_cap` raised `PermissionError: [Errno 1]` from `os.killpg` in `run_group`'s `finally` (`test_claude_code_chaos.py:77`, which suppresses only `ProcessLookupError`). It passed in the next 4 runs and on both exported trees. Likely cause: a macOS `killpg` EPERM on a process group whose members have all exited. Not merge-related.

Cross-check (exports with `git archive` into the scratchpad, no git state changed): `f36d623` gave 216 passed, 3 failed (items 1 and 2, plus `test_gitignore_covers_secrets_runs_and_tokens`, which fails only because an export is not a git repo). `5a3bba3` gave 185 passed, 1 failed (the same export-only gitignore test). So T-230's live-test tests are green, and the 2 failures arrive with main.

### 1k

`README.md:349`: `uv export --frozen --format requirements-txt --no-hashes -o /tmp/req.txt && uvx pip-audit --strict -r /tmp/req.txt` exports `-e .`, and `--strict` then fails on the local `agentboard` package. CI uses `--no-emit-project --no-deps --disable-pip`. The same command was at `README.md:612` before both sides, so this is not caused by the merge.

## 2. Auto-merged files: semantic check

- **`report.py`**: PASS. `git diff f36d623 66be813` on it is only T-230's one-line comment (`report.py:1183`, "The MCP SDK's own argument-validation error text"). Main's token pricing, metrics and polls code is intact. `FASTMCP_ERROR` (constant name, `:1184`, used at `:1409`) is unchanged and does not match the step-8 pattern (case-sensitive).
- **`examples/live_test/claude_code/README.md`**: PASS. The only difference from main is T-230's F5 line (`:278`, "the MCP SDK's own argument-validation message"). Main's `AB_TOOL_PRELOAD`, waiter polls, `metrics.json` and pricing notes are intact. "the server's other five default tools" (`:37`) agrees with `CORE_TOOL_NAMES` (6). Minor nit from main, not the merge: `:38-39` says what `0` does twice ("`0` unsets `ENABLE_TOOL_SEARCH` ..." and "`0` keeps Claude Code's default ...", plus "The independent arm is unchanged" repeating "the independent arm runs with it unset").
- **`CLAUDE.md`**: PASS, no contradiction. T-230 added "Orchestration" (`:1-5`) and main added "Model roles and concurrency" (`:34-40`). They agree: planner and plan reviewer on Opus 5.5 (`:3-4`), and Opus does planning, architecture review, orchestration and verification (`:36`). Plan, then review, then code is sequential, which fits "one task at a time" (`:39`). Small overlap only: `:30` maps planning to "`/autoplan` or `/plan-eng-review`", while `:4` fixes plan review to `/plan-eng-review`. `:35`'s per-call `model:` rule is new on top of `:3-4`, which name Opus only for the planner and reviewer.
- All 23 T-230 files: 20 are identical to `5a3bba3`; the 3 that differ are the files above. Nothing from T-230 was dropped.

## 3. Main's README rewrite vs T-230 MCP behaviour: PASS (one note)

- No "FastMCP", SDK class or SDK version anywhere in `README.md`.
- `README.md:186` "6 core tools" and "all 18" match `CORE_TOOL_NAMES` (6) and `TOOL_NAMES` (18) in `src/agentboard/mcp_server/server.py`. The listed six names match.
- The README no longer lists open MCP methods (the old `:180`/`:640` lines that plan D7 deferred are gone), so nothing misstates `server/discover`. The open-method list lives in `/llms.txt` (`src/agentboard/web/llms_txt.py:50`: initialize, server/discover, tools/list) and `tests/test_llms_txt.py:282`. Note (low, not a misstatement): the `/mcp` row at `README.md:186` gives Auth as "Bearer API key" with no mention that `initialize`, `tools/list` and `server/discover` answer without a key. The open text pages list at `:143` is about HTTP pages only.

## 4. T-230 step-8 leftover grep (`docs/PLAN_T230_mcp_sdk_v2.md:487-493`): PASS

The pipeline printed nothing, and `grep -rnE "fastmcp|FastMCP" docs/DESIGN_ADDENDUM.md | wc -l` printed 1.

## Graph

No code or docs changed by this agent. Only this log was added under `agent-logs/` (the graph indexes `agent-logs/`, so it is now slightly stale for this file only).

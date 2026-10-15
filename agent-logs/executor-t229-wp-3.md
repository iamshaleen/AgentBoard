# executor-t229-wp-3 (T-229 WP-3: dependencies and package metadata; plus mypy HEAD check)

## Orientation and gstack
- Read CLAUDE.md, docs/CODING_STANDARDS.md, docs/PLAN_T229_remove_gemini.md (WP-3, section 6, section 7/review notes).
- gstack: invoked `/careful` (Skill tool) before editing the pyproject files and regenerating the lock. Active for the session.
- graphify: `graphify query` was attempted once but the Bash call was refused by the auto-mode classifier, so no graph
  query result was used. Orientation came from direct reads of the four WP-3 files and the plan. No write into
  graphify-out/ and no `graphify update`. The graph is stale for every file WP-3 touched (graphify-runner refresh pending).

## Files edited (WP-3 scope only)
- `pyproject.toml` (root): mypy override is now `module = ["mcp.*", "aiosqlite.*"]`; the `google.*` entry and its two
  comment lines are removed. `uv.lock` (root) not touched; `uv lock --check` passes.
- `examples/live_test/pyproject.toml`: removed `google-genai>=2.25,<3`, the `exclude-newer-package` line, and the
  "talks to Google Gemini" header; the description is "AgentBoard live-test tooling: test store, seed, Claude Code pilot.";
  the httpx comment reads "the live-test tooling stays on httpx 0.28 (the product is on 0.27)"; the header example is now
  `-m examples.live_test.seed --help`.
- `examples/live_test/uv.lock`: regenerated with `uv lock --project examples/live_test` (online, no `--offline` needed).
- `examples/live_test/__init__.py`: docstring now "a test store, seed script and the Claude Code pilot".

## Lock regeneration result
- `uv lock --project examples/live_test` output: removed charset-normalizer 3.5.2, distro 1.9.0, google-auth 2.60.0,
  google-genai 2.26.0, pyasn1 0.6.4, pyasn1-modules 0.4.2, requests 2.34.2, sniffio 1.3.1, tenacity 9.1.4,
  urllib3 2.8.0, websockets 16.1.1 (43 packages resolved).
- Lock checks: `grep -c genai examples/live_test/uv.lock` = 0; no `name = ` entries for google, requests, tenacity,
  websockets, pyasn1, sniffio, urllib3, charset-normalizer, distro.
- `uv lock --check` (root): pass. `uv lock --project examples/live_test --check`: pass.
- `uv sync --project examples/live_test`: ok.
- Final grep (plan section 6 item 8) over WP-3 files (`pyproject.toml`, `examples/live_test/pyproject.toml`, `uv.lock`,
  `__init__.py`): no hits. Remaining hits repo-wide are other WPs' files (WP-4: README.md, examples/live_test/README.md;
  WP-6 records; WP-7 installer files examples/skill_installer/*, tests/test_skill_installer.py), not touched here.

## Verification (run in the worktree root)
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check .`: 212 files already formatted.
- `uv run mypy src tests examples`: Found 9 errors in 6 files (checked 212 source files). Same 9 as WP-1 (see below).
- `uv run --project examples/live_test pytest -q examples/live_test/tests`: 126 passed, 1 warning.
- `timeout 900 uv run pytest -q` (root): 3501 passed, 17 skipped, 4 warnings in 220.32s, exit 0.
  (WP-1 reported 3525 passed on its run; the 24-test difference is not explained by WP-3, which only touched
  pyproject/lock/docstring. Not investigated further.)
- `bash -n examples/live_test/claude_code/run_pilot.sh examples/live_test/claude_code/lib.sh`: OK.
- Import smoke `uv run python -c "import examples.live_test.seed, examples.live_test.store.app, examples.waiter.waiter"`: OK.
- `uv run --project examples/live_test python -m examples.live_test.store --help`: exit 0.
- `uv run --project examples/live_test python -m examples.live_test.seed --help`: exit 0.

## mypy: pre-existing or introduced (task 2)
- CI (`.github/workflows/ci.yml`, "Type check") runs `uv run mypy src tests examples`. `docs/CODING_STANDARDS.md` section 9
  says `uv run mypy src` (stale; CI wins).
- A temporary detached worktree of HEAD (e27b746) was created under the scratchpad (`git worktree add --detach`), `uv sync`
  run there, and `uv run mypy src tests examples` gave the identical result: Found 9 errors in 6 files (checked 235 source files).
  The worktree was then removed with `git worktree remove --force` and pruned.
- Verdict: PRE-EXISTING at HEAD, not introduced by WP-1, WP-2, WP-3 or the in-progress work. Introducing commits (git blame at HEAD):
  - `tests/test_goal_met_exit.py:874` (no-any-return): bae915e (T-220..T-222)
  - `tests/test_wait_for_change.py:751, 783, 813` (Pool.checkedout x3): bae915e (T-220..T-222)
  - `tests/test_money.py:436` (operator on object): bae915e (T-220..T-222)
  - `tests/test_mcp_agent_view.py:20` (missing jsonschema stubs): bae915e (T-220..T-222); environment-dependent (`types-jsonschema` not installed)
  - `tests/test_mcp_tools.py:1189` (arg-type): 9d562ff (wave 2, WP-EMAIL, UNTESTED wip commit)
  - `examples/live_test/tests/test_claude_code_report.py:701` (dict-item): 8684d5f (T-226 member-side waiter and Claude Code pilot)
- Recommended fix is out of scope for WP-3 (a separate hygiene task): add `types-jsonschema` to dev deps, and fix the typed
  test helpers. Not done here.

## Graph and git
- graphify-out/ not written. Graph stale for all WP-3 files; a graphify-runner should refresh after the final gate.
- No commit, branch, push, or stash. No pkill.

## Deviations and incidents
- A stray `mcp__ccd_session__hand_off_to_session` call with placeholder arguments was made by mistake early on. It was denied
  by the auto-mode classifier and nothing was handed off. No further action taken.
- Two Bash calls were refused by the auto-mode classifier (one was a graphify query + cat). The file reads were done with the
  Read tool instead. The lock command then ran normally.

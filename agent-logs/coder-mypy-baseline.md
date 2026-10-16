# coder: mypy baseline (CI command `uv run mypy src tests examples`)

Model: Haiku 5.5 (coder). Worktree: agentmesh-agentboard-integration-ab6f30.

## Orientation and process
- graphify: ran `graphify query` on the Mcp helper and test-helper call sites (used to confirm
  `Mcp.call` signature and the test call graph). Helped for locating callers; line-level work
  was done by reading the files directly. graph is stale after these edits (not refreshed; only a
  graphify-runner may run `graphify . --update`).
- gstack: no gstack skill fits type-annotation fixes; proceeding directly.
- No commits, branches, pushes. Other sessions have uncommitted changes in this worktree; they
  were left untouched (see "Notes" below).

## Errors, causes and fixes (9 at start)

1. `examples/live_test/tests/test_claude_code_report.py:170` `[no-any-return]`
   `report` is loaded from a script by path (`_load_report() -> ModuleType`), so
   `report.report(...)` is Any. Fix: `text: str = report.report(run)`; return `text.splitlines()`.
2. `examples/live_test/tests/test_claude_code_report.py:701` `[dict-item]`
   `old_gate_lines` inferred as `list[dict[str, object]]` (mixed str/float/bool values), so the
   `make_run` logs dict was rejected. Fix: annotate `old_gate_lines: list[dict[str, Any]]`.
3. `tests/test_goal_met_exit.py:874` `[no-any-return]`
   `_open_seat` returned `session.scalar(...)` (Any). Fix: `validator: StatusValidator | None =
   await session.scalar(...)` then `return validator`. Assertions untouched.
4. `tests/test_mcp_tools.py:1189` `[arg-type]`
   `arguments` dict inferred as `dict[str, object]`. Fix: annotate `dict[str, dict[str, Any]]`.
5-7. `tests/test_wait_for_change.py:751, :783, :813` `[attr-defined]` (`Pool.checkedout`)
   `engine.sync_engine.pool` is typed `Pool`, which has no `checkedout()`. Fix: a helper
   `_checked_out(engine: AsyncEngine) -> int` that asserts `isinstance(pool, QueuePool)` and
   returns `pool.checkedout()`. `AsyncAdaptedQueuePool` subclasses `QueuePool` (verified at
   runtime), so the assertion holds for the `pool_one` engine. No `type: ignore` needed.
8. `tests/test_money.py:436` `[operator]`
   `GOAL_OK` was an untyped list of mixed tuples, so `case[0]` was `object`. Fix: annotate
   `GOAL_OK: list[tuple[dict[str, Any], int, str]]`.
9. `tests/test_mcp_agent_view.py:20` `[import-untyped]` (missing jsonschema stubs)
   Fix: `uv add --dev types-jsonschema` (adds `types-jsonschema>=4.26.0.20261006` to the root
   `[dependency-groups] dev`), then `uv lock` via uv add. No `type: ignore`, no mypy override.

Docs: `docs/CODING_STANDARDS.md` section 9 now says CI runs
`uv run mypy src tests examples` (matches `.github/workflows/ci.yml`).

## Notes
- `type: ignore` used: none.
- `src/` untouched. No real annotation bug in src surfaced by these errors.
- `uv add` rewrote `pyproject.toml` on the same run. The working tree already lacked the
  `google.*` entry in `[[tool.mypy.overrides]]` (HEAD has it, plus a comment block) before this
  work started (uncommitted change from another session). `uv add` left that state as found; it
  was not restored, since the change is not mine. Flagged for the orchestrator.
- Other pre-existing uncommitted changes in this worktree (graphify-out, agent-logs, src/web,
  tests/test_platform.py, etc.) are from other sessions and were not touched.

## Results
- `uv run mypy src tests examples` -> `Success: no issues found in 214 source files` (exit 0).
- `uv run ruff check .` -> All checks passed!
- `uv run ruff format --check .` -> 214 files already formatted.
- `uv lock --check` -> exit 0.
- `uv run --project examples/live_test pytest -q examples/live_test/tests` -> 186 passed, 1 warning.
- Root `timeout 900 uv run pytest -q` -> 3504 passed, 17 skipped, 4 warnings (216s).
- Pytest pass counts are unchanged from the expected baseline; no test assertions were touched.

graph stale: yes (code/tests/docs edited; graphify-out not written).

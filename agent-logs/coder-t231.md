# coder-t231 (Sonnet 5.5, 2026-10-17)

gstack: none fit (a plan-driven edit; verification was the plan's own list). graphify: none run, the
files were named in the plan (known-file edits). Graph stale: graphify-out not refreshed
(graphify-runner only).

## Work per point
1. `write_run` (test_claude_code_chaos.py): `model_usage` keyword, `modelUsage` on the result event, docstring line.
2. Spend test now `cost=10.5, cap_usd=0.10, model_usage={"outputTokens": 840_000}`, plus `"10.500" not in text`, arithmetic comment.
3. New `test_the_chaos_spend_is_priced_from_tokens_not_claude_codes_estimate` (100_000 tokens -> 0.050, no warning).
4. Contract test: removed the import and the CORE_TOOL_NAMES assert; docstring points at the root test.
5. New `tests/test_livetest_tool_lists.py`.
6. One comment line above `TURN_EXTRA_DENY` in lib.sh.
7. New `examples/live_test/tests/test_isolation.py` (relative-parts skip, `MIN_SCANNED_FILES`).
Deviations: none. (Item 1 detail: the model key is computed as `{**base_meta, **meta}["model"]`.)

## Mutation proofs (all reverted)
- Item 7 written first: failed naming `tests/test_claude_code_contract.py:578`; passes after item 4.
- `report.py` spend -> `claude_code_cost(agent, None)`: items 2 and 3 both failed; `git checkout` restored, diff empty.
- Removed `mcp__agentboard__whoami` from TURN_EXTRA_DENY: item 5 failed; restored via git checkout, then item 6 applied.

## Commands, final results
- Both target tests: pass.
- `cd examples/live_test && uv run pytest -q`: 221 passed. Root form `uv run --project examples/live_test pytest -q examples/live_test/tests`: 221 passed.
- Root: `uv sync --frozen` ok; ruff check ok; ruff format --check 218 files ok; mypy src tests examples: no issues in 218 files; `pytest --cov=agentboard --cov-fail-under=85 -q`: 3520 passed, 17 skipped (3537), coverage 96.67%.
- Live-test ruff check and format --check: ok.
- `uv lock --check` both: ok (65 and 46 packages); no lock/pyproject change.
- grep rule check: no output. report.py diff empty; lib.sh diff is the one comment line.
- git status: only the expected files; nothing under graphify-out/.

# fixer-ci

## Failure
CI `uv run mypy src tests examples`: `import-not-found` for `google` / `google.genai` at
examples/live_test/tests/test_livetest_harness_llm.py:582-583 (statically imported in
`test_the_installed_sdk_has_every_name_the_harness_uses`, also :611).

## Root cause
Root uv env has no google-genai on purpose (live-test is its own uv project, T-211). The harness
itself (examples/live_test/harness/llm.py:247-248) uses `importlib.import_module`, which mypy does
not follow, so only the test's static `from google import genai` trips mypy.

## Fix
pyproject.toml: added "google.*" to the existing `[[tool.mypy.overrides]]` (ignore_missing_imports)
with a comment. No dependency / uv.lock change, no strictness change, CI workflow untouched.

## Verification (CI chain, from worktree root, after `uv sync --frozen`)
- ruff check: All checks passed
- ruff format --check: 219 files already formatted
- mypy src tests examples: Success, no issues in 219 source files
- pytest --cov=agentboard --cov-fail-under=85: 3185 passed, 17 skipped; coverage 96.82%
- uv export + pip-audit --strict: No known vulnerabilities found
- git diff --stat -- uv.lock examples/live_test/uv.lock: empty

## Graphify
Ran one `graphify query` (orientation, helped confirm llm.py/test files). Graph not rebuilt; code
unchanged other than pyproject.toml, so graph not stale for source. Note: the query touched
graphify-out/cache/last_query_stamp (tool side effect, not edited by hand).

# coder-t234

Model: Sonnet 5.5 (`claude-sonnet-5-5`). Ran alone (no parallel agents). gstack: no skill fit an
implement-from-approved-plan step (plan-eng-review already ran on the plan). graphify: not queried;
the plan named exact files and lines. Plan: `docs/PLAN_T234_annotations_cache_hints.md` Revision 3
plus the reviewer's README sentence (reads send three hints).

## Work per plan point
- 4.1-4.5 `src/agentboard/mcp_server/server.py`: imports (`CacheableMethod`, `CacheHint`,
  `ToolAnnotations`); `_TITLES`, `_reads()`, `_writes()`, `_ANNOTATIONS`, `CACHE_HINTS` (placed just
  before `build_server`, after the other module tables); `cache_hints=CACHE_HINTS` in `build_server`;
  `title=` and `annotations=` on all 18 `@server.tool` decorators.
- 4.6 module docstring: two bullets (Titles and hints, Cache hints).
- 4.7 `schema_slim.py`, `__init__.py`: untouched.
- 4.8 `tests/test_mcp_tools.py`: raw cap 4,200 -> 4,968, new all-tools cap 10,715 (both `noqa: PLR2004`, comment added).
- 4.9 tests T1-T9 appended after `TestProtocolEras` (`TestToolAnnotations`, `TestCacheHints`) with an independent literal `EXPECTED_HINTS` table.
- 4.10 docs: DESIGN_ADDENDUM K-38 row and Size guards text; CHANGES_vs_main new section 11, Loose ends renumbered 12 and item 2 rewritten; README paragraph uses the reviewer's required sentence (three hints on reads, idempotentHint on the 10 writes).
- `docs/INDEX.md` was already modified before this task; not touched by me.

## Deviations
- None to values or cache decisions. Small: tables sit before `build_server` rather than directly after `_DESCRIPTIONS` (other tables lie between). One extra `# noqa: PLR2004` on the `300_000` assert in the discover test.

## Red / green
- Red 1 (tests only, no src change): `-k "TestToolAnnotations or TestCacheHints"` = 42 failed, 5 passed.
- After src 4.1-4.6, cap still 4,200: 47 passed; `-k test_core_and_all_descriptions` failed (size over 4,200).
- After 4.8: targeted set (test_mcp_tools, test_mcp_agent_view, test_llms_txt, test_livetest_tool_lists) 271 passed; TestSizeGuards unchanged.

## Gate
- `uv run pytest --cov=agentboard --cov-fail-under=85 -q`: 3567 passed, 17 skipped, 0 failed (3,584 collected), coverage 96.64 %, 390 s.
- `ruff check .` first run flagged PLR2004 on `300_000` in my test; fixed with noqa, then clean. `ruff format --check .` 218 files clean. `mypy src tests examples` no issues (218 files). `uv lock --check` ok.
- `examples/live_test`: 253 passed. Re-ran tests/test_mcp_tools.py after the noqa fix: 160 passed.

## Probe (temporary test file, deleted after; no repo writes)
Both eras, `/mcp`, `?tools=all`, header all: 6 / 18 / 18 tools, raw 4,178 / 9,925 / 9,925.
Legacy: no `ttlMs`/`cacheScope` (result keys: tools only). Modern: every listing `ttlMs 0`, `private`.
`server/discover` 300000 / public; resources/list, prompts/list, resources/templates/list 0 / private.
All 18 titles and annotations match plan section 2 in both eras (reads: readOnly true, destructive
false, openWorld false, no idempotentHint). Sizes with 784 instructions: 4,962 / 10,709.

graph stale (not refreshed; graphify-out untouched).

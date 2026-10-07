Model (actually ran): claude-sonnet-5-5

# security-reviewer-lt, T-204 (security part): live-test tooling

- Read-only review of commit cd33b0d: `examples/live_test/**`, `tests/test_livetest_*.py`, `livetest` group in pyproject/uv.lock, contract LT-1, tasks T-196..T-199/T-204. Wrote only `docs/reviews/security-livetest.md` and this log.
- Graphify: one `graphify query "live_test harness tools fetch ANTHROPIC_API_KEY redaction"`; it returned unrelated UI/log nodes (stale graph, no live_test nodes), so I read the source directly. The query touched `graphify-out/cache/last_query_stamp`; restored with `git checkout --`. Graph is stale for examples/live_test (no code changed by me).
- Tests: `uv run pytest -q tests/test_livetest_*.py` -> 90 passed. No servers started, no API calls, no network. `/cso` not run (it writes elsewhere).
- Result: 0 Critical, 0 High, 3 Medium (SEC-LT-1 wrong-target guard, -2 spend amplification per response, -3 untracked spend and no breaker), 6 Low (-4 CLI validation, -5 kill-switch edges, -6 publish not bound to fetched page, -7 redaction/env/tracebacks, -8 perms/gitignore, -9 operator hardening), 1 Info (-10 dependency group).
- Confirmed clean: no SSRF in `fetch_store_page` (slug-only, catalog allowlist, no redirects), keys never in model context, redaction on all write paths, store has no injectable text, operator token/loopback/CSRF, secrets file atomic 0600/0700.

## Re-check 2026-10-07 (T-205/T-206/T-207 fixes, MCP-only harness)
- Read-only re-review of the uncommitted tree on e6f355a: harness (tools, mcp_client, agent, loop, probe, evidence, recorder, llm, cli, config), store (app, cli, operator_auth, state), seed diff, pyproject/uv.lock, DESIGN 6-8, MCP server tool list, webhook SSRF guard. Appended "Re-check 2026-10-07" to docs/reviews/security-livetest.md.
- Tests: `uv run --group livetest pytest -q tests/test_livetest_*.py` -> 276 passed; `uv lock --check --offline` ok. No servers, no API calls. One stand-alone Python snippet confirmed the `_minor` OverflowError (SEC-LT-14).
- Graphify: no new query this round (earlier graph was stale for examples/live_test); nothing written to graphify-out/.
- Result: SEC-LT-1..10 all CLOSED. New: 1 Medium (SEC-LT-11 unrestricted destructive/outbound MCP tools, no in-run damage detection), 3 Low (-12 unfiltered agent text, -13 unbounded MCP results, -14 `_minor` overflow), 2 Info (-15 residual gaps, -16 dead operator form).

## Re-check (Gemini, T-209) 2026-10-07
- Combined code + security review of d00acf6 (diff 1a4f094..d00acf6): llm.py (GeminiLLM), agent.py, recorder.py, cli.py, config.py, tools.py, evidence.py, loop.py, pyproject/uv.lock, DESIGN section 9, fixer logs. Appended "Re-check (Gemini, T-209)" to docs/reviews/security-livetest.md.
- Evidence: `uv run --group livetest pytest -q tests/test_livetest_*.py` -> 358 passed (one earlier run had 3 SDK-test failures, likely a concurrent uv re-sync of the shared .venv, passed on re-run); scratchpad probe of the real GeminiLLM + google-genai 2.26.0 over a mock transport (thought signature, parallel responses, 1 request per 429/500/503/504/400, env base-URL redirect); independent `uvx pip-audit` of the full lock: clean. No model API call. Graphify not used this round (graph stale for examples/live_test). Nothing written to graphify-out/.
- Result: all 16 items CLOSED. New: 3 Low (CR-LT-38 `blocked` flag on local tool errors, CR-LT-39 breaker ignores malformed/max_tokens/refusal, SEC-LT-17 base URL not pinned), 4 Info (CR-LT-40 integral floats, CR-LT-41 estimate bloat, SEC-LT-18 guard test glob, SEC-LT-19 product lock coupling).

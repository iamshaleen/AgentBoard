# architect-t230 (Opus 5.5, 2026-10-16)

Task: T-230 plan, upgrade the MCP Python SDK from 1.30.0 to 2.3.0 with no behaviour change for
AgentBoard's clients. Planning only: no code, test or config edited, no commits, no branches.

User directive (verbatim, relayed by the orchestrator): "now upgrade to the latest mcp sdk in this
worktree and verify that everytjing works after the upgrade"

## Deliverables

* `docs/PLAN_T230_mcp_sdk_v2.md` (new): decisions D1-D8, SDK touch-point table (file:line, verified),
  era-routing diagram, kept-contract and intended-difference tables, WP-A (deps + server port, incl.
  the two test-import fixes so the suite collects), WP-B (v2 client test + both-era tests), WP-C
  (docs wording), WP-D (verification incl. live smoke), risks, eng review and GSTACK REVIEW REPORT.
* `docs/INDEX.md`: one row for the plan, after the PLAN_T229 row.

## Sources read

* Migration guide and what's-new at tag v2.3.0 (`gh api .../contents/docs/migration.md?ref=v2.3.0`,
  `docs/whats-new.md`), release notes v2.0.0, v2.1.0, v2.2.0, v2.3.0, and the SDK pages
  `docs/run/opentelemetry.md`, `docs/advanced/middleware.md` (saved in the session scratchpad only).
* Installed 2.3.0 source, read-only, from the uv cache the orchestrator's trial lock left
  (`~/.cache/uv/archive-v0/.../mcp`, `mcp_types`, `httpx2`): `server/mcpserver/server.py`,
  `context.py`, `exceptions.py`, `tools/base.py`, `utilities/func_metadata.py`,
  `utilities/context_injection.py`, `server/lowlevel/server.py`, `server/runner.py`,
  `server/streamable_http_manager.py`, `server/_streamable_http_modern.py`,
  `server/transport_security.py`, `server/context.py`, `server/_otel.py`, `server/caching.py`,
  `shared/inbound.py`, `client/client.py`, `client/streamable_http.py`, `mcp_types/version.py`.
  Nothing was installed into the worktree venv (still 1.30.0).

## Key findings that changed the orchestrator's premises

* `examples/live_test/pyproject.toml` also pins `mcp>=1.30,<2` (its own lock), though nothing under
  `examples/` imports `mcp`: plan bumps it (D6) and lists removal as a follow-up.
* v2 `streamable_http_app()` auto-enables a localhost-only DNS-rebinding allow-list when no
  `transport_security` is passed (`host` defaults to 127.0.0.1): the port must keep passing it, or
  every real hostname gets 421. Pinned by a planned test.
* `call_tool` override must accept `context` (v2 calls it with three arguments; a two-argument
  override fails as a plain-text tool error).
* Era routing is by the `MCP-Protocol-Version` header only: header-less and handshake-version
  requests take the legacy stateless path unchanged, so every existing raw JSON-RPC test keeps
  working.
* `origin/main` moved to `f36d623` (README rewrite, live-test scaling); no overlap with the port's
  files; README is left alone to avoid a merge conflict (D7).

## Decisions (auto-decided, recommended options; the user may overrule)

D1 per-request listing via a ContextVar set by our ASGI endpoint (no private or provisional SDK
API); D2 `subscriptions=False`; D3 `version=agentboard.__version__`; D4 keep OpenTelemetry (no-op,
api only); D5 keep our body limit; D6 bump the live-test pin; D7 no README edit; D8 declare `httpx2`
in dev deps.

## graphify

* `graphify query "mcp_server build_server _BoardMCP list_tools call_tool FastMCP" --budget 3000`:
  partly useful. It confirmed the touch points (`_BoardMCP`, `build_server`, `.list_tools`,
  `.call_tool`, the test `Mcp` client and its users) but truncated to 91 of 474 nodes and the graph
  is from 2026-10-15 (stale for these files per the read hook). Fell back to a targeted grep of SDK
  imports and private-attribute uses (`from mcp`, `ClientSession`, `session_manager`,
  `_tool_manager`, `get_context`, `request_context`) over `src tests examples`, which gave the exact
  list in section 1.
* Side effect: the query CLI rewrote the tracked `graphify-out/cache/last_query_stamp`; restored with
  `git checkout -- graphify-out/cache/last_query_stamp` (no other graphify-out change). This task
  changed docs only; graph stale for the new plan file.

## gstack

* `/plan-eng-review` (Skill tool). `SESSION_KIND: interactive`, but no human and no AskUserQuestion
  inside this sub-agent: recommended options auto-decided and recorded in the plan (section 0 and
  the review section; complexity gate -> original arrangement). The preamble's one-time proactive
  consent prompt and the cross-project-learnings question were left unanswered (deferred). Outside
  voice unavailable (codex not installed; no TaskOutput/TaskStop for the native fallback). Reality
  rows: `gstack-plan-reality check` -> `rows=11/11 missing=none unverified=0 verdict=complete`.
* Review logged: `gstack-review-log` plan-eng-review status issues_open, 9 issues (all mapped to
  WPs), 0 critical gaps, 0 unresolved, FULL_REVIEW; codex-plan-review unavailable.
* Test plan artifact:
  `~/.gstack/projects/iamshaleen-AgentBoard/shaleen-claude-agentboard-capability-assessment-a3119d-eng-review-test-plan-20261016-213219.md`.
* Learnings logged: graphify query writes its stamp file; mcp v2 listing/transport pitfalls.

## Measurements

* `uv run pytest --collect-only -q`: 3,521 tests; MCP files (`test_mcp_tools.py`,
  `test_mcp_agent_view.py`): 183. Installed `mcp` 1.30.0. anyio 4.15.1.

## Revision 2 (2026-10-16, after plan-reviewer-t230: CHANGES REQUIRED, D1-D8 confirmed)

Re-checked each point against the cached 2.3.0 source and the worktree before editing; all five hold.
1. D1 rationale, A9 docstring and R1 rewritten: the value reaches the 2025 handler through the SDK's
   per-message context copy (`mcp/shared/_context_streams.py:29-37` `ContextSendStream.send`,
   `mcp/shared/jsonrpc_dispatcher.py:692-707` `_spawn` with `sender_ctx.run`, `server/runner.py:655-708`),
   and the 2026 JSON handler runs inline (`_streamable_http_modern.py:465-471`); the SDK's own
   `auth_context_var` / `get_access_token()` relies on the same thing. My earlier task-group
   (`create_task`) explanation was wrong, and so was "relies on stateless". Fallback is now
   "override `_handle_list_tools` and read `ctx.request`"; the middleware hook is not a fallback.
2. New D9: `server/discover` is recorded as open. B5 (WP-B) owns `llms_txt.py:49-50` (length-neutral:
   the guide is 13,497 of 13,500 characters [measured]; the proposed wording plus two trims nets -1)
   and `tests/test_llms_txt.py` (`_OPEN_MCP` + a 2026-era probe in
   `test_open_mcp_methods_are_exactly_the_ones_in_the_guide`). C2 adds one DESIGN_ADDENDUM §7.0
   amendment line. Checked: no test pins the guide's hash or full body.
   **README deferral (D7), logged here as asked:** `README.md:180` and `:640` name only
   `initialize`/`tools/list` as open. Not edited in T-230 because `origin/main`'s README rewrite
   (`993cfbc`) no longer contains either line (`git show origin/main:README.md` has no `initialize` or
   `tools/list`). If the merge keeps this worktree's README instead, add `server/discover` to both.
3. Listen test and section 2.3 item 4: HTTP 404, JSON body, `-32601` (`shared/inbound.py:308-317`),
   via the raw `Mcp.rpc(..., era="modern")` helper; item 5 notes the 404 for unknown methods on the
   2026 path too.
4. Step 8 grep: explicit expected matches (this plan, four historical docs, the one ADDENDUM line)
   and a filter command whose pass rule is "prints nothing"; the live-test test name
   (`test_claude_code_chaos.py:481`) is renamed in C3, and WP-C owns that line.
5. Demo-agent smoke: server started with `QUEUE_MIN_INTERVAL_SECONDS=30
   DEFAULT_CHECK_INTERVAL_SECONDS=30 CLOCK_SKEW_SECONDS=30`, demo run under `timeout 300`, pass rule
   exit 0 plus one mock-purchase line per agent.
Optional suggestions taken: `McpEndpoint` sets the variable for every scope (no untested branch),
the concurrency test also checks a plain listing afterwards, A4 says which transitive packages may
move, D4/C1 mention the span exception-text caveat, R6 says merge `origin/main` before WP-C.
The gstack test-plan artifact was updated to match. Reviewer section left untouched. Graph stale
(docs only).

## Revision 3 (2026-10-16, after the re-review of revision 2)

* R2-1: B5 now specifies the rewrap of `llms_txt.py:50-51` ("the HTML pages" moves to line 51;
  89 and 62 columns [computed]; character count unchanged at 13,496) and adds
  `uv run ruff check` / `ruff format --check` on that file.
* R2-2: A8's comment reworded ("v2 has no ambient request context"), with a note not to write the
  old call syntax. Chose to keep the old class/module names out of C1's CHANGES section, so
  `docs/CHANGES_vs_main.md` stays inside the step 8 grep (no new exclusion); step 8 now states the
  same rule for every new comment and docstring.
Docs only; graph stale.

## Not done

* No code, tests, config or locks changed; no trial install of 2.3.0 in the worktree venv.
* `compass.md`, `compass_artifact_*.md` and the uncommitted `CLAUDE.md` edit untouched.

## Follow-up F1 plan (2026-10-16, code-review minors)

Appended "## Follow-up F1 (code-review minors)" to `docs/PLAN_T230_mcp_sdk_v2.md` from
`agent-logs/reviewer-t230.md` (M-1..M-4, N-1) and `agent-logs/verifier-t230.md`.
* F1.1 CHANGES Proof paragraph -> the verifier's measured numbers, plus the F1 full-run line.
* F1.2 duplicate "## 9.": move the T-230 section to the end as "## 11." so sections 8-10 and every
  in-text "section N" reference (checked: CHANGES lines 34-240, `fixer-docs-model-name.md:6`) keep
  their numbers.
* F1.3 decision: add a test for both unpinned claims (`experimental` absent in `initialize`; legacy
  `subscriptions/listen` and unknown methods -> -32601, plus a modern unknown-method 404 case).
  Narrowed doc wording only for the OpenTelemetry bullet, which no test can pin (I found that third
  unpinned claim while checking the "each is pinned by a test" heading).
* F1.4 append-only dated note in the verifier log about A2.
* F1.5 direct `McpEndpoint` unit test that runs in the test's own task, so a no-op reset fails it;
  checked with the reviewer's `mut_noreset.py` plugin (it replaces the module attribute, so the test
  must read `_LISTING_REQUEST` through the module).
* F1.6 re-run list includes the full `pytest --cov` once (the verifier's full run predates A2; last
  change before commit). No live smoke, pip-audit or live-test re-run (no runtime or dependency
  change).
Planning only: no code, test, config or lock edits. Graph stale (docs only).

## Follow-up F1, revision 2 (2026-10-16, after the F1 plan review)
* F1.2: T-230 goes in as "## 10" before "Loose ends" (renumbered "## 11"), chosen over rewording
  the "Nothing above reaches GitHub" sentence; no document cites section 10 or 11 of CHANGES.
* F1.3(a): added the 2025-era `capabilities.tools.listChanged is False` assertion (true today per
  the reviewer's probe) so "both eras" is pinned; wording unchanged.
* F1.5: the `mut_noreset.py` plugin code is now pasted into the plan (copied from the reviewer's
  scratch file), with a note never to place it under `tests/`.
Docs only; graph stale.

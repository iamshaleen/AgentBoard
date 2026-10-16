# plan-reviewer-t230 log (T-230: MCP Python SDK 1.30.0 -> 2.3.0)

Agent: plan reviewer (Opus 5.5), independent of the architect. Date 2026-10-16. Worktree
`agentboard-capability-assessment-a3119d`; no code, test, config or lock file edited; no branch,
commit or push.

## Output

* Appended "## Plan review (plan-reviewer-t230)" to `docs/PLAN_T230_mcp_sdk_v2.md`.
* Verdict: **CHANGES REQUIRED** (5 required changes, 5 optional suggestions). D1 to D8 stand; the
  required changes are a corrected D1 rationale/fallback, a missed open-surface contract
  (`server/discover`), a wrong HTTP status expectation (modern `-32601` is 404), a leftover grep that
  cannot pass as written, and an unbounded demo-agent smoke step.

## gstack

* Ran `/plan-eng-review` (preamble `gstack-skill-start`, `SESSION_KIND: interactive` but no human and
  no AskUserQuestion in a sub-agent, so every decision point took the recommended option, same as the
  architect run). The preamble's one-time proactive-suggestion consent block was left unanswered
  (deferred to the next interactive run).
* Deviation from the skill: the skill wants `## GSTACK REVIEW REPORT` as the plan file's last `##`
  heading; the orchestrator's brief says to append "## Plan review (plan-reviewer-t230)" at the end, so
  the brief won (Report-back outcome: review not logged with `gstack-review-log`; the architect's
  GSTACK REVIEW REPORT above it is unchanged). Outside voice (codex) not run: not installed.
* Web research: not via Aside; SDK facts came from the released artifacts and GitHub (below).

## graphify

* `graphify query "mcp_server build_server FastMCP streamable_http_app session_manager" --budget 2000`:
  confirmed the touch points (`mcp_server/server.py`, `wiring.py`, `test_mcp_tools.py`, the raw-MCP
  test files) but truncated at 63 of 841 nodes and gave nothing the grep did not; fell back to
  Read/Grep for the line-level checks. The query rewrote `graphify-out/cache/last_query_stamp`;
  restored with `git checkout -- graphify-out/cache/last_query_stamp`. Graph not refreshed (no code
  changed by this agent; the plan doc and this log are new docs, so the graph is stale for them).

## Evidence gathered (static read; nothing executed against v2)

* `pip download mcp==2.3.0 mcp-types==2.3.0 httpx2==2.13.1 opentelemetry-api==1.45.1 --no-deps` into
  the session scratchpad, unzipped, read with grep/sed.
* `gh api repos/modelcontextprotocol/python-sdk/contents/docs/migration.md?ref=v2.3.0` and the
  v2.1.0, v2.2.0, v2.3.0 release bodies.
* Key SDK facts: per-message contextvar snapshot (`mcp/shared/_context_streams.py:29-37`), handler
  spawn in the sender's context (`mcp/shared/jsonrpc_dispatcher.py:692-707`), replay keeps it
  (`mcp/server/runner.py:655-708`), modern json path inline (`mcp/server/_streamable_http_modern.py:465`),
  SDK auth's own ASGI ContextVar (`mcp/server/auth/middleware/auth_context.py:10-19`),
  `METHOD_NOT_FOUND -> 404` (`mcp/shared/inbound.py:308-317`), `_handle_call_tool` / `call_tool`
  (`mcp/server/mcpserver/server.py:427-456, 533-548`), Tool.run error wrapping
  (`tools/base.py:150-213`), OTel attributes (`mcp/server/_otel.py:22-69`).
* Worktree facts: open-surface contract `src/agentboard/web/llms_txt.py:49-50`,
  `docs/DESIGN_ADDENDUM.md:721-729`, `README.md:177-180, 640`, `tests/test_llms_txt.py:282, 397`;
  leftover-grep extra hits in four historical docs and
  `examples/live_test/tests/test_claude_code_chaos.py:481`; demo timing `README.md:428-436`;
  `examples.waiter --help` and `examples.demo_agent --help` flags match the plan.

## Learnings

* No new durable learning beyond the existing `mcp-v2-listing-per-request` entry, except: v2's
  modern era maps JSON-RPC error codes to HTTP status (`-32601` -> 404, `-32602`/`-32600` -> 400),
  so raw tests on the 2026 path must not assume 200 for errors.

## Re-review of revision 2 (same day)

* Verdict: **CHANGES REQUIRED** (two small items). I appended "### Re-review (revision 2)" under the
  review section. All five original required changes are resolved.
* New R2-1: B5's `/llms.txt` wording gives `llms_txt.py:50` 104 characters, and ruff E501 fails
  (I checked by running `ruff check --isolated --line-length 100 --select E501` on a scratch copy).
  Fix: rewrap lines 47-51, which does not change the character count.
* New R2-2: A8's planned `src` comment contains `get_context()`, and C1's CHANGES section would
  probably name `FastMCP`. Both match the step 8 leftover grep, and nothing excludes them.
* Measured: `build_llms_txt(email_features=True)` is 13,497 characters (13,147 with email off),
  against a cap of 13,500. B5's net change is -1. No test pins the phrases being edited or the
  guide's hash. The `origin/main` README (`f36d623`) has no `initialize` or `tools/list`, so the
  D7 deferral holds. I dry-ran the step 8 pipeline: only lines owned by WP-A and WP-C remain.
  The demo agent's purchase line exists (`examples/demo_agent/agent.py:424`), and `timeout`,
  `gtimeout` and `perl` are available.
* No code, test, config or lock file edited. The graph is stale for the plan doc and this log
  (docs only).

## Re-review of revision 3 (same day)

* Verdict: **APPROVED**. I appended "### Re-review (revision 3)" to the plan.
* R2-1: I applied B5's edits to a scratch copy of `llms_txt.py`. Lines 40, 50 and 51 come out at
  60, 89 and 62 columns. `ruff` E501 (100 columns) and `ruff format --check` pass, and
  `build_llms_txt` gives 13,496 characters (email on) and 13,146 (email off), under the 13,500 cap.
  The pinned Auth phrases and `server/discover` are present.
* R2-2: the A8 comment wording, the C1 rule and the step 8 rule are all confirmed in the plan text.
* No code, test, config or lock file edited (the scratch copy lives only in the session
  scratchpad).

## Review of Follow-up F1 (same day)

* Verdict: **CHANGES REQUIRED** (three small items). I appended "### Review (Follow-up F1)" to the
  plan.
  1. The move to "## 11" leaves `CHANGES_vs_main.md:252` "Nothing above reaches GitHub" wrong.
  2. The "listChanged: false in both eras" claim is still unpinned for the legacy era: add one
     assertion, or narrow the wording.
  3. F1.5's plugin fallback cites reviewer text that does not contain the plugin: paste it
     verbatim into the plan.
* Probes (scratch `f1probe/`; the repo fixtures came in through a conftest re-export;
  `-p no:cacheprovider`; worktree untouched):
  * The F1.3 expectations hold: legacy listen 200/-32601, legacy bogus 200/-32601, modern bogus
    404/-32601, no `experimental` key, legacy `listChanged` False.
  * The planned McpEndpoint reset test passes normally and fails under `-p mut_noreset`.
* All F1.1 numbers match `verifier-t230.md`. The F1.2 numeric cross-references stay valid. The
  OpenTelemetry heading wording is accurate. The re-run list is sufficient, and the scope stays
  inside the user's request.
* No code, test, config or lock file edited. The graph is stale for the docs only.

## Re-review of Follow-up F1, revision 2 (2026-10-17)

* Verdict: **APPROVED**. I appended "### Re-review (Follow-up F1, revision 2)" to the plan.
* Item 1: T-230 is now "## 10" before "## 11 Loose ends", so the "Nothing above" sentence still
  covers it, and no "section N" reference breaks. The only external citation is
  `fixer-docs-model-name.md:6` ("section 8").
* Item 2: the legacy `listChanged` assertion is in F1.3(a).
* Item 3: I diffed the plugin text in the plan against `t230-review/mut_noreset.py`: identical.
* No edits outside the plan's review section and this log.

# architect-t234 (Opus 5.5, 2026-10-18)

Task: plan T-234, user directive "from the 'worth adopting (ranked)' adopt 1, 6". Per the
coordinator, that is #1 (tool `title` plus annotations on all 18 tools) and #6 (SDK 2.3
`cache_hints=`). This is a plan only: no code or test edits. Deliverable:
`docs/PLAN_T234_annotations_cache_hints.md`, plus one `docs/INDEX.md` row below the T-233 row.

Ran alone (no sibling coder). The parallel analyst writes only `agent-logs/analyst-mcp-tool-merges.md`,
and our file sets are disjoint. The coordinator relayed the analyst's verdict (no merges) and
the 4,192 / 4,200 budget point. The plan addresses both (scope note, D3).

## Skills and tools

* gstack `/plan-eng-review` (preamble ran, `SESSION_KIND: interactive`, but this is a sub-agent
  with no human to answer, so I took the recommended options and recorded them as D1-D6). Its
  structure is used in the plan: scope challenge, sections 1-4, failure modes, report table.
  No codex outside voice; the Opus 5.5 plan reviewer is the independent check.
* graphify: `graphify query "server.tool annotations build_server CORE_TOOL_NAMES schema_slim
  cache_hints" --budget 2500`. It found `schema_slim.py`, `test_mcp_tools.py` and the size-guard
  tests, but most nodes were unrelated (consensus, platform), so I fell back to Read and grep on
  the known files. The query touched `graphify-out/cache/last_query_stamp`, which I restored with
  `git checkout --`. Nothing under `graphify-out/` is modified.

## Evidence gathered

* SDK 2.3.0 (installed): `mcp/server/caching.py:22-85`, `runner.py:356-362, 376-381`,
  `lowlevel/server.py:141, 429, 671-685`, `mcpserver/server.py:183, 220, 516-530, 669-674`,
  `mcp_types/_types.py:198-213, 593-607, 1365-1408`, `mcp_types/methods.py:411-425`,
  `client/client.py:366, 405-410`, `client/caching.py:40`.
* SDK docs `docs/client/caching.md` at `ref=v2.3.0` (`gh api`), spec
  `docs/specification/2026-07-28/server/utilities/caching.mdx` and `server/tools.mdx` (main), all
  saved to the scratchpad. Key facts: the cache key is method plus params (no URL, no headers);
  defaults are 0/private; hints exist only in the 2026 era and are stripped for 2025; `Client`
  never caches discover.
* Tool semantics read in `operations.py`, `membership_service.py` (join/leave),
  `queue_service.create_or_get` (R11), `webhooks/sender.py:366-372` (a fresh secret on every
  registration), `flag_service.py:116-121` (AlreadyFlagged), `agent_service.py:300-313`,
  `status_service.exit_member_if_goal_met` and DESIGN_ADDENDUM §19.3/19.4 (a goal_met notice on
  join or set-goal exit; rejoin allowed at once after a goal-met exit).
* Probe: `scratchpad/probe/probe_t234.py`. It builds the real app via `tests.api_harness.build_app`,
  sets the planned titles, hints and cache_hints in memory only, and lists through ASGI in both
  eras.
  * Today: core 3,408 raw (+784 instructions = 4,192), all 7,600 (8,384); forwarded 4,198 / 8,402.
  * With the plan (lean D2): 4,100 (4,884) / 9,717 (10,501); forwarded unchanged.
  * With all four hints on every tool: 4,250 (5,034) / 10,117 (10,901).
  * In the 2026 era every list and discover is 0/private today; with the plan, discover is
    300000/public. In the 2025 era there are no cache keys. Titles and annotations appear in both
    eras.
* Baseline: `uv run pytest --collect-only -q` collects 3,537 tests.

## Changes from the analyst's table 1a (7 cells)

* `create_queue` OW=true (webhook_url plus the goal-met notice).
* `leave_queue` OW=false.
* `join_queue` D=true, I=false, OW=true (webhook_url replaces the webhook and rotates the secret).
* `set_goal` OW=true (goal-met notice).
* `flag_status` I=true (a repeat is refused).
* `remove_webhook` OW=false.
* `deactivate_agent` I=true.

Every OW is now explicit, because the default is true.

## Decisions for the user

* D3 (needs approval): raise the raw size cap at `tests/test_mcp_tools.py:313` from 4,200 to 4,890
  (measured 4,884) and add a raw `all` ceiling of 10,510. The model-facing budgets of 4,200 and
  8,500 in `test_mcp_agent_view.py` are unchanged and still pass.
* D5: `server/discover` is cacheable as public for 5 minutes. The user may prefer ttl 0.
* "#6" is cache hints per the coordinator, although the analyst's ranked table lists cache hints
  at rank 10. I planned what the brief defines.

## Files written

* `docs/PLAN_T234_annotations_cache_hints.md` (new)
* `docs/INDEX.md` (one row after T-233)
* `agent-logs/architect-t234.md` (this log)

The graph is not stale from this task, since only docs and logs were added. A graphify-runner
refresh after the coder lands T-234 will index them.

## Revision 2 (2026-10-18): D3 decided

* The user decided D3, relayed by the coordinator: raise the cap. The plan records it as BINDING
  (Revision 2 line under Status, the D3 row, step 4.8 comment wording, report table). Raw
  core-listing cap at `tests/test_mcp_tools.py:313` 4,200 -> 4,890; new all-tools cap 10,510;
  both commented as growth from annotation metadata with the model-facing budgets unchanged. No
  description trimming. The report now ends with NO UNRESOLVED DECISIONS. Plan edits only.

## Revision 3 (2026-10-18): after plan-reviewer-t234 (CHANGES REQUIRED)

* BINDING user decision (relayed by the coordinator), superseding D2 in part and the D3 numbers:
  the 8 read-only tools also send `destructiveHint: false` (OpenAI submission schema requires it).
  `idempotentHint` stays left out on reads. Re-measured with my probe (only `_reads()` changed):
  core raw 4,178 (+784 = 4,962), all 9,925 (+784 = 10,709), forwarded 4,198 / 8,402 unchanged.
  The caps are now 4,968 / 10,715. I updated D2, D3, §2 (column D), §3, steps 4.2, 4.6, 4.8 and
  4.10, T1, T10, §6.5 and R6.
* T3: the walk checks schema keywords only, so `properties` keys are names (create_queue `title`
  argument). It now has an explicit assertion that exercises the skip.
* §2 reasons fixed, all checked against the code:
  * `wait_for_change` writes the rotation catch-up (`watch_service.py:248-257`).
  * `create_queue`'s goal-met notice reason was wrong (`sender.py:569, 635, 687`); its idempotency
    caveat is added (`queue_service.py:168-188`).
  * The `set_goal` notice path is a narrow, untested race.
  * The `flag_status` cite is now `flag_service.py:244`.
  * D1 now says a goal-met exit is non-destructive (`membership_service.py:483-487`).
  * New follow-up F3.
* README wording: "marked stale at once (`ttlMs` 0, private)"; the Goal line is worded the same way.
* Nits: `# noqa: PLR2004` on the new assert; step 4.3 placement fixed (directly after
  `_ANNOTATIONS`); §6.4 uses `git status --short` for the untracked coder log; step 4.2 says
  `ToolAnnotations.title` stays unset.
* No hint value changed apart from `destructiveHint` on reads. Plan edits only. The reviewer's
  section is kept as is. `graphify-out/` was not touched.

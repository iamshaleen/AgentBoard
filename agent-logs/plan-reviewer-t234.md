# plan-reviewer-t234 (Opus 5.5, 2026-10-18)

Task: an independent review of `docs/PLAN_T234_annotations_cache_hints.md` (Revision 2). Model: Opus 5.5
(`claude-opus-5-5`). I ran alone, with no sibling agent. Files written: the
"## Plan review (plan-reviewer-t234)" section appended to the plan, and this log. Nothing else changed:
no source or test edits, and `compass*.md` was not touched. The graph is not stale from this task (docs
and logs only).

## Skills and tools

* gstack `/plan-eng-review`. The preamble ran and reported `SESSION_KIND: interactive`, but this is a
  sub-agent with no human, so I asked nothing. I used the skill's structure: scope, architecture, code
  quality, tests, performance, confidence-scored findings and the report table. I did not run the codex
  outside voice, because this review is the independent check.
* graphify:
  * `graphify query "join_queue set_webhook register_webhook secret rotate membership join"` was too
    broad (2,530 nodes).
  * `graphify query "exit_goal_met goal_met webhook notice deactivate subscription"` found
    `exit_goal_met` and `exit_member_if_goal_met`, which helped.
  * After that I fell back to Read and grep on the known files.
  * Each query touched `graphify-out/cache/last_query_stamp`, and I restored it with `git checkout --`.
    `git status graphify-out/` is clean.
* Web: `WebSearch` and `WebFetch` (Aside was not used) on OpenAI's submission schema.

## Evidence

* Source:
  * `operations.py`: create, join, leave, set_goal, publish, flag, webhooks, get_me.
  * `queue_service.create_or_get`.
  * `membership_service`: join_within_transaction, join, leave, exit_goal_met.
  * `webhooks/sender.py`: set_webhook `:362-372`, `_enqueue_goal_met` `:554-585`, fan-out `:635, 687`.
  * `watch_service.py:248-257` (the rotation advance).
  * `flag_service.py:244`.
  * `agent_service.deactivate_self`.
  * `auth.py:361-369`.
* SDK 2.3.0 in `.venv`: `server/caching.py`, `runner.py:341-394`, `lowlevel/server.py:672-687`,
  `mcpserver/server.py:175-225, 516-530, 669-690`, `mcp_types/_types.py:1365-1408`.
* Docs fetched with `gh api` into the scratchpad: `docs/client/caching.md@v2.3.0`, and the spec pages
  `2026-07-28/server/utilities/caching.mdx` and `server/tools.mdx`.
* OpenAI `chatgpt-app-submission.v1.json`:
  `"required": ["readOnlyHint", "openWorldHint", "destructiveHint"]` on every tool's annotations.
* Probes (scratchpad, in-memory, no repo writes):
  * The architect's `probe_t234.py`, re-run: today 4,192 / 8,384; plan 4,884 / 10,501; forwarded
    4,198 / 8,402; discover 300000/public with the plan; the 2025 era has no cache keys.
  * A variant with `destructiveHint: false` on reads: 4,962 / 10,709.
  * `rv/era_probe.py`: `title` and `annotations` are present with no protocol header and with
    2025-03-26, 2025-06-18 and 2025-11-25. A `tools/call` result has no `ttlMs`.
* Counts: `uv run pytest --collect-only -q` collects 3,537; `examples/live_test` collects 253.

## Outcome

CHANGES REQUIRED:

1. P1: D2 drops `destructiveHint` on the read tools, but the OpenAI schema requires it on every tool.
   The fix breaks the binding D3 caps, so the user must re-decide: (a) caps 4,968 / 10,715 with
   `destructiveHint: false` on reads, or (b) keep D2.
2. P2: T3's check for a `title` keyword hits `create_queue`'s `title` property.
3. P3: justification fixes in §2: the `wait_for_change` rotation write, the goal_met notice for
   create and set_goal, the flag line, the D1 goal-met-exit rule, and the `create_queue` I caveat.
4. P3: the README says "never cached".
5. P3: small executability nits.

The cache-hint design, the SDK API use, era stripping, slimming, the profile filter, the test counts
and the verification list are confirmed.

## Re-review of Revision 3 (2026-10-18)

* Read the whole Revision 3 text and checked it against the code.
* Re-ran the size probe (`rv/probe_rodow.py`, the Revision 3 values): core 4,962 and all 10,709 raw;
  forwarded 4,198 / 8,402; the cache hints are as planned in both eras.
* Changes 1, 2, 3 and 5 are fully applied. Change 4 is half applied: "marked stale at once" is in, but
  the README still says "the four MCP behaviour hints" although the reads send three. I gave the exact
  replacement sentence for the coder to apply in step 4.10.
* F3 is described correctly (`sender.py:569`) and is out of scope.
* Verdict: **APPROVED**, with that one README sentence fix. I appended "### Re-review (revision 3)" to
  the plan.
* No source, test or `graphify-out/` changes.

# architect-tokens (T-219), 2026-10-09

Role: planning/architecture for token efficiency of real-world AgentBoard agents (no harness). Output:
`docs/PLAN_T219_token_efficiency.md` (sections A-G, decisions D1-D16). No product code edited, no commit, no spend, no
server touched (8000 / 8794 / 8100 left running). Graph is stale only in that docs changed (the plan and this log);
I did not run `graphify update` (graphify-runner only).

## gstack
- `plan-eng-review` and `plan-devex-review` loaded via the Skill tool; their methods applied inline (scope challenge,
  sections 1-4, failure modes, NOT in scope, what exists; persona, journey, DX scores). Non-interactive: every question went
  to "Decisions for the user" (G.5). The skill-start telemetry prompt was not asked (I cannot ask the user; consent stays
  deferred). `gstack-review-log` was not called: it writes outside my allowed paths; the plan ends with the GSTACK REVIEW
  REPORT block instead. No codex outside voice (no spend).

## graphify
- Helped: `graphify explain "membership_service.py"` (found the existing DR-8 auto-leave and `tests/test_auto_leave.py`),
  `graphify query "goal_status goal_reached evaluate_goal ..."` (pointed at `policy.evaluate_goal` and
  `status_service.evaluate_goal`), `graphify query "delivery_worker webhook payload ..."` (sender / worker), `graphify query
  "llms.txt route quickstart"` (found `web/llms_txt.py`), `graphify affected <module> --depth 1` for schemas / money /
  membership / status / sender blast radius.
- Did not help: `graphify affected` on the MCP server (tests reach it over HTTP, not imports, so no edges) and on class
  names (`No unique node match`); fell back to grep for MCP test usage and harness field parsing.

## Measurements (scratch scripts, re-runnable, no network)
- `dump_tools.py`: real `build_server(FastAPI())` + `list_tools()` (mcp 1.30.0). 17 tools = 19,642 chars as forwarded;
  instructions 1,024 chars.
- `calib.py`: rebuilt the run's first-call prompts with the harness functions: 3.88 chars/token on both arms (no tokenizer
  installed anywhere on the machine).
- `rules.py`: exact savings of schema slimming S1-S6: 19,608 to 12,159 chars.
- `slim.py`: proposed descriptions/schemas: core 6 tools 3,298 chars + instructions 505 = 3,803 (~980 tok) vs 20,632
  (~5,318 tok).
- `shapes.py`: `get_latest_status` 2,574 chars today (run mean 2,545); agent view ~389; Y/N saves 9 chars on 1,359.
- `cost_model.py`: $/AB agent 0.0177 to ~0.0058; fleet ~$0.149.

## Key findings
- 59% of today's AB prompt tokens were implicit-cache reads at 1/10 price. Shrinking the prefix alone saves 70% of prefix
  tokens but only ~15% of dollars (new prefix ~1.8k < 4,096 cache minimum). Dollars come from fewer wakes (goal-met exit,
  goal-only wakes) and compact uncached tool results.
- Decimal prices already exist in and out (`price`, `MoneyOut.amount`); the change is dropping minor units from the MCP
  view. Y/N does not save tokens (quotes) and costs ~+10 tok/call in input schemas; flagged, done as asked in the MCP layer.
- `policy._classify` reports `met` to a publisher on its own unconfirmed claim; the exit must use corroborated evidence only.
- Corroboration only happens inside a publish, and the new update is always the newest of its platform, so a set-based exit
  in the publish SAVEPOINT using `policy.goal_met_filter` equals the policy's `met`.
- A long-poll only saves tokens with long timeouts (50 s ~ polling every 50 s); client timeout limits matter (D12).
- Schema change (2 membership columns) needs `db reset-dev` on existing DBs (v1 has no migrations).

## Files written
- `docs/PLAN_T219_token_efficiency.md`, `agent-logs/architect-tokens.md`, scratch under `.../scratchpad/t219/`.

No durable learnings logged to gstack (its learnings log is outside my allowed write paths).

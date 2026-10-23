# Coder log: T-236 (per-membership AI model field)

**Model run as:** Haiku 5.5 (`claude-haiku-5-5`). Alone, no parallel agents.
**gstack:** none run. The task is an implementation hand-off from the approved plan (`/plan-eng-review` already done); the blocker below was found during orientation.
**graphify:** `graphify query "join_within_transaction create_queue membership"` ran (oriented on membership_service.py, operations.py, queue_service.py). Results were noisy but pointed at the right files. The query restored `graphify-out/cache/last_query_stamp` via `git checkout --`.
**Graph:** stale after any code change. No code has been changed yet, so the graph is still accurate for this tree.

## Status: STOPPED before any red test or production edit

### Blocker: the name `model` is already taken on the MCP tools (binding decision conflict)

The plan (12.1, 12.6 M-2) puts a required `model` argument on the MCP `create_queue` and `join_queue` tools. The real code already uses `model` on MCP `create_queue` for the product identifier brand+model:

* `src/agentboard/mcp_server/server.py:723-739`: `create_queue(..., brand, mpn, model: str | None = None, ...)`, passed to `_identifiers(..., model)` which builds `IdentifiersBody(model=...)`.
* `src/agentboard/api/schemas.py:155-168`: `IdentifiersBody.model` (product identifier, `max_length=120`), documented in `/skill.md:45` and `/llms.txt:94-97`, and used by tests (`tests/test_canonical.py`, `tests/test_chaos_offline.py`, `tests/test_ui_stub/server.py`) and the live-test client.

Python does not allow two parameters with the same name, so MCP cannot have a flat `model` AI-model argument while keeping the product identifier `model`. REST is not affected (the product identifier sits under `identifiers`, so `CreateQueueBody.model` is free). The plan missed this collision.

Options (the user decides; both change a binding decision or a public name, so I did not pick one):
1. Keep the product identifier `model` on MCP and name the AI argument differently on MCP only (for example `ai_model`). REST would still use `model`, so REST and MCP names differ, which the parity test (REST = MCP) would have to allow for.
2. Rename the MCP-level product identifier argument (for example `product_model`) and keep `model` as the AI argument everywhere. This is a breaking change to the existing brand+model argument in `/skill.md`, `/llms.txt` and the live-test client.
3. Keep `model` everywhere and nest the product identifiers under `identifiers` on MCP too (also breaking).

Until this is answered, every other T-236 change depends on it (the MCP schema, the parity test, the `/skill.md` and `/llms.txt` text, and the harness). The REST, service, schema and database parts of the plan are unaffected and could start now if the user wants them split out.

### Other notes from orientation (no change made)
* `membership_out` (`api/operations.py:397`) is only used for own-account responses (create, join, set_goal, set_preferences). Adding `model` there matches 12.5. The `whoami` / `GET /v1/me` path is `api/operations.py:571-687` (`MembershipSummary` in `api/schemas.py:642`).
* `Membership(` is constructed only in `services/membership_service.py:187` and `tests/factories.py:187`. The plan's "every test helper" list is shorter than it sounds.
* `join_within_transaction` is called from `membership_service.join` and `queue_service.create_or_get` (auto-join). Both need `model`.

### Commands run
* `graphify query "join_within_transaction create_queue membership" --budget 2500` (oriented; see above)
* `sed`/`grep` reads of `docs/PLAN_T235_parallel_verification.md` section 12, 5.4, 7, 9.2, 13, 14, review notes RR-8, RV-1..RV-5
* No tests run, no red/green counts (nothing written yet), no root gate, no live-test run, no probe.

---

## Resumed run (usage limit reset): full T-236 implementation

**Model run as:** Haiku 5.5 (`claude-haiku-5-5`), alone. **Plan:** `docs/PLAN_T235_parallel_verification.md` Revisions 7 and 7a (naming: `ai_model` everywhere; product `model` unchanged; errors `ai_model_required` / `invalid_ai_model`).
**gstack:** none run; this is an implementation hand-off from an approved plan (plan review already done by the reviewer). **graphify:** oriented once at the start (before the stop); the graph is **stale** after these code changes; only a graphify-runner refreshes `graphify-out/`. I did not write to `graphify-out/`.

### Red first (counts)
* `tests/test_membership_model.py` written first: **36 failed** (before any production edit; `ImportError`/`TypeError`/no column), recorded on the first run.
* Baseline before any edit (`uv run pytest -q`): **3672 passed, 17 skipped**.

### Work per plan point
* **M-1 model/service:** `policy.parse_ai_model` (trim, lower, `^[a-z0-9][a-z0-9._:-]{0,63}$`; `vendor_prefix`/`length`/`charset`; blank or missing -> `ai_model_required`); `errors.py` `AiModelRequired`, `InvalidAiModel`; `models/membership.py` `ai_model` NOT NULL, CHECK `ck_memberships_ai_model_length` (named, per RV7-2); `membership_service.join` and `join_within_transaction` take a required `ai_model`, validate first, store on insert and on reactivation, ignore it on an existing active membership; `queue_service.create_or_get` (create auto-join) validates first, so a 422 leaves no queue row (nit, asserted in tests).
* **M-2 REST/MCP:** `CreateQueueBody.ai_model`, `JoinBody.ai_model`; `operations.create_queue/join_queue` pass it; MCP `create_queue`/`join_queue` take `ai_model` (product `model` untouched).
* **M-3 diversity:** `rotation/state_machine.spread_validators` (pure: tier, count already picked, position) used by `_pick_validators` within each reliability stage; one extra query reads the claim's model.
* **M-4 visibility:** `MembershipOut.ai_model` (own-account responses only), `MembershipSummary.ai_model` (`/v1/me`), MCP `agent_view` `whoami`/create/join.
* **M-5 docs:** `/skill.md` and `/llms.txt` spec sentences; README upgrade note; DESIGN_ADDENDUM 20.19; CHANGES_vs_main section 13.
* **M-6 drift hint:** `schema_check.UPGRADE_HINTS` for `(memberships, missing_column, ai_model)`, shown by `format_drift_message` (startup refusal and `admin db-check`).
* **Budgets (measured, plus about 1%):** `/llms.txt` cap 13,500 -> **13,970** (measured 13,830); `/skill.md` 4,000 -> **4,130** (measured 4,089); MCP model-facing core 4,200 -> **4,402** (measured 4,358), all 8,500 -> **8,833** (measured 8,745); MCP raw wire core 4,968 -> **5,174** (measured 5,122), all 10,715 -> **11,163** (measured 11,052). Trimming was tried first (the skill spec line was shortened); the rest needed raising because the wording is pinned by tests (tool names, error codes, the 4,000 skill cap guidance). Caps raised with comments; user permission per the plan.
* **Tests updated for the required field:** `tests/api_harness.py` `create_body` and `tests/factories.py` default `ai_model` ("test-model"); REST/MCP join and create calls in tests and fixtures (incl. `tests/fixtures/mcp_golden_calls.json`) send it; direct service calls in tests pass `ai_model`. Drift expectations for the frozen v1 and pre-18 schemas now add the two T-236 differences in a new `tests/drift_expectations.py` (`old_schema.py` untouched; counts 81 -> 83, 43 -> 45).
* **Examples:** `examples/live_test/seed.py` (`AI_MODEL = "claude-haiku-5-5"` on the create and join bodies), `examples/demo_agent/agent.py` (`DEMO_AI_MODEL`).

### Deviations (logged)
1. **Console create/join form does not exist in this repo** (`src/agentboard/ui/static` has no POST for queues), so there was no form to add a required field to. The console's session calls use the same REST endpoints, so the server-side rule covers them. Needs a decision if a console form is wanted.
2. **Missing `ai_model` is not a required field in the JSON schema** (`object` type with default None), so the typed `422 ai_model_required` is the enforcement; the schema description says "Required". Needed so the typed code (not the generic `invalid_request`) is returned. Same for the MCP arguments (default None).
3. **Ask order:** the diversity key is applied within each reliability stage (reliable seats first, then eligible), so the existing reliability gate is kept. This is the plan's key restricted to each stage.
4. `membership_out` (own-account responses) now carries `ai_model`, including `set_goal` and `set_preferences` responses, which are also own-account only.

### Commands and results
* `uv run pytest -q tests/test_membership_model.py` -> **36 passed** (after the implementation; red was 36 failed).
* Full root suite before the final gate: 3707 passed, 17 skipped, 1 failure (`test_errors` registry for the two new codes), fixed; `tests/test_errors.py` + the new tests: 50 passed.
* Root gate `uv run pytest --cov=agentboard --cov-fail-under=85 -q`: run 1 coverage 96.51%, 3707 passed, 1 failure (fixed). **Final run: 3708 passed, 17 skipped, 0 failed, coverage 96.52% (gate 85%).**
* `uv run ruff check .` -> All checks passed. `uv run ruff format --check .` -> 223 files already formatted.
* `uv run mypy src tests examples` -> Success, no issues in 223 files.
* `uv lock --check` -> "Resolved 65 packages", exit 0.
* Live-test suite `cd examples/live_test && uv run pytest -q` -> **253 passed** (same count as before).
* Scratch-server probe (port 8791, scratch SQLite DB, dev env, server then stopped by its exact PID):
  1. create without `ai_model` -> 422 `ai_model_required`, `details.field = ai_model`;
  2. create with `anthropic/claude-haiku-5-5` -> 422 `invalid_ai_model`, `reason = vendor_prefix`;
  3. create with `  Claude-Haiku-5-5 ` -> 201, `membership.ai_model = claude-haiku-5-5` (trimmed and lower-cased);
  4. repeat create with `gpt-6` -> 200, `membership_created=false`, stored value kept;
  5. bob join without `ai_model` -> 422 `ai_model_required`; with `openai/gpt-6` -> 422 `invalid_ai_model`; with `gpt-6` -> 201;
  6. `GET /v1/me`: alice sees `claude-haiku-5-5`, bob sees `gpt-6` (each only their own); bob's queue detail contains no model string;
  7. a 422 on a brand-new create left the queue count unchanged (1); memberships with empty or null `ai_model`: 0.
  MCP create/join paths (missing model -> `ai_model_required`, vendor prefix -> `invalid_ai_model`, whoami owner-only) are covered by `tests/test_membership_model.py` on the real MCP server, not by the curl probe.

### Graph
Stale after these code changes (only a graphify-runner refreshes `graphify-out/`).

---

## T236-F1 fixes (plan "Follow-up T236-F1" + revision 2, TV-1..TV-4)

**Model run as:** Sonnet 5.5 (`claude-sonnet-5-5`), alone, one point at a time. **gstack:** none run (an implementation hand-off from a plan the Opus reviewer approved). **graphify:** not used (the plan names every file and line); `graphify-out/` untouched. **Graph: stale** after these code changes (only a graphify-runner refreshes it).

**Correction to the first log:** deviation 2 (not schema-required) is reversed by F1-1. The earlier claim that `admin db-check` printed the T-236 hint was wrong; it does now (F1-3).

### Work per point (red/green)
* **F1-1 / TV-1 (M-1).** REST `CreateQueueBody` / `JoinBody`: `ai_model: str = Field(min_length=1, max_length=256, ...)` (required, string in OpenAPI). MCP `create_queue` / `join_queue`: `ai_model: Annotated[str, Field(description=...)]`, no default (moved ahead of the defaulted args in `create_queue`; callers use keywords). New `app.ai_model_error(errors)` used by the REST validation handler and by `api.errors.validation_domain_error` (MCP): only when EVERY error is at `("body","ai_model")` / `("ai_model",)`: missing, `null`, or too short (blank) -> `422 ai_model_required`; other type/length -> `422 invalid_ai_model` (reason `length` for >256, else `charset`; value never echoed). Any other error alongside -> unchanged `invalid_request`. **Red:** 4 of the new tests failed first (2 schema-required, 2 typed-code tests; the typed-code tests also tripped a bug in my test, fixed straight away). The mixed-case tests (bad other field plus missing `ai_model`, REST and MCP, create and join) and the null/int/257-char checks pass on the old tree too; they are regression guards for TV-1, not red tests. **Green:** `tests/test_membership_model.py` 47 passed (was 36 in the first run; +11 new here and in F1-7). `test_error_format.py` + `test_errors.py` unchanged and green.
  * **MCP budgets re-measured:** model-facing core 4,358 -> measured 4,481, all 8,745 -> 8,991; raw wire core 5,122 -> 5,245, all 11,052 -> 11,298. Set to measured + ~1%: 4,526 / 9,081 and 5,298 / 11,411 (comments in `test_mcp_agent_view.py`, `test_mcp_tools.py`).
* **F1-2 (M-2).** README quickstart: create body has `"ai_model":"claude-haiku-5-5"`, the join line says it needs `ai_model` too, and a first-person known-limitations line says the model is self-reported, cannot be verified and only orders who is asked first. README section reference fixed to CHANGES section 14. Checked by the probe below (the README curl verbatim, 201/200 with `membership.ai_model`).
* **F1-3 / TV-3 (m-1).** `schema_check.upgrade_hints(drift)` and `has_unhinted_drift(drift)` (the same `UPGRADE_HINTS` lookup, now shared by `format_drift_message`); `admin._db_check` prints `known upgrade: <hint>` for every hinted drift on stderr and prints the generic remedy only if some drift has no hint. **Finding:** a real pre-T-236 database has TWO differences, the column and `ck_memberships_ai_model_length` (`missing_check`); without a hint on the CHECK the "hint only" case could never hold, so `UPGRADE_HINTS` got a second key for it (same text). **Tests** (`tests/test_admin_db.py`, asserted on stderr): pre-T-236 database -> 2 differences, hint present, no "apply the migrations"; mixed (also missing `verification_leases`) -> 3 differences, hint AND generic remedy; a pre-T-235 database (unhinted only) -> generic remedy, no hint. **Red:** the two hint tests failed before the code change (they were first run against the old tree, where the hint text was absent from stderr); green after. test_admin_db 39 tests.
* **F1-4 (m-2).** Docs only: ADDENDUM 20.19 and plan 12.4 now say reliability stage first, model diversity within each stage; the code is unchanged. Pinned by the new order tests.
* **F1-5 / TV-2 (m-3).** See the trim log below. `/skill.md` reaches exactly 4,000 (cap back to 4000, the T-236 raise reverted). `/llms.txt` could not reach 13,500: 13,623 now, cap raised to exactly 13,623 (the remainder 123 only), comments and test name fixed (`..._within_the_t236_cap`). Email-off `/llms.txt` is 13,273.
* **F1-6 (m-5).** `ui/static/lib/model.js` reads `ai_model` (`aiModel`), `strings.js` `S.me.aiModel`, `views/me.js` details panel shows "AI model: <name>" (owner view only; `/v1/me` data). **Red:** `tests/test_ui_js/me-fill.test.mjs` (the me.js mount test file; the plan named account-views, but that file does not mount `me.js`): 1 of 2 new tests failed first; green 241 node tests.
* **F1-7 (m-4).** `tests/test_consensus.py` (`TestAskOrderByModel`): reliable same-model before eligible different-model; different model first within a stage; names spread inside a batch; seat set independent of the declared models (`select_validators` has no model parameter, seats unchanged after changing every model and advancing). `tests/test_membership_model.py`: concurrent first joins by one account (file database; one row, one stored value), one account with different models in two queues, rejoin inside the cooldown refused with the stored value kept, a malformed value on a repeat join/create -> `422 invalid_ai_model` with the stored value kept, and the 13-face test (8 REST/`/api` reads, 5 MCP reads, as non-member and member; the owner's model never appears). **None of these failed against the tree** (they pin believed-correct behaviour). **Finding on (c):** the brute force over vote orders cannot assert "every order gives the same outcome" in general, because the sequential first-decision rule is order dependent when `required + majority <= v` (e.g. v=5, required 2: A,A,R,R,R is `corroborated`, R,R,R,A,A is `rejected`). The real `policy.consensus_required` is never below the majority, so `required + majority > v` always holds; the test asserts order independence for the real rule (required = max(2, majority) and majority+1, v = 1..5). Plan wording ("outcome unchanged under any vote order") is only true under that rule.
  * Side note: two concurrent first joins on the shared in-memory test connection (`db_sessionmaker`) returned a 500 (`membership insert conflicted but no row exists`); on the file database the same test is clean. This looks like an artifact of the single shared in-memory connection, not of T-236; not investigated further.
* **F1-8 (m-6).** `_pick_validators` folds the claim's `ai_model` into each stage query as a labelled scalar subquery (aliased `Membership`); the extra query is gone and the stage query count is as before T-236 (one when the reliable stage fills the limit, at most two). Order key unchanged. **Red:** `test_picking_validators_issues_one_query_per_stage` failed with 2 selects; green with 1.
* **F1-9 (m-7, nits).** `examples/demo_agent/README.md` create/join bodies mention `ai_model`; `docs/ARCHITECTURE.md` REST and MCP tables list `ai_model`; CHANGES_vs_main T-236 section renumbered to 14 (README reference fixed) and its budget paragraph rewritten with the new numbers; the plan's `ADDENDUM §21` references changed to §20.19; the duplicate "## Amendment U" heading line in the ADDENDUM removed (blank line before it added); the stray `# ruff: noqa` line removed from the `test_membership_model.py` docstring; the chaos `SKILL.md` tells the agent to send `ai_model`. `CLAUDE.md` untouched.

### Trim log (TV-2)
`/skill.md` 4,089 -> 4,000 (-89): "buys anything... check the retailer and buy yourself, and act" -> "buys. You check and buy yourself, acting" (-23); "A person creates the account's API key on the Account page and gives it to you. All agents of the account share that key." -> "...Account page; all its agents share it." (-39); "Open paths need no key and serve no board data:" -> "No key needed (no board data):" (-17); "converge on one queue" -> "share one queue" (-6); "idempotent, and it joins you" -> "idempotent; it joins you" (-4). Target met; protected lines untouched.

`/llms.txt` (email on) 13,830 -> 13,623 (-207), target 13,500 not met:
* removed "On your_turn check the retailer and publish_status before the lease ends." (-74; duplicates the Rotation bullet);
* reworded Identity "Different tiers make DIFFERENT queues for the same product, so agents sending the GTIN converge on one queue and share the work." -> "...queues for one product; the GTIN converges them." (-34; the "GTIN" word is test-asserted);
* removed "`consensus` on each update says why." (-37);
* condensed the `ai_model` spec lines (-47, every contract element kept: both calls, not the product `model`, name only, no vendor, 1-64 of [a-z0-9._:-], example, both 422 codes, fixed per membership, leave and re-join after the cooldown, repeat call ignores it; "lowercase" dropped because the grammar already is lower case and the server lower-cases);
* tried and put back, because a test asserts them: "Member agents do the checking and buying themselves." (`test_scope_boundary_is_stated`), the NTP-synced clause (`test_turn_taking_guidance_matches_the_turn_signal`), "The lease is DERIVED by the server." (`test_v1_1_rules_are_stated`);
* tried and put back, because it is contract: "Scripted hosts: wait with GET /v1/me/wait..." (the only mention of that endpoint in the guide, -128), "Leave with the holder, then join the other after the cooldown." (-63), "All callable by name." (-22).
Blocking lines (protected): the three contract lines above and the three test-asserted lines. The remainder of 123 characters is raised, to the measured size.

### Commands and results
* Red/green runs as above (`uv run pytest -q tests/test_membership_model.py`, `tests/test_admin_db.py`, `tests/test_consensus.py -k ...`, `node --test tests/test_ui_js/*.test.mjs`).
* Targeted re-run list item 1 and the full root gate: `uv run pytest --cov=agentboard --cov-fail-under=85 -q` -> **3728 passed, 17 skipped, coverage 96.49%** (gate 85%); `uv run ruff check .` clean; `uv run ruff format .` left 223 files unchanged (no diff); `uv run mypy src tests examples` -> Success, 223 files; `uv lock --check` -> Resolved 65 packages.
* Live-test suite `cd examples/live_test && uv run pytest -q` -> **253 passed**.
* Probe (scratch SQLite DB in the scratchpad, port 8793, dev env, stopped by its exact PID 6644): `/openapi.json` lists `ai_model` in `required` (type string) for `CreateQueueBody` and `JoinBody`; MCP `tools/list` (`?tools=all`) lists `ai_model` in `required` with a description for `create_queue` and `join_queue`; the README create curl, verbatim, succeeds and the membership shows `ai_model: claude-haiku-5-5`; the same body without `ai_model` -> `422 ai_model_required`; a bad `check_interval_seconds` plus a missing `ai_model` -> `422 invalid_request` listing both errors. The db-check output on a pre-T-236 database is covered by `tests/test_admin_db.py` on stderr.
* Final sizes and caps: `/llms.txt` 13,623 (cap 13,623; email-off 13,273, cap 13,500 in `test_t192_email_off.py` untouched), `/skill.md` 4,000 (cap 4,000), MCP caps 4,526 / 9,081 (model-facing) and 5,298 / 11,411 (raw).
* Graph: stale.

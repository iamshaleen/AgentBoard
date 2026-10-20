# reviewer-t236: code review of T-236 (the per-membership `ai_model`)

Model: Opus 5.5 (`claude-opus-5-5`), run alone. This is a report only: I changed no source, tests or docs and made no
commit. gstack: `/review` (report only) with the `/cso` lens on visibility and seat steering. `/codex` is not
installed. graphify: not used, because the coder log already names the files and I read them directly.
`graphify-out/` is untouched. My scratch probes are in the scratchpad `t236-review/`. I copied each one into `tests/`
only for its run and deleted it straight after.

I reviewed the uncommitted diff against `docs/PLAN_T235_parallel_verification.md` §12 (Revisions 5-7a and the
re-review sections) and against `agent-logs/coder-t236.md`.

## Verdict: CHANGES REQUIRED

There are two majors and no blockers. The service rules, storage, visibility and seating are sound.

## What I ran

| check | result |
|---|---|
| `test_membership_model`, `test_mcp_tools`, `test_mcp_agent_view`, `test_schema_check`, `test_admin_db`, `test_llms_txt`, `test_skill_md`, `test_parity`, `test_consensus`, `test_sealed_batches`, `test_membership`, `test_demo_agent`, `test_livetest_seed` | 682 passed |
| probe: bob reads 8 REST and `/api` faces and 5 MCP tools after alice created a queue with a unique `ai_model` and published | no leak on any face |
| probe: a repeat create of an existing membership with `openai/x` | 422 `invalid_ai_model`, and the stored value is kept |
| probe: MCP `tools/list` | `join_queue.inputSchema.properties.ai_model = {"type":"string"}`, `required: ["queue_id"]`, so the field is **optional** in the schema |

## Findings

### MAJOR

**M-1. `ai_model` is optional in both input schemas (deviation 2).**
- Where: `api/schemas.py:208, 218` declare `ai_model: object = Field(default=None)`, so OpenAPI gives it no type and
  it is not required. `mcp_server/server.py:722, 767` declare `ai_model: str | None = None`, so it is not in
  `required`.
- Why it matters: plan 12.2 says that `ai_model` is **required** in the REST and MCP input schemas and that the
  validation handler maps a missing or bad value to the two typed codes. The user asked for a "mandatory param".
  Models and SDK clients fill parameters from `required`. A field that the schema marks optional, and that only
  the tool description calls REQUIRED, will be left out. Every agent that does so wastes a call on 422.
- Fix:
  - REST: make it a required `str` (`min_length=1`, `max_length` long enough for the untrimmed value) and map
    `RequestValidationError` at `loc=("body", "ai_model")` to `ai_model_required` / `invalid_ai_model`.
  - MCP: declare `ai_model: str` with no default and give the field a description, then map the SDK's
    missing-argument error to `ai_model_required` in the runner.
  - Keep `policy.parse_ai_model` as the semantic check. Put the regex in the description, not as a schema
    `pattern`, so the trim and lower-case rule still holds.
  - Add tests that the field is listed in `required` in both schemas.

**M-2. The README quickstart create command now fails.**
- Where: `README.md:239`. The `curl ... /v1/queues` body has no `ai_model`, and the join hint at line 236 points
  to "the same `goal` body". A copy-paste returns `422 ai_model_required`.
- Fix: add `"ai_model":"claude-haiku-5-5"` to the body and say on that line that join needs it too. In the same
  edit, add the honesty line the plan asks for to the README known limitations: the model is self-reported and
  cannot be verified; it only orders verification turns.

### MINOR

- **m-1.** `admin db-check` does not print the T-236 hint. `admin.py:661-690` uses its own `_format_drift` and a
  generic remedy whose prod half reads "apply the migrations". Only the startup refusal goes through
  `format_drift_message` and `UPGRADE_HINTS`. Plan 12.3 asks for both. ADDENDUM 20.19, CHANGES §13 and the coder
  log say db-check shows the hint, which is not true. Fix: print the matching `UPGRADE_HINTS` in `_db_check`, and
  add an assertion to `test_admin_db`.
- **m-2 (deviation 3).** Plan 12.4 sorts on `(tier, model already in batch, reliability tier, position)`, so
  diversity comes first. The code applies diversity only inside each reliability stage, so reliability comes
  first. That is defensible, because it keeps the miss risk low, but it is a semantic change. An eligible
  validator with a different model is now asked after a reliable one with the same model. ADDENDUM 20.19 ("a
  different model name is asked first") is now inaccurate. Get architect or user sign-off, then fix the docs, or
  change the code to the plan's key.
- **m-3 (deviation 4).** Plan 12.6 says to trim first and to raise the `/llms.txt` and `/skill.md` caps only
  **to the measured size**. In `/llms.txt` nothing was trimmed (the diff only adds lines), and both caps were set
  to the measured size plus about 1% (13,970 against 13,830; 4,130 against 4,089). The comment in
  `tests/test_llms_txt.py` ("may NOT raise it again") and the test name `..._without_growing_the_guide` now
  contradict the asserts. The MCP raises (measured plus 1%) are within Q-R3-3.
- **m-4.** Several tests from plan 12.6 are missing:
  - in `test_consensus`: the ask order in a real `_pick_validators` round, the seat set unchanged by the declared
    models, and the brute-force check that the outcome does not depend on order;
  - concurrent first joins by one account;
  - one account with different models in two queues;
  - a rejoin inside the cooldown;
  - a malformed value on a repeat call (my probe shows the code is right).

  The face test covers only 3 faces; my probe covered 13 and found nothing.
- **m-5.** Plan 12.5 says the owner sees `ai_model` in the console Account / membership views. `ui/static`
  (`views/me.js`) does not show it.
- **m-6.** `_pick_validators` (`state_machine.py:552-558`) adds one query for the claim's model. Plan 12.4 said
  "no extra query". It also runs through `predict_next` on every queue-detail read while a round pointer is set.
  Fold it into the stage query or the caller's claim load.
- **m-7.** Two docs are stale: `examples/demo_agent/README.md:69` (the join and create bodies do not mention
  `ai_model`) and the `docs/ARCHITECTURE.md` MCP and REST tables (`:628, 699-701`).

### NIT

- `docs/CHANGES_vs_main.md` now has two "## 13." headings. Renumber T-236 to 14 and fix the README reference.
- ADDENDUM: the plan names §21, the code uses §20.19, and there is no blank line before "## Amendment U".
- `tests/test_membership_model.py:3`: a `# ruff: noqa` line sits inside the module docstring.
- The chaos `SKILL.md` does not tell the agent about `ai_model`.
- `CLAUDE.md` has an uncommitted change to the model roles that is not part of T-236. Keep it out of the T-236
  commit unless the user intends to include it.

## Deviations

1. **No console create/join form: verified.** `ui/static/api.js` only POSTs to auth and account routes, the
   views are read-only, and `web/templates` has no `<form>`. The planner's assumption behind Q-R3-1 was wrong, so
   Q-R3-1 is moot. A console session calls the same REST endpoints, which enforce the rule. **Accept**, but note
   m-5.
2. **Not required in the schema: not OK. This is M-1.** It contradicts the plan's explicit schema requirement
   and the user's "mandatory param". Models will leave it out and waste a call. Make it schema-required and keep
   the typed 422 codes by mapping the validation errors.
3. **Diversity within each reliability stage: minor.** It needs sign-off and a doc fix (m-2).
4. **Budgets:** the MCP raises are within the allowance. `/llms.txt` and `/skill.md` are not, as written: there
   was no trimming in `/llms.txt`, and both caps sit above the measured size (m-3).
5. **`tests/drift_expectations.py`: accept.** `old_schema.py` is untouched, the exact-set drift checks are
   preserved (83 and 45 items), and the pre-T-236 test builds the current schema without the column, as the plan
   specifies.

## Checked and fine

- **Both join paths enforce it.** `membership_service.join` and the `queue_service.create_or_get` auto-join both
  call `policy.parse_ai_model` before any read or write, on every call. A repeat call ignores a valid value.
  A reactivation stores the new value.
- **A 422 leaves nothing behind.** No queue and no membership row is written; tests and my probe agree.
- **Storage.** NOT NULL `memberships.ai_model` plus the named length CHECK enforce INV-14. A test shows the
  database refuses NULL and `''`. The value is stored only on the membership, never on the agent or user.
- **Visibility.** `ai_model` reaches only `membership_out` (create, join, goal and preference responses),
  `MembershipSummary` (`/v1/me`) and MCP `whoami`. Errors never echo the value. The operator log is the only
  other place it appears.
- **Seating.** `consensus.select_validators` is unchanged, so the seat set cannot be steered by a declared model.
  `spread_validators` is pure and deterministic. The side channel through the ask order is documented.
- **Drift message.** The startup refusal carries the reset hint.
- **Harness.** The live-test seed and the demo agent send `ai_model`.
- **README voice.** The upgrade-note sentence fits the author's first-person README. M-2 and the missing
  limitation line are the gaps.

## Final check of the T236-F1 fixes

Model: Opus 5.5. gstack `/review`, report only: no edits and no commit. Each probe was copied into `tests/` only for its
run and deleted straight after. For the older trees I used `git archive` into the scratchpad, which changes nothing in
the repository. `graphify-out/` is untouched.

**Verdict: APPROVE WITH NITS.** M-1, M-2 and m-1..m-7 are resolved. No new blocker or major.

### Deviation (c): the 500 on two concurrent first joins is a test-fixture artefact, not a product bug

I wrote the probe `scratchpad/t236-review/test_probe_concurrent_join.py`. In each run one account sends two
simultaneous `POST /join` requests to a fresh queue. I ran it 15 times per configuration, once with the same
`ai_model` in both requests and once with different values. A database error hook recorded every error.

| engine | current tree (T-236) | HEAD `7e23667` (T-235, no T-236) | `2596644` (before T-235) |
|---|---|---|---|
| shared in-memory, `StaticPool`, no `BEGIN IMMEDIATE` (the `db_sessionmaker` fixture) | 30/30 runs: both requests 500 | 30/30 runs: both 500 | 30/30 runs: both 500 |
| **file** DB, but one shared connection (`StaticPool`) and no `BEGIN IMMEDIATE` | 30/30 runs: both 500 | 30/30 runs: both 500 | 30/30 runs: both 500 |
| file DB through `build_engine` (production: `BEGIN IMMEDIATE`, one connection per session) | 30/30 runs: 201 + 200, 0 database errors, no duplicate rows | same | same |

What the evidence shows:
- In every failing run the only database error is
  `UNIQUE constraint failed: memberships.queue_id, memberships.user_id`. The 500s are
  `membership insert conflicted but no row exists` (`membership_service.py:334`) and `Could not refresh instance`.
- **The cause** is the single shared DBAPI connection. Both sessions' transactions run on that one connection, so
  the losing request's `ROLLBACK` also discards the winner's uncommitted insert. The loser then sees a conflict on a
  row that no longer exists, and the winner's refresh fails.
- **It is not T-236.** It happens with or without `ai_model`, and with the same or different values.
- **It is not T-235.** It happens identically before T-235.
- **It is not file versus memory.** A file database with a shared connection fails the same way.
- **Production SQLite is safe.** `build_engine` gives every session its own connection with `BEGIN IMMEDIATE`, so
  the second join waits, sees the committed row, and returns 200.
- **Postgres is safe too (reasoned, not run).** Under READ COMMITTED the second INSERT waits on the unique index
  until the first commits. It then gets a unique violation, the SAVEPOINT rolls back, and the re-select sees the
  committed row. If the first transaction rolls back instead, the second INSERT simply succeeds.
- **Verdict:** a fixture artefact. Race tests must use `file_sessionmaker`, as the fixer's new test does.

Nit (pre-existing, not T-236): `_insert_membership` turns *any* `IntegrityError` into "concurrent insert". A future
CHECK or FK failure would then surface as this misleading 500. Narrowing it to the `UNIQUE(queue_id, user_id)`
violation would help.

### Fixes verified

- **M-1 resolved.** REST `ai_model: str` is required with `min_length=1, max_length=256`. MCP `ai_model` is
  required and has a field description (the fixer's probe shows it in `required`). `app.ai_model_error` maps errors
  to `ai_model_required` / `invalid_ai_model` only when every error is on `ai_model`. A mixed error stays
  `invalid_request`. The input value is used only to tell `null` from a wrong type and is never rendered.
- **M-2 resolved.** The README curl includes `ai_model`, the join sentence names it, and the honesty line at :302
  is in the author's first-person voice.
- **m-1 resolved.** `admin._db_check` prints `known upgrade:` on stderr and prints the generic remedy only for
  differences that have no hint. The second hint key, for the named CHECK, is right: a real pre-T-236 database also
  reports `missing_check`.
- **m-2:** the docs now say reliability first (accepted as an explicit decision). **m-5:** the console me view
  shows the AI model (node: 241 pass, 0 fail). **m-6:** the claim's model is now a scalar subquery inside the stage
  query, with a query-count pin. **m-7:** the docs are updated, and CHANGES is renumbered to §14.
- **The `/llms.txt` trim is real.** 207 characters were cut. The three lines the fixer kept are asserted by tests:
  "member agents do the checking and buying themselves" (`test_llms_txt.py:70`), "NTP-synced" (`:258`) and
  "DERIVED" (`:182`). The `GET /v1/me/wait` line is the only mention of that endpoint in the guide. The cap is now
  exactly the measured 13,623. `/skill.md` is back to 4,000 / 4,000. This is within the user's allowance.
- **Deviation (a): accept.** With `required >= majority`, which holds for the real rule, no vote order can decide
  differently. The plan's wording was too broad.
- **Deviation (b): accept.** A blank `ai_model` is semantically missing, so `ai_model_required` is the right code.
- **Runs:** the T-236 selection (`test_membership_model`, `test_llms_txt`, `test_skill_md`, `test_admin_db`, the
  model tests in `test_consensus`) gave 93 passed. The JS tests gave 241 passed.

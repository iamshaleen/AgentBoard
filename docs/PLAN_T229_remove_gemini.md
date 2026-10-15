# PLAN T-229: remove the Gemini 3.5 Flash Lite live-test harness

Status: FOR IMPLEMENTATION (architect, Opus 5.5, 2026-10-15). **Amended 2026-10-15 with the
user's answers** (relayed by the orchestrator, binding): category (b) records "Delete all
records"; installer Gemini CLI target (c) "Remove it"; timing profile "Delete it" (WP-2 as
planned). New WP-6 (records) and WP-7 (installer target); final grep allowlist narrowed to T-229's
own records (section 6). Reviewed with gstack
`/plan-eng-review` (report at the end; log `agent-logs/architect-t229.md`). Roles: executors
Haiku 5.5, reviewer Sonnet 5.5.

User directive (binding, verbatim): "all code, harneess, live test etc that used gemini 3.5 flash
lite are not needed and should be deleted. No gemini 3.5 flash lite related code should exist".
Follow-up (verbatim): "no need to redesign from scratch. smoke test was run yesterday via claude
with 10 agents using agentboard and 10 independent agents. use that" (applies to T-228, see
`docs/PLAN_T227_T228_skill_and_chaos.md` section 2 WP-C2 / section 5).

## 0. Rule used to decide what goes

1. **Delete** everything that exists only to run, test, configure, analyse or document the
   Gemini-driven live test (the T-196..T-225 "harness" series, `uv run ... -m
   examples.live_test.harness`), including its server timing profile and its schedules.
2. **Keep, unchanged in behaviour**, everything the Claude Code pilot (`examples/live_test/claude_code/`,
   T-226, validated runs `docs/live-test/runs/20261014T011656Z-claude-code-pilot/`,
   `20261014-T226-validation/`, `20261014T101935Z-7min-goal/`) and the waiter (`examples/waiter/`)
   need: the test store (`examples/live_test/store/`), the seed (`examples/live_test/seed.py`),
   the pilot schedules, the live-test uv project (`run_pilot.sh` and the pilot README run the
   seed and the store with `uv run --project examples/live_test`), the pilot's tests.
3. **Records** (agent logs, reviews, run summaries, design/plan history; category b): the user
   chose "Delete all records". WP-6 deletes each record whose subject is the Gemini harness or its
   runs, and strips only the Gemini passages from mixed history that later work still relies on.
   **Gemini CLI install target** of the T-227 installer (`~/.gemini/config/skills/`; category c):
   the user chose "Remove it" (WP-7).

## 1. Dependency map (verified by import scan, not only grep)

Who imports the harness (`examples/live_test/harness/**`):

| Importer | Imports | Fate |
|---|---|---|
| `harness/*` (16 files) | each other; `llm.py` imports `google.genai` (GeminiLLM) | delete |
| `examples/live_test/analyze.py` | `profile`, `store.catalog`; reads harness run folders, Gemini price table | delete |
| `examples/live_test/chaos/*` (partial T-228, untracked) | `harness.llm.GeminiLLM`, `harness.config.MODEL_ID`, `harness.mcp_client`, `harness.recorder` | delete (T-228 is re-planned on the pilot) |
| `examples/live_test/tests/support.py`, `test_livetest_harness*.py` (7), `test_livetest_analyze.py`, `test_chaos.py` | harness / analyze / chaos | delete |
| `examples/live_test/tests/test_livetest_store.py` | `harness.llm.parse_store_page` (3 asserts), `profile.RUN_MINUTES`/`IND_WAKE_SECONDS` (10-min schedule test) | **edit** (keep: it tests the store the pilot uses) |
| `tests/test_livetest_harness_app.py` (root) | harness agent/tools/probe/gate on the in-process app | delete |
| `tests/test_chaos_offline.py` (root, partial, untracked) | chaos driver + `harness.recorder` | delete (re-created from scratch by T-228 WP-C2) |

Who does NOT import the harness (verified): `examples/live_test/claude_code/*` (`report.py` is
stdlib-only; `run_pilot.sh`/`lib.sh` call `examples.live_test.seed` and `examples.waiter`),
`examples/waiter/*` (stdlib + httpx), `examples/live_test/store/*`, `examples/live_test/seed.py`
(imports `profile` and `store.*` only), `tests/test_livetest_seed.py`, `tests/test_waiter.py`,
`examples/live_test/tests/test_claude_code_contract.py` (`store.schedule`, `examples.waiter`),
`test_claude_code_report.py`, `test_livetest_store.py` (after the edit). No module in
`src/agentboard` mentions Gemini. CI (`.github/workflows/ci.yml`) runs `ruff check .`, `ruff
format --check .`, `mypy src tests examples`, root `pytest`; it does not run the live-test project's
tests and needs no change.

Timing profile (`examples/live_test/profile.py` + `livetest.env`): the 180 s server profile and the
harness cadence of the Gemini run (DESIGN.md 3.1). After the harness goes, its only users are
`seed.py` (`SERVER_PORT` = 8794, `MAX_AB_AGENTS` = 12) and `tests/test_livetest_profile.py` (which
pins the Gemini-run profile to the server). The pilot uses its own `claude_code/pilot30.env` (same
port 8794). Decision: delete `profile.py`, `livetest.env` and its test; inline the two constants in
`seed.py` (WP-2). Schedules `schedule-10min.json`, `schedule-15min.json`, `schedule-smoke.json`
were the Gemini runs' schedules; the pilot uses `schedule-pilot-10min.json` and
`schedule-pilot-7min-goal.json` (kept).

Dependencies: the root `pyproject.toml`/`uv.lock` never had `google-genai` (0 hits in `uv.lock`);
the root `[[tool.mypy.overrides]]` lists `google.*` only for the harness. The live-test project
(`examples/live_test/pyproject.toml`, own `uv.lock`) carries `google-genai>=2.25,<3`, an
`exclude-newer-package` pin for it, and an `httpx>=0.28.1` floor that exists because of it. No
`.env.example`, `.gitignore`, CI or script entry mentions Gemini (`GEMINI_API_KEY` is read only in
`harness/config.py`/`cli.py`).

## 2. Category (a): delete or strip (the code work)

Delete (tracked unless marked *untracked*):

* `examples/live_test/harness/` — all 16 files (`__init__`, `__main__`, `activity`, `agent`, `cli`,
  `clock`, `config`, `evidence`, `gate`, `llm`, `loop`, `mcp_client`, `pacer`, `probe`, `recorder`,
  `tools`).
* `examples/live_test/analyze.py`, `examples/live_test/TIMING.md`.
* `examples/live_test/chaos/` — 6 files (*untracked*, partial T-228 work; superseded).
* `examples/live_test/tests/`: `support.py`, `test_livetest_harness.py`,
  `test_livetest_harness_beliefs.py`, `test_livetest_harness_cli.py`,
  `test_livetest_harness_gate.py`, `test_livetest_harness_llm.py`,
  `test_livetest_harness_pacing.py`, `test_livetest_harness_recheck.py`,
  `test_livetest_analyze.py`, `test_chaos.py` (*untracked*).
* `tests/test_livetest_harness_app.py`, `tests/test_chaos_offline.py` (*untracked*).
* `examples/live_test/schedules/schedule-10min.json`, `schedule-15min.json`, `schedule-smoke.json`.
* `examples/live_test/profile.py`, `examples/live_test/livetest.env`, `tests/test_livetest_profile.py`.
* `docs/live-test/SMOKE.md` (the Gemini smoke runbook: "needs `GEMINI_API_KEY`", spend-cap
  calibration for the harness).

Strip / edit:

* `examples/live_test/tests/test_livetest_store.py` — see WP-1.
* `examples/live_test/store/cli.py` (help text), `store/schedule.py`, `store/pages.py`,
  `store/realistic.py` (docstrings) — point at the kept schedules / the test reader.
* `examples/live_test/seed.py`, `tests/test_livetest_seed.py` (comment) — WP-2.
* `pyproject.toml` (root) — drop `google.*` from the mypy override and its comment (WP-3).
* `examples/live_test/pyproject.toml` + `examples/live_test/uv.lock` — drop `google-genai`, its
  `exclude-newer-package`, the Gemini header comments; re-lock (WP-3).
* `examples/live_test/__init__.py` docstring ("agent harness") (WP-3).
* `examples/live_test/README.md` — today the Gemini harness runbook; rewrite as a short index of
  what remains (WP-4).
* `docs/INDEX.md` — one line for this plan (WP-5, protected file, after the docs coder).

## 3. Category (b): historical records (user: "Delete all records"; WP-6)

Rule per file: **DELETE** the whole file when its subject is the Gemini harness, its runs, or the
deleted harness code (including harness-era logs that never name the model but record only the
removed harness and link the deleted design doc). **STRIP** only the Gemini passages (and links to
deleted records) when the file is mixed history that later work still relies on. Files that
mention neither the model nor a deleted record are out of scope (mentions of deleted *code* paths
in old logs stay: they are history, recoverable with `git log`).

| File | Action | Why |
|---|---|---|
| `docs/live-test/DESIGN.md` | DELETE | design of the Gemini live test (section 9 = the switch) |
| `docs/live-test/mcp-wire-sample.md` | DELETE | captured during the Gemini runs; section 8 is a Gemini run log |
| `docs/live-test/runs/20261007T083100Z-smoke/` (summary.md, analysis.md) | DELETE | Gemini run record |
| `docs/live-test/runs/20261007T095108Z-real10/` (2 files) | DELETE | Gemini run record |
| `docs/live-test/runs/20261007T113608Z-smoke2/` (2 files) | DELETE | Gemini run record |
| `docs/live-test/runs/20261007T130809Z-smoke3-n10/` (2 files) | DELETE | Gemini run record |
| `docs/reviews/gate-livetest.md` | DELETE | gate of the Gemini harness |
| `docs/reviews/security-livetest.md` | DELETE | security review of the harness |
| `docs/reviews/code-review-livetest.md` | DELETE | code review of the harness tooling; links DESIGN.md (no model name) |
| `agent-logs/architect-lt.md` | DELETE | harness architect (wrote DESIGN.md, the switch) |
| `agent-logs/fixer-lt-docs.md` | DELETE | harness docs/analyze fixer |
| `agent-logs/fixer-lt-harness.md` | DELETE | harness fixer (GeminiLLM) |
| `agent-logs/security-reviewer-lt.md` | DELETE | harness security reviewer |
| `agent-logs/verifier-lt2.md` | DELETE | harness gate (Gemini re-runs) |
| `agent-logs/verifier-lt3.md`, `agent-logs/verifier-lt4.md` | DELETE | harness gates T-220/T-225; link deleted reviews (no model name) |
| `agent-logs/fixer-ci.md` | DELETE | only about the `google.genai` mypy failure |
| `agent-logs/coder-lt-harness.md`, `agent-logs/coder-lt-timing.md` | DELETE | built the deleted harness / timing profile (no model name) |
| `agent-logs/code-reviewer-lt.md` | DELETE | reviewer of the harness tooling (no model name) |
| `agent-logs/verifier-wire.md` | DELETE | its only output is the deleted wire sample |
| `docs/PLAN_T219_token_efficiency.md` | STRIP | cited by `src/agentboard/services/watch_service.py`, `DESIGN_ADDENDUM.md`, T-219 logs: drop the Gemini passages (lines 5, 33, 46, 58, 93, 101, 127, 142, 318, 341, 685, 741) and the `docs/live-test/DESIGN.md` citation (line 624) |
| `docs/reviews/t219-review.md` | STRIP | line 176 "a flash-lite model" -> "the harness model"; the harness recommendations R1/R2 (about lines 210-220) cite "README section 4b" (removed by WP-4), `DESIGN 11.x` sections and harness files: replace each citation of a deleted file or section with "(removed in T-229)" per rule 3, keep the review's verdicts (T-219 review is product work) |
| `docs/DESIGN_ADDENDUM.md` | STRIP | line 3191 cites the deleted `20261007T095108Z-real10` run: keep the sentence, drop the path ("a live run, record removed in T-229") |
| `docs/INDEX.md` | STRIP | row 27 wording "(historical records are kept until the user decides)" -> "(the user chose to delete the Gemini-era records)"; the plan's file name stays (allowlisted) |
| `agent-logs/architect-t227.md` | STRIP | lines 35, 59-60, 67 (T-227 planning history; T-228 superseded part) |
| `agent-logs/graphify-runner.md` | STRIP | line 21 "No Gemini key" -> "No model API key" (graphify's own extractor, not Flash Lite, but the final grep is literal) |
| `agent-logs/investigator-2.md` | STRIP | line 16 "Antigravity/Gemini agent" -> "Antigravity agent" |
| `agent-logs/architect.md`, `agent-logs/security-reviewer-owasp.md`, `agent-logs/fixer-lt-store.md` | STRIP (links only) | they cite deleted records (`architect.md:470`, `security-reviewer-owasp.md:51,53`, `fixer-lt-store.md:5`): replace each path with "(removed in T-229)" |
| `agent-logs/tasks.md` | STRIP (WP-6b, last) | rows T-177, T-196..T-200, T-203, T-205..T-211, T-218, T-228 and every row linking a deleted record; the T-229 row stays as written (allowlisted) |
| `agent-logs/orchestrator.md` | STRIP (WP-6b, last) | Gemini lines 1531, 1533-1540, 1542-1543, 1555, 1572, 1601 and every link to a deleted record (76 references in the 2026-10-07 block) |
| `docs/live-test/SMOKE.md` | DELETE (WP-4, already planned) | Gemini smoke runbook |
| `docs/reviews/T227-WP-B-review.md`, `agent-logs/coder-t227-wp-d.md` | STRIP (WP-7) | the installer's Gemini CLI target only |
| `docs/PLAN_T229_remove_gemini.md`, `agent-logs/architect-t229.md`, `agent-logs/executor-t229-*.md`, T-229 review files | KEEP | they describe the removal (final allowlist) |

Kept on purpose (no model name, history of code that stays): `agent-logs/coder-lt-store.md`,
`coder-lt-seed.md`, `fixer-lt-store.md` (after its link fix), `code-reviewer.md` (its CR-LT
sessions mention agent names, not deleted files), `coder-t219*.md`, the T-226 pilot records
`docs/live-test/runs/20261014*`.

STRIP rules (every STRIP file):
1. Delete a sentence or bullet whose only subject is the Gemini model, its SDK, key, pricing,
   quota or the Gemini runs.
2. In a mixed sentence remove the Gemini clause; in a list of MCP clients drop the Gemini entry
   ("Claude Code / Gemini CLI / Agents SDK" -> "Claude Code / Agents SDK"). Only if a sentence
   cannot stand without it, use a neutral phrase ("the harness model", "the model SDK", "the
   model API key").
3. A path to a file deleted by T-229 becomes plain text "(removed in T-229)". No other edits, no
   re-wrapping of untouched paragraphs, no change to non-Gemini meaning.
4. Check each file: `grep -niE 'gemini|flash-lite|google.genai|genai' <file>` prints nothing
   (`tasks.md`: only the `| T-229 |` row).

## 4. Category (c): Gemini CLI install target (user: "Remove it"; WP-7)

The T-227 installer installs by default into `~/.claude/skills/<name>/` **and**
`~/.gemini/config/skills/<name>/`. After WP-7: default = `~/.claude/skills/<name>/SKILL.md` only;
`--project` = `./.claude/skills/<name>/SKILL.md` and `./.agents/skills/<name>/SKILL.md`
(**`.agents` stays**: a vendor-neutral project convention several agents read, also used by this
repo's own `.agents/` folder; it is not Gemini-specific); `--dir DIR` = `DIR/<name>/SKILL.md`.
`src/agentboard/web/skill_md.py:3` ("a Claude Code / Antigravity style SKILL.md") describes the file
format, not an install target, and has no grep hit: unchanged.

## 5. Work packages (disjoint file sets, tree green after each)

Executors: Haiku 5.5. gstack: no skill fits deletion/edit work (say so in the log); `/careful` is
recommended before the `rm` batch. graphify for orientation only; never write `graphify-out/`;
note "graph stale" in the log. No commits, branches or push (orchestrator commits).

Order and parallelism:

```
WP-1 (harness + tests + schedules)  ──►  WP-2 (profile purge)      ┐
                                    ├─►  WP-3 (deps + re-lock)     ├─►  final gate (section 6)
                                    └─►  WP-4 (live_test README +  ┘
                                              SMOKE.md)
WP-5 (docs/INDEX.md line) — done (agent-logs/executor-t229-wp-5.md).
WP-6a (records: delete + strip)   — now (WP-1 and WP-4 are done), parallel with WP-2, WP-3,
                                    WP-7 and T-228 WP-C2 (disjoint files).
WP-7  (installer target)          — now, parallel with everything above (disjoint files).
WP-6b (tasks.md, orchestrator.md) — LAST, after every other WP and before the final gate.
```

WP-1 first (everything else imports or documents what it deletes). WP-2, WP-3, WP-4 have disjoint
files and may run in parallel after WP-1. None of WP-1..WP-4 touches a file the docs coder or
the T-227 agents hold (`src/agentboard/web/*`, `mcp_server/server.py`, `app.py`,
`tests/test_skill_md.py`, `test_llms_txt.py`, `test_html_ui.py`, `test_platform.py`,
`examples/skill_installer/**`, `README.md`, `claude_code/README.md`, `DESIGN_ADDENDUM.md`,
`docs/INDEX.md`), so **WP-1..WP-4 can run while the docs coder is still on README.md**.

### WP-1: delete the harness, analyze, partial chaos and their tests; fix the store test

Owns: every file in the first six bullets of section 2 "Delete" (harness/**, analyze.py, TIMING.md,
chaos/**, the ten `examples/live_test/tests/` files, `tests/test_livetest_harness_app.py`,
`tests/test_chaos_offline.py`, the three schedules) **plus** edits to
`examples/live_test/tests/test_livetest_store.py`, `examples/live_test/store/cli.py`,
`store/schedule.py`, `store/pages.py`, `store/realistic.py`.

Steps:
0. **First action of the whole T-229 run:** delete the partial chaos files (untracked, plain
   `rm -rf examples/live_test/chaos examples/live_test/tests/test_chaos.py tests/test_chaos_offline.py`).
   The orchestrator reports `tests/test_chaos_offline.py` hangs at ~98% CPU, so until this step
   any suite run needs `--ignore=tests/test_chaos_offline.py`; after it, every later WP verifies
   with a plain `uv run pytest -q`.
1. `git rm -r -q examples/live_test/harness examples/live_test/analyze.py examples/live_test/TIMING.md`
   and the tracked test/schedule files; plain `rm -rf` for the untracked
   `examples/live_test/chaos`, `examples/live_test/tests/test_chaos.py`, `tests/test_chaos_offline.py`.
   Remove stale `__pycache__` under the deleted dirs.
2. `test_livetest_store.py`:
   * Replace `from examples.live_test.harness.llm import parse_store_page` with a private test
     helper `_parse_store_page(text) -> tuple[int | None, bool]`, a verbatim copy of
     `harness/llm.py` `parse_store_page` and its three regexes (`_PRICE_ATTR`, `_PRICE_TEXT`,
     `_STOCK_ATTR`), placed after the imports; update the three call sites (~L1035, L1036, L1137).
     Copy it BEFORE step 1, or from `git show HEAD:examples/live_test/harness/llm.py`.
   * Delete `test_10min_schedule_fits_the_run_and_the_designed_transitions`,
     `test_15min_schedule_produces_the_designed_goal_transitions`,
     `test_10min_schedule_truth_transitions` (they test the deleted schedules).
   * Rewrite `test_shipped_schedules_follow_the_lt2_contract` to loop over every
     `SCHEDULES.glob("*.json")` (now the two pilot schedules) with the same per-file assertions it
     makes today; assert the glob found exactly `{"schedule-pilot-10min.json",
     "schedule-pilot-7min-goal.json"}`.
   * Remove the `from examples.live_test import profile` import if no use is left (it is used only
     by the deleted 10-min test).
3. `store/cli.py` `--schedule` help and `store/schedule.py` docstring: name
   `schedules/schedule-pilot-10min.json` instead of the 15-min/smoke files. `store/pages.py` and
   `store/realistic.py` docstrings: "`parse_store_page` and the published-value checks" ->
   "the store tests' page reader (`tests/test_livetest_store.py`)". Comment/docstring text only.

Verify (all must pass): section 6 commands 1-6.

### WP-2: remove the Gemini-run timing profile

Owns: `examples/live_test/profile.py` (delete), `examples/live_test/livetest.env` (delete),
`tests/test_livetest_profile.py` (delete), `examples/live_test/seed.py`, `tests/test_livetest_seed.py`.

Steps:
1. `seed.py`: delete `from examples.live_test import profile`; add module constants
   `SERVER_PORT: Final[int] = 8794` (comment: "the pilot server port, `claude_code/pilot30.env`
   PORT; not the dev server's 8000 (SEC-LT-1)") and `MAX_AB_AGENTS: Final[int] = 12`; replace
   `profile.SERVER_PORT` / `profile.MAX_AB_AGENTS` (L8 docstring, L102, L122, L825-826, L926-927,
   L971). Change the L619 message "(livetest.env, port 8794)" to
   "(claude_code/pilot30.env, port 8794)". Edit comments that cite the harness (L106 "the harness
   warns below 3", L907 "The gap check of the harness") so they no longer claim a harness reads
   the value; behaviour unchanged. Keep `RATE_LIMIT_SIGNUP_PER_HOUR` guidance. Drop the two
   `DESIGN.md` section citations in the docstring (L56 "(DESIGN.md 10.1 S-10.2, S-10.3,
   S-10.12)", L69 "(DESIGN.md 11.1, D15)"): WP-6a deletes that document.
2. `tests/test_livetest_seed.py` L1094 comment: "livetest.env" -> "pilot30.env". If any test in
   that file reads `seed.profile`, point it at `seed.MAX_AB_AGENTS`/`seed.SERVER_PORT` (scan
   shows none today).
3. `git rm` the three files.

Verify: section 6 commands 1-6, plus `uv run --project examples/live_test python -m
examples.live_test.seed --help` exits 0 and still shows default base URL port 8794.

### WP-3: dependencies and package metadata

Owns: `pyproject.toml` (root), `examples/live_test/pyproject.toml`, `examples/live_test/uv.lock`,
`examples/live_test/__init__.py`.

Steps:
1. Root `pyproject.toml`: the override becomes `module = ["mcp.*", "aiosqlite.*"]`; delete the two
   comment lines about `google.*`/google-genai. Do not touch `uv.lock` (root): it has no Gemini
   package; `uv lock --check` must still pass.
2. `examples/live_test/pyproject.toml`: delete the `google-genai` dependency and the line
   `exclude-newer-package = { google-genai = ... }`; keep `httpx>=0.28.1,<0.29` (unchanged floor
   keeps the lock churn to the removed packages) but replace the comment "google-genai needs ..."
   with "the live-test tooling stays on httpx 0.28 (the product is on 0.27)"; rewrite the header
   comment: the project holds the test store, the seed and the Claude Code pilot tooling; drop the
   "talks to Google Gemini" reason and the `-m examples.live_test.harness --help` example
   (replace with `-m examples.live_test.seed --help`); `description` = "AgentBoard live-test
   tooling: test store, seed, Claude Code pilot."
3. `uv lock --project examples/live_test` then `uv sync --project examples/live_test` (removes
   `google-genai`, `google-auth`, `requests`, `tenacity`, `websockets`… where nothing else needs
   them). If the sandbox has no index access, run `uv lock --project examples/live_test --offline`;
   if that fails too, stop and report (do not hand-edit the lock).
4. `examples/live_test/__init__.py` docstring: "a test store, seed script and the Claude Code
   pilot" (no "agent harness").

Verify: section 6 commands 1-7, plus `grep -c genai examples/live_test/uv.lock` prints 0 and
`uv lock --check` (root) and `uv lock --project examples/live_test --check` pass.

### WP-4: live-test docs (unprotected)

Owns: `examples/live_test/README.md`, `docs/live-test/SMOKE.md` (delete).

Steps: `git rm docs/live-test/SMOKE.md`. Rewrite `examples/live_test/README.md` (target <= 60
lines) as an index of what remains: purpose; a table — `store/` (test store, page profiles,
operator token, `--schedule`), `seed.py` (accounts/queues; split layout `--ab-per-product`),
`schedules/` (the two pilot schedules), `claude_code/` (the pilot: link to its README, which is
the runbook), `../waiter/` (link); the "run from the repo root with `uv run --project
examples/live_test`" note; secrets/run-folder hygiene (`.secrets/`, `runs/` are git-ignored); one
line "The earlier model-driven harness (T-196..T-225) was removed in T-229
(`docs/PLAN_T229_remove_gemini.md`)." Do NOT link `docs/live-test/DESIGN.md`, `SMOKE.md`,
`mcp-wire-sample.md` or the `docs/live-test/runs/20261007*` folders: WP-6a deletes them (user
answer 1); the pilot's run records `docs/live-test/runs/20261014*` may be linked. No harness commands, no API-key variable, no `livetest.env`, and do not write the word "Gemini"
(the final grep would flag it).
Keep every link valid (`ls` each target).

Verify: section 6 commands 1 and 8 (grep), plus every relative link in the README resolves.

### WP-5: index line (protected file; after the docs coder)

Status: done (`agent-logs/executor-t229-wp-5.md`); WP-6a rewords the row.
Owns: `docs/INDEX.md`. Add one row for `PLAN_T229_remove_gemini.md` ("T-229: removal of the
old model-driven live-test harness; records list"; the file name itself is allowed by the grep). Run after the docs coder has finished `docs/INDEX.md`.
Verify: section 6 command 8.

### WP-6a: records (delete + strip), can start now

Status note (orchestrator, 2026-10-15): WP-1 finished (a forked session also ran a duplicate WP-1
that finished; nothing of it runs), WP-4 done (it reported the dangling `SMOKE.md` / README-section
references handled here: `t219-review.md:218` is a STRIP item; the other citers,
`docs/live-test/DESIGN.md:377,1234`, `docs/reviews/{gate,code-review,security}-livetest.md`,
`agent-logs/fixer-lt-harness.md:67`, `agent-logs/coder-lt-harness.md:9`, are DELETE files), WP-5
done (do not re-run it).

Owns: every section-3 row marked DELETE except `SMOKE.md` (WP-4); the STRIP rows
`docs/PLAN_T219_token_efficiency.md`, `docs/reviews/t219-review.md`, `docs/DESIGN_ADDENDUM.md`,
`docs/INDEX.md`, `agent-logs/architect-t227.md`, `agent-logs/graphify-runner.md`,
`agent-logs/investigator-2.md`, `agent-logs/architect.md`, `agent-logs/security-reviewer-owasp.md`,
`agent-logs/fixer-lt-store.md`; and the comment-only edits that drop every citation of the
deleted `docs/live-test/DESIGN.md` from kept code (WP-1 and WP-2 are done, so these files are free):
`examples/live_test/store/pages.py:1` ("DESIGN.md 10.1 S-10.5"),
`examples/live_test/tests/test_livetest_store.py:920` ("DESIGN.md 10.1 S-10.5, F-30"),
`examples/live_test/seed.py:112, 244, 312` ("DESIGN 11.1", "DESIGN 11.1, D15") and `:992` (the
same citation inside an argparse help string: drop only the parenthesis, keep the sentence; no
test asserts that text), `tests/test_livetest_seed.py:662, 849` ("DESIGN 10.1 S-10.2, S-10.3,
S-10.12; F-31", "DESIGN 11.1 (D15)"). Keep the explanation, drop only the citation.

Steps:
1. `git rm -q` the tracked DELETE files (all of them are tracked; `git ls-files` each first).
   `rmdir` the four emptied `docs/live-test/runs/20261007*` folders.
2. Apply the STRIP rules (section 3) to each STRIP file.
3. `docs/INDEX.md`: reword row 27 as in section 3; check no INDEX row links a deleted file.
4. The code-comment edits above (eight lines in four files). Re-run section 6 commands 1-4 after them.
5. Dangling check, expect no output outside `docs/PLAN_T229_remove_gemini.md`, `agent-logs/tasks.md`,
   `agent-logs/orchestrator.md` (WP-6b) and T-229's own logs:
   `grep -rnE 'live-test/(DESIGN|SMOKE|mcp-wire-sample)\.md|live-test/runs/20261007|reviews/(gate|security|code-review)-livetest|(architect-lt|fixer-lt-docs|fixer-lt-harness|security-reviewer-lt|verifier-lt[234]|fixer-ci|coder-lt-harness|coder-lt-timing|code-reviewer-lt|verifier-wire)\.md|(^|[^_])DESIGN(\.md)? [0-9]|SMOKE\.md|README section 4' --exclude-dir=graphify-out --exclude-dir=.git --exclude-dir=.venv --exclude-dir=__pycache__ .`

Verify: section 6 commands 1 and 3 (docs-only, but `tests/` scan docs in a few places), the
dangling check, and `grep -niE 'gemini|flash-lite|google.genai|genai'` on every owned file.
gstack: none fits (docs deletion/edit); `/careful` before the `git rm` batch.

### WP-6b: the two live logs, LAST

Owns: `agent-logs/tasks.md`, `agent-logs/orchestrator.md`. Runs after every other WP (including
T-228 WP-C2 if it runs in this wave) and before the final gate, while the orchestrator pauses its
own writes to these two files (or the orchestrator does it itself). Apply the STRIP rules; keep
every task row and ID (other files cite them); keep the `| T-229 |` row verbatim; in the T-228
row strip the superseded first-plan clauses (model client, model id, API key). Verify with
section 6 command 8.

### WP-7: remove the installer's Gemini CLI target, can start now

Owns: `examples/skill_installer/installer.py`, `examples/skill_installer/README.md`,
`tests/test_skill_installer.py`, `README.md` (the "Member skill" section only, lines ~176-186),
`docs/reviews/T227-WP-B-review.md` (line 47), `agent-logs/coder-t227-wp-d.md` (lines 30, 45).
(`docs/PLAN_T227_T228_skill_and_chaos.md` sections 4, 8 and 10 were amended by the architect in this
planning pass.)

Steps:
1. `installer.py`: the default branch returns `[home / ".claude" / "skills"]` (L157); keep the
   `--project` pair (L156) and `--dir`. Update every docstring/help text that says "per-user
   directories" (plural) or names the second target.
2. `examples/skill_installer/README.md`: the targets table default row -> `~/.claude/skills/<name>/SKILL.md`;
   drop any "mirrors Agent Mesh's two user directories" wording; keep `--project` (`.claude` +
   `.agents`) and `--dir`.
3. `tests/test_skill_installer.py`: rename `test_install_default_writes_both_user_targets_verbatim`
   to `test_install_default_writes_the_claude_user_target_verbatim`; assert the Claude target holds
   the exact bytes AND that the default install created nothing else under `home`
   (`sorted(p.name for p in home.iterdir()) == [".claude"]`); replace the four other
   `home / ".gemini"` assertions (~L131, L133, L324, L354) with that same "only `.claude`" check
   (or drop the line when it only proved the second target); docstring L5 -> "nothing touches the
   real ~/.claude or the current directory".
4. `README.md` Member skill: "To install it for Claude Code:"; "`install` writes
   `~/.claude/skills/agentboard/SKILL.md` (`--project` writes `./.claude/skills` and
   `./.agents/skills` under the current directory instead, `--dir DIR` to choose)".
5. `T227-WP-B-review.md:47` and `coder-t227-wp-d.md:30,45`: drop the second user target from the
   lists (STRIP rules).

Verify: `uv run pytest -q tests/test_skill_installer.py` then the full root suite, ruff, format,
mypy (section 6 commands 1-3), and `grep -niE 'gemini' <owned files>` prints nothing.
gstack: none fits code authoring; reviewer `/review` (+ `/cso` is not needed: the change only
removes a write target).

T-228 (re-planned, `docs/PLAN_T227_T228_skill_and_chaos.md`) owns `examples/live_test/claude_code/**`
(except `README.md` until the docs coder releases it), a NEW `tests/test_chaos_offline.py` and
NEW `examples/live_test/tests/test_claude_code_chaos.py`. Its WP-C2 starts after T-229 WP-1 (the
old `tests/test_chaos_offline.py` must be gone first) and may run in parallel with WP-2..WP-4.

## 6. Verification (run from the worktree root)

1. `uv run ruff check . && uv run ruff format --check .`
2. `uv run mypy src tests examples` (the CI command)
3. `uv run pytest -q` (full root suite; coverage gate as in CI:
   `uv run pytest --cov=agentboard --cov-fail-under=85 -q` once at the final gate)
4. `uv run --project examples/live_test pytest -q examples/live_test/tests`
5. `bash -n examples/live_test/claude_code/run_pilot.sh examples/live_test/claude_code/lib.sh`
6. Import smoke: `uv run python -c "import examples.live_test.seed, examples.live_test.store.app, examples.waiter.waiter"`
   and `uv run --project examples/live_test python -m examples.live_test.store --help >/dev/null`
7. `uv lock --check && uv lock --project examples/live_test --check`
8. Final grep (expect NO output). The only allowed hits are T-229's own records, which describe the
   removal: this plan, T-229's agent logs and reviews, and the `| T-229 |` row of `tasks.md`, plus
   any line whose only hit is this plan's file name (a link such as the `docs/INDEX.md` row or the
   T-227 plan header; the file name itself contains the word).

```
grep -rniE 'gemini|flash-lite|google.genai|genai' \
  --exclude-dir=graphify-out --exclude-dir=.git --exclude-dir=.venv --exclude-dir=.mypy_cache \
  --exclude-dir=.ruff_cache --exclude-dir=.pytest_cache --exclude-dir=__pycache__ . \
| grep -vE '^(\./)?(docs/PLAN_T229_remove_gemini\.md|agent-logs/[^/]*t229[^/]*\.md|docs/reviews/[^/]*[Tt]-?229[^/]*\.md):' \
| grep -vE '^(\./)?agent-logs/tasks\.md:[0-9]+:\| T-229 \|' \
| sed -E 's/PLAN_T229_remove_gemini//g' \
| grep -iE 'gemini|flash-lite|google.genai|genai'
```

   (`(\./)?`: BSD grep on macOS prints `-r .` paths without the `./` prefix.) The `sed` removes the plan's file name before the last check, so a line that only links this
   plan passes while a line with any other mention fails. Allowlist, exactly:
   `docs/PLAN_T229_remove_gemini.md`; `agent-logs/*t229*.md` (`architect-t229.md`,
   `executor-t229-wp-*.md`, reviewer logs named for T-229); `docs/reviews/*T229*` / `*T-229*`; the
   `| T-229 |` row of `agent-logs/tasks.md`; links to this plan by file name. `.venv` is excluded
   because it is not repo content (WP-3's `uv sync --project examples/live_test` removes the
   package from the live-test venv anyway). Every other file, including all category (b) and (c)
   files, must be clean after WP-6 and WP-7. New text written by any executor avoids the word
   (say "the removed harness" and link this plan).

Graph: every WP notes "graph stale" in its log; a graphify-runner refreshes `graphify-out/` after
the final gate (T-229 deletes ~11k-node-graph sources, so the refresh is worth doing).

## 7. Risks

* R1: a kept file still imports a deleted module. Mitigation: commands 2-4 and 6 after each WP;
  the import scan in section 1 found exactly one kept importer (`test_livetest_store.py`).
* R2: re-lock needs the network. Mitigation: `--offline` fallback; never hand-edit a lock.
* R3: deleting `profile.py`/`livetest.env` is broader than "files that mention Gemini". They hold
  no Gemini code but exist only for the Gemini run (the pilot has `pilot30.env`). Reverting is a
  `git checkout` if the user disagrees (flagged in the report).
* R4: untracked partial chaos files are unrecoverable once deleted. Accepted: they are superseded
  (built on GeminiLLM/harness; unreviewed); the attack-class list survives in the T-228 plan
  section 5.3.
* R5: concurrent agents. WP files are disjoint from the T-227/docs agents' files (section 5).
* R6: deleting records loses history (the user's choice). Every DELETE file is tracked, so it stays
  in git (`git log --all -- <path>`); the untracked T-227/T-228 logs are stripped, not deleted.
* R7: dangling references after WP-6a. Mitigation: WP-6a step 5 greps for every deleted path and
  every `DESIGN <section>` citation; the code comments in `store/pages.py`, `test_livetest_store.py`,
  `seed.py` and `tests/test_livetest_seed.py` (WP-6a step 4; WP-2 left some in `seed.py`) drop them; no kept test reads a deleted doc (only the deleted
  `test_livetest_analyze.py` read `examples/live_test/README.md`).
* R8: `agent-logs/tasks.md` and `orchestrator.md` are written by the orchestrator during the run.
  Mitigation: WP-6b runs last, while the orchestrator pauses its own writes.

## Engineering review (gstack `/plan-eng-review`, 2026-10-15)

Run by the T-229 architect sub-agent (Opus 5.5). The skill reports `SESSION_KIND: interactive`, but
no human answers inside a sub-agent and no AskUserQuestion tool exists here, so every decision
point took the recommended option and is recorded below (same practice as the T-227 review). The
one-time consent prompt the preamble raised was not answered (deferred to the next interactive run).

Scope challenge. What already exists: the pilot's `lib.sh` (keys, secret-file cleanup, `kill_tree`,
skill install), `report.py` (stream-json parsing, `total_cost_usd` pricing), the seed, the store,
`tests/api_harness.py` (in-process app, actors, `force_due`), the server's own SSRF guard
(`src/agentboard/webhooks/ssrf_guard.py:77`, `:126`). Complexity gate tripped (T-229 touches ~45
files, nearly all deletions; T-228 touches 7 files, 3 new): auto-decided **original arrangement**,
because no smaller arrangement keeps the directive ("no ... code should exist") and the pilot
working. Result: scope accepted as-is (MODE FULL_REVIEW).

Reality rows:
* REALITY: premise-table pass (unverified=0): root lock has 0 `genai` hits; seed has one client
  (`seed.py:1018` `httpx.AsyncClient(base_url=base_url ...)`, never the store); the pilot runs the
  seed via the live-test project (`run_pilot.sh:151`); CI runs `mypy src tests examples`
  (`ci.yml:33`); the store test imports the harness reader (`test_livetest_store.py:22`); SSRF guard
  in source (`ssrf_guard.py:77`).
* REALITY: already-done pass: `git log origin/main --since=2026-10-14 -- examples/live_test
  pyproject.toml` shows only the T-226 merge already in HEAD (`e27b746`).
* REALITY: surface-check pass: `uv lock --check` / `--offline` in `uv lock --help`;
  `--max-budget-usd` in `claude --help`:101; `--max-turns` hidden but used by validated runs.
* REALITY: binding-decisions pass: user directives quoted verbatim in the header; orchestrator
  notes (category c, pilot reuse, chaos files first) applied (section 4, WP-1 step 0, T-228 C2).
* REALITY: numbers pass: file counts from `ls`/`wc` this session [measured]; baseline suites
  [measured 2026-10-15: live-test 556 passed; root subset 103 passed, 1 failed = the partial chaos test].
* REALITY: deferred-asks finding: the records (b) and the Gemini CLI target (c) are left to the
  user by design (unresolved list below).
* REALITY: pr-count n/a: no PR is opened by this work (repo rule); the orchestrator commits.

Findings (all folded into the plan; dispositions: accepted):
* [P1] (confidence 9) `examples/live_test/claude_code/run_pilot.sh:151` `uv run --project
  examples/live_test python -m examples.live_test.seed` — the live-test uv project is load-bearing
  for the pilot; strip and re-lock, never delete it (WP-3, E1).
* [P1] (confidence 9) `examples/live_test/tests/test_livetest_store.py:22` `from
  examples.live_test.harness.llm import parse_store_page` — hidden coupling; copy the reader into
  the test (WP-1 step 2, E2).
* [P1] (confidence 8) `tests/test_chaos_offline.py` hangs the root suite (orchestrator report;
  baseline here: it failed) — delete first (WP-1 step 0) and bound the replacement (T-228 5.6, G6).
* [P2] (confidence 8) `test_livetest_store.py:801` loads `schedule-15min.json` — after the
  schedules go, the contract test must assert the exact remaining set (WP-1 step 2, E3).
* [P2] (confidence 7) deleting `profile.py`/`livetest.env` goes beyond files that name the model;
  recorded as R3 with the revert path, and flagged to the orchestrator.
* [P3] (confidence 7) CI does not run `examples/live_test/tests`; deferred (unchanged practice for
  the pilot's tests; the root offline test keeps the chaos judge in CI).

Architecture: no new runtime component; deletions plus pure moves. Failure mode per new path:
re-lock without network (R2: `--offline`, else stop); chaos run over budget (`--max-budget-usd`,
watchdog, wall clock). Code quality: no shared-code extraction proposed beyond the two `lib.sh`
moves, which both scripts call. Tests: section 6 commands after every WP; deleted tests only cover
deleted code; kept behaviours (store, seed, pilot, waiter) keep their tests. Performance: n/a
(deletions; the chaos watchdog polls a <= 200-line file every 2 s). Outside voice: skipped (no
independent model run from this sub-agent; the Sonnet 5.5 reviewer is the second opinion).
Failure modes: 0 critical gaps flagged.

Order of execution (summary):

```
T-229 WP-1 ──┬─► WP-2 ─┐
             ├─► WP-3 ─┼─► final gate (section 6) ─► graphify-runner refresh
             ├─► WP-4 ─┘
             └─► T-228 WP-C2 ─► review (/review + /cso) ─► WP-E2 trial (/qa-only)
docs coder done ─► T-229 WP-5 (INDEX.md) and T-228 WP-D2 (claude_code/README.md, after C2)
```

### Delta review (second `/plan-eng-review` pass, after the user's answers)

Target: the amendments (sections 0 rule 3, 3, 4, WP-2 citation fix, WP-4 text, WP-5 status,
WP-6a, WP-6b, WP-7, section 6 item 8, R6-R8) and the T-227 plan's sections 4, 8 and 10. Same
sub-agent conditions as above (recommended options auto-decided). Scope: user-decided, accepted
as-is (FULL_REVIEW). Complexity gate tripped (~40 record files, 6 installer files): no smaller
arrangement keeps "delete all records" and "remove it", so the original arrangement stands.

Reality rows: premise-table pass (unverified=0: all 17 DELETE files and the 8 run files are
tracked, `git ls-files`; no test reads a deleted record, `grep -rn 'docs/reviews|agent-logs/'
tests/*.py`); already-done pass (WP-1 and WP-5 in progress/done per `git status` and
`executor-t229-wp-{1,5}.md`; WP-6/7 not started); surface-check pass (the final grep was dry-run
on the current tree); binding-decisions pass (the three user answers quoted in the header);
numbers pass (hit counts per file from the dry run [measured]); deferred-asks pass (all three
answers mapped to WP-2, WP-6, WP-7); pr-count n/a.

Findings (all folded in; dispositions: accepted):
* [P1] (confidence 9) section 6 grep: `'^\./(docs/PLAN_T229...'` never matched, because BSD grep
  prints `grep -r .` paths without `./` (dry-run output `README.md`, `docs/.md`). Prefix is now
  `^(\./)?`; re-run shows only the expected pre-WP-6/7 hits and no allowlisted file.
* [P2] (confidence 8) WP-4 told the executor to link `docs/live-test/runs/20261007*`, which WP-6a
  now deletes. WP-4 text changed to forbid those links.
* [P2] (confidence 8) `seed.py:56,69`, `store/pages.py:1`, `test_livetest_store.py:920` cite
  `DESIGN.md` sections; they would dangle. WP-2 (seed) and WP-6a step 4 (after WP-1 releases the
  two files) drop the citations.
* [P2] (confidence 7) `agent-logs/tasks.md` / `orchestrator.md` are written live by the
  orchestrator: split out as WP-6b, run last (R8).
* [P3] (confidence 7) WP-7 test edit must prove the default install writes only `.claude`, not just
  delete the second-target asserts: specified (`sorted(p.name for p in home.iterdir()) == [".claude"]`).
* [P3] (confidence 6) `agent-logs/graphify-runner.md:21` mentions the model as graphify's own
  optional extractor key, not the harness; stripped anyway because the final grep is literal.

Order after the amendment (WP-1 running now):

```
WP-1 (running) ─┬─► WP-2 ─┐
                ├─► WP-3 ─┤
                ├─► WP-4 ─┤
                ├─► T-228 WP-C2 ─► review ─► WP-E2
WP-6a (all steps) ─ now ─┤
WP-7 ─────────────── now ─┼─► WP-6b (tasks.md, orchestrator.md) ─► final gate (section 6)
WP-5 (done) ──────────────┘
```

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | not run | - |
| Outside Review | none | Independent 2nd opinion | 0 | skipped (sub-agent; Sonnet reviewer follows) | - |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 2 | ISSUES OPEN (all mapped to WPs) | run 1: 6 issues, 0 critical gaps; run 2 (delta): 6 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | n/a (no UI) | - |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | not run | - |

**OUTSIDE COVERAGE:** none; outside voice skipped in both sub-agent runs. The Sonnet 5.5 plan
reviewer is the independent check.

**VERDICT:** ENG reviewed twice, findings folded in; ready for implementation (WP-6a and WP-7 can
start now, WP-6b last).

NO UNRESOLVED DECISIONS

# T-226 WP-C: pilot waiter modes (coder log)

Implementer: Haiku 5.5 (WP-C). Scope: `examples/live_test/claude_code/` and
`examples/live_test/tests/test_claude_code_report.py`. Nothing under `examples/waiter/`, `src/`,
`tests/` or other folders was edited. Nothing was committed, pushed, branched or stashed.

**graph stale: examples/live_test/claude_code edited** (and the new test file). Not refreshed here.

## Changes

- `examples/live_test/claude_code/run_pilot.sh`
  - `AB_MODE=session|waiter-llm|waiter-gate` (default `session`); validated before anything runs.
    `ab_mode` is written to `meta.json`.
  - `CLAUDE_BIN` (default `claude`), resolved to an absolute path in pre-flight and used by all
    three arms. The session and solo launch lines are otherwise the same as before.
  - Waiter modes, per AgentBoard label: `key-<label>` (0600, from `agents.json` `.api_key`), the
    MCP config (as before), `hooks/<label>-llm.sh` (0700 turn program: one `claude -p` session in
    `$W/abt`, `BROWSE_STATE_FILE` for that agent, the prompt built from the `AGENTBOARD_*` values
    quoted, `--max-turns 12`, the session flags of the session arm, allowlist
    `mcp__agentboard` + exact store goto + `browse text` + `date:*`, deny `WebFetch WebSearch
    Bash(curl:*)`, stdout appended to `$RUN/<label>.jsonl`, stderr to `.err`). In `waiter-gate` also
    `hooks/<label>-gate.sh` (0700, `exec` of the venv python running the gate with the store regexes).
    The waiter is started from the repo root with the venv python, `--until-epoch $END`, the log
    `$RUN/<label>.jsonl`, `--timeout-seconds 300`, and its pid goes into `$RUN/pids`, so the existing
    hard stop covers it. Values are baked into the scripts with `printf %q`; the key is never in a
    script.
  - `SOLO=0` works. Empty arrays are guarded for bash 3.2 (`${arr[@]+"${arr[@]}"}`), and the
    number lists use C-style loops because `seq 1 0` prints `1` and `0` on macOS.
  - The page check in pre-flight captures the page into a variable instead of `curl | grep -q`,
    which can trip `pipefail` with SIGPIPE.
- `examples/live_test/claude_code/skills/ab_turn/SKILL.md` (new, `name: price-turn`): one turn,
  no llms.txt, no waiting. Reads the page with goto then text, calls `publish_status` once
  (queue id from the prompt, `hearthside-goods` or the verify platform, price as a decimal string,
  USD, `in_stock` "Y"/"N", observed_at from `date -u`), no `source_url`, prints `PUBLISHED ...`
  or `NOT_PUBLISHED <code>`, stops. Installed to `$W/abt/.claude/skills/price-turn/SKILL.md`
  with `@BROWSE@` replaced (checked: no placeholder left).
- `examples/live_test/claude_code/report.py`
  - Waiter lines: `your_turn` = wake; verification wakes; non-zero `hook_exit` = hook failure;
    `GOAL_MET` text counts for the first goal.
  - Gate lines: per agent decisions (`republish`/`llm`/`error`) and reasons; a gate line is a store
    visit unless reason `verification_turn` or decision `error`. Gate visits are added to the
    per-agent `store visits` (so the per-arm total includes them).
  - New section "Waiter and gate" (only when waiter or gate lines exist) with per-agent rows and a
    "Gate, all agents" bullet (only when gate decisions exist). The header names the AgentBoard mode
    (old runs without `ab_mode` read as `session`). The existing tables are unchanged.
  - Gate republishes are not scored; the report says so.
  - `waiter_section()` is split out of `report()` for the ruff statement limit.
- `examples/live_test/claude_code/README.md`: Modes table, waiter-mode file layout, how the waiter
  modes are counted, Files table, a waiter-mode run line, Dry run (zero spend) recipe, notes, and a
  Results placeholder for the orchestrator.
- `examples/live_test/tests/test_claude_code_report.py` (new, 22 tests): hand-built run folders for
  session (per-agent and per-arm numbers, stale and refused publishes), AgentBoard-only, solo-only
  with a false goal flagged (`t+100 s (FALSE)`), waiter-gate (wakes, verification wakes, hook
  failure from a run-level gate error, gate counts, store visits, the waiter's GOAL_MET text
  setting the first goal, detection delay), a parametrized rule for which gate lines are visits,
  and waiter-llm (no gate totals).

## Waiter fix round, applied

Orchestrator's message: the waiter gained `--min-lease-seconds` (default 0) and
`--kill-grace-seconds` (default 15); the pilot must pass `--min-lease-seconds 8
--kill-grace-seconds 5` in both waiter modes; the key must be at least 16 characters; new events
`exit`, `interrupted`, `warning` (`lease_too_short`, `no_lease`, and others), and `retry` cover more
cases; a skipped turn is not a wake.

- `run_pilot.sh` `start_waiter`: both flags added (one function serves both waiter modes). The
  waiter accepted them (dry run 6 exit 0).
- `key_file()`: keeps the regular-file, non-symlink and 0600 checks, and adds a length check: the
  file must hold at least 16 characters. The key is read into a local variable and never printed.
  The seed's keys are 55 characters.
- `report.py`:
  - A **wake** is a `your_turn` line, or an `interrupted` line that carries a `turn_kind` (a hook cut
    by a signal: it started, so it is a wake and a hook failure).
  - A `warning` with text `lease_too_short` or `no_lease` is a **skipped turn**: a new column, not a
    wake. (The waiter logs no `your_turn` line for it, so the old count was already right; the
    column makes it visible.)
  - `exit`, `retry`, `left`, a `warning` of another kind and an `interrupted` without a `turn_kind`
    are counted by name only. The "Gate, all agents" wakes figure now uses `Agent.wakes`.
  - The module docstring and the README describe the new rule.
- Tests: 23 pass (one new test, `test_skipped_turn_is_not_a_wake_and_a_cut_hook_is`, covering a
  `lease_too_short` warning, a `retry`, a cut hook, a signal with no turn, and an `exit`). The waiter
  table gained the skipped-turns column; its expected rows were updated.
- Dry run 6 (zero spend, `waiter-gate AB=2 SOLO=0 MINUTES=1`, run `20261014T030006Z`, in the scratch W): exit 0; waiter events `your_turn` (exit 0) and `exit` ("until-epoch reached") per
  agent; no warnings; both agents `llm no_latest`; the skipped-turns column is 0. Servers stopped;
  the originals restored (`pilot.db` 348160 bytes at 09:28, `agents.json` 6726 bytes at 09:17).

## Gate contract update (WP-D fix round), applied

Orchestrator's message: `--out-of-stock-value` is required; `--base-url` must be https, or http
only on loopback; `--key-file` must be a regular, non-symlink file owned by the user, mode 0600; new
gate reasons; a `warn` decision; the waiter fix round will add `--min-lease-seconds` and
`--kill-grace-seconds`.

- `--out-of-stock-value=false`: already in the gate wrapper. The current gate accepted it (dry
  run 5, no exit 64).
- `--base-url http://127.0.0.1:8794`: loopback http, allowed.
- `key_file()` (run_pilot.sh): removes any existing `key-<label>` first (so a leftover symlink is
  not followed), writes it with umask 077, `chmod 600`, and dies unless it is a non-empty regular
  file that is not a symlink. The gate accepted both key files.
- `report.py`:
  - `warn` (clock skew): a warning line, so not a turn, not a republish or llm decision and not a
    store visit. It has its own "gate warn" column.
  - A `republish` with reason `publish_failed` is a failed publish: its own "gate publish failed"
    column, and not in "gate republish" (`Agent.gate_republished`).
  - Store-visit rule: every gate line except `warn` and `error` (run-level), and except the reasons
    decided before the fetch: `verification_turn` and `bad_environment` (both are returned before
    `_regular_turn` fetches). `internal_error` can come from either side of the fetch, so it is
    counted (an upper bound). The other new reasons (`open_claim`, `stock_unknown`,
    `extract_timeout`, `already_published`, ...) are tolerated generically and count as visits.
  - The run-level `error` reasons are key problems (`no_key`, `bad_key_file`, `bad_key`).
    `bad_environment` is decision `llm`, so it is not a run-level error (my earlier fixture had it
    as `error`; corrected to `bad_key_file`).
  - The waiter's new `{"event":"exit"}` lines (written at the end) are tolerated: they count under
    `waiter_events["exit"]` and carry no `text`, so they do not touch GOAL_MET.
- Tests: 22 pass (the visit rule is parametrized over 14 gate lines; `publish_failed` and the
  successful republish are separate). The waiter-gate fixture now has a `warn` line and a
  `bad_key_file` error.
- README: the gate counting bullets are updated.
- Waiter flags `--min-lease-seconds 8 --kill-grace-seconds 5`: **not added** (per the instruction,
  waiting for the coordinator's signal that the waiter fix has landed).

Dry run 5 (zero spend, `waiter-gate AB=2 SOLO=0 MINUTES=1`, run `20261014T025002Z`): `browsers up:
2`, `started AgentBoard waiters (waiter-gate): 2`, no `error` or `warn` lines, no hook failures,
`ab-1` 2 llm (`no_latest`) and `ab-2` 1 llm, both fetched; the report's "gate publish failed" and
"gate warn" columns are 0. Servers stopped, the dry-run DB and secrets removed, the originals
restored (`pilot.db` 348160 bytes, 09:28; `agents.json` 6726 bytes, 09:17).

## Checks

- `bash -n examples/live_test/claude_code/run_pilot.sh`: ok, under GNU bash 3.2.57 (the `bash` on
  PATH here). `shellcheck` is not installed, so it was not run.
- `uv run --project examples/live_test ruff check examples/live_test/claude_code
  examples/live_test/tests/test_claude_code_report.py`: All checks passed.
- `ruff format --check` on report.py and the test file: formatted.
- `uv run --project examples/live_test mypy examples/live_test/claude_code/report.py`: no issues.
- `uv run --project examples/live_test pytest examples/live_test/tests/test_claude_code_report.py -q`:
  23 passed (after the waiter fix round); 22 after the gate contract update, 12 before it.
- Pre-flight refusals (no side effects): `AB_MODE=bogus .../run_pilot.sh` printed
  `run_pilot: AB_MODE must be session, waiter-llm or waiter-gate (got 'bogus')`, exit 1.
  `CLAUDE_BIN=/no/such/claude ...` printed `CLAUDE_BIN '/no/such/claude' not found`, exit 1.

## Dry runs (zero spend; the real `claude` was never run)

Setup: a fake `claude` at `$SCR/wpc/fake-claude` printed one init and one result line and logged
its argv and `AGENTBOARD_*` env to `$SCR/wpc/fake-claude.log`. `W` was a scratch dir
(`$SCR/wpc/w`) with a dummy `oauth.token`, so `~/agentboard-smoke` was not touched. The servers were
started as in the README (AgentBoard with `pilot30.env` on 8794, the store with
`--page-profile realistic --schedule schedule-pilot-10min.json` on 8100, fresh DB, no `agents.json`).
The existing `runs/pilot.db` and `.secrets/agents.json` were moved aside before the dry runs and
restored afterwards (same size and mtime).

1. `waiter-gate`, `AB=2 SOLO=0 MINUTES=1` (run `20261014T024027Z`). The tail:
   ```
   browsers up: 2
   store clock started; END 02:41:28 UTC
   started AgentBoard waiters (waiter-gate): 2
   launched independent agents: 0 (one check every 30s each)
   run finished: 02:41:34 UTC
   ... | ab-1 | 2 | 0 | ... | 2 | ... | - |  ab-2 | 1 | ...
   ## Waiter and gate
   | ab-1 | 2 | 0 | 0 | 0 | 2 | 0 | 2 | no_latest 2 |
   | ab-2 | 1 | 0 | 0 | 0 | 1 | 0 | 1 | no_latest 1 |
   - **Gate, all agents:** 0 republish and 3 llm decisions (0% answered without a model), 3 wakes, 3 page fetches by the gate.
   ```
   Also checked: the gate's `llm` decision with `no_latest` means it fetched and extracted the
   page (the price and stock regexes matched the realistic page). The turn ran from `$W/abt`, with
   the per-agent browse state and config, and the expected allowlist flags. The `AGENTBOARD_*`
   env reached the turn session with no API key variable (`api_key_vars_in_env: 0`). The key
   string was not found in any run file, hook, or log (grep). After the run, no waiter, gate,
   browse, or fake process was left.
2. `waiter-llm`, `AB=2 SOLO=0 MINUTES=1` (run `20261014T024234Z`): `started AgentBoard waiters
   (waiter-llm): 2`; ab-1 and ab-2 each show 1 wake and 1 session; no gate section, no store
   visits (the fake never browses). Report header: `AgentBoard mode waiter-llm`.
3. `session` (default), `AB=1 SOLO=1 MINUTES=1` (run `20261014T024358Z`): `launched AgentBoard
   agents: 1`, `launched independent agents: 1`; ab-1 1 session, solo-1 2 sessions; no waiter
   section; header `AgentBoard mode session`.

Dry-run bugs found and fixed: (a) `seq 1 0` gave two solo slots with `SOLO=0`, which also made
`$((i * EVERY / SOLO))` divide by zero (fixed with C-style loops); (b) `examples/waiter/gate_hook.py`
now requires `--out-of-stock-value` (WP-D changed the CLI while this ran; the first dry run exited
64 on every gate call), so the wrapper passes `--out-of-stock-value=false`, the value the store
uses. `GATE_HOOK.md` now documents the same migration.

## Incident (disclosed)

While checking the arg handling I ran `examples/live_test/claude_code/run_pilot.sh` once with no
environment overrides. That was a mistake: it would have used the real `claude` and
`~/agentboard-smoke`. It stopped in pre-flight at the `agents.json exists` check (the run-4 seed had
left one), before any run folder, `CLAUDE_CONFIG_DIR`, or launch. I checked: no new folder under
`~/agentboard-smoke/runs`, no file under `~/agentboard-smoke` modified in the last 15 minutes, the
token and `claude-home` untouched, and no `claude` process started by me.

## Cleanup

Servers stopped (ports 8794 and 8100 free). The dry-run DB and secrets were removed; the original
`runs/pilot.db` and `.secrets/agents.json` were restored. The dry-run folders stay under
`$SCR/wpc/w/runs/` (scratch, not in the repo).

## graphify

- `graphify query "run_pilot report.py claude_code" --budget 1500`: returned report and test nodes
  and the CLAUDE.md rules; the list was cut before the pilot scripts. Partly helpful.
- `graphify query "gate_hook record decision llm republish waiter log" --budget 800`: noisy.
  It matched an unrelated `record()` in a test and a stub `gate()`. Not helpful; I read the files.
- `graphify explain "report"`: ambiguous (three matches). Not used.
- `graphify query "waiter gate hook decision reasons store visit" --budget 600`: noisy (app.js
  and other unrelated nodes). Not helpful.
- Direct reads of `examples/waiter/*` and the pilot files were what I actually used. The Read
  hook suggested `graphify update`; I did not run it.

## gstack

No gstack skill covers writing this code, so none was invoked (the process rule in the
dispatch). The two failures in the dry run were explained by the run logs on the first look
(the `seq` behaviour and the gate's argparse error), so `/investigate` was not needed.

## Open issues for the orchestrator and the reviewer

1. **Gate republishes are not accuracy-scored.** The gate log holds decisions and reasons only, so
   `wrong readings` covers only the turn sessions' publishes and the independent checks. Scoring
   the gate would need the gate to log the published price and stock (no page text). That is a
   WP-D decision.
2. **Store visits count two reads per model turn** in `waiter-gate` (the gate's fetch and the
   session's own `goto`). The report follows the spec's rule; the write-up should say so if the
   comparison is per check.
3. **The pilot folder is untracked in git** (`?? examples/live_test/claude_code/`), so there is no
   git diff to review; read the files directly.
4. **Not run:** a real model turn, `shellcheck`, and the validation pilot (per the plan, after
   the user approves the spend). The `ab_turn` skill is untested against a model: its
   instructions are reasoned from the `ab` skill and the `publish_status` schema.
5. **Gate CLI drift.** The plan's WP-C text and the first version of `GATE_HOOK.md` omitted
   `--out-of-stock-value`. The wrapper and the doc now agree, but the plan should be updated.
6. **`--queue-id` not passed.** The waiters watch every queue of the agent's account, as the
   plan's CLI example does. Each pilot agent is in one product queue, so this is fine here.

## Fix round 1 (review)

Input: `docs/reviews/T226-WP-C-review.md` (Sonnet 5.5, APPROVE WITH FIXES) and the orchestrator's decisions
(P1-1 both ways; P2-1..P2-4; P3-1..P3-7). Files: `examples/live_test/claude_code/{run_pilot.sh, lib.sh (new),
report.py, README.md, skills/ab_turn/SKILL.md}`, `examples/live_test/tests/{test_claude_code_report.py,
test_claude_code_contract.py (new)}`. No root test was needed: the live-test project imports `examples.waiter`
(httpx 0.28.1). Nothing in `examples/waiter/`, `src/` or `tests/` was edited. No git state changed.

**Status per item**

- **P1-1 (a) gate scoring.** Done. `report.py` reads the optional `price`/`in_stock` of `unchanged` republish
  lines and scores them against `store_state` at `ts`. Section "Gate republishes against the store" (scored,
  wrong, unscored). An older line without values is unscored. Tests: contract (2 scored, 1 wrong at +250).
- **P1-1 (b) server record.** Done. `run_pilot.sh` `save_status_history` reads every page of the queue
  (`GET /v1/queues/<id>/status?limit=100`, following `next_cursor`), with the key in a 0600 header file, never
  in argv. Saved to `$RUN/status-history.json`. `report.py` section "Published statuses (the server's record)":
  per publisher arm, statuses, wrong (at `observed_at`), `decided_by` (quorum / attestation / inheritance /
  undecided), `corroborated_by` links, no price. Label `wrong readings (model)` in the waiter modes.
  Correction to the review: `limit=500` is rejected (`MAX_PAGE_LIMIT = 100`, `api/operations.py:112`), so
  100 per page with the cursor. The record is saved in every mode (session too).
- **P2-1 pre-flight.** Done: `.venv/bin/python -c 'import httpx, examples.waiter.waiter, examples.waiter.gate_hook'`.
  Waiters: `sleep 3`, then `kill -0` on each (`$RUN/waiters` holds `label pid`); a dead one prints the end of
  its `.err` and dies (the EXIT trap stops the rest). Not exercised end to end (no safe way to kill a waiter
  at startup here); bash 3.2 check: a reaped child reports dead to `kill -0`.
  `report.py`: warning line when AgentBoard logs < `meta.ab`; waiter table columns `waiter errors`, `exits`,
  `interrupted lines`.
- **P2-2 skill and README.** Done. Skill: "about 30 seconds: no extra checks"; the server time and lease time
  are not `observed_at`; `NOT_PUBLISHED page_error` / `NOT_PUBLISHED price_not_found` branch. README: a
  `publishes (err)` above 0 in a waiter mode usually means a turn overran the lease.
- **P2-3 README in-session advice.** Done with the reviewer's text.
- **P2-4 tests.**
  (1) Contract: `gate_hook.record` for every reason of GATE_HOOK.md's decision table (21 lines, the
  documented-reason check against the doc), and the real `Waiter` (stub `httpx.MockTransport`) writing
  `your_turn`, `warning lease_too_short`, `goal_met`, `exit`; both fed into `report.py`.
  (2) Wiring: `lib.sh` generators run in a scratch folder with the constants read from `run_pilot.sh`: key file
  0600 regular (a leftover symlink replaced, its target untouched), a 16-character minimum (refused without
  printing the key), programs 0700, the key in no program, the gate arguments parsed with
  `gate_hook.parse_arguments`, both regexes extracting the three schedule states from `PageBuilder(profile=
  "realistic")`, the turn program's stream (blank line first, one allowed tool, the denied list), the skill
  placeholders filled, the waiter's flags in `--help`.
  (3) Killed session: `est` cost and the session count (the fitted rates are exact in the fixture).
  (4) CLI path (`python -I report.py`), unknown `ab_mode` (named, not guessed).
- **P3-1** blank line before claude in the turn program (wiring test checks it). **P3-2** `GOAL_MET` price
  group `(\S+)` (test: a `-` price still sets the first goal). **P3-3** both `republish/(republish+llm)` and
  `republished/wakes` in the gate bullet. **P3-4** turn allowlist `mcp__agentboard__publish_status` only (the
  session arm keeps `mcp__agentboard`; wiring test asserts it). **P3-5** skill: example price "12.34", "send only
  these fields", `@PLATFORM@` and `@CURRENCY@` filled by `install_skill` from the variables the gate gets.
  **P3-6** all key files and programs built before any waiter starts; `trap cleanup EXIT`, `trap ... INT`/`TERM`
  (run once; the normal end calls it after the status history is saved); `CLAUDE_PATH` absolute (`abs_path`);
  `.venv/bin/python -I` for the report. Also new: the cleanup removes `$W/mcp-*.json` too (each holds its
  member's key in its headers; found in dry run 7). **P3-7** the four comparability notes in the README.

**Commands and counts**

- `bash -n examples/live_test/claude_code/run_pilot.sh` and `lib.sh`: ok (GNU bash 3.2.57).
- `uv run --project examples/live_test ruff check examples/live_test/claude_code examples/live_test/tests/test_claude_code_report.py examples/live_test/tests/test_claude_code_contract.py`: All checks passed.
- `ruff format --check` (report.py and both test files): 3 files already formatted.
- `uv run --project examples/live_test mypy examples/live_test/claude_code/report.py`: no issues.
- `pytest examples/live_test/tests/test_claude_code_report.py`: 31 passed (was 23; +8 new).
- `pytest examples/live_test/tests/test_claude_code_contract.py`: 9 passed (new).
- `pytest examples/live_test/tests` (whole live-test project): 458 passed, 1 unrelated warning (starlette).
- Baseline regression (`report.py` on `~/agentboard-smoke/runs/20261014T011656Z` vs the committed
  `summary.md`): identical except line 3 (the mode sentence), 2 changed lines.

**Dry runs (zero spend; the real `claude` never run; scratch work dirs; real AgentBoard and store on fresh DBs)**

- Run 7, `AB_MODE=waiter-gate AB=2 SOLO=0 MINUTES=1` with a fake that POSTs one status (89.99, in stock) through
  REST: exit 0. Both waiters alive after 3 s. `ab-1`: `llm no_latest` (first turn), `ab-2`: `republish unchanged`
  with `price`/`in_stock` (1 scored, 0 wrong). `status-history.json`: 2 items (`ab-1` publish, `ab-2` gate
  republish). Afterwards: no key-*, no mcp-*, no `.status-*`, no waiter/gate/browse/fake process.
- Run 8, the same with `TERM` after 25 s: the run exits, waiters and browsers stopped, key and MCP files removed,
  the waiter logged its own `interrupted SIGTERM` line (not a wake).
- Run 9, `AB=1 SOLO=1 MINUTES=1` (default `session`): exit 0, both arms launched; the fake cannot publish in
  session mode (no `AGENTBOARD_QUEUE_ID` in that arm's environment), so the record is empty and the section says so.
- Restored: both servers stopped (8794, 8100 free); the dry-run DB and secrets removed; the original
  `runs/pilot.db` (348160 bytes, 09:28) and `.secrets/agents.json` (6726 bytes, 09:17) back in place.

**Open after this round**

- The dead-waiter branch (P2-1) is only reasoned and checked in bash, not run end to end.
- `ts` in a gate line is the gate's clock at publish, a few seconds after the reading. The server record uses
  `observed_at`, so it is the figure to compare across arms.
- The turn's allowlist (publish only) must be checked by the canary: the deferred MCP tool may need `ToolSearch`.
- The graph is stale for `examples/live_test/claude_code` and the new files; `graphify update` was not run.

## Fix round 2 (re-review 1)

Input: `docs/reviews/T226-WP-C-review.md`, section "Re-review 1" (APPROVE with P3 findings N1-N5). Applied N1, N2,
N4, N5. N3 deferred as the orchestrator instructed (not done; see below). Files: `examples/live_test/claude_code/{
run_pilot.sh, lib.sh, report.py, README.md}`, `examples/live_test/tests/{test_claude_code_report.py,
test_claude_code_contract.py}`. Nothing in `examples/waiter/`, `src/` or `tests/` was edited. No git state changed.

**Per item**

- **N1 (history step cannot end the run; header and temp files).** Done.
  - `run_pilot.sh`: the final call is `save_status_history || echo "status history: failed" >> "$RUN/events.log"`,
    so a failed fetch cannot stop the report.
  - Inside `save_status_history` the checks are explicit (`set -e` is off inside a `||` call): every reply must
    be a JSON object with an `items` array (`jq -e`), else the fetch stops with no file; the history is written to
    `$tmp/history.json` and moved into place only when complete; the header file is removed right after the last
    request.
  - `report.py` (`warnings_for`): a missing `status-history.json` in a run with `ab_mode` in its meta prints
    "> WARNING: no `status-history.json`: the server's record was not saved (see `events.log` ...)". The session
    baseline has no `ab_mode` key, so it stays unflagged (test `test_a_run_from_before_the_record_is_not_flagged`).
    An invalid file keeps its "is not readable" warning.
  - Tests: `test_a_pilot_run_without_the_record_says_so`, `test_a_run_from_before_the_record_is_not_flagged`.
- **N2 (contract test allowlist).** Done. The two override pairs (`TURN_ALLOW=`, `DENY=`, two each) were deleted from
  `test_claude_code_contract.py`. The allowlist assertions now run against the arrays copied from `run_pilot.sh`.
  All 9 contract tests still pass (the real arrays have the asserted shape: 4 entries, no bare `mcp__agentboard`).
- **N4 (undecided breakdown).** Done. `report.py` `history_section`: a second table "Consensus state of the same
  statuses" with columns `corroborated, pending, debated, rejected, expired, no_validators, unknown` per publisher
  arm (the six `ConsensusState` values in `models/enums.py`). Test: `test_the_servers_record_is_scored_by_arm_and_split_
  by_decision_source` (fixture items now carry `consensus.state`; one item has none, to cover `unknown`).
- **N5 (exact paths, not a glob).** Done.
  - `lib.sh`: `secret_file <path>` appends the path to `$RUN/secret-files`; `key_file` records `$W/key-<agent>` before
    writing it.
  - `run_pilot.sh`: `$RUN/secret-files` is created with the run folder; each `$W/mcp-<agent>.json` is recorded before
    it is written; the status fetch records its header file and temp folder.
  - `cleanup` calls `remove_secret_files`, which removes exactly the recorded paths (`rm -rf -- "$f"`, empty lines
    skipped). The glob `rm -f "$W"/key-* "$W"/mcp-*.json` is gone.
  - README "Cleanup" bullet: the key files, the MCP configs, the header file and temp folder, the manifest, no glob;
    plus the observation that `kill <pid>` of `run_pilot.sh` alone is handled only when its foreground command
    returns (Ctrl-C and TERM to the group act at once).

**N3 (deferred, not done):** the run-level shell (`cleanup`, `stop_processes`, the liveness check,
`save_status_history`) still lives in `run_pilot.sh`, which the tests cannot source; the server-record fixtures are
still hand-built (`history_item`). `agentboard` is not importable in the live-test project. Both are for a later
round: move the run-level functions into `lib.sh` with a trap harness and a stub-server pagination test, and pin
the `StatusOut`/`ConsensusOut` field names with a root-level test against `agentboard.api.schemas`.

**Commands and counts**

- `bash -n examples/live_test/claude_code/run_pilot.sh`: ok. `bash -n examples/live_test/claude_code/lib.sh`: ok.
- `uv run --project examples/live_test ruff check examples/live_test/claude_code examples/live_test/tests/test_claude_code_report.py examples/live_test/tests/test_claude_code_contract.py`: All checks passed.
- `uv run --project examples/live_test ruff format --check` on `report.py` and both test files: 3 files already formatted.
- `uv run --project examples/live_test mypy examples/live_test/claude_code/report.py`: no issues in 1 source file.
- `uv run --project examples/live_test pytest -q examples/live_test/tests/test_claude_code_report.py examples/live_test/tests/test_claude_code_contract.py`: 42 passed (33 report, 9 contract; was 40).
- `uv run --project examples/live_test pytest -q examples/live_test/tests` (whole project): 460 passed, 1 unrelated warning.
- Session baseline: `.venv/bin/python -I examples/live_test/claude_code/report.py ~/agentboard-smoke/runs/20261014T011656Z` vs the committed `summary.md`: 2 changed lines, both line 3 (the mode sentence).

**Dry run 10 (zero spend; real AgentBoard and store on a fresh DB; fake that POSTs one status):**
`CLAUDE_BIN=<fake> AB_MODE=waiter-gate AB=1 SOLO=0 MINUTES=1 W=<scratch>`. Exit 0.
- The manifest listed exactly 4 paths: `mcp-ab-1.json`, `key-ab-1`, `.status-headers`, `.status.<random>`.
- Decoys planted in W (`key-keepme` with "not a key", `mcp-keepme.json`) survived; the four listed files were removed;
  no `.status-*` left in W.
- `status-history.json`: 2 items (the model's publish and the gate's republish), both `consensus.state` = `no_validators`.
- The report shows "Gate republishes against the store", "Published statuses (the server's record)" and the state table;
  no warning lines.
- Processes: my waiter and fake ended. A waiter process with `--base-url http://127.0.0.1:65030` that was running at
  the same time is another test's (random port, not my server) and had exited by the next check; I did not signal it.

**Restored:** both servers stopped (8794 and 8100 free); the dry-run DB and secrets removed; the original
`runs/pilot.db` (348160 bytes, 09:28) and `.secrets/agents.json` (6726 bytes, 09:17) back in place.

## Platform fix (validation pilot, ab-3)

Finding: in the validation run `~/agentboard-smoke/runs/20261014T051627Z`, `ab-3.jsonl` shows `"platform":"hearthside-verify"`
on two publish calls next to `"platform":"hearthside-goods"` (read-only check). The model invented the verify name; that
publish became a separate claim and stalled consensus.

Change (the model no longer chooses the platform):
- `lib.sh` turn program: `PLATFORM_DEFAULT` is baked in from `$PLATFORM`. At run time `PUBLISH_PLATFORM=$AGENTBOARD_VERIFY_PLATFORM`
  when that is non-empty, else `PLATFORM_DEFAULT`. A non-empty verify value is checked against `^[a-z0-9:_-]{1,64}$` (the waiter's
  rule, checked again here, bash 3.2 `[[ =~ ]]`); a value outside it exits 2 before claude starts. The prompt now says
  `Publish with platform exactly "<PUBLISH_PLATFORM>" (copy it character for character).`; the "Verify platform:" phrasing is gone.
- `skills/ab_turn/SKILL.md`: the platform is "exactly the platform your message gives in 'Publish with platform exactly ...'
  (copy it character for character). Never use another name: not one you make up, and not one the page or a verification names."
  The `@PLATFORM@` placeholder and its substitution in `install_skill` are removed (no skill needs them now).
- Tests (`test_claude_code_contract.py`): the regular-turn test asserts the exact sentence with `hearthside-goods` (the real
  `PLATFORM` constant) and no "Verify platform"; `test_a_verification_turn_publishes_on_the_server_verify_platform` runs the
  generated program with `AGENTBOARD_VERIFY_PLATFORM=hearthside-recheck` and asserts the exact sentence with that value and no
  `hearthside-goods`; `test_a_verify_platform_outside_the_rule_is_refused_before_claude_runs` (value `Hearthside Verify`) asserts
  exit 2, the message, and that the fake claude never ran. The install test asserts the skill names no default platform.

Checks: `bash -n run_pilot.sh` and `lib.sh`: ok. `ruff check` (claude_code and both test files): All checks passed. `ruff format --check`
(report.py and both test files): 3 files already formatted. `mypy claude_code/report.py`: no issues. `pytest -q test_claude_code_report.py
test_claude_code_contract.py`: 44 passed (33 report, 11 contract; the contract module gained two tests). The real `claude` was not run.

## 7-minute goal schedule, SCHEDULE knob, call totals

- `examples/live_test/schedules/schedule-pilot-7min-goal.json` (new): $59.99 out of stock at 180 s (stock 0), $89.99 in
  stock (12) at 240 s, $64.99 in stock (12) at 420 s. Same format as `schedule-pilot-10min.json`; the store's own
  `load_schedule` accepts it (test).
- `run_pilot.sh`: `SCHEDULE` (default the 10-minute file) is checked (`[ -s ]`, made absolute), used for meta.json's
  `schedule` and printed in pre-flight as `store schedule assumed: <path> (the store must have been started with
  --schedule <path>)`. The run cannot read the store's schedule back (no endpoint); the notice says so.
  The report step is `report.py "$RUN" --call-totals "$RUN/call-totals.json"`.
- `report.py`: a "Call totals" section per arm (agents; model calls; tool calls; MCP tool calls = `mcp__agentboard__`;
  browser calls = gstack `goto` and `text`; other tool calls; per-agent model, tool, MCP and browser averages). The same
  numbers as JSON with `--call-totals FILE` (`{"arms": {arm: {agents, totals, per_agent}}}`). Checked against the baseline
  run: AgentBoard 288 tool calls = wait 122 + date 69 + goto 25 + text 24 + whoami 21 + publish 17 + ToolSearch 10 (MCP 160,
  browser 49, other 79); independent 507 = date 169 + goto 169 + text 169 (browser 338, other 169).
  The baseline's committed `summary.md` now differs by line 3 and the new section (both expected).
- Tests: `test_call_totals_count_each_kind_per_arm_and_write_the_json` (report, CLI with `--call-totals`);
  `test_the_7min_goal_schedule_loads_in_the_store_and_puts_the_goal_at_420_seconds` (contract).
- Dry run 11 (`waiter-llm AB=1 SOLO=1 MINUTES=1 SCHEDULE=...7min-goal.json`, fake publisher): exit 0; the schedule in
  meta.json is 180/240/420; `call-totals.json` and the section were written; no process left. The totals are 0 because
  the fake emits no assistant messages.
- Note on the store state: `runs/pilot.db` and `.secrets/agents.json` were already absent when this task started (their
  directories changed at 13:27, after my last restore in fix round 2; my backup folders were empty). I did not delete
  anything that existed. My dry run created them and I removed them again, so they are absent as before.

Checks: `bash -n run_pilot.sh`: ok. ruff check (claude_code and both test files): All checks passed. ruff format --check (3
files): already formatted. mypy `claude_code/report.py`: no issues. `pytest -q test_claude_code_report.py
test_claude_code_contract.py`: 46 passed (34 report, 12 contract).

## Gate removal (user decision 2026-10-14)

User rule: agents read the page with the gstack browser and run the model on every turn; no script reads the page.
Authorised beyond my WP-C ownership for this removal only.

- Deleted: `examples/waiter/gate_hook.py`, `examples/waiter/GATE_HOOK.md`, `tests/test_waiter_gate.py`.
- `examples/waiter/README.md`: the GATE_HOOK.md link line removed. `waiter.py` not changed.
- `run_pilot.sh`: `AB_MODE` accepts `session|waiter-llm` only; the gate's regex constants, the gate program call, the
  gate pre-flight import and the `waiter-gate` branches removed. New pre-flight: the `SCHEDULE` file must be a JSON list of
  entries with `at_seconds` and `slug` (the exact jq line runs in the contract test, four cases).
- `lib.sh`: `gate_wrapper` removed; PRICE_RE/STOCK_RE gone from the header comment; comments updated.
- `report.py`: gate parsing (`_record_gate`, `_gate_reading`, the `gate` line branch), the gate columns and totals in the
  waiter table, and the "Gate republishes against the store" section removed. The waiter table is now "## Waiter" (agent,
  wakes, verification wakes, hook failures, skipped turns, waiter errors, exits, interrupted lines). Call totals, the
  server record (with its consensus-state table) and the warnings are kept. Old logs with `gate` lines are read without
  error (those lines are ignored); an old `waiter-gate` meta is named "unknown mode".
- Tests: report file 19 tests (the 14 gate visit cases and the failed-republish test removed; the waiter tests now use
  waiter-llm fixtures `ab1_waiter`/`ab2_waiter`). Contract file 11 tests (the gate document test and the gate program test
  removed; the schedule pre-flight test added; the waiter producer, key, turn-program, platform, skill, flags and 7-minute
  schedule tests kept).
- README: waiter-gate removed from the modes table and text; the Results table keeps session, waiter-llm and independent,
  with the one-line note on the removed experiment; the 7-minute run added (AgentBoard $0.240/agent, 72 model calls,
  70 tool calls (14 MCP, 28 browser), 14 page fetches; independent $1.217/agent, 489 model calls, 421 tool calls, 140 page
  fetches). Each number was checked against `docs/live-test/runs/20261014T101935Z-7min-goal/summary.md` and
  `call-totals.json` before it was written; $0.094/agent checked against `docs/live-test/runs/20261014-T226-validation/`.
- `docs/PLAN_T226_member_cost.md`: section 7 "Decision: gate removed (2026-10-14)" added. Sections 2 (WP-D), 5 and 6 are
  the history and are unchanged.
- `agent-logs/tasks.md`: the T-226 row appended with the removal.

Grep for remaining references (outside `docs/reviews/`, `docs/live-test/runs/`, `agent-logs/coder-t226-wp-d.md`,
`graphify-out/`), after the cleanup:
- `docs/PLAN_T226_member_cost.md`: the WP-D design and the validation history (lines 98-104, 142-143, 182-192): kept as the
  record; section 7 says the gate is removed.
- `agent-logs/coder-t226-wp-a.md` (2 lines) and `agent-logs/coder-t226-wp-c.md` (earlier sections, which describe the work
  as it was done): historical logs, kept. This note and the tasks row say what changed.
- `agent-logs/tasks.md` T-226 row: the row's original text, plus the removal appended.
- `examples/waiter/waiter.py:105,717`: `PRICE_RE` is the waiter's own price-format check, not the gate's (a false positive
  of the grep).
- Nothing operational remains: no code, test, runbook or README refers to the gate, except the two README lines that
  say it was removed.
- `graphify-out/` (generated graph) was not edited; it still lists the removed files until the graph is rebuilt.

Checks (after the removal):
- `uv run pytest -q tests/test_waiter.py tests/test_platform_hint.py`: 98 passed.
- `uv run mypy examples/waiter`: no issues in 3 source files.
- `uv run ruff check .`: All checks passed.
- `uv run ruff format --check .`: 234 files already formatted.
- `bash -n` on `run_pilot.sh` and `lib.sh`: ok.
- Live-test project: `ruff check examples/live_test`: All checks passed; `ruff format --check examples/live_test`: 43 files
  already formatted; `mypy examples/live_test/claude_code/report.py`: no issues; `pytest -q examples/live_test/tests`:
  448 passed, 1 warning (starlette).
- Dry run 12 (`waiter-llm AB=1 SOLO=0 MINUTES=1`, fake publisher, real servers on fresh state): exit 0; the schedule
  notice printed; the report with call totals, the waiter table and the server record; nothing left running; the dry-run
  DB and secrets removed (the state at the start: `pilot.db` and `agents.json` absent, `operator.token` present).

## Gate-removal review round (APPROVE items)

- P3-1: `examples/waiter/__init__.py` docstring now `"""Reference member-side tool: the long-poll waiter (T-226)."""`.
- P3-2: `docs/PLAN_T226_member_cost.md` marks "(REMOVED 2026-10-14, see section 7)" on the status line, the 1b row, the
  WP-D heading and the section 5 row D. `examples/waiter/README.md` pointer: "(the gate figures there are history; the
  gate was removed)".
- P3-3: two report tests. An old `waiter-gate` run (meta and `{"type":"gate"}` lines) loads without error: named as an
  unknown mode, gate lines ignored, one wake and one store visit from the waiter and session lines. A message id repeated
  across two stream events is one model call, with both tool uses counted (tool 2, MCP 1, browser 1).
- P3-4 (flaky `tests/test_waiter.py::test_a_forking_hook_is_swept_so_no_child_survives_its_kill`): reproduced under full CPU
  load (2 failures in 25 runs; then 1 in 6). The failure is a real bug in `examples/waiter/waiter.py`, not a test race:
  `os.killpg` raised `PermissionError: [Errno 1] Operation not permitted` (EPERM) from `_sweep_group`. At the moment of the
  EPERM the group had no members left (`ps -g` empty), so the kernel refuses a signal while the group tears down. The
  `PermissionError` escaped `run_program`, which `_exec` reports as "hook could not be started" (exit 127), and the sweep
  was abandoned. Fix (waiter.py, two places): `_kill_group` and `_sweep_group` treat EPERM as transient (the bounded sweep
  retries; a group that stays unsignalable is still bounded by `GROUP_SWEEP_SECONDS`). Not reproduced in isolation (the
  probe got ESRCH); reproduced only under load.
- Test side: `_group_gone` keeps polling through a transient EPERM (still bounded at 10 s). The child check is one bounded
  wait over all recorded pids (`_all_children_gone`, 10 s), with one `ps -o pid=,stat=` call per poll; a zombie has exited
  and does not count. A failure lists the pids still running and their state. No assertion was weakened: a group or child
  that stays alive still fails.
- Verification: the forking test 60 of 60 under full CPU load (was 2 of 25 and 1 of 6 before); `run_program` 200 of 200
  under load with no exception (the capture script raised within 2 tries before the fix); `tests/test_waiter.py` 83 passed
  three times in a row, and once concurrently with `uv run --project examples/live_test pytest -q examples/live_test/tests`
  (450 passed).
- Checks: `uv run ruff check .`: All checks passed. `uv run ruff format --check .`: 234 files already formatted.
  `uv run mypy examples/waiter`: no issues in 3 source files. live-test `ruff check` (claude_code and the two test files):
  All checks passed; `ruff format --check` on the two test files: 2 files already formatted; mypy `report.py`: no issues.
  `pytest -q` on `test_claude_code_report.py` and `test_claude_code_contract.py`: 32 passed (21 report, 11 contract).

## EPERM sweep fix: review P2 changes (T226-WP-A review "EPERM sweep fix")

1. `_kill_group(process)` now takes the `Process`. `killpg` on the live leader; on `PermissionError` the leader is killed
   with `process.kill()` (a `ProcessLookupError` from it is suppressed; a `PermissionError` propagates, loudly). Both the
   timeout path and the cancel path use it, so `kill_after` is always enforced. The cancel path's sweep runs in an inner
   `finally`, so a propagated error does not skip it. `_sweep_group` still treats EPERM as transient (zombie-only group).
2. `_sweep_group` remembers whether a round got ESRCH. If the loop ends without it, one warning line goes to stderr with
   `stderr_sink(_note(...))`: "hook process group could not be swept within 2 s; a child may remain".
3. Tests added to `tests/test_waiter.py`:
   (a) `test_transient_eperm_from_the_group_kill_is_retried_and_the_exit_code_comes_back`: `os.killpg` raises EPERM for its
   first three calls, then delegates; the hook's exit code (3) comes back; the group (a background child included) ends empty.
   (b) `test_a_permanent_eperm_ends_the_sweep_in_bounded_time_with_one_warning`: permanent EPERM; the sweep ends within
   `GROUP_SWEEP_SECONDS` (+5 s margin) and exactly one warning line is written (captured stderr).
   (c) `test_a_timed_out_hook_is_killed_by_the_leader_when_the_group_kill_gives_eperm`: EPERM forced on the timeout path; the
   leader is killed by `Process.kill` (recorded) within `kill_after` + 1.5 s, and the exit is -SIGKILL.
   The forking test's child and group waits are the bounded ones from the previous round (unchanged).

Verification:
- `uv run pytest -q tests/test_waiter.py`: 86 passed in each of three serial runs (21.5, 21.3, 21.3 s), and once while
  `uv run --project examples/live_test pytest -q examples/live_test/tests` ran in the background (86 passed; the live-test
  suite 450 passed).
- Forking test under full CPU load after this change: 30 of 30 passed.
- `uv run mypy examples/waiter`: no issues in 3 source files.
- `uv run ruff check examples/waiter tests/test_waiter.py`: All checks passed.
- `uv run ruff format --check examples/waiter tests/test_waiter.py`: 4 files already formatted.

# T-226 WP-C review: pilot waiter modes (`examples/live_test/claude_code/`)

Reviewer: Sonnet 5.5 (code review, measurement validity). Implementer: Haiku 5.5. Date: 2026-10-14.
Scope: `examples/live_test/claude_code/{run_pilot.sh, report.py, README.md, skills/ab_turn/SKILL.md}` and
`examples/live_test/tests/test_claude_code_report.py` (all untracked, so there is no git diff: read directly).
Spec: `docs/PLAN_T226_member_cost.md` section "WP-C" and 0.5. Sibling files read for contract checks:
`examples/waiter/{waiter.py,gate_hook.py,GATE_HOOK.md,README.md}`, `docs/reviews/T226-WP-{A,D}-review.md`.
Nothing in the repo was edited, committed, pushed, stashed or reset. Experiments ran in the session scratchpad,
outside the repo. `~/agentboard-smoke`, `runs/pilot.db` and `.secrets/agents.json` were only read (the baseline
run folder `~/agentboard-smoke/runs/20261014T011656Z/`, and key *lengths*, never key values). The real `claude`
was never run; `run_pilot.sh` was not run.

Snapshot note: these files were edited in parallel while I reviewed (the waiter gained its flags at 10:56;
`report.py`, `run_pilot.sh` and the tests changed at 10:59). Findings below are checked against the state at
11:01 (`run_pilot.sh` 10:59:17, `report.py` 10:59:08, test file 10:59:41, README 11:01:36, SKILL 10:33:29). Items that
those parallel edits already fixed are listed under "Already fixed while I reviewed".

## Verdict: APPROVE WITH FIXES

No P0. The plumbing is sound and the session-mode default is unchanged (proved by re-running the new
`report.py` on the baseline logs, below). The three modes measure what the README says, with one real exception:
in `waiter-gate` most publishes are made by the gate, and the report cannot score them (P1-1). Four P2 items
(a dead waiter is invisible, one-turn latency is unmeasured, the in-session advice is wrong, no producer/consumer
contract test) should be closed before the validation pilot spends quota. The rest is P3.

Evidence kinds: **run** (executed here), **static** (read, not executed), **experiment** (scratchpad replica
of the real code path).

## Findings, most severe first

### P1-1. Gate republishes are not accuracy-scored, and the corroboration path is not counted
`report.py:327-` (`readings`, built only from model `publish_status` tool calls and `CHECK` lines),
`report.py:358` (column `wrong readings`), `report.py:420-` (the "not scored" footnote), README "Gate republishes
are not scored". **static + run.**

In `waiter-gate` a healthy run has most publishes made by the gate (everything that is "unchanged"). The
`wrong readings` column in the per-agent table covers only the model's minority, so it will read near 0 whatever
the gate does. The gate is the one component that can publish a wrong value without a model (a regex that matches
a decoy; the stock label mapping), so this is the figure a reader will want. The caveat exists, but only as a
footnote under the waiter table; the per-agent column carries no mark.

WP-D F4 also asked WP-C to count how claims were corroborated (`inheritance` / `attestation` / `quorum`) so that
"one model call per change" is measured, not asserted. Not done, and not in the WP-C spec.

Fix (WP-C only, one change covers both): at the end of `run_pilot.sh`, fetch the server's own record and save it as
`$RUN/status-history.json`: `GET $BASE/v1/queues/<queue_id>/status?limit=500` with one member's key (queue id is on
every `{"type":"waiter"}` line; pass the key with `curl -H @file` from a 0600 file so it is never in argv). Each
item is a `StatusOut` (`api/schemas.py:336-352`): `price`, `in_stock`, `observed_at`, `corroborated_by`,
`publisher`. `report.py` then (a) scores every publish, model or gate, against `store_state`, and (b) prints counts
of `corroborated_by` per value. Smaller alternative: have the gate add `price` and `in_stock` (validated decimal and
boolean, not page text) to its `republish` line (WP-D change) and score those with the line's `ts`.
Until then, label the column `wrong readings (model publishes only)` in `waiter-*` runs, and do not claim equal
accuracy from this report.

### P2-1. A dead waiter or gate is invisible; the run only fails after 12 minutes
`run_pilot.sh:48-49` (only `-x .venv/bin/python`), `:221-236` (start loop), `:277-286` (pids watched only for
liveness). **static + experiment.**

Waiter and gate import `httpx` from the root venv. A stale `.venv`, a bad `--key-file` (exit 64), a 401 (exit 2) or a
crash leaves the process dead within a second, with the reason only in `<agent>.err`. `run_pilot.sh` never reads the
exit code (`$!` is not waited on), the seed has already created the accounts, and the report would show an agent with
zero wakes, or no row at all if the waiter died before it created its log (`report.py:433-`, `AGENT_LOG` glob: an
absent file is an absent agent, `meta.ab` is never compared with the number of logs).

Fix: (1) pre-flight: `"$REPO/.venv/bin/python" -c 'import httpx, examples.waiter.waiter, examples.waiter.gate_hook'`
(I ran it: passes, httpx 0.27.2). (2) After the start loop, `sleep 3` and `kill -0` every waiter pid; on a dead one
print its `.err` and `die` (stop the others first, see P3-6). (3) `report.py`: warn when the AgentBoard log count is
below `meta["ab"]`, and show the waiter's own lines that the new WP-A waiter now writes (`error`, `exit`,
`interrupted`) in the waiter table, not only `your_turn`; `waiter_events` already holds them, they are just not
printed.

### P2-2. One turn inside a 30 s lease is plausible but unmeasured; the skill gives the model no help with speed or failure
`skills/ab_turn/SKILL.md:19-31`, `run_pilot.sh:163-167` (`--max-turns 12`), `pilot30.env` (lease 30 s). **static + run (baseline latencies).**

A late publish is `lease_expired`, a miss, and in the waiter modes it would turn a cost measurement into a failure
measurement. Evidence from the baseline: the 169 fresh `claude -p` check sessions of the independent arm (date,
goto, text, final: four model calls, up to ten agents running at once) took p50 8.9 s, p90 11.6 s, max 20.6 s
(`duration_ms` in `~/agentboard-smoke/runs/20261014T011656Z/solo-*.jsonl`). A turn session adds the MCP publish call
and, because the baseline shows `ToolSearch` once per session (summary: `ToolSearch 10`), probably a ToolSearch call:
expect p50 about 13 s and p90 about 17-20 s, one session at a time. That fits, but with little headroom at the tail
and the plan has no measurement of it.

Fix: (1) run one real canary turn (a few cents) before the validation pilot and read `duration_ms`, `num_turns` and
whether `ToolSearch` appears; the plan already budgets a canary for `MCP_TOOL_TIMEOUT`. (2) Skill: add the line the
session skill had, "You have about 30 seconds: no extra checks"; one failure branch ("if the page does not load,
print `NOT_PUBLISHED page_error` and stop"); and say that the server time and lease time in the message are not
`observed_at`. (3) In the report README note that `publishes (err)` above 0 in a waiter mode usually means a turn
overran the lease (`lease_expired` / `not_your_turn`).

### P2-3. README advice for in-session members (#3) is wrong
README "Notes", last bullet (lines 180-182). **static.**

The plan (item 3) says `server_time` is already in every wait result, and it is: `WaitOut.server_time`
(`api/watch_schemas.py:60`), `lease_expires_at` is on each entry. The README says "Returning `server_time` and
`seconds_left` in the wait result would remove that arithmetic", which reads as if it were missing, and gives no
advice, although the WP-C spec asks for "the `server_time` advice for in-session members". Fix: replace with the
advice: "an in-session member should size its next `wait_for_change` from `server_time` and `lease_expires_at` in
the previous result instead of calling `date` (one model call saved per wake). `observed_at` must still come from a
clock read at the time of the reading: `server_time` is the time of the reply, not of the reading."

### P2-4. The report's input contract is only tested against hand-written fixtures, and the shell wiring has no test
`examples/live_test/tests/test_claude_code_report.py` (fixtures `gate()`, `waiter()`, `your_turn()`, lines 150-165).
**static + experiment.**

The producer lines kept changing during this WP (`publish_failed`, `warn clock_skew`, `bad_environment`,
`lease_too_short`, `interrupted`, `exit`); each time the fixtures had to be edited by hand to follow. Nothing fails
when a producer renames a field. Missing, in priority order:
1. A contract test that produces lines with the real code and feeds them to `report.py`: call
   `examples.waiter.gate_hook.record(path, when, qid, decision, reason)` for each row of the decision table in
   `GATE_HOOK.md`, and drive `examples.waiter.waiter.Waiter._record` (or the real waiter against the existing
   in-process app) for `your_turn`, `warning`, `goal_met`, `exit`; assert wakes, skips and visit counts.
2. A wiring test of `run_pilot.sh`'s generated programs. I did this by hand (see Commands): extract
   `key_file`/`turn_wrapper`/`gate_wrapper`, run them in a temp dir with a fake `agents.json`, then assert key file
   mode 0600 and regular, programs 0700, no key text in any program, the gate arguments parse with
   `gate_hook.parse_arguments` (this catches the next `--out-of-stock-value`-style drift, which broke dry run 1), and
   the two regexes extract price and stock from `PageBuilder(profile="realistic")` in all three schedule states.
3. A killed-session case in a waiter log: `init`, assistant messages, no `result`, then a waiter line: `est` cost and
   session count.
4. The CLI path (`python3 -I report.py <folder>`), and the unknown-`ab_mode` fallback.

What is good: the 14-row parametrized visit rule, the stale and refused publish rows, the false-goal flag, and the
expected numbers are worked out from the fixture comments (I recomputed `ab-1` = 10 visits, 5 gate fetches + 5
session reads, and the 20 s detection delay by hand: correct).

### P3-1. A killed session can glue its partial line to the next line and lose it
`run_pilot.sh:163-167` (claude stdout appended with `>>`), `report.py:200-210` (`load`, a bad line is skipped). **experiment.**
When the waiter kills a turn at lease + grace or at the hard stop, claude can leave an unterminated JSON line; the
waiter's next line is then appended to it and both are dropped. Reproduced with a synthetic log: the killed turn's
`your_turn` (`hook_exit 143`) vanished, so wakes 1 instead of 2 and hook failures 0 instead of 1. Rare, but it is
exactly the slow-turn case. Fix: `printf '\n' >> "$RUN_OUT"` in the turn wrapper before starting claude (an empty
line is skipped by `load`).

### P3-2. A `GOAL_MET` with no price is lost
`report.py:53` (`GOAL_LINE ... \$?([0-9.]+)`), waiter writes `GOAL_MET <queue> - <time>` when the entry has no
price (`waiter.py` `_goal_met`: `price or '-'`). Reproduced: the first-GOAL_MET cell shows `-` although the waiter
logged the goal. Normally the entry carries the status, so this is rare, but it is a silent loss of the detection
delay. Fix: accept `(\S+)` for the price group.

### P3-3. "Answered without a model" overstates the gate when turns fail
`report.py:420` (`republish / (republish + llm)`). A wake whose hook failed (`error`, `publish_failed`, exit 64) is in
neither term. Show both: share of decisions and `republished / wakes`.

### P3-4. Turn allowlist is the whole MCP server
`run_pilot.sh:103` (`TURN_ALLOW=(mcp__agentboard ...)`). The turn needs one tool. `mcp__agentboard__publish_status`
keeps a confused or injected turn from calling `wait_for_change` (it would hold the lease), `leave_queue` or
`set_webhook`. WP-A's review made the same point for the waiter README. The session arm keeps `mcp__agentboard`
(baseline parity); the turn arm has no such constraint.

### P3-5. Skill details that would blur the measurement
`skills/ab_turn/SKILL.md`:
- line 24: the example price `"89.99"` is the store's initial price and its live price for most of the run. A lazily
  copied example would be scored correct. Use an off-schedule example (`"12.34"`).
- the skill does not forbid `promo_code` / `promo_description`. The page has a promo bar, and the gate returns
  `promo_present` (to the model, forever) if the latest status carries one. Say: "send only these fields".
- `hearthside-goods` and `USD` are hard-coded in the skill and again in `run_pilot.sh` (`PLATFORM`, `--currency=USD`).
  `install_skill` already substitutes `@BROWSE@`; add `@PLATFORM@`. The platform mismatch is real: the baseline
  models published `Hearthside Goods` (2, rejected), `hearthside` (3) and `hearthside-goods` (9), and the gate turns
  any difference into `platform_mismatch`.
- It does tell the model about the decoys by category (list price, bundles, related items, protection plan) and by
  structure (the `Price:` line next to `Availability:`, which is the only element the gate regex also matches). That
  is the right rule; the page also has menu and shipping dollar amounts, so structure is the better cue than a list.

### P3-6. Error paths leave things running
`run_pilot.sh:130-141,224-236` (`key_file` calls `die` inside the start loop), no `trap`. `die` in the middle of the
loop leaves the waiters already started (until `END`) and all browsers running; Ctrl-C does the same; the key files
`$W/key-*` stay on disk after the run. Fix: build all key files and programs first, then start waiters; a
`trap cleanup EXIT INT TERM` that runs the existing hard-stop block; `rm -f "$W"/key-*` at the end.
Also: `CLAUDE_PATH=$(command -v ...)` (line 47) keeps a relative `CLAUDE_BIN=./fake` relative, and every use is after a
`cd`; resolve with `$(cd "$(dirname "$p")" && pwd)/$(basename "$p")`. The last line uses whatever `python3` is on
PATH; `report.py` needs 3.11+ (`datetime.UTC`); use `"$REPO/.venv/bin/python"`.

### P3-7. Comparability notes the README should carry
- **Store visits across modes.** The session baseline's 15 total visits were low because agents spent 20-30 s booting
  and missed early turns. Waiter modes take every turn, so total visits will be higher at equal behaviour. Compare
  visits per turn taken, or say so beside the result.
- **AgentBoard calls** counts model tool calls only; the waiter's long polls and the gate's REST calls are not in it.
- **Detection delay** in waiter modes is the server's `server_time` on the waiter's `goal_met` line, in session mode
  the agent's `date` after its model call: the waiter figure excludes model latency by design. Same host clock.
- `--min-lease-seconds 8` is a reasonable guard; note that a model turn needs about 13 s (above), so for the model
  path 8 s still lets through a start that cannot finish; it mainly protects the gate path.

## Answers to the review questions

**Fair measurement.** `session`: unchanged, see the regression check. `waiter-llm`: cost, calls and tokens are the
sessions' own `result` events (`total_cost_usd`), one `result` per `claude -p`, message ids deduplicated across
sessions; wakes are `your_turn` lines (plus an `interrupted` line that names a turn); nothing is double counted:
store visits are `goto` tool calls, one per model read. `waiter-gate`: gate fetches add a visit per gate line except
`warn`, `error`, `verification_turn`, `bad_environment`; `internal_error` is counted as a visit (upper bound,
documented). A turn the gate hands to the model has two visits (gate fetch plus the session's `goto`): this is real
retailer traffic and the README says so. Missed: gate-republish accuracy and corroboration source (P1-1). GOAL_MET:
the waiter's `goal_met` text feeds `first_goal` through the same regex as model text; a model turn never prints it;
no double count. Accuracy of model publishes: same rule as before (`observed_at` from the model's `date`, taken
before the read, so a change between `date` and the page read can count as wrong: identical to the session arm).

**Session default unchanged.** Run: `python3 -I report.py ~/agentboard-smoke/runs/20261014T011656Z` against the
committed `docs/live-test/runs/20261014T011656Z-claude-code-pilot/summary.md`: byte-identical except line 3, which now
begins "AgentBoard mode `session` (one long session per agent, woken by wait_for_change)." `meta.json` of the
baseline equals the committed one. `run_pilot.sh` itself has no prior version to diff (untracked); the session branch
reads the same as the pilot runbook describes (`ABT` allowlist, `--max-turns 200`, `> $RUN/$label.jsonl`).

**`run_pilot.sh` under bash 3.2 and `set -euo pipefail`.** Verified by experiment on GNU bash 3.2.57: the array
construction and the slice loop for (AB, SOLO) = (2, 0), (0, 0), (7, 3): no unbound variable, no division by zero,
solo offsets 0/10/20. `printf %q` values round-trip: the generated gate program, parsed with `shlex` and the real
`gate_hook.parse_arguments`, gives the right platform, currency, both stock values and byte-identical regexes. The
turn prompt is built from `${VAR:-}` expansions inside one double-quoted string (no `eval`); the only server-controlled
values in it are the validated queue id, the turn kind (`regular`, `verification` or empty), ISO times and a platform
that passed `[a-z0-9:_-]{1,64}` in the waiter. Key file: `rm -f`, `umask 077`, `chmod 600`, then `-f`, not `-L`, `-s`,
and (new) at least 16 characters; the program listing shows `-rw-------`, owner me. Programs `0700`, directory
`0700`. The key appears in no generated program (grep: 0 hits) and the fake `claude` saw no `AGENTBOARD_API_KEY`
(env scrub by the gate). `kill_tree` follows `pgrep -P` across sessions: a waiter whose hook runs in its own session
and has two descendants was fully killed (experiment). Hard stop at `END + 90` covers lease + 5 s grace + one model
turn with margin. Not covered: SIGKILL escalation (SIGTERM only, as before) and a hook whose waiter already died
(reparented to init).

**ab_turn skill.** Consistent with the gate: platform `hearthside-goods`, `USD`, `in_stock` `Y`/`N` (MCP `YesNo`),
verify platform on a verification turn (the server sets `verify_platform` exactly on verification turns, so
"none" appears only on regular turns), `observed_at` from `date -u` taken before the read, no `source_url`, one
publish. It never uses `AGENTBOARD_SERVER_TIME` as `observed_at` (it only appears in the prompt as context; P2-2 asks
to say so explicitly). Speed and failure guidance are missing (P2-2).

**Test quality.** 23 tests pass (10 test functions; one is parametrized over 14 rows). Strong on arithmetic and on the
visit rule; weak on the producer contract and on everything outside `report.py` (P2-4).

## Compatibility with the waiter and gate changes landing in parallel

- Gate CLI: `run_pilot.sh` already passes `--out-of-stock-value=false`; all other required flags present; the
  wrapper's arguments parse with the current `gate_hook.parse_arguments` (run).
- Waiter flags: `start_waiter` now passes `--min-lease-seconds 8 --kill-grace-seconds 5`; the current waiter accepts
  them (run, `--help`, and a real waiter against a stub server with 10/3). A turn skipped for a short lease is a
  `warning` line, not a `your_turn`: `report.py` now counts it as `skipped turns (lease)` (checked with the real
  waiter's line).
- Waiter environment: inapplicable variables are now empty strings (`AGENTBOARD_VERIFY_PLATFORM=""` on a regular
  turn) and every inherited `AGENTBOARD_*` is dropped. The turn program uses `${VAR:-}` and `[ -n "$VERIFY" ]`, so both
  forms work; `run_pilot.sh` sets no `AGENTBOARD_*` variable.
- Waiter key rule (regular file, owned by the user, no group/other bits, at least 16 characters, no symlink) and gate
  rule (same, `O_NOFOLLOW`): met by `key_file()`; pilot keys are 55 characters.
- New waiter lines (`exit`, `interrupted`, `retry`, `warning`): parsed, counted by name; only skips and interrupted
  turns are shown (P2-1 asks to show `error`/`exit`).
- If P1-1 is fixed by the gate adding `price`/`in_stock` to its `republish` line, `report.py` must read them as
  optional keys (old logs stay valid).
- The parallel WP-D/WP-A fixes do not require changes to the skill or to the wrappers.

## Already fixed while I reviewed (not findings)

- `key_file()` now removes a leftover first (a symlink would have been followed), `chmod 600`, checks regular,
  non-symlink, non-empty, and 16+ characters.
- `--min-lease-seconds 8 --kill-grace-seconds 5` added to the waiter command.
- README "How the report counts" now matches `report.py` (wakes include an `interrupted` hook, skipped turns shown
  apart; gate decisions and visits).
- `report.py`: `publish_failed` is not counted as a successful republish; `warn` and `error` lines are not turns or
  visits; `bad_environment` is not a visit; `wakes`, `interrupted` hooks and `skipped turns (lease)` added; the test file
  follows (23 tests).

## Commands and results

| Command | Result |
|---|---|
| `bash -n examples/live_test/claude_code/run_pilot.sh` (GNU bash 3.2.57) | OK |
| `uv run --project examples/live_test pytest -q examples/live_test/tests/test_claude_code_report.py` | 23 passed (22 earlier in the review, 12 originally) |
| `uv run --project examples/live_test ruff check examples/live_test/claude_code examples/live_test/tests/test_claude_code_report.py` | All checks passed |
| `uv run --project examples/live_test mypy examples/live_test/claude_code/report.py` | no issues in 1 source file |
| `uv run --project examples/live_test ruff format --check` on `report.py` and the test | already formatted |
| `python3 -I report.py <baseline folder>` vs committed `summary.md` | identical except the new mode sentence on line 3 |
| Generated programs: extracted `key_file`/`turn_wrapper`/`gate_wrapper` from the script, ran them in a scratch dir with a fake `agents.json` | key 0600 regular, programs 0700, 0 key hits; gate program run with a verification turn and a fake `claude`: gate line `llm verification_turn`, fake saw `-p "/price-turn ..."`, the allowlist/denylist flags, `cwd=$W/abt`, per-agent `BROWSE_STATE_FILE`, no key variable |
| `shlex` + `gate_hook.parse_arguments` on the generated gate command; `gate_hook.extract` on `PageBuilder(profile="realistic")` | parses; extracts `89.99 True`, `59.99 False`, `64.99 True` (the three schedule states); exactly one `id="price"` and one `data-in-stock` in the page |
| Real waiter (`--min-lease-seconds 10 --kill-grace-seconds 3`) vs a stub server, fake hook, then `report.py` | turn started once, a 6 s lease skipped with `warning lease_too_short`, `goal_met` text parsed, `exit` line written, report shows 1 wake, 1 skipped turn |
| Synthetic log with a truncated line before a waiter line; with `GOAL_MET q - <time>` | reproduces P3-1 and P3-2 |
| Bash 3.2 array experiment (AB, SOLO) in {(2,0), (0,0), (7,3)}; `kill_tree` across sessions | no unbound variables; process tree fully killed |
| Baseline latency: `jq` over `solo-*.jsonl` `result.duration_ms` (n = 169) | p50 8.9 s, p90 11.6 s, max 20.6 s |
| `shellcheck` | not installed (not run) |
| `run_pilot.sh` with the real or a fake `claude`; any server or store | not run (static review plus the experiments above) |

## gstack and graphify

- **gstack:** the `review` skill was invoked on the WP-C files (Skill tool). I applied its two-pass checklist
  (shell injection, trust boundary, races, enum/value completeness for the new `ab_mode` value traced through
  `report.py`, completeness, sideways sweep for sibling producers/consumers). Not applicable and skipped: the base-branch
  diff scans (the files are untracked and the tree holds many unrelated changes: the gate-diff scan listed unrelated
  binary files only), Greptile (no PR), the specialist army and the auto-fix step (report-only), `gstack-review-log`.
  Gate integrity: the only test file is new (inventory, no relaxed gate). The skill's one-time "proactive suggestions"
  prompt needs a human; a sub-agent cannot ask it, so it was left for the next interactive run. No `/ship`, no commit.
- **graphify:** `graphify query "run_pilot report.py claude_code live_test seed" --budget 1500` and
  `graphify query "gate_hook waiter.py run_program examples/waiter" --budget 800`: both returned unrelated nodes
  (tests, `analyze.py`, design notes). Not helpful: the graph was built on 2026-10-09 and these files are newer and
  untracked. Fell back to Read. `graphify update` was not run (graph stale for `examples/live_test/claude_code`).

---

# Re-review 1 (delta after "Fix round 1")

Reviewer: Sonnet 5.5. Date: 2026-10-14, 12:45. Scope: `examples/live_test/claude_code/{lib.sh (new), run_pilot.sh,
report.py, README.md, skills/ab_turn/SKILL.md}`, `examples/live_test/tests/{test_claude_code_report.py,
test_claude_code_contract.py (new)}`. Snapshot: the files were stable from 12:30 (`run_pilot.sh` 12:30:05, `README.md`
12:30:27, `report.py` 12:23:08, SKILL 12:23:28, tests 12:26:37 / 12:26:44, `lib.sh` 11:10:55). Nothing in the repo was
edited, committed, pushed, stashed or reset; the real `claude` was never run; I started no AgentBoard server or store, so
`runs/pilot.db` (348160 bytes, 09:28) and `.secrets/agents.json` (6726 bytes, 09:17) were never moved and are unchanged.
All experiments ran in the session scratchpad with stand-ins (a fake browse binary, stub HTTP servers, fake keys).

## Verdict: APPROVE

Every P1/P2/P3 item of the first review is fixed or answered, and I found no new P0, P1 or P2. The new
`lib.sh`/trap/cleanup logic behaves correctly under GNU bash 3.2.57 in all five scenarios I drove (below). The
status-history fetch is correct against `api/status.py`, `operations.py` and `status_service.history`, and the key
never appears in argv. Five new P3 findings remain; N1 is two lines and worth doing before the paid run because it
guards the one thing a quota-spending run must always produce, the printed report.

Correction to my own first review: P1-1 said `GET .../status?limit=500` and "counts of `corroborated_by` per value".
Both were wrong. `check_limit` rejects anything above `MAX_PAGE_LIMIT = 100` (`api/operations.py:112-121`), and
`StatusOut.corroborated_by` is the id of the corroborating status (`operations.py:326`, `corroborated_by_status_id`);
the source enum is `ConsensusOut.decided_by` (`api/schemas.py:318`). The implementer's deviation (100 per page with the
cursor; `decided_by` counted, `corroborated_by` counted as a link) is the right reading.

## Status of the first review's items

| Item | Status | Evidence |
|---|---|---|
| P1-1 gate republishes unscored | **Fixed** | `report.py:201-211,227-232,617-642`: an `unchanged` line with `price` (str) and `in_stock` (bool) is scored at `ts` (`store_state`); a line without them counts as unscored. The gate writes both on every republish line (`gate_hook.py` `_finish`, and `publish_failed`); WP-D pins this (`tests/test_waiter_gate.py:1088,1917`). Contract test: 2 scored, 1 wrong (the decoy at +250). |
| P1-1 server record, corroboration source | **Fixed** | `run_pilot.sh:241-274` + `report.py:393-431,645-696`. Fields read are the real ones: `observed_at`, `price_minor` (else `price`), `in_stock`, `publisher.display_name`, `consensus.decided_by`, `corroborated_by` (checked against `api/schemas.py:296-352`). Pagination run against a stub of `status_service.history` (see Commands): 250 items in 3 pages, no duplicates, cursor URL-encoded, `limit=100`. The column is now `wrong readings (model)` in the waiter modes. |
| P2-1 dead waiter | **Fixed** | Pre-flight import check (`run_pilot.sh:50-53`). Liveness check after `sleep 3` (`:198-207`): I ran the real `start_waiter` with a refused key file; `kill -0` reports the reaped child dead on bash 3.2, the script printed the end of `<agent>.err`, died with exit 1, and the EXIT trap removed the key. Report: warning for a missing log (`report.py:477-489`), columns `waiter errors`, `exits`, `interrupted lines`. |
| P2-2 skill speed and failure | **Fixed** (canary still pending) | SKILL.md:11-12 (about 30 s, server and lease time are not `observed_at`), :24-26 (`NOT_PUBLISHED page_error` / `price_not_found`). New evidence for the open canary question: in the baseline the model's `ToolSearch` (`select:mcp__agentboard__whoami,...publish_status`) ran under an allowlist that did not name it and returned three `tool_reference` results with `is_error` null (`ab-1.jsonl`). So `dontAsk` does not block `ToolSearch`, and the narrowed `mcp__agentboard__publish_status` allowlist should load the tool. The canary still has to confirm it. |
| P2-3 README #3 | **Fixed** | README "Advice for in-session members": `server_time` and `lease_expires_at`, and `observed_at` from a clock read at the reading. |
| P2-4 tests | **Fixed, with notes** | 31 report tests + 9 contract tests. The real `Waiter` (stub transport) writes `your_turn`, `warning`, `goal_met`, `exit` into `report.py`; `lib.sh` generators run for real; killed session, CLI path, unknown mode, missing log, unreadable record are covered. See N2 and N3 for what is still not pinned. |
| P3-1 partial line | **Fixed** (residual noted) | `lib.sh:61` writes a blank line before claude. It keeps the next turn's `init` apart from a partial line; the waiter's own `your_turn` line after a kill would still be glued to it. In practice claude writes each stream-json line in one write, so a partial line is very unlikely. Not a finding. |
| P3-2 `GOAL_MET -` | **Fixed** | `report.py:61` `(\S+)`; test `test_a_goal_met_with_no_price_still_sets_the_first_goal`. |
| P3-3 share | **Fixed** | `report.py:601-613`: share of decisions and `republished / wakes`. |
| P3-4 allowlist | **Fixed** | `run_pilot.sh:130-131`; the contract test checks the generated program's argv (but see N2). |
| P3-5 skill details | **Fixed** | Example price `"12.34"`, "these fields and no others", `@PLATFORM@`/`@CURRENCY@` filled by `install_skill` (`lib.sh:22-26`, test `test_install_skill_fills_the_placeholders`). |
| P3-6 error paths | **Fixed** (N1, N5 residue) | Keys and programs are built before any waiter starts (`run_pilot.sh:155-173`); `trap` on EXIT/INT/TERM; `CLAUDE_PATH` absolute (`abs_path`); report run with `.venv/bin/python -I`. |
| P3-7 comparability notes | **Fixed** | README "Comparability across modes". |

## New findings

### N1. P3: the history step can end the run before the report, and leaves the key on disk
`run_pilot.sh:241-274` (`save_status_history`), `:286`, `:97-103` (`cleanup`). **experiment.**
`save_status_history` runs under `set -e` without a guard. A 200 reply that is not JSON (a gateway page), or any `jq`
failure, ends the script at that line. Reproduced with a stub that answers `<html>`: `jq: parse error`, exit 5, the line
after the call never ran, so `report.py` would not have run and `summary.md` would not exist (the logs are intact, the
report can be re-run by hand). The function's key header file `$W/.status-headers` (mode 0600, contains the bearer key)
and the temp dir `$W/.status.XXXXXX` stay behind, and so they do after Ctrl-C or TERM during the fetch, because `cleanup`
removes only `key-*` and `mcp-*.json`.
Fix: call it as `save_status_history || echo "status history: failed" >> "$RUN/events.log"` (an `||` context disables
`set -e` inside the function), and add `rm -rf "$W"/.status-headers "$W"/.status.*` to `cleanup`.

### N2. P3: the wiring tests override the production allowlist
`examples/live_test/tests/test_claude_code_contract.py:146-147` and `:450-451` redefine `TURN_ALLOW` and `DENY` after
`shell_constants()` has copied the real lines from `run_pilot.sh`. The assertions on the allowed tools
(`len(allowed) == 4`, `"mcp__agentboard" not in allowed`) therefore check the test's own array: changing
`run_pilot.sh:131` back to the whole server would still pass. Fix: delete the four override lines (the copied constants
are sufficient).

### N3. P3: the run-level shell logic has no test, and the server-record fixtures are hand-built
`cleanup`, `stop_processes`, the liveness check and `save_status_history` live in `run_pilot.sh`, which a test cannot
source, so only `lib.sh` is covered. I exercised all of them by hand and they pass (Commands); they are one refactor
from regressing. Fix: move them into `lib.sh` and add (a) a trap harness like mine (nothing started, normal end, partial
start, SIGINT to the group, TERM) and (b) a stub-server test of the pagination (cursor encoding, `limit=100`, no key in
`ps`). Separately, `history_item()` in `test_claude_code_report.py:611-628` builds a `StatusOut` by hand with only the
fields the report reads. `agentboard` is not importable in the live-test project (by design), so pin the field names with
a root-level test against `agentboard.api.schemas.StatusOut/ConsensusOut` (`price_minor`, `observed_at`, `in_stock`,
`publisher.display_name`, `consensus.decided_by`, `corroborated_by`).

### N4. P3: `undecided` mixes five different states
`report.py:661-662`. A status with no `decided_by` is `no_validators` (it meets nobody's goal: the 89.99 and 59.99 claims,
most statuses of this pilot), `pending`, `debated`, `rejected` or `unverified`. For "how many claims needed a vote, and
how were they decided" these differ. `ConsensusOut.state` is in the same record: add a count by `consensus.state`
next to `decided_by`.

### N5. P3: cleanup deletes by glob in a directory the user chooses
`run_pilot.sh:102` (`rm -f "$W"/key-* "$W"/mcp-*.json`). With the default `W=~/agentboard-smoke` this is fine; with a `W`
that holds other `key-*` files they would be removed. Fix: record the exact paths the run creates (one line per file in
`$RUN/secret-files`) and remove those. The README "Cleanup" bullet also still lists only `key-*`; it removes the MCP configs
too.

Observation, not a finding: `kill <pid>` of `run_pilot.sh` alone (without its process group) is handled only when the
foreground command returns (bash defers a trap while a child runs): 6.1 s in my run with an 8 s `sleep`, up to the
whole seed if it arrives then. Ctrl-C (group signal) is immediate. Say so in the README if the harness stops runs with
`kill <pid>`.

## Trap and cleanup under bash 3.2 and `set -euo pipefail` (the block `CLEANED=0 ... trap ... TERM`, extracted unchanged from `run_pilot.sh` and run with `lib.sh`)

| Scenario | Result |
|---|---|
| Nothing started, `die` | exit 1; cleanup ran once (2 `browse stop` calls for 2 names, not 4); key and MCP files removed; `unrelated.txt` kept |
| Normal end: explicit `cleanup`, then the EXIT trap | the second call returns at the `CLEANED` guard (2 browse calls, not 4); exit 0 |
| Partial start: two registered children (each with a `sleep` descendant), then `die` | exit 1; both trees killed (0 `sleep` left); events.log shows two `stopped:` lines; files removed |
| SIGINT to the process group during a foreground `sleep 60` (stands for the seed) | exit 130 within 0.1 s; child tree killed; browsers stopped; files removed |
| SIGINT during the browser start-up `wait` | exit 130 after the start-up jobs finished (2.5 s); the browsers were started before `browse stop` ran, so none leaks |
| SIGTERM to the PID only during a foreground `sleep 8` | exit 143 after 6.1 s (deferred until the child returned); cleanup complete |
| Waiter dies at startup (refused key file), real `start_waiter` + the real check loop | message plus the last lines of `<agent>.err`, `die`, exit 1, key removed |

## Status-history fetch

- Key handling: the function writes `Authorization: Bearer <key>` and the agent header to a file created under `umask 077`
  (listing: `-rw-------`) and passes `-H @file`. `ps` during the three requests showed
  `curl -sf -H @.../.status-headers http://127.0.0.1:PORT/v1/queues/q-1/status?limit=100[&cursor=...]` and nothing else; the key
  is in no argv and in no run-folder file (`events.log` lines carry no key).
- Pagination: `status_service.history` is a keyset (`created_at`, `id`) newest-first with a `limit + 1` look-ahead and
  `next_cursor` null on the last page; `HistoryOut` is `{items, next_cursor}`. The loop stops on an empty cursor (cap 100
  pages) and uses `limit=100` = `MAX_PAGE_LIMIT`. With a stub of that contract (250 items, cursors containing `+`, `/`, `=`):
  3 requests (`cursor` absent, `c+100/x==`, `c+200/x==`), 250 items, 250 unique. After `stop_processes` nothing inserts,
  so the keyset cannot skip. `jq -s` over `page-*.json` merges in glob order (`page-1, page-10, ...`); the report only counts,
  so order does not matter.
- Access: `GET /v1/queues/{id}/status` depends on `ReadQueue` -> `ReadAgent` (`api/deps.py:76`), a general read with no
  membership check, so a member that left at `goal_met` can still read. The first label's key is used.

## Contract tests: do they use the producers?

- `Waiter`: yes. The real class runs against `httpx.MockTransport`; its real `_record` lines (`your_turn`, `warning`,
  `goal_met`, `exit`) go into `report.py`, and the test asserts the key is in the headers and in no log line.
- Gate: `gate_hook.record` is real, but the (decision, reason, extra) rows are the test's input, so the test pins the line
  format and the doc's reasons, not which scenario makes the gate emit which row. That half is pinned by WP-D's own tests
  (`tests/test_waiter_gate.py:1088,1917`: `price`/`in_stock` on the republish line). Together the two suites cover the
  contract; I do not count this as a finding.
- `lib.sh` generators: yes (run in a scratch folder with the constants read from `run_pilot.sh`, except N2).
- Server record: no producer (hand-built items); see N3.

## Commands and results

| Command | Result |
|---|---|
| `bash -n examples/live_test/claude_code/run_pilot.sh` and `lib.sh` (GNU bash 3.2.57) | both OK |
| `uv run --project examples/live_test pytest -q examples/live_test/tests/test_claude_code_report.py examples/live_test/tests/test_claude_code_contract.py` | 40 passed (31 + 9) |
| `uv run --project examples/live_test ruff check` on `claude_code/` and both test files | All checks passed |
| `ruff format --check` on `report.py` and both test files | 3 files already formatted |
| `uv run --project examples/live_test mypy examples/live_test/claude_code/report.py` | no issues in 1 source file |
| `.venv/bin/python -I report.py ~/agentboard-smoke/runs/20261014T011656Z` vs committed `summary.md` | identical except line 3 (the mode sentence): session default unchanged |
| Trap harness (7 scenarios above): the cleanup block extracted by `sed` from `run_pilot.sh`, `lib.sh` sourced, fake browse binary, signals sent with `os.killpg` / `os.kill` | all as tabled |
| `save_status_history` extracted by `sed`, run against a stub of the history route (250 items, 0.8 s per reply), `ps` sampled during the requests | 3 requests, 250 unique items, key only in the 0600 header file |
| Same function against a stub answering 200 `<html>` | exit 5 before the next statement; `.status-headers` and `.status.*` left in `$W` (N1) |
| Real `start_waiter` + the extracted liveness loop with a 0644 key file | die with the waiter's last log lines, exit 1, key removed |
| `kill -0` on a reaped child, bash 3.2 | reports dead |
| Baseline log: `ToolSearch` call and its `tool_result` | `is_error` null, three `tool_reference` results, under an allowlist that did not name `ToolSearch` |
| `shellcheck` | not installed |
| `run_pilot.sh` end to end, any server or store | not run by me (the implementer's dry runs 7-9 are in `agent-logs/coder-t226-wp-c.md`) |

## gstack and graphify (re-review)

- **gstack:** the `review` skill was invoked again on the seven WP-C files (Skill tool) and applied as in the first
  review: critical pass (shell injection in the generated programs and the history fetch, trust boundary, races on the
  shared jsonl, secret handling), informational pass, sideways sweep over the siblings of each finding (every `rm` and
  every file that receives the key, every producer of a log line). Base-diff scans, Greptile, specialists and the
  auto-fix step are not applicable to untracked files in a report-only run; no commit, no `/ship`.
- **graphify:** one query, `graphify query "status_service history HistoryOut next_cursor MAX_PAGE_LIMIT" --budget 800`:
  it found `HistoryOut` and `history()` in `services/status_service.py` (graph line L1094; the file is at L1120 now: the graph
  dates from 2026-10-09), which was enough to open the right files. The rest (`api/status.py`, `api/operations.py`,
  `api/deps.py`, `api/schemas.py`) was read directly. The new WP-C files are untracked and not in the graph.
  `graphify update` was not run.

## Review: 7-min schedule and call totals

Verdict: APPROVE (no P0/P1; one P2 worth a one-line fix, P3 notes).
Evidence: static read of `schedules/schedule-pilot-7min-goal.json`, `store/schedule.py`, `claude_code/run_pilot.sh`,
`claude_code/report.py`; `bash -n run_pilot.sh` ok; `pytest -q test_claude_code_report.py test_claude_code_contract.py`:
46 passed. A real baseline log (`~/agentboard-smoke/runs/20261014T051627Z/ab-1.jsonl`) was read for the stream shape.
The real `claude` was not run and no server was touched.

Checked and correct:
- Schedule: `load_schedule` accepts it (known slug, ints, strict); `report.goal_met_at` walks it with `store_state`: 180 s is
  5999 / stock 0 (out of stock, not a goal), 240 s is 8999 (in stock, above `TARGET_MINOR=6999`), 420 s is 6499 / stock 12
  (<= 6999) so the goal is met at exactly t0+420; the contract test asserts this. Offsets are from `/operator/run/start`,
  `T0` is taken right after it (second-floored, so up to ~1 s of skew; same as the 10-minute file).
- SCHEDULE knob: default kept; `[ -s ]` check, `abs_path`, `jq --slurpfile` into meta.json (`$schedule[0]`); bash 3.2 safe
  (plain `${VAR:-}`, no arrays/`${var,,}`); `set -e` safe (`|| die`); the notice says the store's schedule cannot be read back.
- Call totals: model calls = `len(agent.messages)` (keyed by message id, so repeated ids count once); tool calls = one per
  `tool_use` block (real log: each tool_use id appears once, one block per event); MCP = `mcp__agentboard__` prefix;
  browser = `browse goto`/`browse text` labels; other = remainder. Waiter and gate lines go through `_record_waiter` /
  `_record_gate` only, never `_record_tool_use`. Table columns match `CALL_KEYS[:4]` averages. `call-totals.json` holds only
  integers/floats keyed by arm (no tokens, paths, prompts or agent names).

Findings:
- P2 `run_pilot.sh:57-58, 166`: the schedule is only checked for non-empty. A malformed or non-list file passes
  pre-flight, and `jq --slurpfile` fails at line 166 after seeding and after `/operator/run/start` armed the store clock
  (the EXIT trap stops processes, but the armed store run is spent and meta.json is missing). Fix, after line 57:
  `jq -e 'type == "array" and length > 0 and all(.[]; has("at_seconds") and has("slug"))' "$SCHEDULE" >/dev/null || die "SCHEDULE is not a JSON list of schedule entries: $SCHEDULE"`.
- P3 `run_pilot.sh:41,57`: a relative `SCHEDULE` is resolved against `$REPO` (the script `cd`s first), not the caller's cwd.
  Matches the README examples (repo-relative); mention it or accept.
- P3 `tests/test_claude_code_report.py:728`: the call-totals test does not cover (a) the same message id repeated across
  events counting one model call, or (b) waiter/gate lines adding no tool calls. Both hold in code (`report.py:172-175`,
  `_record_waiter`/`_record_gate`); a small test would pin them.
- P3 `report.py:151-168`: tool calls are counted per event block, not de-duplicated by block id (fine for the observed
  stream); a chained `goto ... && text` Bash command counts as one browser call.

---

# Review: gate removal (2026-10-14, Sonnet 5.5, gstack /review, scoped, no edits)

Scope: the user's decision to remove the T-226 gate hook (agents read the page with the gstack browser and run the model on
every turn). Files read directly (all untracked, so no diff): `examples/waiter/README.md`, `examples/waiter/__init__.py`,
`examples/live_test/claude_code/{run_pilot.sh,lib.sh,report.py,README.md}`,
`examples/live_test/tests/{test_claude_code_report.py,test_claude_code_contract.py}`, `docs/PLAN_T226_member_cost.md`
(section 7), `agent-logs/tasks.md` (T-226 row), `agent-logs/coder-t226-wp-c.md` ("Gate removal").

**Verdict: APPROVE.** No P0, P1 or P2. Four P3 items, none blocking.

Evidence (static read plus commands run; the real `claude` was never run, no server started):
- `bash -n run_pilot.sh` and `bash -n lib.sh`: both ok (GNU bash 3.2.57, the macOS bash).
- `uv run --project examples/live_test pytest -q test_claude_code_report.py test_claude_code_contract.py`: 30 passed.
- Whole `examples/live_test/tests`: 448 passed. `uv run --project examples/live_test ruff check examples/live_test`: all passed.
  `uv run ruff check examples/waiter`: all passed.
- `AB_MODE=waiter-gate` and `AB_MODE=bogus` with `bash run_pilot.sh`: both exit at line 42 with "AB_MODE must be session or
  waiter-llm" before any side effect. An empty `AB_MODE` falls to `session` (`${AB_MODE:-session}`) and stops at the
  AgentBoard health check (no server running); nothing was created.

## 1. No remaining path runs or recommends a page-reading script: PASS
Grep for `gate_hook|waiter-gate|GATE_HOOK|PRICE_RE|STOCK_RE|gate hook|test_waiter_gate|script-gated|on unchanged` over the
repo, excluding `docs/reviews`, `docs/live-test/runs`, `agent-logs`, `graphify-out`, `.claude/worktrees`:
- Code, tests, shell, env files, skills (`skills/{ab,ab_turn,solo}`), `pilot30.env`, `examples/waiter/{README.md,waiter.py}`: no
  match. `waiter.py` `PRICE_RE` (lines 105, 717) is the waiter's own price-format check, as stated.
- Remaining hits are historical: `docs/PLAN_T226_member_cost.md` (sections 1, 2 WP-C/WP-D, 5, 6, 7), the two README lines that
  say the experiment was removed, and the `tasks.md` row. See P3-2.
- The three deleted files are gone (`examples/waiter` holds `README.md`, `__init__.py`, `__main__.py`, `waiter.py`). A stale
  `__pycache__/gate_hook.cpython-313.pyc` exists but is git-ignored and a sourceless pyc in `__pycache__` is not importable.
- `README.md` (claude_code) states the rule in its opening paragraph and does not offer a gated mode anywhere.

## 2. `waiter-llm` and `session` modes: PASS
- `run_pilot.sh:40-43` accepts exactly `session | waiter-llm`; the case runs after `lib.sh` is sourced, so `die` exists.
- Every conditional that used to name the gate now tests `waiter-llm` (lines 124, 179) or `session` (186); no dangling
  variable (`PRICE_RE`, `STOCK_RE`, `GATE_*`) is referenced; `PLATFORM`, `CURRENCY`, `TARGET_MINOR`, `SLUG` are all still used
  (turn program, `install_skill`, `meta.json`).
- Bash 3.2 + `set -euo pipefail`: empty arrays are guarded (`${names[@]+"${names[@]}"}`, `${SOLO_NAMES[@]+...}`), no `${var,,}`,
  no associative arrays, `for ((...))` only. Verified by running the script under `/bin/bash` 3.2.
- Cleanup intact: `trap cleanup EXIT`, `INT` -> 130, `TERM` -> 143, `CLEANED` guard, `stop_processes` (kill_tree on `$RUN/pids`,
  stop each browser), `remove_secret_files` removes exactly the paths in `$RUN/secret-files` (`key-<label>`, `mcp-<label>.json`,
  `.status-headers`, the status temp dir). `lib.sh` `key_file` and `secret_file` unchanged in effect; the turn program holds no
  key. `start_waiter` flags (`--until-epoch`, `--log`, `--min-lease-seconds`, `--kill-grace-seconds`) match
  `test_the_waiter_accepts_the_flags_the_pilot_passes`.
- New SCHEDULE pre-flight (line 53-54): `[ -s ]`, then `jq -e 'type=="array" and length>0 and all(.[]; has("at_seconds") and
  has("slug"))'`, then `abs_path`. This resolves the P2 of the earlier WP-C re-review (a malformed schedule used to fail after the
  store clock was armed). Both shipped pilot schedules pass it; `{}`, `[]`, an entry without `slug` and `[1,2]` (jq exit 5,
  also non-zero) are refused before anything is started. It runs before the browsers, the seed and `/operator/run/start`.

## 3. `report.py`: PASS
- Call totals: model calls = `len(agent.messages)` (keyed by message id), tool calls per `tool_use` block, MCP by
  `mcp__agentboard__` prefix, browser by `browse goto|text`, other = remainder; `call_totals_section` prints exactly the four
  per-agent columns (`CALL_KEYS[:4]`) its header names. `call-totals.json` holds integers and floats keyed by arm.
- Waiter table: `## Waiter` with 8 columns matching `WAITER_COLUMNS`; `_record_waiter` is the only waiter-line path; the
  "Waiter, all agents" total line is kept. Server record: `history_section` (statuses, wrong share, `decided_by`, consensus
  state table, `corroborated_by`) unchanged and its footnote no longer mentions gate publishes.
- Old logs: I ran `report.py` on a synthetic folder with `ab_mode: "waiter-gate"` and `{"type":"gate",...}` lines. It exits 0,
  ignores the `gate` lines (they fall through `load`), counts the waiter wake and exit, names the mode "unknown mode, not one
  of session, waiter-llm", and writes `call-totals.json`.

## 4. Tests: PASS (one gap, P3-3)
- 19 report tests and 11 contract tests (was 46 before; the 14 gate visit cases, the failed-republish test, the gate document
  test and the gate program test are gone). No orphaned fixtures or imports: `ruff` is clean, `CONSTANTS` lists only names that
  `run_pilot.sh` still defines and `lib.sh` still reads, `ab1_waiter`/`ab2_waiter` are used by the waiter tests.
- The producer-to-consumer test still runs the real `Waiter` class into `report.py`. The new
  `test_the_schedule_check_in_pre_flight_refuses_what_is_not_a_schedule` extracts the actual `jq -e` line from `run_pilot.sh`
  (so a change to the script is tested, not a copy) and runs it with `die` from `lib.sh` over good, object, empty and
  no-slug files. `test_waiter_run_has_wakes_and_no_gate_columns` and `test_an_unknown_mode_is_named_not_guessed` assert the new
  shape.

## 5. README results vs the run: PASS
`docs/live-test/runs/20261014T101935Z-7min-goal/summary.md` and `call-totals.json`: AgentBoard $0.240/agent, 72 model calls,
70 tool calls, 14 MCP, 28 browser, 14 store visits (page fetches); independent $1.217/agent, 489 model calls, 421 tool calls,
140 visits. All match `README.md:255-257`. The 7:00 goal (t+420 s) matches the schedule. The results table (0.664 / 0.245 /
1.465; 26.6 / 7.9 / 59.4; 15 / 15 / 169; 88 s / 16 s) and "about $0.16 and 10-13 s per warm turn session" and "$0.094/agent"
match `20261014-T226-validation/analysis.md` and `summary-waiter-*.md`. The 7-minute table row in the README says nothing the
call-totals file contradicts.

## Findings
- **P3-1** `examples/waiter/__init__.py:1`: the docstring still reads "the long-poll waiter and the gate turn hook (T-226)".
  The only text in code that names the removed script. Fix: `"""Reference member-side tool: the long-poll waiter (T-226)."""`.
- **P3-2** `docs/PLAN_T226_member_cost.md:3, 42, 98, 142-143, 182-192` (and the T-226 row of `agent-logs/tasks.md`): sections
  1, 2, 5 and 6 still present the gate as "DO, P0", "implemented" and the headline result ($0.094, "the gate beat it"); only
  section 7 at the end says it was removed. A reader of the status line or the table never sees the reversal. The history is
  worth keeping, so mark it rather than delete: add "(REMOVED 2026-10-14, see section 7)" to the status line (line 3), the
  1b table row, the `### WP-D` heading and the section 5 row D; the `tasks.md` row already carries the removal sentence.
  `examples/waiter/README.md:5` ("Measured costs and the design are in docs/PLAN_T226...") points at the same document; a
  short "the gate numbers are history" clause there would remove the ambiguity.
- **P3-3** `tests/test_claude_code_report.py`: the claim "old logs with `gate` lines are read without error" is true (I ran
  it) but no test pins it. A 10-line test (a `waiter-gate` meta, two `{"type":"gate"}` lines, assert the report renders, the
  mode is named unknown and there is no "Gate" line) would keep the old run folders readable. Also the earlier review's P3 (the
  call-totals test does not pin a repeated message id counted once) is still open.
- **P3-4** Unrelated to this change: `tests/test_waiter.py::test_a_forking_hook_is_swept_so_no_child_survives_its_kill` failed
  once when run right after the 448-test live-test suite (timing under load) and passed alone and in two further full runs
  (83 passed each). `waiter.py` is untouched by the removal. Not a regression; note it for flake tracking.
- Info: `docs/live-test/runs/20261014T101935Z-7min-goal/summary.md` was written by the pre-removal `report.py`, so it has a
  "Waiter and gate" heading and gate columns of zeros. It is a record of that run; the numbers the README quotes are correct.
  A relative `SCHEDULE` is still resolved against the repo root (the script `cd`s first), matching the README examples.

Graph stale: `graphify-out/` still lists the deleted files; a graphify-runner should refresh. Nothing in the tree was edited
by this review except this file.

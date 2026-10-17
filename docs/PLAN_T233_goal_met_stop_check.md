# PLAN T-233: the solo-loop stop check matches the full GOAL_MET line

Status: FOR IMPLEMENTATION (architect, Opus 5.5, 2026-10-17). Line format pinned with gstack
`/investigate`, plan checked with gstack `/plan-eng-review` (report at the end; log
`agent-logs/architect-t233.md`). Roles: coder Sonnet 5.5, plan reviewer Opus 5.5.

**Revision 2 (architect, 2026-10-17), after the plan review (CHANGES REQUIRED, section "Plan review
(plan-reviewer-t233)" at the end):** every time field is limited to its valid range (month 01-12,
day 01-31, hour 00-23, minute and second 00-59, offset hour 00-23 and minute 00-59), so the loop no
longer stops on a time `report.py` cannot parse (reviewer: 8 such stop-only lines, 1 left:
calendar-invalid days such as `2026-02-30`, R3); the `-` price is dropped (0 of 53 solo lines; only
the waiter prints it); cases are now 9 goal lines and 19 non-goal lines, and the counts follow
(20 failed / 12 passed red, 32 passed green, 253 in the full suite). D1 is now a binding user
decision.

User directive (binding, verbatim): "harden the solo-loop stop check to match the full GOAL_MET
line format (queue, price, ISO time), via planner, plan review and coder"

Goal: an independent (`solo-N`) agent stops only when its session's result has a whole line
`GOAL_MET <queue> <price> <ISO 8601 time>`, never on prose that starts with or names `GOAL_MET`.
Every genuine solo GOAL_MET line from every recorded pilot run under the current skill still stops
the loop. No `src/` change, no `report.py` or `compare.py` change, no root-project file change.

## 0. Decisions (architect; the user may overrule any of them)

| ID | Question | Decision | Why |
|---|---|---|---|
| D1 | Which time forms stop the loop? | **BINDING (user decision, 2026-10-17, relayed by the coordinator): ISO 8601 only.** `YYYY-MM-DDTHH:MM:SS` with each field in its valid range (Revision 2), optional fractional seconds, then `Z` or a `+hh:mm` / `+hhmm` offset (offset hour 00-23, minute 00-59). The `date -u` default form (`Wed Oct 14 00:34:23 UTC 2026`) does NOT stop the loop. | The user confirmed ISO only, and asked for "ISO time" in the directive for "ISO time". The solo skill prints the output of `date -u +%Y-%m-%dT%H:%M:%SZ` (`skills/solo/SKILL.md:16,19`) in every committed version (introduced with the skill in 8684d5f). The only 6 non-ISO goal lines in all recorded runs come from `20261014T0031Z-smoke`, a pre-commit smoke run (section 1.3). `report.py` keeps parsing that form for old runs. |
| D2 | Price forms? | **`64.99`, `$64.99` or `6499` (an integer = cents)**; no `-` (Revision 2). | All three forms occur in real solo lines (37 / 2 / 14 of 53, section 1.3). `report.py` already treats a bare integer as cents (`to_minor`, `report.py:617-619`). `-` is the waiter's "no price" form (`waiter.py:749`), which this check never sees: the solo skill always prints a price (`skills/solo/SKILL.md:19`), a goal needs one, and 0 of 53 solo lines use `-`; the directive asks for "queue, price, ISO time". |
| D3 | One shared regex constant for the shell and Python, or a test that pins agreement? | **A test pins agreement; no shared constant.** `report.py` is not changed. | The shell needs `[[:space:]]` (POSIX class, portable across BSD and GNU grep); Python `re` does not support POSIX classes, so one string cannot serve both without a translation layer. What matters is one direction: every line that stops the loop must count as a goal in the report, or `compare.py` reports the agent as stopped early (`early_stopped`, `compare.py:156-174`). A parity test asserts that over the whole test corpus (item 5). `report.py`'s `GOAL_LINE` (`report.py:85`) is looser on purpose and stays so (follow-up F1). |
| D4 | Fix the `grep -q` + `pipefail` miss found while probing? | **Yes, in T-233**: `grep -E ... > /dev/null` instead of `grep -qE`. | Same line, same purpose ("the stop check fires on a genuine goal line"). Measured: under `set -euo pipefail` (`run_pilot.sh:16`), a result over ~64 KB whose goal line comes early does not stop the loop, 0/5 runs at 84 KB and 168 KB; 5/5 with `-E > /dev/null` (section 1.4). Real solo results are at most 683 characters, so it has not bitten yet. |
| D5 | Anchor the queue to `$SLUG`? | **No**: any token of `[A-Za-z0-9_-]+`. | Prose rejection comes from the price and time fields, not the queue. A generic queue token costs nothing and keeps the extracted test line self-contained (no `SLUG` in its environment). |
| D6 | Accept a goal line wrapped in backticks or indented? | **No.** Trailing whitespace (spaces, tabs, CR) is accepted; anything else around the line is not. | 0 of 67 real goal lines (solo and AgentBoard) have leading characters, CR or trailing whitespace (section 1.3). A model that wraps the line keeps checking until END (cost, not a wrong result; risk R2). CR and trailing blanks are cheap to allow and common in model text. |

## 1. Root cause and evidence (verified 2026-10-17, HEAD 1ee82f7)

### 1.1 The check today

`run_pilot.sh:219`:

```
if jq -Rr 'fromjson? | select(.type == "result") | .result // ""' "$cur" | grep -qE '^GOAL_MET '; then
```

7a92b4b anchored it after the unanchored match stopped 3 solo agents in the 5/8/10/12 scaling runs
on "... no GOAL_MET line is printed." (`docs/live-test/runs/20261016-scaling/SUMMARY.md:31`,
`analysis.md:195`). The anchor still accepts any line that only BEGINS with `GOAL_MET `.
Probe [measured, scratchpad emulation of item 4 under `set -euo pipefail`]: `^GOAL_MET ` stops
the loop on 17 of the 19 non-goal results of item 4 (all but the original prose, case 3, and the
backtick-wrapped line, case 15), e.g. `GOAL_MET was not reached`, `GOAL_MET aurora-kettle 64.99`
(no time), `GOAL_MET aurora-kettle 64.99 soon`.

Residual risk after T-233: a model that prints a well-formed goal line when the goal is NOT met
(a wrong reading). The stop check cannot tell; the report's wrong-reading count and
`goal_met_at` vs first GOAL_MET are the guard for that, unchanged.

### 1.2 The authoritative format

* Solo skill, `examples/live_test/claude_code/skills/solo/SKILL.md:16-19`: step 1 runs
  `date -u +%Y-%m-%dT%H:%M:%SZ`; step 4 prints `GOAL_MET <slug> <price> <the time from step 1>`.
  `run_pilot.sh:213` starts each solo session as `/price-watch Check $STORE/products/$SLUG with
  target price $69.99 (6999 cents).` from `$W/solo` (the price in cents in the prompt is why some
  models print `6499`).
* AgentBoard session skill, `skills/ab/SKILL.md:26-28`: same line, same `date` command.
* Waiter, `examples/waiter/waiter.py:749`: `GOAL_MET {queue_id} {price or '-'} {iso_z(...)}`.
* Consumers: `report.py:85` `GOAL_LINE = re.compile(r"GOAL_MET \S+ \$?(\S+) ([^\n`]+)")`
  (unanchored, any 3 fields; `first_goal`, `report.py:588-591`, keeps a match only when
  `to_epoch` parses the time, `report.py:566-577`, which accepts ISO and the `date -u` default).
  `compare.py:156-174` (`early_stopped`) intersects "stopped" from `events.log` with "no first
  GOAL_MET" from `summary.md`; it reads the events.log text `"GOAL_MET, stopping"`, which T-233
  keeps byte-identical.

### 1.3 Real lines

The committed artefacts under `docs/live-test/runs/` hold summaries, `events.log` and
`changes.jsonl` only: no agent stream, so no genuine GOAL_MET line [measured: `grep -rhoE
"GOAL_MET[^|]{0,80}" docs/live-test/runs` finds only prose and `"GOAL_MET, stopping"`]. The raw
streams are in the pilot work dir `~/agentboard-smoke/runs/` (11 run dirs, outside the repo, read
only). Every `result` text line starting with `GOAL_MET` there [measured: `jq -Rr 'fromjson? |
select(.type == "result") | .result // ""'` over `*/solo-*.jsonl` and `*/ab-*.jsonl`]:

| Source | Goal lines | Price forms | Time forms | Accepted by the new pattern |
|---|---|---|---|---|
| solo, 6 runs since 20261014T011656Z | 51 | `64.99` 37, `6499` 12, `$64.99` 2 | ISO `Z`, whole seconds | 51 / 51 |
| solo, `20261014T0031Z-smoke` | 2 | `6499` | `date -u` default | 0 / 2 (D1) |
| ab, `20261014T011656Z` | 10 | `64.99` | ISO `Z` | 10 / 10 |
| ab, `20261014T0031Z-smoke` | 4 | `64.99` | `date -u` default | 0 / 4 (D1) |

Per scaling run, solo goal lines accepted: 4/4, 8/8, 9/9, 11/11 (5v5, 8v8, 10v10, 12v12; the
missing agents are the 3 harness early stops). No line has CR, trailing blanks or leading
characters. Longest solo result text: 683 characters. Prose lines naming GOAL_MET in the same
corpus (7, e.g. "... so the goal is not met and no GOAL_MET line is printed.") are all rejected.

### 1.4 The pipefail miss (D4)

`run_pilot.sh:16` sets `-euo pipefail`. `grep -q` exits at the first match; if `jq` is still
writing, it gets SIGPIPE, the pipeline's status is jq's non-zero status, and the `if` is false.
Probe [measured, scratchpad, a result = the goal line + N lines of 21-byte prose, 5 runs each]:
2 KB / 10 KB / 42 KB 5/5 stop; 84 KB / 168 KB 0/5 stop. Same 168 KB input: `grep -E ... >
/dev/null` 5/5 stop; `grep -qE` without pipefail stops. The test helper `solo_stops`
(`test_claude_code_contract.py:581-597`) runs the line without `pipefail`, which is why no test saw
it.

### 1.5 The pattern (POSIX ERE)

```
^GOAL_MET [A-Za-z0-9_-]+ \$?[0-9]+(\.[0-9]+)? [0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]+)?(Z|[+-]([01][0-9]|2[0-3]):?[0-5][0-9])[[:space:]]*$
```

Time fields: month `(0[1-9]|1[0-2])`, day `(0[1-9]|[12][0-9]|3[01])`, hour `([01][0-9]|2[0-3])`,
minute and second `[0-5][0-9]`, offset `[+-]([01][0-9]|2[0-3]):?[0-5][0-9]`. Leap seconds (`:60`)
are rejected, as `report.py` rejects them.

Constructs: bracket expressions, one POSIX class, intervals, groups, alternation, `?`. All are
POSIX ERE, so `grep -E` on macOS (BSD) and Linux (GNU) treat them the same; measured on BSD grep
2.6.0-FreeBSD (`/usr/bin/grep`, what `bash` resolves) and ugrep 7.8.4; GNU grep [static: not run
here, see R4]. Probe [measured, scratchpad, Revision 2 pattern, `/usr/bin/grep`]: 61/67 real
lines, 51/53 solo (the rejected ones are D1's), 7/8 synthetic lines (CRLF, trailing blanks,
`.123Z`, `+00:00`, `+0800`, integer price and UUID queue accepted; the `-` price rejected), 0/19
bad lines; out-of-range times `2026-00-00`, `:61:`, `:60Z`, `+99:99`, `+2400` rejected,
`2026-02-30` accepted (R3). Parity probe [measured by the reviewer, `report.py` loaded by path in
the live-test venv]: the Revision 1 pattern had 8 "stop-only" lines (the loop stops, the report
counts no goal: month 13, hour 25, `:61:`, `:60Z`, `2026-02-30`, `2026-00-00`, `+99:99`, `+2400`);
the Revision 2 pattern has 1 (`2026-02-30`), and 0 over the real corpus. Lines the report counts
but the loop does not stop on remain (the report is looser: `date -u` form, no seconds, naive
time, `sixty` as price, backticks, leading space).

## 2. Changes (coder, Sonnet 5.5; one pass, sequential)

1. **WHAT:** define the pattern once, as a top-level shell variable directly above `solo_loop()`:

   ```
   # A solo goal line (skills/solo/SKILL.md step 4): GOAL_MET <queue> <price> <ISO 8601 time>.
   # Price 64.99, $64.99 or 6499 (cents); time from `date -u +%Y-%m-%dT%H:%M:%SZ`, each field in
   # range (offsets and fractional seconds allowed); trailing blanks or CR allowed. Prose that
   # names GOAL_MET does not match. Pinned by tests/test_claude_code_contract.py (T-233).
   GOAL_LINE_ERE='<the pattern of section 1.5, verbatim>'
   ```

   Single quotes, so `\$` reaches grep as an escaped dollar. Exactly one line starts with
   `GOAL_LINE_ERE=`.
   **WHERE:** `examples/live_test/claude_code/run_pilot.sh`, between the
   `# --- independent agents` comment (line 206) and `solo_loop() {` (line 207).
   **WHY:** one named place for the format, next to its only user; the test reads it from there.

2. **WHAT:** change the stop line to
   `if jq -Rr 'fromjson? | select(.type == "result") | .result // ""' "$cur" | grep -E "$GOAL_LINE_ERE" > /dev/null; then`.
   Keep it one line starting `if jq -Rr` (it no longer contains the text `GOAL_MET`; item 3
   finds it by `GOAL_LINE_ERE`). Keep the next line
   `echo "$name: GOAL_MET, stopping" >> "$RUN/events.log"` byte-identical (`compare.py:172`).
   **WHERE:** `run_pilot.sh:219`.
   **WHY:** the full-line match (directive) and the pipefail fix (D4).

3. **WHAT:** update `solo_stops` (test helper):
   * find the stop line as the one line whose stripped text starts with `if jq -Rr` and contains
     `GOAL_LINE_ERE` OR `GOAL_MET` (so the helper also runs on today's file for the red step);
     assert exactly one such line;
   * collect the lines that start with `GOAL_LINE_ERE=` (0 today, 1 after item 1); assert at most
     one;
   * run `bash -c` with the script
     `set -euo pipefail\n<assignment line, if any>\ncur="<path>"\n<stop line>\n echo stop; fi`.
   Docstring: "Run the solo loop's stop test (the pattern and the jq | grep line of run_pilot.sh)
   on one result, under run_pilot.sh's own `set -euo pipefail`."
   **WHERE:** `examples/live_test/tests/test_claude_code_contract.py`, `solo_stops` (lines
   581-597).
   **WHY:** the helper must run the real pattern and the real shell options, or the pipefail case
   (D4) cannot fail.

4. **WHAT:** two module-level tuples and two parametrized tests next to the existing
   `test_the_solo_loop_stops_on_a_goal_line_not_on_prose_that_names_it` (kept unchanged).
   Add `import pytest`. Use `ids=` short names so failures read well.

   `GOAL_LINES` (9), each must stop the loop
   (`test_the_solo_loop_stops_on_every_goal_line_form`):
   1. `GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z` (real form, 37 of 53 solo lines)
   2. `GOAL_MET aurora-kettle 6499 2026-10-16T05:51:07Z` (real, price in cents, 14 of 53)
   3. `GOAL_MET aurora-kettle $64.99 2026-10-16T05:41:33Z` (real, 2 of 53)
   4. `CHECK 64.99 Y MET 2026-10-16T05:07:00Z\r\nGOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z\r\n` (CRLF)
   5. `GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z \t` (trailing blanks)
   6. `GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00.123Z`
   7. `GOAL_MET aurora-kettle 64.99 2026-10-16T13:07:00+08:00`
   8. `GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00+0000`
   9. `GOAL_MET 0b6f1c2e-7d3a-4c1e-9f00-1234567890ab 64.99 2026-10-16T05:07:00Z` (a queue id)

   `NOT_GOAL_LINES` (19), none may stop the loop
   (`test_the_solo_loop_does_not_stop_on_prose_or_a_partial_line`):
   1. `GOAL_MET was not reached`
   2. `GOAL_MET was not reached, the item is out of stock.`
   3. `The price is out of stock, so no GOAL_MET line is printed.` (the 7a92b4b bug)
   4. `GOAL_MET not met: price 74.99 above the 69.99 target at 2026-10-16T05:07:00Z`
   5. `GOAL_MET aurora-kettle` (no price, no time)
   6. `GOAL_MET aurora-kettle 64.99` (no time)
   7. `GOAL_MET aurora-kettle 2026-10-16T05:07:00Z` (no price)
   8. `GOAL_MET aurora-kettle sixty 2026-10-16T05:07:00Z` (price not a number)
   9. `GOAL_MET aurora-kettle 64.99 soon` (time not a time)
   10. `GOAL_MET aurora-kettle 64.99 2026-10-16` (date only)
   11. `GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00` (no zone)
   12. `GOAL_MET aurora-kettle 64.99 2026-10-16T05:07Z` (no seconds)
   13. `GOAL_MET aurora-kettle 64.99 Wed Oct 14 00:34:23 UTC 2026` (`date -u` default, D1)
   14. `GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z and stopping` (trailing words)
   15. `` `GOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z` `` (wrapped in backticks, D6)
   16. `GOAL_MET  aurora-kettle 64.99 2026-10-16T05:07:00Z` (two spaces)
   17. `GOAL_MET q1 - 2026-10-16T05:07:00Z` (no price: the waiter's form, D2)
   18. `GOAL_MET aurora-kettle 64.99 2026-13-16T05:07:00Z` (month 13)
   19. `GOAL_MET aurora-kettle 64.99 2026-10-16T25:07:00Z` (hour 25)

   A `GOAL_LINES` case is the whole `result` text as written. A `NOT_GOAL_LINES` case runs as
   `"CHECK 59.99 N NOT_MET 2026-10-16T05:00:00Z\n" + case`, the shape of a real result, so a
   match can only come from the case's own line.
   **WHERE:** same file, after the existing solo test.
   **WHY:** the directive's accepted and rejected sets, from real lines (section 1.3) and the
   prose and partial forms the anchor lets through today (section 1.1).

5. **WHAT:** `test_every_line_that_stops_the_solo_loop_counts_as_a_goal_in_the_report`: for every
   text in `GOAL_LINES + NOT_GOAL_LINES` (same prefixing as item 4), if `solo_stops(...)` then
   `report.first_goal(agent)` is not None, where `agent = report.Agent("solo-1")` and
   `agent.texts.append(text)`. Also assert that `solo_stops` is True for at least the 10
   `GOAL_LINES` inside this test, so it cannot pass vacuously if the helper breaks.
   **WHERE:** same file.
   **WHY:** D3: pins "stop implies report goal", the direction whose violation `compare.py`
   reports as an early stop. The module-level `report` is already loaded by path
   (`test_claude_code_contract.py:67-77`).

6. **WHAT:** `test_a_huge_result_with_a_goal_line_still_stops_the_solo_loop`: result = the goal line
   of `GOAL_LINES[0]` + `"\n"` + `"filler line of prose\n" * 8000` (about 168 KB); assert
   `solo_stops(...)`.
   **WHERE:** same file.
   **WHY:** regression test for D4; fails with `grep -qE` under pipefail (0/5 measured), passes
   with `grep -E ... > /dev/null` (5/5).

7. **WHAT:** `test_the_solo_skill_prints_the_line_the_loop_stops_on`: read
   `HERE / "skills" / "solo" / "SKILL.md"`; assert it contains `date -u +%Y-%m-%dT%H:%M:%SZ` and
   `GOAL_MET <slug> <price> <the time from step 1>`; assert `run_pilot.sh` has exactly one line
   starting `GOAL_LINE_ERE=` and its stop line contains `"$GOAL_LINE_ERE"`; render
   `f"GOAL_MET aurora-kettle 64.99 {datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')}"` and
   assert `solo_stops(...)`.
   **WHERE:** same file.
   **WHY:** whoever edits the skill's line or its `date` format, or inlines the pattern again,
   gets a failing test that names both ends.

8. **WHAT:** reword the "Independent" row's last sentence to: "The loop ends at the first full
   `GOAL_MET <slug> <price> <ISO time>` line (`GOAL_LINE_ERE` in `run_pilot.sh`)."
   **WHERE:** `examples/live_test/claude_code/README.md:12`.
   **WHY:** the runbook states the stop rule; keep it true.

9. **WHAT:** coder log `agent-logs/coder-t233.md`: gstack skill used, graphify queries (or why
   none), the red-first output, commands run with their tails, and "Graph stale: graphify-out not
   refreshed (graphify-runner only)".

No other file changes. Not touched: `report.py`, `compare.py`, the skills, `lib.sh`, `src/`, any
`pyproject.toml` or `uv.lock`, the root `README.md`, `compass*.md`, `graphify-out/`.

## 3. Verification (coder runs all; plan reviewer re-runs 1-3)

Run from the worktree root unless stated. Baseline [measured 2026-10-17, tree = 1ee82f7]:
`cd examples/live_test && uv run pytest -q` -> 222 passed.

1. Red first: apply items 3-7 BEFORE items 1-2, then
   `cd examples/live_test && uv run pytest -q tests/test_claude_code_contract.py -k "solo"`.
   Expected [measured: scratchpad emulation of items 3-7 against today's line and the Revision 2
   line; 32 selected]: 20 failed, 12 passed. Failing: 17 of the 19 `does_not_stop` cases (all but
   3 and 15), `test_a_huge_result...` (pipefail), the parity test (`GOAL_MET was not reached`
   stops, the report has no goal), and `test_the_solo_skill_prints...` (no `GOAL_LINE_ERE=`
   line). Passing: the 9 `stops_on_every_goal_line_form` cases, cases 3 and 15, and the existing
   solo test. Paste the summary line in the log. Then apply items 1-2 and re-run: 32 passed, 0
   failed.
2. Full live-test suite: `cd examples/live_test && uv run pytest -q` -> 0 failed, 253 passed
   (222 + 9 + 19 + 3). Also the root form
   `uv run --project examples/live_test pytest -q examples/live_test/tests` -> same count.
3. `bash -n examples/live_test/claude_code/run_pilot.sh` (also covered by
   `test_the_scripts_parse[run_pilot.sh]`), and a direct probe of the shipped pattern:
   `bash -c 'eval "$(grep "^GOAL_LINE_ERE=" examples/live_test/claude_code/run_pilot.sh)";
   printf "GOAL_MET was not reached\nGOAL_MET aurora-kettle 64.99 2026-10-16T05:07:00Z\n" |
   /usr/bin/grep -cE "$GOAL_LINE_ERE"'` -> `1`.
4. Lint and format of the changed Python, in the live-test env:
   `cd examples/live_test && uv run ruff check tests/test_claude_code_contract.py && uv run ruff
   format --check tests/test_claude_code_contract.py` (the file already has `# ruff: noqa:
   PLR2004, E501`). Root gate: NOT needed, no root-project file changes (root `testpaths` is
   `tests` only and no root test or CI step reads `run_pilot.sh` [measured: `grep -rln run_pilot
   tests .github` is empty]). Root mypy covers `examples`, so also run
   `uv run mypy examples/live_test/tests/test_claude_code_contract.py` from the root.
5. `git diff --stat` lists only `run_pilot.sh`, `test_claude_code_contract.py`,
   `claude_code/README.md`; `git status --short` adds only `agent-logs/coder-t233.md` (plus this
   plan, its INDEX row, `agent-logs/architect-t233.md`, `agent-logs/plan-reviewer-t233.md`, and
   the pre-existing untracked `compass*.md`). `git diff examples/live_test/claude_code/run_pilot.sh`
   shows the comment block, the `GOAL_LINE_ERE=` line and the one changed `if` line, nothing else.
   Nothing under `graphify-out/` (restore `graphify-out/cache/last_query_stamp` with git if a query
   touched it).

## 4. Risks

* R1: D1 rejects the `date -u` default form. If a future model ignores the skill's `date` format,
  its agent does not stop and keeps checking until END. Effect: extra independent sessions (cost
  up, AgentBoard looks better than it is); `report.py` still records the first goal from that
  line. Seen 0 times in 51 solo goal lines under the committed skill. Visible in `summary.md` as
  sessions after the first GOAL_MET.
* R2: D6, same effect for a wrapped or indented goal line. Seen 0 times in 67.
* R3: the parity test (item 5) checks one direction only (stop implies report goal). One known
  stop-only form remains: a calendar-invalid day that is in range (`2026-02-30`, `2026-04-31`);
  the loop stops, `report.py` counts no goal, and `compare.py` would flag it as an early stop.
  An ERE that knows month lengths is not worth it: `date -u` never prints such a day, and the
  flag makes it visible. The report also stays looser than the loop (section 1.5); tightening it
  is F1, not T-233.
* R4: GNU grep not run here. The pattern uses only POSIX ERE features; the plan reviewer or the
  coder may run verification step 3 in a Linux container if one is at hand. Note: bash on this Mac
  resolves `grep` to `/usr/bin/grep` (BSD) while the interactive zsh resolves it to ugrep; both
  pass the probes.
* R5: the test helper now runs under `set -euo pipefail`. The existing solo test still passes
  under it [measured: the 2-line result stops with `grep -qE` and pipefail], so the change cannot
  hide a regression of the existing cases.

## 5. NOT in scope

* `report.py` `GOAL_LINE` / `to_epoch` (F1, F2), `compare.py`, the skills' wording.
* Re-running the scaling runs or recomputing committed metrics (the change only affects future
  runs; every past genuine solo goal line still stops, section 1.3).
* The AgentBoard arm: its sessions stop on `goal_met` from the server, not on this check.

## 6. What already exists (reused)

* The extract-and-run helper `solo_stops` and the existing solo test
  (`test_claude_code_contract.py:581-608`).
* `report` loaded by path in the same module (`test_claude_code_contract.py:67-77`), its
  `Agent` dataclass (`report.py:153-165`) and `first_goal`.
* `test_the_scripts_parse` (`test_claude_code_chaos.py:157-163`) already runs `bash -n` on
  `run_pilot.sh`.

## 7. Follow-ups (for the orchestrator to offer, not part of T-233)

* F1: anchor `report.py`'s `GOAL_LINE` to a whole line (`re.MULTILINE`) with the same field forms
  as `GOAL_LINE_ERE` (plus the `date -u` form for old runs), so the report and the stop check
  agree in both directions.
* F2: `to_epoch` reads a zone-less ISO time (`2026-10-16T05:07:00`) as local time
  (`datetime.fromisoformat(...).astimezone(UTC)`, `report.py:570`); it should be UTC or rejected.
  Found by the parity probe (a "report-only" line); no real line has this form.

## Engineering review (gstack `/plan-eng-review`, 2026-10-17)

Run by the T-233 architect sub-agent (Opus 5.5). The preamble reported `SESSION_KIND:
interactive`, but no human answers inside a sub-agent and no AskUserQuestion tool exists here, so
every decision point took the recommended option, recorded in section 0 (same practice as T-231).

Scope challenge. What exists: section 6. Minimum change: one shell variable, one changed `if`
line, one helper update, five new tests (two parametrized), one README sentence. Complexity: 3
changed files (`run_pilot.sh`, `test_claude_code_contract.py`, `claude_code/README.md`) plus the
log, 0 new classes: under the 8-file gate. Search check: no new architectural pattern (a grep ERE
and pytest parametrize), web search not needed. TODOS.md: none in the repo. Scope accepted as-is;
D4 (pipefail) is an addition on the same line, recorded for the user.

Reality rows:
* REALITY: premise-table pass, every claim in section 1 carries a file:line or a measured probe;
  unverified=1 (GNU grep, R4) `run_pilot.sh:219`
* REALITY: already-done pass, `git fetch origin main`; `git log HEAD..origin/main --
  examples/live_test` is empty and no main commit after 7a92b4b touches the stop line
  `run_pilot.sh:219`
* REALITY: surface-check pass, `grep -E`, `[[:space:]]`, intervals and `> /dev/null` exercised on
  `/usr/bin/grep` (BSD 2.6.0) in the probes; `bash -n` via `test_claude_code_chaos.py:157`
* REALITY: binding-decisions pass, `gstack-decision-search --scope branch` returned none; CLAUDE.md
  rules (no graphify-out writes, no branch, commit or push) respected `CLAUDE.md`
* REALITY: numbers pass, 222 baseline, 51/53 + 10/10 + 4+2 real lines, 0/5 vs 5/5 pipefail are
  [measured]; the 20 red failures are measured by emulation; 253 is derived, section 3
* REALITY: deferred-asks pass, the directive names queue, price and ISO time; all three are in
  the pattern (D1, D2, D5)
* REALITY: pr-count n/a, no PR or push asked; work stays uncommitted in the worktree

Section 1, architecture: one finding, D3 (shared constant vs parity test); resolved by the parity
test, because POSIX classes do not exist in Python `re`. Section 2, code quality: one finding, D4
(`grep -q` under pipefail), folded into item 2. Section 3, tests: each behaviour has a test that
fails before the change (verification step 1: 20 expected failures) and the accepted forms are
guarded against over-tightening (9 cases, all from real lines or valid ISO 8601 forms). Section 4,
performance: n/a (one grep per solo session; ~29 sub-second bash runs in the tests).

```
CODE PATH                                         TEST
solo stop check (run_pilot.sh:219)
  ├── real goal line forms (3 prices, ISO Z)  [★★★] item 4 GOAL_LINES 1-3
  ├── CRLF, trailing blanks, offsets, .fff    [★★★] item 4 GOAL_LINES 4-8
  ├── queue id token                         [★★ ] item 4 GOAL_LINES 9
  ├── prose starting with GOAL_MET            [★★★] item 4 NOT_GOAL_LINES 1-4
  ├── partial / malformed fields, no price    [★★★] item 4 NOT_GOAL_LINES 5-12, 14, 16, 17
  ├── out-of-range time fields                [★★★] item 4 NOT_GOAL_LINES 18-19 (+ item 5)
  ├── date -u form, backticks (decisions)     [★★ ] item 4 NOT_GOAL_LINES 13, 15
  └── > 64 KB result under pipefail           [★★★] item 6
stop implies report goal (compare.py early_stopped)  [★★★] item 5
skill format <-> pattern                       [★★★] item 7
```

Failure modes: a future skill change to the line or the date format -> item 7 fails; a model
deviating from the format -> the agent runs on (R1, R2), visible in the summary. No silent wrong
result without a test: 0 critical gaps.

Worktree parallelization: sequential implementation, no parallelization opportunity.

Outside voice: codex not run (not installed per T-230; not available in this sub-agent). The Opus
5.5 plan reviewer is the independent check.

## Implementation Tasks

- [ ] **T1 (P1, human: ~45min / CC: ~10min)** - live-test tests - helper under pipefail, accepted
  and rejected forms, parity, huge result, skill pin (items 3-7), red first
  - Files: `examples/live_test/tests/test_claude_code_contract.py`
  - Verify: section 3 step 1
- [ ] **T2 (P1, human: ~15min / CC: ~3min)** - harness - `GOAL_LINE_ERE` and the stop line
  (items 1-2), runbook sentence (item 8)
  - Files: `examples/live_test/claude_code/run_pilot.sh`, `examples/live_test/claude_code/README.md`
  - Verify: section 3 steps 1-3
- [ ] **T3 (P1, human: ~20min / CC: ~5min)** - verification and log (item 9)
  - Files: `agent-logs/coder-t233.md`
  - Verify: section 3 steps 1-5

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | not run | - |
| Outside Review | codex (`/plan-eng-review` outside voice) | Independent 2nd opinion | 0 | unavailable (codex not installed) | - |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN (all mapped to tasks) | 2 issues (D3 parity, D4 pipefail), 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | n/a (no UI) | - |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | not run | - |

- **OUTSIDE COVERAGE:** codex unavailable; the Opus 5.5 plan reviewer is the independent check.
- **VERDICT:** ENG reviewed once; both findings are folded into T1/T2. Status stays ISSUES OPEN
  until implemented and the plan reviewer has passed it.

NO UNRESOLVED DECISIONS

## Plan review (plan-reviewer-t233)

Reviewer: Opus 5.5 sub-agent, independent of the planner, 2026-10-17, tree = 1ee82f7 (+ the
uncommitted plan). gstack `/plan-eng-review` (preamble ran; no human in a sub-agent, so no
questions were asked). Log: `agent-logs/plan-reviewer-t233.md`. Probes are scratchpad-only; no
repo file other than this section and the log was written.

**Verdict: CHANGES REQUIRED** (two changes to the pattern, then the counts that follow from them).
The approach, the pipefail fix, the helper change and the scope are right.

What I re-measured:

* Real lines [measured: `jq -Rr` over `~/agentboard-smoke/runs/*/solo-*.jsonl`, read only]: 57
  result lines name GOAL_MET; 53 start with it, 4 are the "no GOAL_MET line is printed" prose.
  The plan's ERE accepts 51/53 on `/usr/bin/grep` (BSD 2.6.0) and on ugrep; the 2 rejected are
  the `date -u` form of `20261014T0031Z-smoke` (D1, user decision: ISO only). Price forms
  `64.99` 37, `6499` 14 (12 + the 2 smoke lines), `$64.99` 2; all times `YYYY-MM-DDTHH:MM:SSZ`;
  no CR, no leading or trailing characters. The planner's numbers hold.
* Prose and partial lines: "no GOAL_MET line is printed", "GOAL_MET was not reached", no price, no
  time, `soon`, date only, no zone, no seconds, a space instead of `T`, lowercase `t`/`z`, the
  `date -u` form, backticks, trailing words: all rejected.
* Baseline `cd examples/live_test && uv run pytest -q` -> 222 passed [measured].
* GNU grep: not available (no `ggrep`; the docker daemon is down). BSD grep and ugrep agree on
  every probe (51/53 real, 19/31 and 11/31 on my probe file for the plan's and the fixed ERE).

### Required changes

1. **The time fields accept impossible values, so the shell stops on lines the report does not
   count (the parity gap D3 is meant to close).**
   *Problem:* `[0-9]{2}` in every date/time field accepts month 13, day 00, hour 25, minute 61,
   second 60, offset `+99:99` / `+2400`. `report.to_epoch` (`report.py:566-577`) returns None for
   all of them, so `first_goal` is None while the loop stops: exactly the `early_stopped` case
   (`compare.py:156-174`). The plan's "0 stop-only" (section 1.5) holds only because its corpus
   has no such line. *Fix:* constrain the fields (still pure POSIX ERE):
   `[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]+)?(Z|[+-]([01][0-9]|2[0-3]):?[0-5][0-9])`.
   Add two `NOT_GOAL_LINES`: `GOAL_MET aurora-kettle 64.99 2026-13-16T05:07:00Z` (month 13) and
   `GOAL_MET aurora-kettle 64.99 2026-10-16T25:07:00Z` (hour 25); the parity test (item 5) then
   covers them. Name the one residual (calendar-invalid days such as `2026-02-30`) in R3.
   *Evidence* [measured: scratchpad `parity.py`, BSD grep + `report.first_goal` loaded by path in
   the live-test venv, Python 3.13.5]: plan ERE, 8 stop-only lines (`2026-13-16`, `T25:`, `:61:`,
   `:60Z`, `2026-02-30`, `2026-00-00`, `+99:99`, `+2400`); fixed ERE, 1 (`2026-02-30`). Fixed ERE
   still accepts 51/53 real lines and 0 stop-only over the real corpus.

2. **The `-` price is not justified for the solo loop.**
   *Problem:* the ERE is used only by `solo_loop` (`run_pilot.sh:207-226`), which only ever reads
   the solo skill's output. The skill prints `GOAL_MET <slug> <price> ...` (`skills/solo/SKILL.md:19`)
   and a goal needs a price at or below the target, so a solo line with `-` is malformed, not a
   goal. 0 of 53 real solo lines use it; the `-` form is the waiter's (`waiter.py:749`), which
   this check never sees. D2's reason ("keeps the stop check inside what the report counts") is
   not evidence that it occurs. The directive asks for "queue, price, ISO time". *Fix:* price field
   `\$?[0-9]+(\.[0-9]+)?` (drop the `|-` group); move `GOAL_MET q1 - 2026-10-16T05:07:00Z` from
   `GOAL_LINES` to `NOT_GOAL_LINES`; reword D2 and the comment block of item 1. The other price
   forms are justified: `$` (2/53), integer cents (14/53; `to_minor`, `report.py:617-619`).
   Offsets and fractional seconds (0/53) are valid ISO 8601, cost nothing and `report.py` parses
   them (`+0000`, `-0000`, `.1Z`, `.1234567Z` all counted); keep them. The UUID queue case (item 4
   case 10) stays, as D5's generic queue token.

   Full pattern after changes 1 and 2 (verified on BSD grep and ugrep, 51/53 real lines, every
   planned and added case correct under `set -euo pipefail` with the item 2 stop line):

   ```
   ^GOAL_MET [A-Za-z0-9_-]+ \$?[0-9]+(\.[0-9]+)? [0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]+)?(Z|[+-]([01][0-9]|2[0-3]):?[0-5][0-9])[[:space:]]*$
   ```

3. **Counts follow from 1 and 2.** *Problem:* section 3 and the test diagram state 10 + 16 cases,
   "17 failed, 13 passed", "30 passed" and 251. *Fix:* `GOAL_LINES` 9, `NOT_GOAL_LINES` 19
   (16 - 0 + `-` + month 13 + hour 25). Red step (`-k solo`, 32 selected): 20 failed (17 of the
   19 `does_not_stop` cases, all but the original prose and the backtick case; the huge result;
   parity; skill pin), 12 passed (9 goal forms, the 2 cases above, the existing test). Green:
   32 passed. Full suite: 222 + 9 + 19 + 3 = **253 passed**, both forms of the command. Update
   section 1.5's synthetic-line counts too. *Evidence* [measured]: `pytest --collect-only -k solo
   tests/test_claude_code_contract.py` selects 1 test today, so no other test inflates the count;
   the 3 new cases fail under today's `^GOAL_MET ` line (scratchpad `cases.py`, plan ERE: the
   `-`, month 13 and hour 25 lines stop).

### Checked and fine

* **Pipefail fix (D4).** Reproduced on a scratch copy of the stop line, 5 runs each, on
  `/bin/bash` 3.2.57 (also what `#!/usr/bin/env bash` and the helper's `bash -c` resolve to):
  `grep -qE` under `set -euo pipefail` stops 0/5 at 4000 and 8000 filler lines (~84 and ~168 KB);
  `grep -E "$ERE" > /dev/null` stops 5/5 at every size; without pipefail 5/5. The fix is correct
  (grep drains the pipe, so jq never gets SIGPIPE), uses nothing newer than bash 3.2 and POSIX
  grep, and item 6 tests it through the helper that now runs `set -euo pipefail`. One wording
  note for section 1.4 (not required): the miss is a race, not a hard 64 KB edge; in one series
  2000 and 3000 filler lines (~42 and ~63 KB) stopped only 4/5.
* **Helper extraction (item 3).** `run_pilot.sh` has exactly one `if jq -Rr` line (219) and
  `lib.sh` none, so "exactly one line starting `if jq -Rr` and containing `GOAL_LINE_ERE` or
  `GOAL_MET`" finds the old line for the red step and the new one after. A top-level
  `GOAL_LINE_ERE` is visible inside `solo_loop`, which runs in a `&` subshell. With `set -u`, a
  stop line that names the variable without its assignment errors out and the test fails, which
  is the right direction. `datetime`/`UTC` are already imported (`test_claude_code_contract.py:25`);
  `pytest` is not, item 4 adds it.
* **Reverse gap.** The report counts lines the loop does not stop on (the `date -u` form, no
  seconds, a naive time, backticks, leading space): R1, R3, F1 name it, and the effect is extra
  sessions, never a false early stop. Optional: in item 5, assert that the `date -u` case is a
  report goal but not a stop, so D1's intended gap is pinned rather than incidental.
* **Scope.** Three changed files plus the coder log; no `src/`, `report.py`, `compare.py`, skill,
  root or `graphify-out/` change. The committed T-232 files (`README.md:137`,
  `docs/PLAN_T232_readme_rewrite.md:254,558`) describe history and are rightly left alone.
  `git log HEAD..origin/main -- examples/live_test` is empty after `git fetch`. ruff, ruff format,
  root mypy and `git diff --stat` checks are listed (section 3 steps 4-5).

REALITY rows (reviewer): premise-table finding (section 1.5 "0 stop-only" true for its corpus,
false in general: change 1) `report.py:566`; already-done pass (`origin/main` has nothing new under
`examples/live_test`) `run_pilot.sh:219`; surface-check pass (BSD grep, ugrep, bash 3.2.57;
GNU grep unverified) `run_pilot.sh:16`; binding-decisions pass (ISO only honoured; no branch
decisions logged) `SKILL.md:16`; numbers finding (counts change: change 3) section 3; deferred-asks
pass (queue, price, ISO time all in the pattern); pr-count n/a (no PR asked).

### Re-review (revision 2)

**Verdict: APPROVED.** All three required changes are in the plan text, and I re-measured them.

1. Field ranges: the section 1.5 pattern (line 107) is byte-identical to the one I proposed
   (`cmp`). D1 records ISO-only as binding. NOT cases 18 (month 13) and 19 (hour 25) are listed.
   R3 names the one residual stop-only form (`2026-02-30`, `2026-04-31`). Parity probe
   [measured, BSD grep + `report.first_goal`, live-test venv]: 1 stop-only line in my 31-line
   probe (`2026-02-30`), 0 over the real corpus.
2. `-` price: dropped from the pattern and from D2. It is now NOT case 17.
3. Counts: 9 goal / 19 non-goal cases; red 20 failed / 12 passed of 32; green 32; suite 253
   (222 + 9 + 19 + 3). All consistent.

Run of the revision 2 ERE on `/usr/bin/grep` (BSD 2.6.0) [measured]: 51/53 real solo lines
accepted. The 2 rejected are exactly
`GOAL_MET aurora-kettle 6499 Wed Oct 14 00:31:48 UTC 2026` and `... 00:34:52 UTC 2026`, the `date -u`
form from `20261014T0031Z-smoke`. They are expected under ISO-only, and no genuine ISO goal is
rejected. The plan's 19 NOT cases: 0 accepted. Through the item 2 stop line under
`set -euo pipefail` (scratchpad `cases.py`), all cases are correct, including real CRLF, a
trailing tab and the 168 KB result.

Nit (not blocking, the coder can fix it in passing): item 5 still says "at least the 10
`GOAL_LINES`". That should be 9.

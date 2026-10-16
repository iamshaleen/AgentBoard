# Review: scaling smoke-test harness changes (uncommitted, 2026-10-16)

Reviewer: Opus 5.5 (gstack `/review`, adapted to an uncommitted diff, report only).
Scope: `examples/live_test/claude_code/{lib.sh,run_pilot.sh,report.py,README.md}`,
`examples/waiter/{waiter.py,README.md}`, `examples/live_test/tests/test_claude_code_{report,contract}.py`,
`tests/test_waiter.py`. Plan: `docs/live-test/runs/20261016-scaling/PREREG.md`.

**Verdict: ship for the runs.** No blockers. Two should-fix items: S1 is a check to make on the
priced pilot before the series (it is not a code defect), and S2 is a gap in the metrics output.
Neither changes turn behaviour.

## Evidence

* `uv run pytest examples/live_test/tests/test_claude_code_report.py examples/live_test/tests/test_claude_code_contract.py tests/test_waiter.py -q`: **126 passed** (22.5 s).
* `ruff check` and `ruff format --check` on the changed Python files: clean. `mypy waiter.py report.py`: no issues. `bash -n run_pilot.sh lib.sh`: OK.
* Replay (static fixture, zero spend): I ran `report.py <run> --call-totals ... --metrics ...` on a scratch run built from the 10-14 run's `meta.json` and `status-history.json`, plus one solo log. Exit 0. `wrong_statuses()` matches the record section's `wrong` column (AgentBoard 0 of 14).
* No `claude -p` run and no live waiter run.

## Focus questions

**Does the waiter change alter turn behaviour, timing, retries or leases?** No. `_fetch`
(waiter.py:657-659) adds one synchronous `_record("poll")` before the request. It runs only when
`config.log_polls` is set. `_get`'s loop, the `_until_reached` check before the fetch, backoff, 429
handling and the lease and kill logic are unchanged. Hooks are awaited inline (`_run_with_event`),
so no poll runs during a turn, and poll lines cannot interleave with a claude stream in the shared
`$RUN/<agent>.jsonl`. I/O failure is safe: `file_sink` (waiter.py:471-484) catches `OSError`,
falls back to stderr and warns once, so a log failure cannot stop the waiter. The cost is one
open/append/close per request, a few to a few dozen per agent per run, so it is negligible.

**Does `ENABLE_TOOL_SEARCH=false` reach claude, and only the AB arm?** Yes. It is emitted as
`export ENABLE_TOOL_SEARCH=false` into the generated turn program (lib.sh:66), before the
`"$CLAUDE_BIN" -p` line. `${AB_TOOL_PRELOAD:-1}` is safe under `set -u`. A contract test runs a
fake claude and checks that it sees `TS=false`. The solo loop and `AB_MODE=session` do not use
`turn_wrapper`, so neither arm is affected. See N1 and N2 for edge cases.

**Are report.py's existing semantics unchanged?** Yes. `wrong_readings`, `detection_delays` and
`median_delay` are pure extractions with the same logic as before (upper-middle median). Poll lines
are `type: waiter`, so they only touch `waiter_events` and never count as model, tool or MCP calls.
`call-totals.json` keeps `totals` and `per_agent` as before; `waiter_polls` sits beside them. The
arg parser handles `RUN --call-totals X --metrics Y` (the pilot's order) and either flag alone.

**Will run_pilot.sh work at AB=12 SOLO=12?** Yes, as far as static review can tell. The new
lines are a validated `0|1` knob, one `--argjson`, and one more flag in the `report.py`
continuation. Nothing changes in the array or loop code.

## Findings

### Blockers

None.

### Should-fix

**S1 [confidence 5/10, verify on the pilot] lib.sh:66, README.md:33. `ENABLE_TOOL_SEARCH=false`
preloads every deferred tool, not just `publish_status`.**
With tool search off, Claude Code puts the schema of every MCP tool the server exposes into the
first request. Here that is the default `/mcp` toolset (`whoami`, `wait_for_change`,
`publish_status`, `get_latest_status`, `create_queue`, `leave_queue`), plus any built-in tools that
Claude Code itself defers. `--allowedTools` limits permission, not context. Only
`--disallowedTools` removes tools from context, and the turn `DENY` list (run_pilot.sh:151) has
only `WebFetch WebSearch Bash(curl:*)`.
Failure scenario: the ToolSearch call disappears (H4's `ToolSearch = 0` passes), but every one of
the ~4 calls per turn carries a few thousand more prompt tokens. The warm-turn cost then misses
PREREG's $0.115 prediction for a reason that has nothing to do with scaling.
Fix, either:
- add the other five `mcp__agentboard__*` tools to the turn session's disallowed list, or
- point the turn MCP config at a tools-limited URL.

Either way, in the three-item priced pilot, compare the init event's `tools` array and the first
call's `cache_creation_input_tokens` against the 10-14 run before freezing the predictions. The
README sentence ("loads `mcp__agentboard__publish_status` in the first request") should then say
what is actually loaded.

**S2 [confidence 8/10] report.py:753-772. `metrics.json` drops the estimate flag and the
side-call cost.**
`agent_row` returns stats, but `metrics()` uses only `cost`. The `estimated` flag from `cost()`
(report.py:273) and the side-call cost are lost. PREREG's metric table says "`est` marks a killed
session". In `metrics.json`, a killed turn session (likely at the end of a run with
`--kill-grace-seconds 5`) is silently estimated. If `fit_rates` returns None, it costs $0.
Failure scenario: a chart built from `metrics.json` shows an AgentBoard arm cost that is partly
fitted, or under-counted, with no marker. H1 and H2 (cost flat in N, about 1/N per agent) are
judged on that number.
Fix: per arm, add:
- `agents_cost_estimated` (or `unfinished_sessions`: `sum(len(a.unfinished))`)
- `side_cost_usd`
- `rates_fitted: bool`

Add a test with an unfinished session.

### Nits

**N1 run_pilot.sh:167. `ab_tool_preload` is recorded as `true` in `AB_MODE=session`, where it has
no effect.** A later reader of `meta.json` or `metrics.json` would think the session-mode baseline
ran with preload. Record `($preload == 1 and $mode == "waiter-llm")`, or null outside waiter mode.

**N2 lib.sh:66. `AB_TOOL_PRELOAD=0` does not unset an inherited `ENABLE_TOOL_SEARCH`.** The solo
arm also inherits whatever the operator's shell exports. If the operator has
`ENABLE_TOOL_SEARCH=false` (or `true`) set globally, the "off" arm and the independent arm are not
what meta says. Fix: emit `unset ENABLE_TOOL_SEARCH` in the `0` branch. Optionally, make
run_pilot.sh warn or die in pre-flight when it is already set.

**N3 report.py:750-752. `metrics()` skips an arm with no agent logs.** That arm's
`wrong_published_statuses`, which come from the server record and not the logs, are dropped too.
Reproduced: with solo logs only and the 10-14 history, the AgentBoard arm is missing from
`metrics.json`, but the record has 14 AgentBoard statuses. This is rare (all AB waiters failed),
and the report's warnings already flag missing logs. Still, emit the arm with `agents: 0` when the
history has statuses for it.

**N4 report.py:754-772. `metrics.json` has no wake, verification-wake, hook-failure,
skipped-turn or waiter-error counts.** PREREG's "Sessions" and "Lease health" rows read these from
`summary.md`. That works, but the file README describes as "the numbers a chart needs" is
incomplete for the AB arm's turn count.

**N5 Test gaps that matter for the runs:**
- No CLI test with both `--call-totals` and `--metrics` together, which is the pilot's exact
  invocation. I verified it by hand, but it has no test.
- No `metrics` test with a non-zero `wrong_published_statuses`, a non-null
  `median_detection_delay_s`, or a solo-only run.
- No waiter test that a retried request (5xx, 429, network error) writes one `poll` line per
  attempt, although README.md documents "retries included".
- `test_the_turn_program_turns_mcp_tool_search_off_by_default` depends on `AB_TOOL_PRELOAD` being
  unset in the test runner's environment. `scratch_env` may or may not scrub it. Set it explicitly
  for determinism.

**N6 PREREG.md "Metrics and their source".** The copy list names `summary.md`, `meta.json`,
`call-totals.json` and `status-history.json`, but not the new `metrics.json`. Add it to the files
copied into `docs/live-test/runs/20261016-scaling/<NvN>/`.

## Not covered

* No live `claude -p` (spend forbidden), so S1's token effect is unverified.
* No real waiter against a live server. Only the in-process served test.
* Review Army specialists, exploratory QA probes and the adversarial pass of the full `/review`
  skill were not run. They do not fit a report-only, zero-spend review of a small harness diff.
* Gate scan and the review-log persistence steps were skipped, because they target a committed
  branch diff.

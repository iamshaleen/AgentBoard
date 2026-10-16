# coder-scaling (Sonnet 5.5 implementer)

## Changed
- `examples/live_test/claude_code/lib.sh`: `turn_wrapper` emits `export ENABLE_TOOL_SEARCH=false` when `AB_TOOL_PRELOAD` is 1 (default); `start_waiter` passes `--log-polls`. Independent arm untouched.
- `run_pilot.sh`: `AB_TOOL_PRELOAD` knob (0|1, validated), `ab_tool_preload` (bool) in meta.json, `--metrics $RUN/metrics.json`.
- `examples/waiter/waiter.py` + README: opt-in `--log-polls` -> `{"event":"poll","text":"state"|"wait"}` line before every HTTP request to the wait endpoint (retries included). Opt-in so existing waiter log contracts/tests are unchanged. The waiter did NOT log polls before.
- `report.py`: Waiter table column `waiter polls`, "Waiter, all agents" line, a polls line under Call totals; `call-totals.json` gets `arms.<arm>.waiter_polls` and `waiter_polls_per_agent` (outside `totals`/`per_agent`, so call counts are unchanged); new `--metrics FILE` -> `metrics()`; refactors `wrong_readings`, `detection_delays`, `median_delay` (same semantics).
- Tests: `test_claude_code_report.py` (+3, 5 table-row asserts gain the polls column), `test_claude_code_contract.py` (+4, 1 row, `--log-polls` in help), `tests/test_waiter.py` (+1, `make_waiter(log_polls=)`).
- README (claude_code, waiter), PREREG.md (poll field names only).

## Tool-preload evidence
claude 2.1.165. `strings` on the binary: `ENABLE_TOOL_SEARCH` present; mode function: value `auto`/`auto:N` -> auto modes, truthy -> "tst", falsy (`false`) -> "standard" (tool search off; log text "[ToolSearch:optimistic] mode=standard ... result=false"). So `false` disables deferred-tool loading. Not run against a live session (no spend); the contract test checks the generated program exports it and a fake claude sees `ENABLE_TOOL_SEARCH=false`.

## Tests
`uv run pytest examples/live_test/tests/test_claude_code_report.py examples/live_test/tests/test_claude_code_contract.py tests/test_waiter.py`: 126 passed. ruff check + ruff format clean on the 5 .py files; mypy examples/waiter + report.py clean; `bash -n` on run_pilot.sh, lib.sh ok.

## graphify / gstack
graphify query "turn_wrapper report.py waiter jsonl" returned only live_test/analyze.py nodes (not the claude_code harness): not helpful, fell back to Read/Grep. gstack: none fit plain implementation; no test failed unclearly, /investigate not needed. Graph stale (code and docs changed; not refreshed).

## Review fixes (docs/reviews/scaling-harness-review.md)
- S1: lib.sh `TURN_EXTRA_DENY` (wait_for_change, whoami, create_queue, get_latest_status, leave_queue = CORE_TOOL_NAMES minus publish_status, confirmed in src/agentboard/mcp_server/server.py) appended to the turn program's DENY only; solo/session unchanged. README fixed. Contract test also compares against CORE_TOOL_NAMES.
- S2/N4: metrics.json per arm adds side_cost_usd, cost_estimated, unfinished_sessions, rates_fitted, wakes, verification_wakes, hook_failures, skipped_turns, waiter_errors.
- N1: ab_tool_preload = (preload==1 and mode==waiter-llm). N2: AB_TOOL_PRELOAD=0 emits `unset ENABLE_TOOL_SEARCH`; solo subshell unsets it.
- N3: arm without logs appears (agents 0) if the record has statuses for it. N5: tests added (both flags together, wrong statuses/detection/solo-only, estimate flags, retried request = one poll line per attempt, explicit AB_TOOL_PRELOAD). N6: PREREG copy list names metrics.json.
- Tests: 131 passed (3 files). ruff check/format and mypy clean, bash -n ok. Graph stale.

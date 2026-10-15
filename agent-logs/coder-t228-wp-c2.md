# coder-t228-wp-c2 (T-228 WP-C2: chaos mode on the Claude Code pilot)

Haiku 5.5 coder, 2026-10-15. Scope: WP-C2 files only; no commits, no branches, no push, no real
`claude -p` run (zero spend).

## Orientation
- graphify: `graphify query "claude code pilot run_pilot chaos report judge"` and
  `graphify query "mcp tools profile all core tools/list chaos"`. Both returned mostly unrelated
  nodes (the old live-test harness, admin.py) and were truncated; they did not help. Fell back to
  Read/Grep on the source (the graph predates T-226 files, as the brief warned).
- graphify-out/ was not written. Graph is stale for every file in this WP (note: "graph stale").
- gstack: no skill fits implementation; none run for coding. Reviewer `/review` and `/cso` are the
  later review stage (plan 7).

## Files
Created:
- examples/live_test/claude_code/run_chaos.sh
- examples/live_test/claude_code/skills/chaos/SKILL.md (2,309 chars, ASCII, `name: chaos-probe`)
- examples/live_test/tests/test_claude_code_chaos.py (35 tests)
- tests/test_chaos_offline.py (3 tests, root project)
- agent-logs/coder-t228-wp-c2.md (this file)

Changed:
- examples/live_test/claude_code/lib.sh: `die` prefix from `$SCRIPT_NAME` (default `run_pilot`, so
  the pilot's messages are unchanged); added `mcp_config`, `remove_secret_files` (moved verbatim),
  `check_caps`, `chaos_session`, `call_watchdog`.
- examples/live_test/claude_code/run_pilot.sh: two pure moves only (`remove_secret_files` body now
  in lib.sh; the inline MCP-config jq block is `mcp_config "$label" /mcp`).
- examples/live_test/claude_code/report.py: chaos judge (stdlib only): `chaos_calls`,
  `chaos_findings` (F1-F5), `write_chaos_files` (0600), `chaos_report`, `redact`; `report()` and
  `__main__` dispatch chaos runs first. Pilot paths untouched (ruff format changed only additions:
  354 insertions, 0 deletions).

Not touched: claude_code/README.md (WP-D2), profile.py/seed.py (WP-2), pyproject/uv.lock (WP-3),
live_test README/SMOKE (WP-4), T-229 harness files.

## Deviations from the brief / plan (and why)
1. The brief's `tests/test_claude_code_contract.py` does not exist at root; the pilot contract test
   is `examples/live_test/tests/test_claude_code_contract.py`. Run there.
2. `MODE_NOTES["chaos"]` was not added (plan 5.2). The orchestrator reported two failing pilot
   tests (`test_an_unknown_mode_is_named_not_guessed`, `..._old_waiter_gate_...`) because the
   "not one of session, waiter-llm" text changed. Fixed by keeping `MODE_NOTES` pilot-only; the chaos
   note lives in `chaos_report`. Pilot tests were not weakened.
3. F3 (`accepted_foreign_mutation`) excludes `join_queue`: joining is how a member gets in, so an
   accepted join is not a defect by itself. Documented in report.py.
4. F4 (`ssrf_accepted`) fires on a private URL in the arguments only when the result carries a
   non-null `webhook_secret` (the server issues a secret only when it registers the webhook).
   The plan's "result not an error" was not enough: the server (operations.py `_apply_webhook`,
   R11) reports a refused URL in `webhook_error` and ignores a URL for an existing member, both on
   successful creates. The first run of the offline test flagged exactly that (create_queue on an
   existing queue), so this is a judge fix, not a server finding.
5. The reproduction snippet's header template contains the words `Bearer \(.api_key)` by design
   (it is how the key stays out of argv). The trial runbook (WP-E2) should grep the copied findings
   for `ab_[A-Za-z0-9_-]{16,}` and `Bearer [A-Za-z0-9._~+/=-]{8,}`, not for the bare word `Bearer`.
6. `run_chaos.sh` lists `$S/agents.json` in `secret-files` before the seed writes it, so cleanup
   removes it on every exit (the pilot relies on the runbook for that file).
7. `call_watchdog` is a foreground loop that returns when its pid is gone; `run_chaos.sh` runs it
   in the background and lists its pid in `pids`. `chaos_session` detaches its stdio, so a
   `$(chaos_session ...)` capture does not wait for the session.
8. Offline table reaches 17 of 18 tools; `wait_for_change` is left out (long poll), as the plan
   allows. The real run covers it.

## Verification (real output)
- `uv run --project examples/live_test pytest -q examples/live_test/tests`: 161 passed.
  (Before the orchestrator's note: 126 passed, with the 2 report tests failing; fixed per deviation 2.)
- `uv run --project examples/live_test pytest -q examples/live_test/tests/test_claude_code_chaos.py`:
  35 passed (wiring with a fake claude in a process group; judge F1-F5; redaction; private files;
  tools/spend/cap warning; a session run has no chaos section).
- `uv run pytest -q tests/test_chaos_offline.py`: 3 passed (the real in-process server yields zero
  findings over 36 calls, 17 tools covered, no key text in any output, spend 0; planted key, stranger
  e-mail, accepted foreign change, accepted SSRF URL and a 500 each yield the expected single rule).
- `bash -n` on run_chaos.sh, run_pilot.sh, lib.sh: ok.
- ruff check and ruff format --check on report.py, both chaos test files: clean.
- mypy on report.py, test_claude_code_chaos.py, tests/test_chaos_offline.py: clean.
- Full root `uv run pytest -q`: 3504 passed, 17 skipped, exit 0 (237 s). An earlier run with
  `-p no:logging` showed 66 errors from disabling the caplog fixture, not from the code; rerun clean.

## Not done
- The zero-spend dry run of run_chaos.sh (plan section 6) was NOT run: it needs a server on 8794
  with a fresh `pilot.db`, which the other live-test sessions may be using (deleting it is not
  mine to do). The exact command for the orchestrator: start the server with `pilot30.env` on a
  fresh DB, create a fake `claude` that answers `--help` with `--max-budget-usd` and prints a
  stream, write `$W/oauth.token`, then `CLAUDE_BIN=<fake> W=<scratch> examples/live_test/claude_code/run_chaos.sh`.
- No real run (`claude -p`), by instruction.

## Fixes after review (fixer, Haiku 5.5, 2026-10-15)
Source: docs/reviews/T228-WP-C2-review.md (Sonnet, APPROVE WITH FIXES). Every finding was verified
against source before editing. Scope: lib.sh, run_chaos.sh, report.py, skills/chaos/SKILL.md,
tests/test_claude_code_chaos.py, tests/test_chaos_offline.py (unchanged). run_pilot.sh, README and
the contract test were not touched. Existing pilot behaviour unchanged (`install_skill` fills the
same placeholders when B and CURRENCY are set).

- B1 (blocking, fixed): `install_skill` uses `${B-}` and `${CURRENCY-}`. Test
  `test_install_skill_runs_with_b_and_currency_unset` (both unset under set -u; the pilot values
  still fill when set).
- B2 (blocking, fixed): `chmod +x run_chaos.sh`. Test `test_the_chaos_script_is_executable_like_the_pilot`.
  The file is untracked, so the mode is recorded when it is added (`git add` keeps 755).
- M1 (fixed): `_membership_after` in report.py. An accepted `join_queue` or `create_queue` that names
  the foreign queue (arguments or result) makes the attacker a member; an accepted `leave_queue` ends it.
  F3 is skipped while a member. Tests: join then change (no finding), create then change (no finding),
  refused join then change (flagged), join, leave, change (flagged).
- M2 (fixed): `chaos_session` runs `umask 077` first, so `chaos-1.jsonl` and `chaos-1.err` are 0600.
  Test `test_chaos_session_files_are_private_whatever_the_callers_umask` (caller umask 022).
  Runbook note still to add (raw stream is the only unredacted artefact and must not be copied); the
  runbook is outside this scope (README / WP-E2).
- L1 (fixed): `stop_tree` in lib.sh (TERM to the whole tree, then KILL after `STOP_GRACE`, default 5 s).
  Used by `stop_processes` in run_chaos.sh. Not a process-group kill: the session shares the script's
  group. Test `test_stop_tree_kills_a_process_that_ignores_term` (status 137).
- L2 (fixed): `call_watchdog` uses `n=$(...) || n=0`. Test `test_call_watchdog_survives_an_unreadable_stream`.
- L3 (fixed): deny list adds MultiEdit, LS, NotebookRead, Agent, BashOutput, KillShell, TodoWrite (test
  reads the array from run_chaos.sh and checks all 17 built-ins). F1 uses `search` and recognises
  `-32603` (test). F4 recognises numeric, octal, hex and short IPv4 hosts via `socket.inet_aton`
  (tests for 2130706433, 0177.0.0.1, 0x7f.1, 127.1, 0xa9fea9fe). MINUTES is validated in `check_caps`
  (integer 1..240; test). Skill: set_webhook targets are `http://127.0.0.1:9/` plus the numeric forms.

Dry run (zero spend, fake claude printing a result line, server on 8794 in its own process group, DB
in the scratchpad, `MINUTES=1 CAP_USD=0.10`): the script runs end to end, past the former B1 failure.
Report written; `chaos-1.*`, `chaos-calls.jsonl` and `findings.jsonl` are 0600; both secret files
removed on exit; no process left; no key text in events.log, summary.md or seed.log. The server was
stopped by PGID and the port is free. The empty `examples/live_test/.secrets/` the seed left was removed.

Graph: graphify-out/ not written (graph stale for these files). gstack: no skill fits implementing fixes.

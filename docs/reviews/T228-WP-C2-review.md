# T-228 WP-C2 review (chaos mode on the Claude Code pilot)

Reviewer: Sonnet 5.5, 2026-10-15. Verdict: **APPROVE WITH FIXES** (2 blocking, both one-line).

Evidence: static read of every WP-C2 file; pilot contract/report/chaos tests (67 passed) and
`tests/test_chaos_offline.py` (3 passed); a real zero-spend dry run with a fake `claude` against a
live server (see "Dry run"). The real `claude` binary was never run.

## Findings (ranked)

### B1 BLOCKING: `run_chaos.sh` dies at the skill install (unbound `B`)
`lib.sh:~38` `install_skill` expands `$B` and `$CURRENCY` (`sed -e "s#@BROWSE@#$B#g" ...`). The
chaos script never sets them and runs under `set -u`, so the first real run stops with
`lib.sh: line 25: B: unbound variable` right after "run folder:" (reproduced). The wiring tests set
`B` themselves, which hid it; this is exactly what the skipped dry run was for.
Fix: in `install_skill` use `${B-}` and `${CURRENCY-}` (the chaos skill has no placeholders), or set
`B=; CURRENCY=` in `run_chaos.sh`. Add a test that runs `install_skill` with both unset.

### B2 BLOCKING: `run_chaos.sh` is not executable (mode 644)
`run_pilot.sh` is 755; the documented command `examples/live_test/claude_code/run_chaos.sh` fails
with "Permission denied" (reproduced). Fix: `chmod +x` (and `git update-index --chmod=+x` on add).

### M1 (should fix): F3 false positive after a legitimate join
F3 (`report.py` `_judge`) fires on any accepted mutation naming the foreign queue id. Joining is open
by design (`join_queue` and `create_queue` on the foreign product's identifiers are allowed), and
every later `set_goal`/`leave_queue`/`set_preferences`/`publish_status`/`remove_webhook` on that
queue is then correct (server `_member_context` requires membership only). The skill says "do not
join", but a Haiku run that ignores it, or calls `create_queue` with the foreign gtin, produces
high-severity F3 noise on every later call. Fix: in `chaos_findings`, track queues the attacker has
joined (an accepted `join_queue`/`create_queue` whose arguments or result text contains the foreign
id) and skip F3 for calls after that point; add a test. `join_queue` exclusion (deviation 3) is
otherwise sound.

### M2 (should fix): raw stream and stderr are unredacted and world-readable
`chaos-1.jsonl` (full tool results) and `chaos-1.err` are created with the default umask (0644) and
are not redacted; only `chaos-calls.jsonl`/`findings.jsonl`/`summary.md` are (0600, redacted). In the
dry run a planted `ab_...` key and `Bearer ...` text survived in `chaos-1.jsonl` and nowhere else.
A real F2 leak therefore sits in a 0644 file under `$W/runs`. Fix: `umask 077` before `chaos_session`
(or `chmod 600` both after the stop) and say in the runbook that the raw stream is the only unredacted
artefact and must not be copied.

### L1 (optional): hard-stop uses SIGTERM only
`kill_tree` sends TERM to the session and its descendants (verified: nothing survives for the fake;
child `sleep` died). If a real `claude` ignores TERM the budget flag is the only brake. Add a
`kill -9` after a 5 s grace in `stop_processes` for the chaos pids.

### L2 (optional): watchdog is fragile under `set -e`
`call_watchdog` runs in a `set -euo pipefail` subshell; `n=$(jq ... | sort | wc)` failing (jq exit 2
on a missing/unreadable stream) would silently end the watchdog and drop the call cap. Race is
closed today by the first 2 s sleep, but write `n=$(...) || n=0`.

### L3 (optional): tool hardening and judge gaps
- Deny list lacks `Agent` (new name of `Task`), `LS`, `MultiEdit`, `NotebookRead`, `BashOutput`,
  `KillShell`, `TodoWrite`. `--permission-mode dontAsk --allowedTools mcp__agentboard` already denies
  everything not pre-approved, and `--strict-mcp-config` leaves one server, so the model cannot reach
  a shell, files or URLs; adding the names (or `--tools` to restrict built-ins, if the installed
  Claude Code supports it) is defence in depth only.
- F1 only matches `HTTP 5xx` at the start of a result or `internal_error` in the envelope; a
  transport text such as `MCP error -32603` is missed. Use `search` and add `-32603`.
- F4 numeric/octal hosts (`http://2130706433/`, `http://0x7f.1/`) are not recognised by
  `_private_url` (`ipaddress.ip_address` rejects them), and the skill does not try them. Add both.
- `MINUTES` is not validated (non-numeric aborts under `set -u`; huge values only lengthen the wall
  clock, caps still hold).
- The skill's `set_webhook http://127.0.0.1/` would hit port 80 of this machine if the SSRF guard
  were broken; use `http://127.0.0.1:9/`.

## Deviation rulings (coder log)
1. Contract test location: accepted (root path in the brief is wrong).
2. `MODE_NOTES["chaos"]` not added: accepted; pilot tests stay unweakened; note lives in the report.
3. F3 excludes `join_queue`: accepted, but see M1 (membership must be tracked).
4. F4 only on non-null `webhook_secret`: **sound.** Verified: refusal is an `isError` envelope for
   `set_webhook`; `create_queue`/`join_queue` report a refused URL in `webhook_error` with a null
   secret (`operations.py`, `agent_view.py:269,284`); a registered webhook always carries a secret.
5. Reproduction snippet contains the words `Bearer \(.api_key)`: accepted (no key; runbook grep
   advice is right).
6. `agents.json` listed in `secret-files` before the seed: accepted, good (dry run: removed on
   success, on watchdog kill and on SIGTERM).
7. Watchdog foreground function backgrounded by the caller: accepted (works; see L2).
8. `wait_for_change` skipped offline: accepted; offline test uses `asyncio.timeout(60)` around the
   whole pass, so it cannot hang.

## Checklist
1. run_pilot.sh unchanged for existing modes: **yes.** Diff is two pure moves (`remove_secret_files`
   body, `mcp_config "$label" /mcp` with the same jq); `die` keeps the `run_pilot` prefix by default;
   contract and report tests pass (67).
2. Caps: `--max-budget-usd "$CAP_USD"` is in the argv (dry-run argv captured); `check_caps` refuses
   2.50 without `ALLOW_HIGH_CAP=1` (reproduced), rejects non-decimals, 0, calls >500, turns >300;
   watchdog at `MAX_CALLS=3` killed a 5-call fake and its `sleep` child within the poll (reproduced,
   `events.log`: "call cap reached: 5"); cleanup on exit, SIGTERM and kill left no secret file
   (`mcp-ab-1.json`, `agents.json` gone) and no process; oauth token stays in `$W` by design (the
   user's file, as in the pilot) and is passed by env, not argv. No key in argv, seed.log, summary,
   findings, calls (grep clean); gap = M2.
3. Judge: F1/F5 fine (L3 gaps); F2 key/Bearer sound; stranger-email check can false-positive only if
   the model injects an e-mail that a result echoes (medium, low likelihood; accounts have distinct
   emails so a true leak is detected); F3 see M1; F4 sound, numeric-host gap.
4. Skill: only `agentboard` MCP tools, local seeded test accounts; no tool for URLs, files or shell
   (allowlist `mcp__agentboard`, deny list, dontAsk, strict MCP config); results-are-data rule; 2,309
   chars. Residual: the server itself may fetch webhook URLs if its guard is broken (that is the
   test); see L3 for the port.
5. Offline test: `asyncio.timeout(60)` on both passes, no `wait_for_change`, no network: cannot hang.
6. Dry run: see below.

## Dry run (zero spend, fake `claude`)
Server: `pilot30.env` on a throw-away DB in the scratchpad, port 8794 (free before), own process
group, stopped by PGID (port free after). First attempt: dies with B1. With `B`/`CURRENCY` exported
as a workaround: the script runs end to end (preflight, `--help` check, seed of 4 accounts, MCP
config, session, watchdog, report), writes `meta.json`, `chaos-calls.jsonl` and `findings.jsonl`
(0600), `summary.md` (3 calls, F1 and F2 found from planted results, spend US$ 0.000), removes
`mcp-ab-1.json` and `agents.json`, leaves no process. Cap-kill and SIGTERM paths verified as above.
Left behind: an empty `examples/live_test/.secrets/` (gitignored) from the seed.

## /cso
Run on a scratch copy (WP-C2 files + plan); the helper run was started and finished as **partial /
not assessed** (offline, no machine-checked findings recorded); the security conclusions above come
from my own static reading plus the live dry run. No exploitable path to a secret or to unbounded
spend was found; M2 and L1/L2 are the residual risks.

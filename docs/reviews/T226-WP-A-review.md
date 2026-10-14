# T-226 WP-A review: reference waiter (`examples/waiter/`)

Reviewer: Sonnet 5.5 (code + security). Author: Haiku 5.5. Date: 2026-10-14.
Scope: `examples/waiter/waiter.py`, `examples/waiter/__main__.py`, `examples/waiter/README.md`,
`tests/test_waiter.py` (all untracked, read directly). Spec: `docs/PLAN_T226_member_cost.md`
sections 0, 0.5, "WP-A". Server read for protocol checks: `services/watch_service.py`,
`api/watch_schemas.py`, `api/agents.py` (wait route), `errors.py`, `status_service.py`.
Nothing was edited, committed, pushed, stashed or reset. Scratch experiments live in the session
scratchpad, outside the repo.

## Verdict: APPROVE WITH FIXES

The core is sound and the CLI/env names need no change, so WP-C can keep building. Two P1 defects
(the retry loop ignores `--until-epoch`; `invalid_cursor` kills the waiter) should be fixed before
the validation pilot relies on it. No P0. The no-shell exec, process-group kill, SIGTERM handling,
event file and key-file checks all held up under real-process tests.

Verified good (evidence in "Commands"):
- argv-only `create_subprocess_exec`, stdin `/dev/null`, own session; SIGTERM mid-hook: exit 143, hook
  shell and its child both dead, event file removed (real waiter process against a stub server).
- A turn seen in the state read runs the hook once; the next wait with that cursor does not re-emit it
  (real app test). A turn on queue B assigned while the hook for queue A runs is reported by the next
  wait (the cursor still holds B's non-turn signature, `_detect` reads it as a new turn).
- Key never in logs, error text, or hook env; redirects are not followed (httpx default), so the
  bearer header cannot be forwarded.

## Findings, most severe first

### P1-1. Retry loops, backoff and Retry-After ignore `--until-epoch`; Retry-After is uncapped
`waiter.py:423-456` (`_get`, `_pause`, `_backoff`), `:280-287` (`_retry_after`).
`_get` is `while True` with no deadline check; the until test lives only in `_loop` between waits.
Reproduced with a fake clock: server down after the deadline, the waiter was still retrying at
+2.4 million seconds (until was +100 s); one 429 with `Retry-After: 86400000` slept 86,400,000 s
(until was +10 s). A harness that waits for the waiter at END hangs; a proxy or middlebox with a bad
header parks the member and its leases lapse (quarantine). The wait-slot 429 always sends `Retry-After: 1`
(`errors.py:661`; other rate-limit buckets can send more), so this is a robustness and trust-boundary
hole, not a normal path.
Fix: in `_get` check `self._until_reached()` before each attempt and return a sentinel/raise `_Stop(EXIT_OK)`;
clip every sleep to `until - now`; cap Retry-After (`min(value, 60.0)`). Tests: outage past
`--until-epoch` exits 0 within one backoff; huge Retry-After is clipped. (Security label: availability.)

### P1-2. `400 invalid_cursor` ends the waiter (exit 1); a server restart without `API_KEY_PEPPER` triggers it
`waiter.py:441-442`; server `watch_service.py:134-137` (no pepper: per-process random cursor key, "cursors
then do not survive a restart"). `API_KEY_PEPPER` is only required in `ENV=prod` (`config.py:599`); the
pilot env (`pilot30.env`) does not set it. Reproduced: a stub 400 `invalid_cursor` gives
`{"event":"error","text":"http 400 invalid_cursor"}`, exit 1. Any server restart silently removes every
waiter member from the run.
Fix: treat `invalid_cursor` as "re-read the state": clear `self.since`, call `_read_state()` (it reports a
turn held right now), log a `retry` line, continue. Test: scripted 400 `invalid_cursor` after a state, then
state, then timeout.

### P2-1. No minimum spacing: a server that answers every wait at once makes the waiter a hot loop
`waiter.py:390-397`, `:416-421`. Real HTTP stub answering `timeout` instantly: 4,881 wait calls in 3 s
(about 1,600/s per waiter). Realistic causes: the server's graceful-shutdown flag (`watch_service.py:109-112`
returns `timeout` at the next poll), a gateway answering early, a caching proxy.
Fix: measure each wait with `self.monotonic()`; if a no-event reply came back in less than
`min(5, timeout/2)` seconds, sleep the shortfall via the backoff schedule (1, 2, 4 ... 30 s, reset by a
normal-length wait). Test with a fake clock: instant timeouts space out.

### P2-2. Lease clock is stale for the second and later entries; late turns still launch; the +15 s grace buys nothing
`waiter.py:157-161`, `:474-485`, `:504-531`, `:412-414`. `AGENTBOARD_LEASE_SECONDS_LEFT` and the kill
timeout are computed from the reply's `server_time` when the hook starts, not from receipt. Reproduced:
two `your_turn` entries in one reply, the first hook ran 100 s; the second got `lease_seconds_left 60`
and `kill_after 75` although its lease had ended 40 s earlier. Same for several turns in one state read.
A turn whose lease is already over still starts (lease 10 s past: hook started, killed after 5 s).
The server rejects a publish at or after the lease end with `LeaseExpired` and no grace
(`status_service.py:960`), so the +15 s only lets a paid `claude -p` session run on after it cannot publish.
The pilot lease is 30 s (`pilot30.env`: `QUEUE_*_LEASE_SECONDS=30`) and a Haiku turn takes 15-25 s, so
start lag matters.
Fix: stamp `received = self.monotonic()` with each reply and use
`left = lease - server_time - (monotonic() - received)` for both the env value and the kill time; skip an
entry with `left <= 0` (log `warning`, "lease over before the hook could start"); add
`--min-lease-seconds N` (default 0 keeps the plan's contract) and consider `--kill-grace-seconds`
(default 15 per spec; WP-C should use 3-5). Tests: two entries with a slow first hook; expired lease skipped.

### P2-3. The wait is account-wide, so the waiter's exit and its events are too
Verified with the real app (agents `default` and `second` of one account, same key): after agent `default`
left its queue, its waiter kept running to `--until-epoch` because agent `second`'s queue was still active, and
it logged a `left` event for `second`'s queue. `_load_rows` filters by `user_id`, `_active_member` only
sets `is_my_turn` for the named agent; the entry has no agent id, so the client cannot filter. The same
applies to `goal_met`: agent A's `--on-goal-met` would run for agent B's goal.
Fix (client): document it, and for several agents per account require `--queue-id` (the client cannot detect
other agents' entries). Fix (server, separate WP): add `agent_id`
or filter by agent. The pilot uses one account per agent (`seed.py`), so it is not hit.

### P2-4 (security, medium). Proxy variables bypass the "plain http only for loopback" guard; the key goes to the proxy in clear text
`waiter.py:768` (`httpx.AsyncClient(base_url=..., timeout=...)`, `trust_env` default True), guard at `:655-665`.
Reproduced: with `HTTP_PROXY` set, a request to `http://localhost:8123` reached a fake proxy as an
absolute-URI request with `Authorization: Bearer ...`. README line 134 states the opposite.
Fix: `httpx.AsyncClient(..., trust_env=False)` (pass `verify=` explicitly if a CA bundle is needed);
add a test that sets `HTTP_PROXY` and checks the route is direct.

### P2-5 (security, medium). SIGHUP (and SIGKILL) orphans the hook; a paid model session keeps running
`waiter.py:766` handles only SIGTERM (SIGINT via `asyncio.run`); the hook is in its own session
(`:321`), so a terminal hangup does not reach it. Reproduced: `kill -HUP` gave waiter exit 129 and the hook
shell and its `sleep` child were still alive. Fix: `add_signal_handler` for SIGHUP as well (exit 129);
state in README that SIGKILL cannot be handled and the harness should send SIGTERM, then wait.

### P2-6. Environment contract differs from the README and the implementer's note
`waiter.py:513-535`, README `:62-69`. On a regular turn `AGENTBOARD_VERIFY_PLATFORM` and
`AGENTBOARD_GOAL_*` are absent, not empty (verified), but README says "Variables that do not apply are
set to an empty string, so a hook can use `set -u`" and design note 6 says the goal variables are empty on
`your_turn`. Also the parent's own `AGENTBOARD_VERIFY_PLATFORM`/`AGENTBOARD_GOAL_*` survive the scrub and then look
server-provided (a stale value turns every regular turn into a "verification"). Security label: low.
Fix: drop every inherited name starting with `AGENTBOARD_` and set `AGENTBOARD_VERIFY_PLATFORM`
and the four `AGENTBOARD_GOAL_*` to `""` when not applicable. Existing WP-C code already uses
`${VAR:-}`, so it is compatible either way.

### P2-7. Test gaps (41 tests pass, 88% line coverage of `waiter.py`)
Most tests are strong (real app, fake clock, real subprocess). Missing, in priority order:
1. Request headers: nothing asserts `Authorization` or `X-AgentBoard-Agent`. The real-app tests pass even if
   the agent header is dropped because the account's agent is named `default`. Add an assertion on the
   recorded requests and a second-agent test.
2. `_serve`, `main()` happy path, `file_sink`, `stderr_sink` (uncovered lines 340-353, 762-770, 782-787); add a
   subprocess test against a tiny stub server: exit codes, 0600 log file, SIGTERM kills the hook (I ran this by hand).
3. Real `goal_met` or at least stub replies built from `WatchEventOut.model_dump(mode="json")` so the stub
   cannot drift from the server schema.
4. P1-1, P1-2, P2-1, P2-2 regression tests above; HTTP proxy test (P2-4); SIGHUP (P2-5).
5. A hook exiting non-zero is logged and the waiter continues (`FakeHooks.exit_codes` is never used).
6. Redirect (3xx) exits 1 and does not follow.
No test is a tautology; `test_bad_arguments_exit_64` does not assert the reason (acceptable).

### P3 (grouped)
- Server-provided `price`/`currency` go into env and log unvalidated (`waiter.py:221-222`, `:293-301`); a NUL
  in an env value makes `create_subprocess_exec` raise `ValueError`, which `_exec` (`:573-578`, OSError only)
  does not catch: the waiter dies (reproduced). Validate `[0-9]{1,15}(\.[0-9]{1,6})?` and `[A-Z]{3}`; catch
  `(OSError, ValueError)`; cap the response size. (Security, low: needs a hostile server/middlebox.)
- Key file (`:727-741`): no regular-file/owner check. A FIFO blocks forever, a directory gives a traceback
  (reproduced). Open with `O_NONBLOCK`, require `S_ISREG` and `st_uid == geteuid()`; add `O_NOFOLLOW` to
  the log open (`:349`, `:754`). `KEY_RE` accepts a 1-character key (`:73`), and the scrub (`:516`) would then
  drop most of the environment; require at least 16 characters. (Security, low.)
- Sequential hooks: while one hook runs, other queues' turns wait (they can lapse). Fine for the pilot (one
  queue per agent); document, or run one hook per queue concurrently.
- Goal hook has no time limit (`:493`) and would stall every other turn; cap it (for example 300 s).
- At-least-once for turns (a restart re-runs a turn still held), at-most-once for `goal_met` (lost if the
  waiter is down; a goal met before the state read is shown inactive and never logged). Document.
- No log line when a hook is interrupted (SIGTERM mid-hook: log stayed empty) and none when the waiter
  exits cleanly; add `exit` / `interrupted` lines so WP-C can tell "finished" from "died".
- Behind a gateway with a 60 s idle timeout the default `--timeout-seconds 300` yields 504s and 30 s
  backoffs. README: set `--timeout-seconds` below the shortest idle timeout (the server default is 50).
- `waiter.py:81` comment ("Entry kinds this client acts on") sits above `STATE_TIMEOUT` (stale);
  `_usage()` at `:651` is a pointless wrapper; `FakeHooks.exit_codes` dead.
- `# ruff: noqa: PLR2004` is file-wide in the test (justified in its header; informational).

## Answers to the specific questions

**Cursor, state-turn, double run, missed turn.** The cursor is replaced by every reply (`_read_state`,
`_apply`) and passed back unchanged. The state read reports `is_my_turn` and its cursor holds the turn
signature (`sha1(assigned_at|goal|...)`), so the next wait does not re-emit that assignment: one hook per
assignment, tested against the real app. Exceptions: a restart (turn re-run), two waiters for one agent.
A turn on queue B while queue A's hook runs is reported afterwards (verified from `_detect`), but it is lost
if its lease ends first (sequential hooks). The confirm state read is correct and needed: a membership that
joined after the cursor is reported by no wait. It also absorbs events between the cursor and itself, but any
held turn is returned by the read, so only a `goal_met` in that gap can be lost. `--queue-id`: state shows
only that queue yet the cursor covers all; waits are scoped to it; unknown queue gives 404 (exit 1), not a
member gives 403 (exit 2), left queue gives a silent exit 0.

**Instant server / tight loop:** yes, a real risk; see P2-1. **Concurrency (429):** one wait in flight per
waiter; limits are 20 per account and 500 total; the server sends `Retry-After: 1`; fine once P1-1 caps it.

**Timing:** see P2-2. The +15 s grace is useful only for the hook's own clean-up; the server gives none.

**Security checklist.** No shell: pass. Process-group kill: pass for timeout, cancel, SIGTERM; fails for
SIGHUP/SIGKILL (P2-5). Env scrub: pass for the key and key-bearing values; gaps in P2-6 and the short-key
case. Event file: `mkstemp` (O_EXCL, 0600), written then unlinked in `finally`; none left after SIGTERM.
Key file: `fstat` on the open fd (no TOCTOU), 4 KiB cap, ASCII/charset; gaps in P3. http refusal: pass for
the URL, bypassed through proxy env (P2-4). Untrusted fields: `verify_platform` is `fullmatch`ed against the
platform rule before the env; `status.platform` only in the event file; price/currency gap. Log injection: none
(JSON encoding; `text` is constant, a validated queue id, or the server price). SIGTERM: pass.

**README.** The Claude Code hook example quotes correctly (run with a fake `claude`: the event JSON, with `$()`,
backticks and quotes, arrived as one literal argument). Problems: it allows only `mcp__agentboard`, so the model
cannot read the page it is told to check; that allowlist is the whole server (including `deactivate_agent`,
`leave_queue`, `set_webhook`), so use `mcp__agentboard__publish_status` plus the read tools needed; needs
`--mcp-config`; the event JSON (agent-written fields) is in argv, visible in `ps`. The log example shows
`"text": null` but the line has no `text` key unless set. The sentence on empty variables is wrong (P2-6).
Add: run from the repo root (`examples` is not installed), POSIX only, the SIGKILL caveat, account-wide events.

## Contract changes WP-C must know

1. No renames needed. Flags and variable names are as specified.
2. Inapplicable `AGENTBOARD_VERIFY_PLATFORM` / `AGENTBOARD_GOAL_*` are absent today; keep `${VAR:-}`. After the P2-6
   fix they become empty strings; both forms work with `${VAR:-}`.
3. `AGENTBOARD_SERVER_TIME` is the reply time, not "now". A `claude -p` session reads the page 10-25 s later,
   so do not publish it as `observed_at` without adding the elapsed time (or use `date`/the fetch time).
   `AGENTBOARD_LEASE_SECONDS_LEFT` is also at receipt.
4. Exit codes: 2 also means "not a member of `--queue-id`" (403); 1 covers 404, other 4xx, `invalid_cursor`
   (until P1-2 is fixed) and unreadable replies. Check the `error` log line's `text`, not only the code.
5. Do not rely on the waiter to exit at `--until-epoch` (P1-1) or promptly (a hook in progress runs to its kill
   time, up to lease + 15 s). `run_pilot.sh` already records pids: stop with SIGTERM, wait, never SIGKILL first.
6. Log shape: `your_turn` is written after the hook ends; a hook killed by SIGTERM leaves no line; no `text` key
   unless set; extra events `retry`, `warning`, `error`. WP-C's wake count should tolerate a missing last line.
7. With a 30 s lease, set `--min-lease-seconds` (after P2-2) or accept wasted hooks on late turns.
8. One agent per account only (P2-3), or pass `--queue-id`.
9. Without `API_KEY_PEPPER` a server restart kills the waiters (P1-2): set a pepper in the pilot env or apply the fix.
10. `.venv/bin/python -m examples.waiter` works only from the repo root; `run_pilot.sh` does `cd "$REPO"` (line 36), fine.
11. Waiter lines and the hook's output can share one JSONL file: both append (O_APPEND), the waiter writes each
    line in a single `write`.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/test_waiter.py` | 41 passed (1.2 s) |
| `uv run pytest -q tests/test_waiter.py --cov=examples.waiter.waiter --cov-report=term-missing` | 88% (467 stmts, 50 missed; gaps above) |
| `uv run mypy examples/waiter/waiter.py examples/waiter/__main__.py` | Success: no issues found in 2 source files |
| `uv run ruff check examples/waiter tests/test_waiter.py` | All checks passed |
| `uv run ruff format --check` (3 files) | 3 files already formatted |
| fake-clock experiments (`scratchpad/exp1.py`) | outage past until: hang; invalid_cursor: exit 1; stale 2nd entry: 60 s / kill 75 s; Retry-After 86,400,000 s slept; late start launched; regular-turn env has no VERIFY_PLATFORM/GOAL_* |
| real waiter vs stub HTTP server, SIGTERM mid-hook | exit 143, hook group dead, no event file left, log empty |
| same, SIGHUP | exit 129, hook still alive (orphaned) |
| same, instant-timeout server, 3 s | 4,881 wait calls |
| two agents of one account (real app, scratch pytest) | waiter of agent 1 logs `left` for agent 2's queue, no early exit |
| `HTTP_PROXY` set, `http://localhost` base URL | key reached the proxy in clear text |
| `--key-file` directory / FIFO | traceback / blocks forever |
| README hook run with a fake `claude` | argument passed intact |

## gstack skills and graphify

- `review` (gstack): preamble, checklist (shell injection, async/sync, trust boundary, gate integrity, sideways sweep)
  applied to the four files. Not run because the files are untracked and the task forbids git writes: base-diff
  gate scan, `gstack-review-log` persistence, Review Army specialist subagents (no re-delegation). Its one-time
  "proactive suggestions" prompt was left unanswered for the user (no config change made).
- `cso` (gstack): the full repo exceeds the helper's 64 MiB source cap (`MISSING_INPUT`), so after the one allowed
  correction I audited a 5-file scratch checkout (run `1791945447495-8aeb1471972b7617`, offline, `--code`).
  Result: **partial**, 6 supported findings (P2-4, P2-5, P1-1, the price/currency item, key/log file opens,
  P2-6), no scanner or runtime reproduction through the helper (my reproductions ran outside it), challenge
  mode "sequential challenge; independent agent unavailable". Snapshot hash of `waiter.py` equals the repo file.
- graphify: `graphify query "wait_for_change watch_service WaitOut since cursor WAIT_MAX_CONCURRENT_PER_USER" --budget 2000`
  (619 nodes, unrelated hits), `graphify explain "watch_service"` (no node), `graphify query "watch_service.py
  wait_for_change" --budget 1200` (no useful hit). Not helpful (the graph predates the wait code and
  examples/waiter); fell back to Read. Never ran `graphify update`. Graph stale: new `examples/waiter/`.

---

## Re-review 1 (delta of "Fix round 1")

Reviewer: Sonnet 5.5. Date: 2026-10-14. Scope: `examples/waiter/waiter.py` (now 1,019 lines),
`README.md`, `tests/test_waiter.py` (now 72 tests), against the findings above. Review only, no product
edits. The implementer's log was read; every claim below was re-run, not taken from it.

### Verdict: APPROVE WITH FIXES

All P1 and P2 findings of round 0 are fixed and verified live. The fixes introduced two new
security-labelled defects (P2) that should be fixed before the pilot is relied on for unattended runs,
plus a few P3 items. The CLI and variable names are unchanged. WP-C can proceed; it already passes
`--min-lease-seconds 8 --kill-grace-seconds 5`.

### Round 0 findings, re-verified

| Finding | Result | Evidence |
|---|---|---|
| P1-1 deadline in `_get`, clipped sleeps, Retry-After cap | Fixed | Fake-clock outage past until: exit 0 (was a hang). `Retry-After: 86400000` with until +10 s slept 10 s (clipped); unit test shows the 60 s cap without a deadline. `_get` checks the deadline before each attempt (`waiter.py:505-507`), `_clipped` (`:557-562`) is used by `_pause`, `_backoff` and the early-reply sleep. |
| P1-2 `invalid_cursor` re-reads state | Fixed, with a caveat (N-3) | Only a 400 `invalid_cursor` on a call that has `since` is treated so (`:520-525`); a 400 on the state call still exits 1. State is re-read after a 1 s backoff, a held turn starts its hook. |
| P2-1 early-reply spacing | Fixed | Real HTTP stub answering at once, 3 s: 2 wait calls (was 4,881), log shows `retry ... wait answered early; next wait in 1s / 1.9s`, clipped to the deadline, then `exit`. |
| P2-2 receipt-based lease, `--min-lease-seconds`, `--kill-grace-seconds`, skip expired | Fixed | Two entries with a slow first hook: the second is skipped (`lease_too_short`), no hook; a lease already over is skipped. `left = lease - server_time - (monotonic - received)` (`:580-586`) feeds both the env value and the kill time. |
| P2-3 account-wide wait | Documented | README paragraph and a test; no server change (as agreed). |
| P2-4 `trust_env=False` | Fixed | CLI run with `HTTP_PROXY/http_proxy/ALL_PROXY` pointing at a stub: proxy saw 0 requests, target saw all. See N-5 for the `SSL_CERT_FILE` question. |
| P2-5 SIGHUP/SIGINT/SIGTERM | Fixed, with a regression (N-2) | SIGHUP with a running hook: waiter exit 129, hook shell and its child gone, one `interrupted` line (`SIGHUP`, queue, turn kind). SIGTERM x3 runs incl. a second SIGTERM right after the first: exit 143, no traceback. |
| P2-6 `AGENTBOARD_*` scrub, empty vars | Fixed | A regular turn now carries 13 `AGENTBOARD_*` variables (VERIFY_PLATFORM and the four GOAL_* empty); every inherited `AGENTBOARD_*` name is dropped (`:662-666`). `gate_hook.py` and `run_pilot.sh` read only the waiter-provided names, so nothing else breaks. |
| P3 hardening | Fixed | Key file: directory and FIFO both give a clean exit 64 ("is not a regular file") at once; `O_NONBLOCK|O_NOFOLLOW`, fstat checks on the descriptor, owner and mode, >= 16 chars. 1 MiB reply cap read as a stream (`_read_capped`, bounded even for gzip because the loop stops once the decoded size exceeds the cap). Price and currency formats checked, a bad value is dropped with a `warning` that does not echo it. Log `O_NOFOLLOW` at startup and per write. Goal hook cut at 300 s. `exit` and `interrupted` lines present (seen live). |
| P2-7 tests | Mostly fixed | Headers asserted on every recorded request; `_serve`/`main`/sinks now covered by subprocess tests; stubs built from `WaitOut`/`WatchEventOut`; non-zero hook exit, redirect, oversize, unreadable reply covered. Gaps in N-6. |

### New findings (most severe first)

#### N-1 (P2, security medium). The group kill can miss a child forked while SIGKILL is delivered; the orphan survives
`waiter.py:353-381` (`_kill_group`, `run_program`). One `killpg(SIGKILL)`, no sweep. Reproduced two ways:
(a) the new test `test_a_stop_signal_kills_the_hook_group_and_exits_with_its_code[15-143]` failed in 2 of 13
full-file runs under CPU oversubscription (20 busy loops on 10 CPUs) with "the hook's process group
survived the stop"; the leftover process was `sleep 60`, ppid 1, in the hook's process group (an orphan that
escaped the kill, not a slow zombie reap). (b) A hook that forks in a loop left 10 survivors over 6 kills
(1-3 per kill). A candidate fix, a repeated `killpg` after the leader is reaped until `ProcessLookupError`,
left 0 survivors in 6 of 6 trials. So the flake is a real, rare defect: a browser or MCP child started by
`claude -p` at the moment of the lease kill or of a stop signal keeps running, which is exactly what the
README promises cannot happen.
Fix: after `process.wait()` returns (timeout, cancel and normal paths) loop `os.killpg(pid, SIGKILL)` until
`ProcessLookupError` (about 20 tries, 20 ms apart; safe, a pid cannot be reused while its group has members).
Make the test use the same wait for an empty group. This also closes the documented "children that outlive a
normal exit" item if applied to the normal path.

#### N-2 (P2, security medium). The stop-signal handlers replace an inherited `SIG_IGN`: `nohup` no longer works
`waiter.py:58, 993-995` (`_serve`). Handlers are installed unconditionally for SIGTERM, SIGHUP and SIGINT.
Reproduced: started with SIGHUP ignored (`sh -c 'trap "" HUP; exec python -m examples.waiter ...'`, which is
what `nohup` does) a SIGHUP made the waiter log `interrupted` and exit 129. So `nohup waiter ... &` followed
by closing the terminal now ends the watch (cleanly, but ends it). Python's own default leaves an ignored
SIGINT alone; background jobs of a non-interactive shell (what `run_pilot.sh` uses) also start with SIGINT
ignored, so Ctrl-C at the harness now reaches the waiters too (acceptable, but a change).
Fix: install the SIGHUP and SIGINT handlers only if `signal.getsignal(signum) is not signal.SIG_IGN`
(SIGTERM always). Test: a child started with SIGHUP ignored survives a SIGHUP.

#### N-3 (P3). A rejected cursor re-runs the hook for an assignment already run
`waiter.py:475-490`. Reproduced: hook ran (exit 1, no publish), the server then answered 400 `invalid_cursor`,
the state re-read still showed the same lease, and the hook ran a second time for lease `12:05:00Z`. The new
test `test_a_turn_held_when_the_cursor_is_rejected_still_runs_once` only covers a turn first seen on the re-read,
so the name promises more than it checks. A server behind several workers without a pepper would repeat this
about once a second (cursor rejected, 1 s backoff, state read).
Fix: keep a bounded set of `(membership_id, lease_expires_at)` already started in this process and skip a repeat
(log a `warning`). Add the missing test.

#### N-4 (P3, security low). Any `OSError` from the log sink kills the waiter; this is the implementer's open symlink item and more
`waiter.py:396-402` (`file_sink.write`). Reproduced: a symlink placed at `--log` after startup gives exit 1 with a
traceback (nothing is written through the link, so `O_NOFOLLOW` does its job); `chmod 000` on the log gives
`PermissionError`, exit 1; ENOSPC or EIO would do the same. On the signal paths the exit code becomes 1 instead of
129/130/143. A logging problem should never stop the member.
Fix: catch `OSError` in `write`, emit the line to stderr (once with a note) and carry on.

#### N-5 (P3). `trust_env=False` is wider than the finding required; answer on `SSL_CERT_FILE`
Confirmed that it also ignores `SSL_CERT_FILE`: against a local https server with a private CA,
`trust_env=True` + `SSL_CERT_FILE` gives HTTP 200; `trust_env=False` gives `CERTIFICATE_VERIFY_FAILED`, and the real
waiter retried until the deadline logging only `network error (ConnectError)` (no hint it is TLS). It also cannot
work where an egress proxy is mandatory. Is that acceptable? For the pilot (plain http on loopback) yes, and the README
says so. For any remote self-hosted https server with an internal CA it is not; before recommending the waiter beyond
the pilot do one of: (preferred) keep `trust_env=True` for https and force it off only for plain-http loopback, since
an https request through a proxy is a CONNECT tunnel with TLS end to end and the original leak was the plain-http
case; or add an explicit `--ca-file PATH` (validated like the key file). Either way treat `ssl.SSLCertVerificationError`
as fatal with a clear `error` line (exit 1) instead of retrying silently. No flag is needed for the pilot.

#### N-6 (P3). Tests: reliability and remaining gaps
- Speed and stability: the suite takes 6.9 s (5 of 5 serial runs pass; the 5 subprocess tests are 0.3-3 s each).
  Under 2x CPU oversubscription 2 of 13 runs failed, both the `[15-143]` stop-signal case, caused by N-1 (a real
  race, not test noise). `test_main_runs_the_turn_hook_logs_it_and_exits_at_the_deadline` uses `--until-epoch now+2.5`: if
  interpreter start-up exceeds that on a loaded runner the hook never runs; use 5 s or start from the hook's marker.
- `test_a_turn_held_when_the_cursor_is_rejected_still_runs_once` is the weak case (N-3).
- Not covered: SIGINT (130) in a subprocess; a signal ignored at start (N-2); log write failure (N-4); TLS failure
  message (N-5).
- Coverage of `waiter.py` is 89% in-process (the subprocess paths are not counted).

#### N-7 (P3, docs and messages)
- A symlinked `--key-file` (for example a Kubernetes secret volume) now fails with the generic "cannot read --key-file";
  say "is a symbolic link; pass the real path", or drop `O_NOFOLLOW` for the key (the descriptor checks already protect it).
- README Claude Code example allows an unscoped `Read` next to `publish_status`: a prompt-injected model could read the
  MCP config (it holds the key) and send characters out through the 64-character `platform` field. Scope `Read` to the
  event file (a permission rule on `$AGENTBOARD_EVENT_FILE`) or tell the model not to read other files and keep the
  allowlist minimal. Severity low (injection surface is only a slug).
- README mentions "WP-C's runs" in user-facing text; say "several waiters can share one file".
- README should say the waiter cannot be used where an egress proxy is mandatory (N-5).

### Contract notes for WP-C (changes since round 0)
1. The 13 `AGENTBOARD_*` variables are always set (empty when not applicable); inherited `AGENTBOARD_*` are dropped.
2. New log events: `exit` (clean end), `interrupted` (signal), `warning` with `lease_too_short`/`no_lease` for a skipped
   turn, `retry` also for early waits and a rejected cursor. A report counting wakes should count `your_turn` lines
   only and may list `warning: lease_too_short` as missed turns.
3. Stop with SIGTERM and wait; after N-1 and N-2 are fixed SIGHUP is also safe.
4. Exit 1 for a redirect, an oversize reply or an unreadable reply; `invalid_cursor` no longer exits.
5. `run_pilot.sh` already uses `--min-lease-seconds 8 --kill-grace-seconds 5` (good for the 30 s lease).

### Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/test_waiter.py` | 72 passed (6.9-7.2 s); 5 of 5 serial reruns pass |
| same under CPU oversubscription (20 busy loops on 10 CPUs) | 13 full-file runs: 11 pass, 2 fail (`[15-143]`, "process group survived"; orphan `sleep 60` ppid 1) |
| `uv run pytest tests/test_waiter.py --cov=examples.waiter.waiter` | 89% (subprocess paths not counted) |
| `uv run mypy examples/waiter/waiter.py examples/waiter/__main__.py` | Success: no issues found in 2 source files |
| `uv run ruff check examples/waiter tests/test_waiter.py` | All checks passed |
| `uv run ruff format --check` (3 files) | 3 files already formatted |
| fake clock: outage past `--until-epoch` | exit 0 (was hang) |
| fake clock: `Retry-After: 86400000`, until +10 s | slept 10 s |
| real HTTP stub answering at once, 3 s | 2 wait calls (was 4,881), `exit` line |
| SIGHUP with a running hook | exit 129, hook and child gone, `interrupted` line |
| `HTTP_PROXY/ALL_PROXY` set, CLI vs stub | proxy 0 requests, target 3 |
| two entries, slow first hook | second skipped (`lease_too_short`) |
| started with SIGHUP ignored, then SIGHUP | waiter exits (regression N-2) |
| held turn, cursor rejected | hook ran twice for one lease (N-3) |
| log symlink swapped / `chmod 000` mid-run | exit 1 with traceback (N-4) |
| private-CA https server, `SSL_CERT_FILE` set | `trust_env=True` 200; waiter: retries, "network error (ConnectError)" (N-5) |
| forking hook, 6 kills | 10 surviving children; with a post-reap `killpg` sweep: 0 (N-1) |
| key file directory / FIFO | exit 64 "is not a regular file", no hang |

### gstack and graphify
- `review`: re-run on the four files (checklist: shell injection none, async/sync: small sync file writes in the sink,
  trust boundary, sideways sweep of the signal and kill patterns across `gate_hook.py` and `run_pilot.sh`). Same
  limits as round 0 (untracked files, no git writes, no Review Army, no review-log). Its proactive-suggestions prompt
  was again left for the user.
- `cso`: run `1791952005244-fb182462d4bc0fbd` on a 5-file scratch checkout (the full repo exceeds the 64 MiB cap),
  offline, `--code`: partial, 5 supported findings (N-1, N-2, N-5, N-4, N-3), sequential challenge, no helper reproduction.
- graphify: not re-queried (this round was behavioural; the graph does not index `examples/waiter`). Never ran
  `graphify update`. Graph stale: `examples/waiter/` changed again.

## Review: EPERM sweep fix

Reviewer: Sonnet 5.5 (review only, no edits, no commit). Scope: `examples/waiter/waiter.py` (`_kill_group`, `_sweep_group`,
`run_program`) and `tests/test_waiter.py` (`_group_gone`, `_running_among`, `_all_children_gone`, the forking-hook test).
Both files are untracked, so there is no diff; they were read directly.

**Verdict: REQUEST CHANGES** (small: one P2 hole in `_kill_group`, one P2 observability gap, one P2 missing regression test).
The fix does cure the reported flake and nothing in it is wrong for the macOS case; the findings are about what the
same suppression hides when the EPERM is real.

### EPERM semantics (local probe, scratch dir, macOS)
- A group whose only member is an unreaped zombie: `killpg(pgid, 0)` and `killpg(pgid, SIGKILL)` both raise EPERM (errno 1),
  while `kill(pid, 0)` on that same zombie succeeds. After the zombie is reaped: ESRCH (errno 3). So on macOS, "empty but
  tearing down" is EPERM, as the coder reported; the diagnosis is right.
- Linux: an empty group is ESRCH; a zombie accepts the signal (success, no-op); EPERM from `killpg` means the kernel
  signalled nobody and the last refusal was a permission one. On Linux EPERM is therefore never transient.
- A group you may not signal at all (probe: `killpg(1, 0)`) is EPERM, indistinguishable by errno from the macOS teardown case.

### Findings
- **P2** `waiter.py:382` and `:421-423` (`_kill_group` on the timeout path): EPERM is swallowed and then
  `await process.wait()` is unbounded. The docstring says "the sweep that follows retries", but on the timeout path the
  sweep runs only after `wait()` returns. If the EPERM is real (the leader is alive but not signalable, for example the hook
  exec'd a setuid binary, which is the one way a same-uid, own-session group can refuse the waiter), `kill_after` is not
  enforced at all. Probe (`os.killpg` forced to raise EPERM, `sleep 3`, `kill_after=0.3`): `run_program` returned 0 after
  5.12 s (3 s natural run plus the 2 s sweep), no error, no log. With `sleep 3600` the waiter would stall for an hour on
  one turn. Before the change this path raised (exit 127, also wrong, but loud and not a stall). A live leader cannot be the
  transient case (a live member makes `killpg` succeed), so the suppression is only needed once the leader has exited.
  Fix: in `_kill_group`, on `PermissionError` fall back to `process.kill()` (the leader only; it works on a macOS zombie
  and on a live same-uid leader, and asyncio ignores a process that has already been reaped); let a `PermissionError`
  from that propagate. Pass the `Process` in rather than the bare pgid. Same for the cancel path at `:425-427`.
- **P2** `waiter.py:394-401` (`_sweep_group`): the sweep is bounded (at most `round(2.0 / 0.02)` = 100 rounds, about 2 s
  plus 100 syscalls; EPERM goes through the same `asyncio.sleep`, so there is no spin), but when it ends still seeing EPERM
  it returns silently. A real-EPERM group (child under another uid, setuid) therefore survives, the hook is reported as
  finished, and nothing is logged; the module has `stderr_sink(_note(...))` for exactly this. Fix: track the last outcome
  and, when the loop ends without ESRCH, write one `_note("hook process group could not be swept (EPERM or still alive); a
  child may remain")` to stderr. Not a security hole by itself (the waiter and the hook run as the same user and a hook is
  operator-supplied), but a silent give-up on a cleanup guarantee is the wrong default.
- **P2** `tests/test_waiter.py` (no test): nothing exercises the fix deterministically. The flake test passes with or
  without it on an idle machine. Add one test that monkeypatches `waiter.os.killpg` to raise `PermissionError` for the first
  few calls, then delegates, and asserts `run_program` returns the hook's code and does not raise; and one with a permanent
  EPERM asserting the sweep ends within about `GROUP_SWEEP_SECONDS` and (after the fix above) a note is written.
- **P3** `tests/test_waiter.py:1785-1797` (`_group_gone`): treating EPERM as "not gone yet" is right for macOS and fails
  closed (a real EPERM waits 10 s and returns False, so the assertion fails). On Linux it just adds nothing. Fine. Optional:
  `ps`-based wait would not mask it either way, no change needed.
- **P3** `tests/test_waiter.py:1800-1826` (`_running_among`): `ps -p a,b,c` with 200 pids works on macOS and Linux; a
  nonzero exit when none exist is covered by `check=False`; zombies (`Z*`) correctly do not count. A pid reused by an
  unrelated process inside the 10 s window would give a false failure; negligible, no change.

### Answers to the questions asked
- Could EPERM-as-transient mask a real permission problem? Yes, in two places (above): the sweep gives up silently after
  about 2 s, and on the timeout path the kill is skipped and the waiter blocks until the hook ends by itself. Reachability is
  low (same uid, own session; needs a setuid or privilege-changing hook), which is why these are P2, not P1.
- Is the sweep still bounded by `GROUP_SWEEP_SECONDS`? Yes. 100 rounds of kill plus 20 ms sleep; EPERM takes the same path
  as a live group. The unbounded part is `process.wait()` on the timeout path (first P2), not the sweep.
- Is the EPERM path logged? No. Neither `_kill_group` nor `_sweep_group` writes anything, and `run_program` has no log
  parameter. Second P2.

### Commands and results
- `uv run pytest -q tests/test_waiter.py` twice: 83 passed (16.49 s), 83 passed (16.25 s). Idle machine, so this does not
  reproduce the flake (the coder reported it only under full CPU load).
- `uv run mypy examples/waiter`: no issues in 3 source files.
- `uv run ruff check examples/waiter tests/test_waiter.py`: All checks passed.
- Probes in the scratchpad (macOS zombie-group errno; forced-EPERM `run_program` timing). Nothing run in the repo, no
  servers touched, real `claude` not run.

### gstack skills and graphify
- `review`: loaded and applied to the two files. Limits: untracked files (no diff base, no gate scan), no Review Army, no
  review-log write, no Greptile; its proactive-suggestions prompt was left for the user.
- `cso` lens: applied by reasoning on the change (the full-repo `cso` start is refused above 64 MiB and a scratch checkout
  was not worth it for a 10-line delta); no `cso` run recorded, so coverage is by reading and the two probes, not a tool run.
- graphify: not queried (known file and lines; the graph does not index `examples/waiter`). Never ran `graphify update`.

## Re-review: EPERM sweep fix

Reviewer: Sonnet 5.5 (review only, no edits, no commit). Delta: the implementer's "EPERM sweep fix: review P2 changes"
note in `agent-logs/coder-t226-wp-c.md`.

**Verdict: APPROVE** (all three P2s closed; one P3 left as an option, no new P0 to P2).

### Verification of each finding
- **P2 1 (unbounded `wait()` after a swallowed kill): closed.** `_kill_group(process)` (`waiter.py:378-392`) tries
  `killpg`, and on EPERM kills the leader with `process.kill()`; `ProcessLookupError` is suppressed, a `PermissionError`
  from the leader kill propagates. Used on the timeout path (`:442`) and the cancel path (`:447`); the cancel path's sweep
  is in an inner `finally` (`:445-450`), so a propagated error does not skip the sweep. Probes re-run:
  - killpg forced to EPERM, `sleep 3`, `kill_after=0.3`: returned -9 after 2.49 s (0.3 s timeout, kill by leader, 2 s
    sweep), one warning line. Before: returned 0 after 5.12 s, no log. `kill_after` is now enforced.
  - killpg and `Process.kill` both forced to EPERM (a real refusal): raised `PermissionError` after 2.48 s with one
    warning line; loud and bounded. (The leader keeps running in that case, by construction; I killed the probe's sleep.)
  - On macOS the leader-only kill works on a zombie leader (`kill(pid, 0)` succeeded in the earlier probe), so the
    transient case still ends with the leader reaped.
- **P2 2 (silent give-up): closed.** `_sweep_group` (`:395-421`) sets `swept` only on ESRCH and writes exactly one
  `_note` line to stderr when the 100-round loop ends without it. Bounded as before (about 2 s). Observed JSON line
  `type: waiter, event: warning, text: "hook process group could not be swept within 2 s; a child may remain"`.
- **P2 3 (no deterministic test): closed.** Three new tests (`tests/test_waiter.py:1953-2032`): transient EPERM for the
  first three `killpg` calls with the hook's exit code (3) returned and the group (background child included) emptied;
  permanent EPERM ends in `GROUP_SWEEP_SECONDS` to +5 s with exactly one warning; timeout path with EPERM kills via
  `Process.kill` within `kill_after` + 1.5 s and exits -SIGKILL. They monkeypatch the global `os.killpg`, which is also used
  by `_group_gone`, but the patched tests never call it while patched (the transient one calls it after the third call, when
  it delegates). The `>= GROUP_SWEEP_SECONDS` lower bound is safe (100 sleeps of 20 ms plus process start).

### New findings
- **P3** `waiter.py:868-869`: a `PermissionError` from the leader kill is an `OSError`, so `_exec` reports it as "hook could
  not be started" (exit 127). Loud and bounded, but the text is wrong (the hook did start and may still be running). Option:
  catch it in `run_program` and raise a distinct error, or leave as is; not required for approval.
- **P3** `_sweep_group` on Linux: a killed child that is a zombie awaiting reaping by init still accepts `killpg`, so a slow
  reaper could (rarely) produce the "could not be swept" note for a group that is in fact dead. Harmless noise; no change.

### Commands and results
- `uv run pytest -q tests/test_waiter.py` twice: 86 passed (21.34 s), 86 passed (21.41 s).
- `uv run mypy examples/waiter`: no issues in 3 source files.
- `uv run ruff check examples/waiter tests/test_waiter.py`: All checks passed.
- Probes in the scratchpad only; nothing run in the repo, no servers touched, real `claude` not run. graphify not queried
  (known lines), `graphify update` never run.

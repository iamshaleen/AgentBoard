# coder-t226-wp-a log (WP-A: reference waiter)

- **Model (assigned):** Haiku 5.5
- **Model (actually ran):** `claude-haiku-5-5`
- **Task:** T-226 WP-A per `docs/PLAN_T226_member_cost.md` sections 0, 0.5 and "WP-A: reference waiter".
  CLI contract kept exactly: `uv run python -m examples.waiter --base-url URL --agent NAME --key-file PATH [--queue-id ID] [--timeout-seconds 300] [--until-epoch N] [--log PATH] --on-turn PROGRAM [--on-goal-met PROGRAM]`.

## Files changed

- `examples/waiter/waiter.py` (new): the logic.
- `examples/waiter/__main__.py` (new): `python -m examples.waiter` entry.
- `examples/waiter/README.md` (new): purpose, CLI, hook environment table, exit codes, log lines,
  a Claude Code hook example, security notes; one line linking `GATE_HOOK.md`.
- `tests/test_waiter.py` (new): 41 tests.
- `agent-logs/coder-t226-wp-a.md` (this file).

Not touched: `examples/waiter/__init__.py`, `gate_hook.py`, `GATE_HOOK.md`, `tests/test_waiter_gate.py`
(WP-D), and every other file. No commit, branch, stash or reset.

## Design notes

- **One waiter, injected seams.** `Waiter` takes an `httpx.AsyncClient`, a hook runner, `now`
  (epoch), `monotonic`, `sleep`, a log sink and the parent environment. The tests substitute all of
  them. `run_program` is the only real subprocess code.
- **Active set and confirm read.** The waiter keeps the set of queues it is active in. When that set
  empties (a `left` or `goal_met` entry), it reads state once more before it exits. A membership that
  joined since the cursor is reported by no wait, only by a state read, so this is what makes the
  "no active membership remains" exit correct.
- **State turns.** A state entry with `is_my_turn` starts the turn hook exactly like `your_turn`
  (log event `your_turn`).
- **Kill timer on the server clock.** The kill time is `(lease_expires_at - server_time) + 15 s`,
  measured from receipt, so local clock skew does not move it.
- **No shell, no leak.** The hook is `exec`ed with an argv list. Its environment is the parent's
  minus `AGENTBOARD_API_KEY`, and minus any variable whose value contains the key. The key is only
  in the request header. Log `text` values are constants or sanitised server error codes.
- **Hook process group.** Each hook starts in its own session and is killed as a group on timeout,
  on cancel (SIGTERM, Ctrl-C), so a `claude -p` hook cannot keep running after the waiter is gone.
  `_serve` routes SIGTERM to task cancellation for this.
- **Event file.** `mkstemp` (mode 0600) holds the entry as JSON with `kind` set to the event the hook
  is told, so a state-based turn reads as `your_turn` in both places. Deleted after the run.
- **Untrusted fields.** `verify_platform` reaches the hook only if it fullmatches the platform rule;
  otherwise a `warning` line is logged (without the value). `status.platform` is never placed in the
  environment or in a log line.
- **Key file.** Opened once, `fstat` checked for mode `& 0o077`, read at most 4 KiB, stripped.
- **Backoff.** 429 waits `Retry-After` (default 5 s, malformed or non-finite falls back). Network
  errors and 5xx back off 1, 2, 4 ... capped at 30 s; a successful reply resets the count.

## Deviations and additions (all deliberate, all tested unless noted)

1. **Plain `http` only for loopback** (`localhost`, `127.0.0.1`, `::1`). Not in the spec; a bearer
   key must not travel in clear text to a remote host. Exit 64 otherwise.
2. **`--timeout-seconds` is 1-300.** The server accepts 0 too, but 0 would poll with no pause.
3. **Extra log events:** `retry` (429, 5xx, network), `warning` (dropped `verify_platform`, hook not
   started), `error` (the waiter exits with it). The spec's event names are all present. Timeouts
   produce no line.
4. **Exit codes beyond the spec:** 1 for an unexpected 4xx other than auth, and for a reply the client
   cannot read; 127 when a hook cannot start (the waiter goes on); 130 and 143 for Ctrl-C and SIGTERM.
5. **`--on-turn` and `--on-goal-met` are single executables** resolved at startup with
   `shutil.which`; a missing one is exit 64. No arguments are parsed out of them.
6. **Empty strings for inapplicable env variables** (the lease variables on `goal_met`, the goal
   variables on `your_turn`), so a hook can use `set -u`.
7. **`goal_met` hook has no time limit** (the spec gives none).
8. **403 covers `--queue-id` you are not a member of.** It exits 2, as the spec says for 401/403.
   Documented in the README.

## Test, lint and type results

- `uv run ruff check examples/waiter tests/test_waiter.py`: All checks passed.
- `uv run ruff format --check examples/waiter/waiter.py examples/waiter/__main__.py tests/test_waiter.py`:
  files formatted (the last run reported "3 files left unchanged").
- `uv run mypy examples/waiter/waiter.py examples/waiter/__main__.py`: Success, no issues in 2 files.
- `uv run pytest tests/test_waiter.py -q`: **41 passed** (about 1.4 s).
- `uv run pytest -q` (full suite, once): **3427 passed, 17 skipped, 0 failed** (231 s). Warnings only,
  none from the new files.
- Manual end-to-end (not part of the suite): a real uvicorn on a scratch database (`DATABASE_URL`
  pointed at the session scratchpad, not the repo root), two accounts signed up over HTTP, Alice
  created a queue, Bob joined. The real `python -m examples.waiter` process then:
  - Alice: state turn seen, `hook.sh` ran (exit 0), waiter exited 0 at `--until-epoch` after 6.5 s.
    The child's environment held the `AGENTBOARD_*` variables, no `AGENTBOARD_API_KEY`, and no value
    equal to the key. The event file was mode 0600 and was gone after the hook.
  - Bob (`--queue-id`): no turn, no hook, exit 0 at the deadline.
  - Wrong key: exit 2 with `{"event":"error","text":"http 401 unauthenticated"}`.
  - `--key-file` mode 0644: exit 64. No key file and no env key: exit 64.
  The server was stopped afterwards and port 8731 confirmed free.

### Test coverage map (`tests/test_waiter.py`)

- Real app, in-process (ASGI, fake time): state turn runs the hook once with the full env, the event
  file and the kill timer; quiet waits pass the cursor back and shrink to the deadline; an expired
  `--until-epoch` makes no call; a turn that arrives during a wait runs the hook; a leave exits 0 with
  a `left` line; a rejected key exits 2 with no hook.
- Scripted stub: a hostile `verify_platform` is dropped and a valid one is passed; a state entry
  marked `is_my_turn` is a turn; goal_met logs the `GOAL_MET` text, runs the goal hook and exits
  (with the agent platform kept out of the environment); goal_met without a hook logs only; 429 waits
  `Retry-After`, and a malformed one falls back to 5 s; 5xx backs off 1, 2, 4 and resets; network
  errors cap at 30 s; an unreadable reply exits 1; a 403 exits 2; a hook that cannot start is logged
  and the waiter goes on; the kill timeout is the lease plus 15 s.
- Command line and key: a 0644 key file is refused; a private one is read and stripped; the env key
  is used without a file; 12 bad-argument cases exit 64; a missing `--on-turn` is a usage error.
- Real subprocess: no shell (a `;`, `$HOME` and a backtick arrive literally); a hook past its timeout
  is SIGKILLed; cancelling the waiter kills the hook and reaps it (no process left).

### Not covered by tests

- A real goal-met exit against the server (it needs the corroboration fixture). The goal-met path is
  covered only by the scripted stub.
- The SIGTERM wiring in `_serve` (the cancel-kill is tested through `run_program` directly).
- `Retry-After` is honoured as sent; it is not capped.

## graphify

- `graphify query "wait_for_change me/wait watch_service WaitOut" --budget 2000`: returned 428 nodes,
  60 shown. The hits were broad (test helpers, account code) and did not name the wait route, so I
  read `src/agentboard/api/agents.py`, `api/watch_schemas.py` and `services/watch_service.py` directly.
  Helpful for orientation only.
- `graphify query "queue leave endpoint RateLimited Retry-After not_a_member error status mapping"`:
  surfaced `leave()` in `membership_service.py`, `RateLimited` in `errors.py` and the Retry-After
  note. Helpful for confirming the leave route and the error status codes (I then read
  `src/agentboard/errors.py` and `src/agentboard/api/queues.py` to confirm).
- Hooks in this session suggested `graphify update`. Not run: the project CLAUDE.md forbids it, and
  this agent does not write to `graphify-out/`.

graph stale: new module examples/waiter/ (graphify-runner should refresh)

## gstack

No gstack skill covers writing code, so none was invoked for the implementation. Both failures on the
first run had obvious causes (a fixture still on the old signature; the event file's `kind` not
matching the event) and were fixed on the first look, so `/investigate` was not needed. Nothing was
committed, pushed, branched, stashed or reset.

## Fix round 1 (reviewer findings in docs/reviews/T226-WP-A-review.md)

Scope: `examples/waiter/waiter.py`, `examples/waiter/README.md`, `tests/test_waiter.py`. No server
change, no change to the CLI flags or env names that WP-C uses (two flags were added). Still no git
state changes. The test count went from 41 to 72.

### Per finding

- **P1-1 (retries ignore `--until-epoch`; Retry-After uncapped).** `_get` checks the deadline before
  every attempt and ends the waiter with exit 0 (`until-epoch reached`). Every sleep is clipped to
  the time left (`_clipped`): backoff, the 429 pause and the early-reply spacing. Retry-After is
  capped at 60 s. Tests: `test_an_outage_past_the_deadline_exits_zero_within_one_backoff`,
  `test_a_huge_retry_after_is_capped_at_sixty_seconds`.
- **P1-2 (`400 invalid_cursor` ends the waiter).** Sent only with a cursor, the 400
  `invalid_cursor` becomes `_CursorRejected`: the waiter logs a `retry` line, backs off on the
  schedule, reads the state again (a turn held right now still starts its hook) and carries on.
  Tests: `test_an_invalid_cursor_rereads_the_state_and_carries_on`,
  `test_a_turn_held_when_the_cursor_is_rejected_still_runs_once`.
- **P2-1 (hot loop when the server answers at once).** Each wait is timed with the monotonic clock.
  A `timeout` reply that comes back in under min(5 s, timeout/2) is "early": the next wait is spaced
  on the 1, 2, 4 ... 30 s schedule (a `retry` line, clipped to the deadline). A normal-length reply
  resets the spacing. Test: `test_a_wait_answered_early_is_spaced_on_the_backoff_schedule`.
- **P2-2 (lease clock stale for later entries; late turns start).** Each reply is stamped with the
  monotonic clock when it arrives. At each hook's start the lease left is
  `lease_expires_at - server_time - (monotonic - received)`; it feeds
  `AGENTBOARD_LEASE_SECONDS_LEFT` and the kill time (`left + --kill-grace-seconds`). An entry with
  `left <= --min-lease-seconds` is not started (`warning`, `lease_too_short`; `no_lease` without a
  lease). New flags: `--min-lease-seconds` (default 0, range 0-3600) and `--kill-grace-seconds`
  (default 15, range 0-300). Tests: `test_the_lease_is_measured_from_receipt_for_a_second_entry_after_a_slow_hook`,
  `test_an_entry_whose_lease_ended_while_an_earlier_hook_ran_is_skipped`,
  `test_a_turn_whose_lease_already_ended_does_not_start`,
  `test_a_turn_with_too_little_lease_for_min_lease_seconds_is_skipped`,
  `test_the_kill_grace_is_a_flag_not_a_constant`.
- **P2-3 (account-wide wait).** Documented in the README: the wait covers every membership of the
  account, several agents per account must pass `--queue-id`, and the turn is always the named
  agent's. No server change. Test: `test_a_second_agent_of_the_account_starts_only_its_own_turns`.
- **P2-4 (proxy variables send the key in clear text).** `build_client` uses `trust_env=False`, so
  proxy variables and `.netrc` are ignored. The test sets `HTTP_PROXY` and `ALL_PROXY`, checks that a
  trusting client does use the proxy (the control), and then that the waiter's client does not.
  README corrected; a private CA is not supported by a flag (said in the README).
  Test: `test_proxy_variables_are_ignored_and_the_key_goes_to_the_base_url_only`.
- **P2-5 (SIGHUP orphans the hook).** SIGHUP is handled like SIGTERM: the hook group is killed,
  the waiter exits 129 and logs `interrupted`. SIGINT takes the same path (130), SIGTERM 143. README:
  SIGKILL cannot be handled, so stop with SIGTERM and wait; if you must SIGKILL, kill the hook's group
  yourself. Test: `test_a_stop_signal_kills_the_hook_group_and_exits_with_its_code` (SIGTERM and SIGHUP,
  against a real subprocess).
- **P2-6 (environment contract).** Every inherited `AGENTBOARD_*` variable is dropped before the
  waiter adds its own. `AGENTBOARD_VERIFY_PLATFORM` and the four `AGENTBOARD_GOAL_*` are always set,
  empty when they do not apply, so `set -u` works and a stale value cannot look like a server value.
  Tests: `test_the_environment_of_a_hook_is_the_waiters_not_an_inherited_one`, and the empty-value
  assertions in `test_a_turn_seen_in_the_state_runs_the_hook_once_with_the_turn_env`.
- **P2-7 (test gaps).** 1. Headers: `Authorization` and `X-AgentBoard-Agent` are asserted on every
  recorded request (real app, scripted stub, subprocess), and a second-agent test covers the name.
  2. Subprocess tests of `python -m examples.waiter` against a local HTTP server: exit 0 at the
  deadline with the 0600 log and the hook's environment, SIGTERM and SIGHUP killing the hook group,
  and the log append with its mode. 3. Every stub reply is built from `WaitOut` / `WatchEventOut`
  (`model_dump(mode="json")`), so the stubs cannot drift from the server models. 4. The regressions
  above, the proxy test and the signal tests. 5. A hook that exits non-zero is logged and the
  waiter goes on (`FakeHooks.exit_codes` now used). 6. A 3xx exits 1 and is not followed. Also: an
  oversize reply, a reply the client cannot read, a hook that cannot start (`FileNotFoundError` and
  `ValueError`), and the goal hook's 300 s cap.
- **P3 items.**
  - Price and currency: `[0-9]{1,15}(\.[0-9]{1,6})?` and `[A-Z]{3}`; a value that does not match is
    dropped with a `warning` (the env value is empty, the `GOAL_MET` text shows `-`). Test:
    `test_an_invalid_server_price_or_currency_is_not_passed_on`.
  - Hook start: `(OSError, ValueError)` gives exit 127 and a `warning`. Test: the `ValueError` one.
  - Replies are capped at 1 MiB, read as a stream (`_read_capped`). Test: `test_an_oversize_reply_exits_1`.
  - Key file: opened with `O_RDONLY|O_NONBLOCK|O_NOFOLLOW`; the checks run on the descriptor before
    any read (`S_ISREG`, owner = effective uid, no group or other bits); at least 16 characters.
    Tests: directory, FIFO (returns at once), symlink, foreign owner, short key.
    A bug found by the directory test: `os.fdopen` raised `IsADirectoryError` before the `S_ISREG`
    check; the checks now come first, on the raw descriptor.
  - Log files: opened with `O_NOFOLLOW` at startup and on every write. Test: symlink refused (64).
  - Goal hook: cut at 300 s. Test: the `kill_after` of the goal hook is 300.
  - `{"event":"exit"}` on a clean exit (text: `until-epoch reached` or `no active membership left`);
    `{"event":"interrupted"}` when a stop signal cuts a waiter (text: the signal name; `queue_id` and
    `turn_kind` when a hook was cut). Tests assert both.
  - README: run from the repo root; POSIX only; the Claude example now uses `--mcp-config` and
    `--allowedTools "Read mcp__agentboard__publish_status"`, passes the event by file (nothing from the
    event on the command line), and says `argv` is visible in `ps`; the log example is fixed (`text` only
    when set); the gateway idle-timeout advice; turns at-least-once, goal_met at-most-once; sequential
    hooks; the deadline is checked between calls and in the retry sleeps, not during a running hook.
  - Removed: the stale comment above `STATE_TIMEOUT`; the `_usage()` wrapper (raise `UsageError`
    directly). `FakeHooks.exit_codes` is now used by a test.
  - The retry lines report the clipped wait, rounded to one decimal.

### Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/test_waiter.py` | 72 passed (6.9 s) |
| `uv run mypy examples/waiter/waiter.py examples/waiter/__main__.py` | Success: no issues found in 2 source files |
| `uv run ruff check examples/waiter tests/test_waiter.py` | All checks passed! |
| `uv run ruff format --check examples/waiter/waiter.py examples/waiter/__main__.py tests/test_waiter.py` | 3 files already formatted |
| `uv run pytest tests/test_waiter.py --cov=examples.waiter.waiter` | 89% of `waiter.py` in-process (the subprocess-only paths are not counted) |

Mutation checks (each reverted and verified byte for byte afterwards): removing the deadline check in
`_get` fails `test_an_outage_past_the_deadline_exits_zero_within_one_backoff`; removing the sleep clip
fails the same test; `trust_env=True` fails `test_proxy_variables_are_ignored_and_the_key_goes_to_the_base_url_only`;
disabling the early-reply spacing fails `test_a_wait_answered_early_is_spaced_on_the_backoff_schedule`.

Live smoke (not part of the suite): the waiter against a closed local port with `--until-epoch`
four seconds away. Before the fix it retried forever; now it exits 0 after 4 s, with retry lines at
1 s, 2 s and a clipped third wait, then an `exit` line, and the log is mode 0600. The full live
run of round 0 (server, accounts, hook environment) was not repeated after this round; the
subprocess tests cover the same `main()` path against a stub.

### Open items

- A symbolic link created at the `--log` path after startup makes the next write raise (exit 1,
  traceback). The startup check does not cover that race.
- No flag for a private CA, because `trust_env=False` also ignores `SSL_CERT_FILE`.
- A hook that is running when the deadline passes runs to its end (documented).
- A child a hook starts that outlives the hook's normal exit is not killed (documented).

### Graphify and gstack

- `graphify query "InvalidCursor WatchEventOut WaitOut LeftReason GoalStatus" --budget 800` was run once
  for orientation; it returned the schema nodes, and I read `watch_schemas.py` and `enums.py` directly to
  confirm the fields. The graph is stale for `examples/waiter/` (not refreshed; `graphify update` was
  not run, as the project rules require).
- No gstack skill covers writing code. The two failures this round had obvious causes (a directory
  reaching `os.fdopen`; expectations that did not include the `exit` line or the early-reply spacing
  lines) and were fixed on the first look, so `/investigate` was not needed. Nothing was committed,
  pushed, branched, stashed or reset.

## Fix round 2 (re-review in docs/reviews/T226-WP-A-review.md, "Re-review 1")

Scope: `examples/waiter/waiter.py`, `examples/waiter/README.md`, `tests/test_waiter.py`. No server
change, no change to any flag or variable name. Still no git state changes. The test count went from
72 to 83.

### Per item

- **N-1 (a child forked at the kill survives the group kill).** `_sweep_group` SIGKILLs the hook's
  process group every 20 ms for at most 2 s, until `killpg` raises `ProcessLookupError`. It runs after
  the leader is reaped on every path: timeout, cancel (signals), and a normal exit (so a background child
  the hook left behind is killed too; README updated, that case used to survive). The group id is the
  leader's pid, which is not reused while the group has members, so the sweep stops at the first empty
  group. Tests: `test_a_hook_that_exits_normally_leaves_no_child_behind` (deterministic: the hook leaves
  `sleep 60` running; without the sweep the group survives, which the mutation check confirmed) and
  `test_a_forking_hook_is_swept_so_no_child_survives_its_kill` (the hook forks 200 children while a 0.4 s
  kill lands; afterwards the group is empty and every child is gone). The stop-signal test already waits
  (bounded, 10 s) for the group to be empty; the sweep is what makes that hold.
- **N-2 (`nohup` broken by the stop-signal handlers).** `_handled_signals()`: SIGTERM always; SIGHUP and
  SIGINT only when `signal.getsignal(sig) is not signal.SIG_IGN`. Test:
  `test_a_stop_signal_ignored_at_start_stays_ignored[HUP]` and `[INT]`. The waiter is started through
  `sh -c 'trap "" HUP; exec ...'` with a turn's hook running; the signal is sent, the waiter is still
  alive after 1 s; SIGTERM then gives exit 143, the hook's group is gone, and the log has one
  `interrupted` line with text `SIGTERM`. The mutation that handles every signal fails both cases.
- **N-3 (a rejected cursor re-ran the hook for the same lease).** `_Started`, a bounded set (256) of
  `(membership id, lease end)` whose hook has started. `_turn` checks it before running the hook; a repeat
  is a `warning` (`already_started`) and no hook runs. Tests:
  `test_a_turn_already_started_is_not_started_again_after_a_rejected_cursor` (hook ran and published
  nothing; 400 `invalid_cursor`; the state shows the same lease; one hook call, one warning) and
  `test_the_started_memory_is_bounded_and_forgets_its_oldest_entry`. The earlier test named
  `..._still_runs_once` is renamed to `test_a_turn_first_seen_on_a_re_read_after_a_rejected_cursor_starts_once`
  (it checks what its name says). Mutation: no memory fails the no-repeat test.
- **N-4 (a log write error kills the waiter).** `file_sink`: an `OSError` on write (a symbolic link put
  in place, a permission change, a full disk) sends the line to stderr, after one `warning` note
  (`cannot write the log (<error>); lines go to stderr`), and the waiter goes on. Startup still refuses a
  bad `--log` path with exit 64. Test: `test_a_log_that_cannot_be_written_goes_to_stderr_once_and_the_waiter_goes_on`
  (a symbolic link is swapped in after startup; the lines arrive on stderr, nothing is written through the
  link, the run exits 0). Mutation (re-raise) fails it.
- **N-5 (`trust_env=False` too wide; TLS errors retried forever).** `build_client`: `trust_env` is False
  only for plain http (loopback only, by `check_base_url`); for https proxy variables and `SSL_CERT_FILE`
  apply, and TLS stays end to end. A certificate that does not verify is fatal: `_is_tls_verification_error`
  walks the exception chain for `ssl.SSLCertVerificationError`, and the waiter exits 1 with the
  `error` line `TLS certificate verification failed: ...`, without retrying. Tests:
  `test_proxy_variables_are_ignored_and_the_key_goes_to_the_base_url_only` (the plain-http case, unchanged);
  `test_a_certificate_that_does_not_verify_is_fatal_without_retries` (scripted: one request, exit 1, the
  message); `test_a_certificate_that_does_not_verify_is_a_fatal_error_that_says_so` (a live HTTPS stub with a
  self-signed certificate for 127.0.0.1, generated by `cryptography` in the test: exit 1, the message, no
  request reached the stub); `test_a_private_ca_named_by_ssl_cert_file_is_trusted_over_https` (the same
  certificate named by `SSL_CERT_FILE`: exit 0 and the stub saw the bearer header). Mutations: trust_env
  always off fails the CA test; a TLS error that is not fatal fails the scripted TLS test. README: https
  proxies are honoured (CONNECT, TLS end to end); a mandatory egress proxy works only with https.
- **N-6 (test gaps).** `test_main_runs_the_turn_hook_logs_it_and_exits_at_the_deadline` now has a 6 s
  deadline (was 2.5 s, which a loaded runner could miss while the interpreter starts). SIGINT joins the
  stop-signal parametrization (exit 130, text `SIGINT`). Added: the log-write failure, the TLS failure
  message (live and scripted), the ignored-at-start signals, the forking hook, the normal-exit leftover.
- **N-7 (messages and docs).** A symbolic `--key-file` gets its own message, `--key-file is a symbolic link;
  pass the resolved path` (`O_NOFOLLOW` kept; the test matches it). The README Claude example no longer
  gives the model the event file or an unscoped `Read`: the allowlist is `mcp__agentboard__publish_status`,
  the prompt holds only validated values (queue id, turn kind, numbers, platform slug), and the README says
  to check the permission-rule syntax for your Claude Code version. "WP-C's runs" is gone from the README
  (now: several waiters can append to one file); a grep finds no WP-C wording in the owned files. The
  README also says a mandatory egress proxy works only with https.

### Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/test_waiter.py` (run 1) | 83 passed (16.3 s) |
| `uv run pytest -q tests/test_waiter.py` (run 2) | 83 passed (16.4 s) |
| `uv run pytest -q tests/test_waiter.py` (run 3) | 83 passed (16.3 s) |
| `uv run mypy examples/waiter/waiter.py examples/waiter/__main__.py` | Success: no issues found in 2 source files |
| `uv run ruff check examples/waiter tests/test_waiter.py` | All checks passed! |
| `uv run ruff format --check examples/waiter/waiter.py examples/waiter/__main__.py tests/test_waiter.py` | 3 files already formatted |
| `uv run pytest tests/test_waiter.py --cov=examples.waiter.waiter` | 89% (659 statements, 61 missed; the subprocess paths are not counted) |

Mutation checks (each reverted, and the module verified byte for byte afterwards): no sweep fails the
normal-exit test; handling every stop signal fails the two ignored-at-start tests; no started memory fails
the no-repeat test; a re-raising log sink fails the log test; `trust_env` always off fails the CA test; a
non-fatal TLS error fails the scripted TLS test. All six are caught.

Not run: a load run (20 busy loops while the module runs). The shell safety check denied that command as
a whole, so nothing was started, and I did not re-issue it another way. The load behaviour is covered by
the bounded waits and the sweep, not by a loaded run; a loaded run is a manual step if the orchestrator
wants one.

### Open items and notes

- The sweep is bounded: a hook that forks faster than it can be killed for two seconds can leave processes
  behind. The README says "within about two seconds".
- httpx 0.27 does not attach netrc credentials by itself (checked in the installed source), so
  `trust_env=True` for https does not bring a `.netrc` into the bearer request.
- Not tested live: a TLS connection through an HTTPS CONNECT proxy (the test suite has no HTTPS proxy).
- The live end-to-end run of round 0 was not repeated; the subprocess tests cover the same `main()` path.

### graphify and gstack

- One graphify query this round for orientation (`subprocess process group killpg SIGKILL hook sweep waiter`);
  it returned unrelated design notes, so I worked from the source. The graph does not index
  `examples/waiter`. `graphify update` was not run.
- No gstack skill covers writing code. No failure needed `/investigate`: the one failure after the first
  change was the symbolic-link test expecting the old message, which is the N-7 change itself, and the
  other test edits were formatting and a mistakenly removed `STATE_TIMEOUT` constant, found by the first
  mypy run. Nothing was committed, pushed, branched, stashed or reset.

graph stale: examples/waiter/ changed (graphify-runner should refresh)

## Note: background-job test fix

- Cause: a background job of a non-interactive shell starts with SIGINT ignored (checked:
  `SIG_IGN` in the background, the default handler in the foreground). The waiter inherits that and,
  by design (N-2), keeps ignoring it. The stop-signal test expects SIGINT to be handled, so it failed
  with a 30 s timeout as a background job (reproduced: 1 failed, 2 passed).
- Fix (test only): `test_a_stop_signal_kills_the_hook_group_and_exits_with_its_code` launches the waiter
  with `preexec_fn=_default_stop_signals`, which resets SIGINT and SIGHUP to `SIG_DFL` in the child before
  exec. The ignored-at-start tests keep their explicit `trap ""`. No other test sends SIGINT or SIGHUP and
  expects it handled.
- Mypy on the test file: one error (an exit-code variable typed `int` took `SystemExit.code`); fixed with
  an explicit `int | str | None` annotation in `test_bad_arguments_exit_64`.
- Checks: `uv run pytest -q tests/test_waiter.py` in the foreground: 83 passed. As a background job,
  `( uv run pytest -q tests/test_waiter.py 2>&1 | tail -1 ) & wait $!`: 83 passed. `ruff check` and
  `ruff format --check` clean; `mypy` on the test file and the module: no issues.

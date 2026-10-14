# coder-t226-wp-d log

- **Task:** T-226 WP-D, gate hook (script turn hook for the waiter), per `docs/PLAN_T226_member_cost.md` sections 0, 0.5 and "WP-D: gate hook".
- **Model (assigned):** Haiku 5.5 (`claude-haiku-5-5`)
- **Date:** 2026-10-14
- **gstack:** no gstack skill covers writing code, so none was invoked; the code was written directly. No test failed, so `/investigate` was not needed.

## Files (owned, and only these)

- `examples/waiter/gate_hook.py`: new. The gate module and CLI (`python -m examples.waiter.gate_hook`).
- `examples/waiter/GATE_HOOK.md`: new. What it does and why, CLI, decision table, verification-turn rule, wrapper example for `--on-turn`, limits, security notes.
- `tests/test_waiter_gate.py`: new. 67 tests.

Not touched: `examples/waiter/__init__.py`, `waiter.py`, `__main__.py`, `README.md`, `tests/test_waiter.py`, `graphify-out/`, and every other file in the shared tree. Nothing was committed, staged or reverted.

## Design notes

- **Flow (regular turn):** read identity from the waiter environment, then fetch the page (clock taken first, so `observed_at` is the earliest honest time), then extract price and stock, then `GET /v1/queues/{id}/status/latest`, then compare. Equal means `POST /v1/queues/{id}/status` with `Idempotency-Key: gate-<membership>-<lease epoch>`, and no model call. Any other outcome runs the LLM hook.
- **Verification turns** run the LLM hook first, before any fetch or identity check.
- **Page client vs AgentBoard client are separate `httpx.AsyncClient`s.** The page client never carries `Authorization` or `X-AgentBoard-Agent` (a test asserts it). The AgentBoard client has `base_url` set.
- **LLM hook:** `asyncio.create_subprocess_exec`, no shell, environment = the waiter's environment minus `AGENTBOARD_API_KEY`. Exit code passed through (negative signal codes become `128 + N`; a program that cannot start gives 127). On cancellation (SIGTERM from the waiter), the child is killed and the gate exits 143.
- **Page limits:** `asyncio.timeout(10 s)` as a total deadline, and httpx's 10 s per operation. Body read up to 2 MiB of decoded bytes; over that is `fetch_failed`. Non-2xx is `fetch_failed`. Redirects are followed.
- **Extraction:** group 1 of each regex, price with commas removed, must match the server's decimal shape (`[0-9]{1,15}(\.[0-9]{1,6})?`). Stock is compared with `--in-stock-value` after collapsing whitespace and casefolding.
- **Key:** `--key-file` must be a regular file with no group or other permission bits (`mode & 0o077`), else exit 64. Falls back to `AGENTBOARD_API_KEY`. Length and charset are checked (`[!-~]{1,512}`), so the key can always go in a header. The key is excluded from `GateConfig.__repr__`.
- **Log:** one JSON line per run that gets past argument parsing, to `--log` or stderr. Only `type, ts, queue_id, decision, reason`. Page text, the key and the environment never reach the log.
- **Arguments:** validated through argparse types. Any argument error exits 64 via a custom parser (not argparse's default 2).

## Deviations and additions (for the reviewer)

1. **Platform guard.** The baseline is `status_update` (the queue's latest), as the spec says. It is also required to be for the same platform, else `platform_mismatch`. Without this a single gate could compare against another platform's price. Cost is only extra model calls, never a wrong republish. Open question: a per-platform baseline from `latest_by_platform` would save more on multi-platform queues.
2. **Promo guard.** A baseline with `promo_code` or `promo_description` goes to the LLM (`promo_present`). The republish body carries only the five spec fields, so it would otherwise drop the promo silently.
3. **Extra reasons:** `latest_failed` (GET latest fails or has an unexpected shape, so the gate cannot prove "unchanged"), `platform_mismatch`, `promo_present`.
4. **Extra decision `error` (exit 64):** run-level problems (`bad_environment`, `bad_key_file`, `no_key`, `bad_key`, unknown `AGENTBOARD_TURN_KIND`). Logged, nothing published, no model call. The spec's enum had only `republish|llm`.
5. **Publish transport error** (no response) is reported as `publish_failed`, even if the server may have committed. Documented in GATE_HOOK.md.
6. **Republish body** is exactly `{platform, price, currency, in_stock, observed_at}`. `source_url` and `platform_ref` are not carried.

## Known limits (also in GATE_HOOK.md)

- The regexes are trusted. A regex that matches the wrong element republishes a wrong value while it stays equal to the latest.
- Out of stock with no price shown: extraction misses, so every turn goes to the model.
- A decimal comma (`64,99`) is read as `6499`. Commas are removed as thousands separators.
- A same-lease retry sends a new `observed_at` under the same idempotency key, so the server returns 409 `idempotency_key_reused`. The first publish stands.
- `not_newer` (server) or a clock behind the group gives `publish_failed`. Hosts need NTP.

## Interface to WP-A (waiter), please confirm

- The waiter must run the gate through a wrapper that passes `--key-file` (the waiter removes the key from the hook environment, so the gate cannot get it otherwise). GATE_HOOK.md has the wrapper example.
- The gate reads `AGENTBOARD_TURN_KIND`, `AGENTBOARD_QUEUE_ID`, `AGENTBOARD_MEMBERSHIP_ID`, `AGENTBOARD_LEASE_EXPIRES_AT`. It does not import from `waiter.py`.
- Exit codes: 0 republished or LLM succeeded; the LLM hook's code when it ran; 1 publish refused or failed; 64 usage or environment; 143 terminated.

## Checks

| Check | Command | Result |
| --- | --- | --- |
| Format | `uv run ruff format --check examples/waiter/gate_hook.py tests/test_waiter_gate.py` | already formatted (2 files) |
| Lint | `uv run ruff check examples/waiter/gate_hook.py tests/test_waiter_gate.py` | All checks passed |
| Types | `uv run mypy examples/waiter/gate_hook.py` (strict) | Success: no issues found in 1 source file |
| Module tests | `uv run pytest tests/test_waiter_gate.py -q` | 67 passed in 2.82s |
| Full suite | `uv run pytest -q` | see "Full suite" below |

### Test coverage (what each group proves)

- **Republish path:** unchanged page republishes; the published body, the `Idempotency-Key` (`gate-<membership>-<epoch>`), `observed_at` equal to the clock, and the LLM hook not called; the page client sends no credentials.
- **LLM paths:** `changed`, `no_latest`, `platform_mismatch`, `promo_present`, `extract_failed` (two regex misses), `fetch_failed` (503, connection error, slow page cut off by the timeout), `oversize` (over 2 MiB), `latest_failed` (500 from latest), `verification_turn` (no fetch and no AgentBoard request at all). The LLM exit code is the turn's exit code. The LLM hook never receives the key.
- **Publish failure:** a non-assignee's republish is refused (409), exits 1, logs `republish/publish_failed`, and does not call the LLM hook.
- **Unknown turn kind:** exit 64, `error/bad_environment`, nothing sent.
- **Key:** group- or world-readable key files refused (exit 64, `bad_key_file`; the key content is not in the log); owner-only key accepted; env fallback; `no_key`; the key is never in the log or in `repr`.
- **Helpers:** extraction (commas, casing, spacing, too-many-decimals), latest parsing (ten bad shapes), comparison matrix, identity (bad environment), CLI validation (exit 64 for bad platform, currency, regex, URL, agent), `run_program` (exit code, environment passed, missing program 127, cancellation kills the child in under 10 s).

## graphify

Queries run (CLI on PATH, not `.graphify_python`; no `graphify update`, no writes under `graphify-out/`):

1. `graphify query "publish_status status/latest Idempotency-Key StatusPublishBody" --budget 2000`: helped. It located `api/status.py`, `api/schemas.py` (`StatusPublishBody`), `services/status_service.py` (`publish`, `_request_hash`), `IdempotencyKeyReused`. It was truncated (63 of 490 nodes), so I read the source directly for every shape: `schemas.py` (`StatusPublishBody`, `LatestStatusOut`, `StatusOut`), `status.py`, `status_service.py` (`latest`, `_check_observation`, `_normalise`).
2. `graphify explain "StatusPublishBody"`: confirmed the schema location; the source was used.
3. `graphify query "make_actor membership_id_of rest_create_queue force_due api_harness" --budget 1200`: helped. It pointed to `tests/api_harness.py` (`make_actor` L128, `force_due` L228) and `tests/test_rest_api.py`. Truncated, so the helpers were read from source.
4. `graphify explain "DemoAgent"`: confirmed `examples/demo_agent/agent.py` (L111) and its test; the style of one injected client was copied from the source.

Verdict: graphify located the right files quickly; every shape and rule was verified in source, since the graph is a snapshot. The PreToolUse hook suggested `graphify update` during the run. Not run, per CLAUDE.md (only graphify-runner refreshes it).

**Graph stale:** new module `examples/waiter/gate_hook.py` (plus `GATE_HOOK.md` and `tests/test_waiter_gate.py`). graphify-runner should refresh.

## Fix round 1 (review docs/reviews/T226-WP-D-review.md, orchestrator decisions, 2026-10-14)

Files changed (own files only): `examples/waiter/gate_hook.py`, `examples/waiter/GATE_HOOK.md`,
`tests/test_waiter_gate.py`. No git state changed. No other file touched.

### Per finding

- **F1 (P1) three-valued stock.** `--out-of-stock-value` added and required; the two labels must differ
  (exit 64 otherwise). Text equal to neither label is `stock_unknown` (routed to the LLM, nothing published).
  GATE_HOOK.md wrapper now captures against a closed label set. Tests: `test_an_unrecognised_stock_label_goes_to_the_llm_and_publishes_nothing`
  (baseline out of stock, page "Only 3 left - order now" -> llm, no POST); the out-of-stock label republishes an out-of-stock baseline.
- **F2 (P2) regex time bound.** `extract(..., seconds=2.0)` arms `signal.setitimer(ITIMER_REAL)` with a private
  handler; the timer is always disarmed and the previous handler restored in `finally`; a timeout maps to
  `extract_timeout` -> LLM. `Gate.extract_seconds` is injectable. "Patterns must be linear" is under Limits.
  Tests: a 200k-space quadratic page is cut off in 0.2 s; the alarm state is restored; a linear pattern is not cut off.
- **F3 (P2) environment faults route to the model.** Unknown/empty turn kind and malformed identity -> LLM with
  `bad_environment` (no fetch, no AgentBoard call). Exit 64 is kept for argparse errors and key problems
  (`no_key`, `bad_key_file`, `bad_key`), with the miss cost documented. `Gate.run` has a last-resort
  `except Exception` -> LLM with `internal_error`; the LLM call sits outside that guard so a failing hook
  cannot run twice. The test that pinned exit 64 for an unknown kind is rewritten.
- **F4 (P2) open claims.** The latest status is an open claim when `consensus.state == "pending"`, or
  `"debated"` with `consensus.rechecking` true (the API view of the server's `round_continues`). Such a
  claim -> LLM with `open_claim`. A status without a `consensus` object is malformed -> `latest_failed`.
  GATE_HOOK.md line 11 and the verification section rewritten; Limits list corroboration inheritance,
  the open-claim rule, and that fetch independence is kept while extraction is shared. Test: a second
  seated member (joined with an `in_stock` goal, so it is a validator), page unchanged, latest pending -> llm.
  NOT done here: counting corroborations by origin (`inheritance` / `attestation` / `quorum`) is a WP-C measurement.
- **F5 (P2) lease-aware deadlines.** Page budget `min(--page-timeout-max, max(2, L/4))` (flag default 10,
  no lease -> the maximum). One shared API deadline `min(10, max(2, L/4))`, every AgentBoard call inside
  `asyncio.timeout_at` on it. Arithmetic in GATE_HOOK.md ("Lease arithmetic"): gate work <= L/2 + 2 s.
  Tests: budget unit tests; an 8 s lease cuts a 5 s page off at 2 s (`test_the_page_budget_follows_the_lease`).
- **F6 (P2) tests.** The cancel test asserts the hook's pid is gone, bounded by `asyncio.wait_for`
  (it fails if the kill is removed). `run_cli` with injected transports: a 302 hop and the page carry no
  `Authorization` or agent header and `Accept-Encoding: identity`; AgentBoard calls carry both
  (`test_run_cli_keeps_the_key_off_the_page_and_sends_it_to_agentboard`). POST and GET transport errors,
  200 replay, 409 idempotency, `observed_at` taken before the fetch (stepped clock and event order),
  `promo_description`-only baseline, 128+N exits (TERM -> 143, KILL -> 137), SIGTERM -> 143 for a
  non-leader and for a group leader whose background descendant must die.
- **F7 (P3) process group.** Leader (`os.getpgrp() == os.getpid()`): on SIGTERM, ignore our own copy,
  `killpg` the group with SIGTERM, cancel after a 2 s grace. Non-leader: cancel (direct child killed).
  The child is never started in a new session. Inaccurate kill sentences in GATE_HOOK.md fixed.
  Test: a subprocess gate in its own session, a hook with a background `sleep`, SIGTERM -> 143 and the grandchild is gone.
- **F8 (P3) plain http.** `--base-url` accepts `http` only for `127.0.0.1`, `::1`, `localhost`; else exit 64.
  Tests: rejection of `http://agentboard.example.com`; acceptance of https and the three loopback forms.
- **F9 (P3) key file.** `os.open(O_RDONLY | O_NOFOLLOW)`; checks on the open descriptor: `S_ISREG`,
  `mode & 0o077 == 0`, `st_uid == os.getuid()`, size cap. Every OS error is `bad_key_file`. Tests:
  symlink refused, directory refused, group/world-readable refused, owner-only accepted. The owner check is
  not exercised (it needs a second uid). A test run found a bug here: a directory raised `IsADirectoryError`
  out of `os.fdopen`; fixed.
- **F10 (P3) log and transport hygiene.** The log is created with `os.open(..., 0o600)`; test checks the mode.
  The page request sends `Accept-Encoding: identity`. Redirects are followed with no credential on any hop
  (documented as acceptable member-side behaviour).
- **F11 (P3) publish robustness.** One bounded retry on a transport error or 5xx, identical body and
  key, a 0.5 s pause, only inside the deadline. 200 and 201 succeed; 409 `idempotency_key_reused` ->
  exit 0, reason `already_published`. `publish_failed` carries `http_status` and `server_code` (validated
  `[a-z_]{1,40}`). A `warn` / `clock_skew` line when the host clock is more than 10 s from
  `AGENTBOARD_SERVER_TIME` (no behaviour change). Tests for each.
- **F12 (P3) documentation.** The decimal-comma claim is corrected (a mis-scaled price is `changed` on every
  turn, not published; the real hazard is an element matching the wrong number). The key fallback is
  documented as standalone only. Currency is documented as coming from `--currency`. The test section no
  longer claims a count.

### Addendum (coordinator, WP-A security review P2-4): proxy variables

`run_cli` builds the API client with `trust_env=False`, so `HTTP_PROXY` / `HTTPS_PROXY` cannot carry the
bearer key to a proxy, even for a loopback base URL. The page client keeps the default (it sends no credential).
Test `test_an_http_proxy_variable_never_carries_the_key_to_agentboard`: both servers are real sockets; the
proxy must receive nothing and AgentBoard must receive the key.

### Mutation probe (scratch copy of the module, restored byte-for-byte after each run)

15 mutants: unknown stock read as out of stock (killed), open claim not routed (killed), no group kill
(killed), hook not killed on cancel (killed), `observed_at` after fetch (killed), 200 replay not success
(killed), no publish retry (killed), page client carries the key (killed after pattern fix), no identity
accept-encoding (killed), promo_description ignored (killed), idempotency reuse not success (killed),
log created with umask mode (killed), bad turn kind exits 64 (killed), no lease-aware page budget
(survived; test added, then killed), API client trusts env proxies (killed).

### Checks

| Check | Command | Result |
| --- | --- | --- |
| Module tests | `uv run pytest tests/test_waiter_gate.py -q -p no:cacheprovider` | 133 passed in 6.88s |
| Format | `uv run ruff format --check examples/waiter/gate_hook.py tests/test_waiter_gate.py` | 2 files already formatted |
| Lint | `uv run ruff check examples/waiter/gate_hook.py tests/test_waiter_gate.py` | All checks passed |
| Types | `uv run mypy examples/waiter/gate_hook.py` (strict) | Success: no issues found in 1 source file |

The full repository suite was not re-run in this round; the earlier 15 failures were all in
`tests/test_waiter.py` (WP-A).

### Known limits and open items

- SIGALRM timer is main-thread only. Called from another thread, the signal call raises ValueError -> `internal_error` (LLM every turn). The CLI is always main-thread.
- A tiny race: an alarm firing between the regex finishing and the disarm escapes `extract` as an
  unexpected exception -> `internal_error` (LLM). Still the safe route.
- Leader path: a descendant that ignores SIGTERM can survive the group signal; the waiter's group SIGKILL is the backstop.
- The key owner check (`st_uid`) is not exercised by a test.
- Corroboration-origin measurement (`inheritance` / `attestation` / `quorum`) is a WP-C task.

### WP-C: what must change (required)

1. Add `--out-of-stock-value false` to the pilot's gate invocation. The flag is required; without it the gate exits 64 on every turn.
2. `--base-url` must be `https`, or plain `http` only for loopback (`127.0.0.1`, `::1`, `localhost`).
3. `--key-file` must be a regular file, owned by the running user, mode `0600`, not a symlink.
4. Expect new reasons in the log: `open_claim`, `stock_unknown`, `extract_timeout`, `bad_environment`, `internal_error`, `already_published`, and decision `warn`. An unknown or empty turn kind now exits with the LLM hook's code, not 64.

**Graph stale:** `examples/waiter/gate_hook.py` changed again in this round; graphify-runner should refresh.

## Fix round 2 (Sonnet re-review, "Re-review 1" in docs/reviews/T226-WP-D-review.md, orchestrator decisions)

Files changed (own files only): `examples/waiter/gate_hook.py`, `examples/waiter/GATE_HOOK.md`,
`tests/test_waiter_gate.py`. No git state changed.

### Per item

- **N1 (P3) FIFO at the key path.** The key file is opened with `O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC`;
  the existing `S_ISREG` check then refuses a FIFO without blocking. Test `test_a_fifo_at_the_key_path_is_refused_without_blocking`
  (`os.mkfifo`; the open runs in a thread with a 5 s bound; a writer releases the open only if it regresses).
  Mutant "no O_NONBLOCK" killed.
- **N2 (P3) wrapper and process group.** GATE_HOOK.md wrapper now runs `exec "$REPO/.venv/bin/python" -m examples.waiter.gate_hook`
  from the repo root; "Run it" uses the same interpreter. Sentence added: `uv run` makes uv the process-group leader and the
  gate its child, so the gate's own group signal does not engage; the waiter's group SIGKILL is the backstop.
- **N3 (P3) TLS trust with `trust_env=False`.** `api_verify(env)`: when `SSL_CERT_FILE` or `SSL_CERT_DIR` is set, the API
  client gets `verify=ssl.create_default_context(cafile=..., capath=...)`; otherwise `True`. `trust_env=False` is kept.
  An unreadable path falls back to the default bundle (verification stays on; AgentBoard then fails as `latest_failed`).
  Documented under Limits. Tests: the context is built from the variable (spy on `ssl.create_default_context`, with
  `certifi.where()` as the real file), no variable -> `True`, unreadable path -> `True`. Mutant "CA variables ignored" killed.
- **N4 (P3) whitelist of settled states.** Settled = `corroborated`, `rejected`, `expired`, `no_validators`, and
  `debated` with `rechecking` false. Everything else (`pending`, `debated` with `rechecking`, unknown) is open -> LLM
  `open_claim`. Deviation to note: the orchestrator's list said "unverified/expired"; `unverified` is not a consensus
  state (it is the `verification` field; a fresh claim's consensus state is `pending`), so the list uses the enum.
  `no_validators` is included: seats are fixed at publish, so no vote can ever be cast on such a claim. Tests: the
  open-claim table gains `frobnicated` (unknown), `""` and `corroborated` with `rechecking` true. Mutant "unknown state
  settled" killed.
- **N5 (P3) documentation.** The code comment and GATE_HOOK.md call it the **vote window**, not `round_continues`. The
  latest status is the only one checked: an older open claim the member is seated on can still take a republish as a
  vote (rare). Where a claim stays `pending` until W (2-member queue: one validator, quorum unreachable) the gate
  republishes nothing there. The decision-table row and the open-claim paragraph list the settled states exactly.
- **N6 (P3) the seven survivors.**
  - SIGALRM restoration: the test installs a sentinel handler first and asserts it is put back. Killed.
  - LLM run twice: test `test_a_failing_llm_hook_runs_once_and_its_error_is_not_retried` (the hook raises; exactly one call;
    the error propagates). Killed.
  - API deadline on `latest`: `test_a_slow_latest_read_is_cut_off_by_the_api_budget` (lease 8 s -> 2 s budget; a 5 s
    read is cut off before 4.5 s; reason `latest_failed`). Killed.
  - Key owner check: `test_key_file_owner_must_be_the_running_user` (running uid moved by a patched `os.getuid`). Killed.
  - SIGTERM not ignored in the leader and grace cancel not scheduled: `test_a_leader_ignores_its_own_group_signal_and_cancels_after_the_grace`
    (in process; `killpg` patched; checks SIG_IGN, one group signal, and the cancel after the grace). Killed.
    Plus `test_a_group_leader_cancels_a_hook_that_traps_sigterm_after_the_grace` (subprocess; the hook traps SIGTERM with
    `trap "" TERM` and `exec sleep`; the elapsed time shows the grace ran; the hook's pid is gone).
  - Retry pause ignores the deadline: no code fix was needed (`out_of_time` already breaks before the pause). Test
    `test_a_retry_is_not_taken_when_its_pause_would_pass_the_deadline` (the first publish answers 503 after 1.8 s of a
    2 s budget; exactly one publish). Killed.
  - Extra coverage: `_parse_instant` failure, `_decode` fallback, `_server_error_code` for non-object and invalid-code bodies.
  - Also added: owner-only key mode checked on the open descriptor (a patched `os.fstat` reports group read; refused).
- **N7 (P3) stderr fallback.** `record` wraps the stderr write in `contextlib.suppress(OSError, ValueError)`. Test
  `test_a_closed_stderr_after_a_published_turn_does_not_reroute_it` (closed stderr, no log path; the publish succeeds,
  exit 0, no LLM call). Mutant killed.
- **Extra (WP-C accuracy).** Republish lines (success, `already_published` and `publish_failed`) carry `price` (the
  validated decimal string) and `in_stock`. These are extracted, validated values; never raw page text. Tests assert
  the fields on the success line and on a refused publish. Mutant "republish line lacks price" killed.

### Mutation probe (scratch copy, module restored byte-for-byte)

12 mutants, one per item (`S1`-`S7` the survivors; `R1`-`R5` the round-2 changes): all 12 killed.
Probe script: `scratchpad/mutate_round2.py`.

### Checks

| Check | Command | Result |
| --- | --- | --- |
| Module tests | `uv run pytest tests/test_waiter_gate.py -q -p no:cacheprovider` | 150 passed (18.9 s), up from 133 |
| Format | `uv run ruff format --check examples/waiter/gate_hook.py tests/test_waiter_gate.py` | 2 files already formatted |
| Lint | `uv run ruff check examples/waiter/gate_hook.py tests/test_waiter_gate.py` | All checks passed |
| Types | `uv run mypy examples/waiter/gate_hook.py tests/test_waiter_gate.py` (strict) | Success: no issues found in 2 source files |

The test file's mypy errors (module attributes `os`/`ssl` and a task type) were fixed in the tests, not the module.

### Notes and open items

- A crashing LLM hook (it started, then raised inside the gate's own call, which only tests can produce; a hook that
  cannot start gives 127 as before) propagates the exception: a traceback and exit 1. The waiter sees a failed hook.
- The owner check and the running-uid behaviour are exercised by moving the uid with a patched `os.getuid`, not by a second user.
- The leader trapping test relies on `exec sleep` replacing the shell so the trapped child is the recorded pid.
- The full repository suite was not re-run this round (earlier failures were all in `tests/test_waiter.py`, WP-A).

**Graph stale:** `examples/waiter/gate_hook.py` changed in this round; graphify-runner should refresh.

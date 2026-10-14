# T-226 WP-D review: gate hook (`examples/waiter/gate_hook.py`)

Reviewer: Sonnet 5.5 (code and security). Implementer: Haiku 5.5. Date: 2026-10-14.
Scope: `examples/waiter/gate_hook.py` (618 lines), `examples/waiter/GATE_HOOK.md`, `tests/test_waiter_gate.py` (67 tests). Review only: no product file was edited, nothing was committed, staged, stashed or reset.

## Verdict: APPROVE WITH FIXES

The core design is sound and matches the spec: verification turns never touch the extractor, the page client never carries the key (verified end to end), the LLM hook gets the environment without the key, no shell, regex-only handling of the page, and the republish path is integration-tested against the real app. One finding is a real correctness hazard that the documented example configuration triggers (F1, P1). Three more should be fixed before the pilot relies on the gate (F2 to F4, P2). Everything else is hardening, test gaps and documentation accuracy.

Evidence kinds used below: **run** (executed here), **static** (read the code, not executed), **in-process** (real AgentBoard app via the test harness).

## Findings, most severe first

### F1. P1 (correctness and trust): an unknown stock label becomes "out of stock", and a stuck out-of-stock is never challenged

`gate_hook.py:199`: `in_stock=_norm(raw_stock) == _norm(config.in_stock_value)`. Any text other than the in-stock value maps to `False`. `GATE_HOOK.md:36` documents this, but the documented example (`GATE_HOOK.md:97`, `--stock-regex='id="availability">([^<]+)<'`) captures arbitrary text, so it is the unsafe configuration.

Reproduced in-process (real app, scratch copy of the tests): latest status out of stock; page now says "Only 3 left - order now". The gate published `in_stock: false` as `republish/unchanged`, exit 0, zero LLM calls.

Why the server will not catch it: `policy.goal_met_filter` returns `false` for an out-of-stock update (`policy.py:596-597`), so such a claim has `v = 0` validators (`no_validators`, DESIGN_ADDENDUM 18.3.2 step 3): no round, no verification turn, ever. In a fully gated group a restock with an unrecognised label is never detected and no goal can be met. (A tight regex such as `(In stock|Out of stock)` avoids it, since a miss goes to the LLM, but nothing forces that.)

Fix (small): make the mapping three-valued. Add `--out-of-stock-value` (required, or a documented default list); text equal to neither value is `extract_failed` (reason `stock_unknown`) and goes to the LLM. Change the `GATE_HOOK.md` example to capture a closed set, and add a test: baseline out of stock + unknown label -> LLM, no publish. WP-C's `data-in-stock="(true|false)"` is already closed, so the pilot is not affected, but the reference doc is.

### F2. P2 (security, CSO medium): operator regex on a hostile page has no time bound

`gate_hook.py:177-199` (`_group_one` -> `pattern.search(text)`), page up to 2 MiB (`:58`). `re` has no timeout and runs synchronously, so a quadratic pattern blocks the event loop: the 10 s fetch timeout (`:215`) and the SIGTERM handler (`:605`) cannot run; the LLM fallback is never reached.

Run: pattern `class="price">\s*\$?\s*([0-9,]+(?:\.[0-9]{2})?)\s*<` against `class="price">` plus N spaces: 10k = 0.37 s, 20k = 1.5 s, 40k = 6.0 s (quadratic; 2 MiB is hours). The documented example pattern is linear (0.001 s on 2 MiB). Attacker: whoever controls page text (marketplace seller fields, reviews, or an on-path attacker when `--page-url` is http). Impact: the member's turn is lost until the waiter SIGKILLs the group at lease + 15 s; repeated misses quarantine and auto-leave the member.

Fix: wrap `extract` in `signal.setitimer(ITIMER_REAL, ~2 s)` with a handler that raises, and map it to `extract_failed` (-> LLM). Verified here: SIGALRM interrupts a runaway `re.search` in 1.0 s (CPython's sre polls signals). Also add a "patterns must be linear (no adjacent or nested unbounded quantifiers)" line to `GATE_HOOK.md` Limits and a test with a hostile page.

### F3. P2 (robustness): environment problems fail closed and cost the member its turn

`gate_hook.py:354-355` (unknown or empty `AGENTBOARD_TURN_KIND` -> `GateError`), `:156-166` (malformed identity), `:434-437` (exit 64). The waiter sets `AGENTBOARD_TURN_KIND` to `""` when the entry has no turn kind (`waiter.py:524`). Exit 64 runs no model and publishes nothing, so the turn expires as a miss; repeated misses quarantine the member (DESIGN_ADDENDUM 1.3). Every other failure in this tool routes to the LLM ("the safe direction", `GATE_HOOK.md:111`); this one does not. The test `test_an_unknown_turn_kind_is_refused_with_exit_64` pins the fail-closed behaviour.

Fix: an unknown or empty turn kind, and any malformed `AGENTBOARD_*` identity on a regular turn, should go to the LLM hook (reason `bad_environment`). Keep exit 64 for argparse errors. For `no_key` / `bad_key_file` fail-closed is defensible (loud, operator-visible) but document that each turn then costs a miss. Add a last-resort `except Exception` in `Gate.run` that routes to the LLM with reason `internal_error`; today an unexpected exception is a traceback and exit 1, no model.

### F4. P2 (trust model and documentation): the "independent check" and the cost claim are overstated

Static read of `status_service.py:450-529` (`_cast_votes`), `:532-580` (`_try_inherit`), `:660-673`, `policy.py:565-588`.

1. A gate republish is an ordinary claim (`UNVERIFIED`, snapshot of validators) unless it inherits corroboration. Honesty of the reading is fine: `observed_at` is the gate's UTC clock taken before the fetch (`gate_hook.py:357`), inside the turn (`before_turn`), newer than any prior observation when clocks are sane (`not_newer`), and every check in `_check_observation` (`status_service.py:285-308`) applies unchanged. It is not laundering: the page really was fetched this turn.
2. Three paths bypass the verification-turn rule, so the rule is necessary but not sufficient for independence:
   - **Inheritance**: a gate republish equal to another user's corroborated reading with a root younger than W (7200 s) is corroborated immediately, no round, no LLM, for up to 2 h.
   - **Passive vote**: any publish by a seated validator on a regular turn is a vote on the open claim (`_cast_votes`), so a regex reading can complete a quorum with no verification turn.
   - **Correlated extractor**: if the claim and the vote both came from gates with the same regexes, the quorum shows "N accounts fetched the same page and the same regex matched", not that the regex is right. Independence of fetch (per account, which is the bot-feeding defence in the plan) is kept; independence of extraction is not.
3. `GATE_HOOK.md:11` ("about one model call per page change") ignores that the change claim then needs up to `required` LLM verification turns (about 2 to 6 at 3 to 15 users), plus one round per W even when nothing changes, and in 2-user queues about one verification turn per regular turn (DESIGN_ADDENDUM 18.3.3 S5). `GATE_HOOK.md:129-130` says the verification turns are the independent check; per point 2 they only run when no inheritance or passive vote decides first.

Fix: rewrite those two statements to say what holds ("one reading per turn, one model call to publish a change, plus the quorum's verification turns; unchanged pages inherit corroboration for up to W"), list the three paths under Limits, and have the pilot (WP-C) count corroborations decided by `inheritance` / `attestation` versus `quorum` so the claim is measured. Optional product-level mitigation (not for this WP): none is needed to ship the example.

### F5. P2 (timeouts): no lease-aware deadline

`gate_hook.py:56,215,592`. Happy path is fast (measured 0.12 s process start plus three requests). On a fetch failure the gate spends up to 10 s before the model starts, a third of a 30 s lease (the pilot lease), and the API calls have only per-operation 10 s timeouts (`httpx.Timeout(10)`), not a total. A late LLM publish is `lease_expired`.

Fix: derive the page timeout from `AGENTBOARD_LEASE_SECONDS_LEFT` (for example `min(10, max(2, left / 4))`), make it a flag, and bound the API calls with one `asyncio.timeout` of the same budget. Document the lease arithmetic.

### F6. P2 (tests): the wiring that carries the security property is untested, and one cleanup test cannot fail

Branch coverage of `gate_hook.py` with the suite: 91 % (28 statements, 10 branches missed). Missed: `run_cli` after the key load (`:591-597`, the construction of the two clients), `_supervised`/`main` signal path (`:603-609,618`), POST transport error (`:412-413`), latest transport/JSON errors (`:387-394`), `_decode` fallback, `_parse_instant` failure, `promo_description`-only baseline.

Mutation probe (27 hand-made mutants applied to a scratch copy, suite run each time): 18 killed, **9 survived**: redirects disabled (M8), 200 replay not counted as success (M12), `observed_at` taken after the fetch (M13), key file need not be regular (M17, equivalent for directories), `promo_description` ignored (M18), POST transport error counted as published (M24), latest transport error read as "no latest" (M25), negative signal code not mapped to `128 + N` (M26), **cancel does not kill the child (M27)**.

- `test_cancelling_the_gate_stops_the_llm_hook` (`tests/test_waiter_gate.py:580-588`) only asserts that cancellation returns in under 10 s; with the kill removed it still passes. Make the script write its pid and assert the process is gone.
- `test_the_page_client_never_carries_the_key` (`:619-627`) uses a client the fixture built, not the ones `run_cli` builds. I verified the real wiring by hand (a local server saw no `Authorization` or `X-AgentBoard-Agent` on the page requests, including after a 302, and both on the API request), but it should be a test: drive `run_cli` with a patched transport.
- Add: stepped clock (M13), redirect (M8), 200 replay, POST and GET transport errors, signal exit code, SIGTERM -> 143, F1, F2, F3.

What is good: the republish, change, no-latest, regex-miss, fetch-error (503, connect, slow), oversize, verification, latest-failure, platform, promo, refused-republish and unknown-kind paths run against the real app with real leases and idempotency; assertions check the published body, the key header and the log. These are not tautologies.

### F7. P3 (security, CSO low): LLM hook's descendants survive a gate-level SIGTERM

`gate_hook.py:303-310` kills only the direct child. Run: a wrapper script that starts the model as a background child; `kill -TERM <gate>` exited 143 and the child kept running. Under the waiter this is masked (the waiter starts the gate in its own session and SIGKILLs the group, `waiter.py:304-333`, and the LLM child inherits that group). `GATE_HOOK.md:66-67` says the gate "kills it" and that the waiter stops it with SIGTERM; both are inaccurate. Fix: when `os.getpgrp() == os.getpid()` ignore SIGTERM in the gate and `killpg` the group (SIGTERM, then SIGKILL after a grace), else document that the guarantee relies on the waiter. Do not give the child its own session: that would hide it from the waiter's group kill.

### F8. P3 (security, CSO low): the bearer key is sent over plain http to any host

`gate_hook.py:498-502` (`_http_url` accepts http), `:376-380`. Refuse `http://` unless the host is loopback, or add `--allow-insecure`.

### F9. P3 (security, CSO informational): key file check is stat-then-open and follows symlinks

`gate_hook.py:445-448`. Use `os.open(path, O_RDONLY | O_NOFOLLOW)` then `os.fstat(fd)` for `S_ISREG` and `& 0o077`. Exploitation needs write access to the key's directory, which already implies control of the key. Also add an owner check (`st_uid == os.getuid()`).

### F10. P3 (security, CSO informational): redirects, log permissions, decompression overshoot

- **SSRF: acceptable, stated explicitly.** `fetch_page` follows redirects to any http(s) target (`:216-218`) from the member's host. The URL is the operator's choice, the page client carries no credentials (run), the body is never echoed or logged, and the only data that can leave is group 1 after `_AMOUNT_RE` (at most 15 digits, a dot and 6 digits) inside a published price. Document it in `GATE_HOOK.md`; optionally refuse off-host redirects and https -> http downgrades.
- `record()` opens `--log` with the process umask (`:330`), while the waiter creates its log 0600 (`waiter.py:349`). The line holds queue ids and decisions only. Create it with `os.open(..., 0o600)`.
- The 2 MiB cap is enforced while streaming (`:221-224`), not after reading everything. Run: a 1 MiB gzip body that inflates to 1 GiB returned `None` and raised peak RSS by about 48 MiB, so the overshoot is one decoded chunk (about 1000 times the 16 KiB network chunk). Sending `Accept-Encoding: identity` reduces it further; optional.

### F11. P3 (publish robustness)

- One bounded retry of the POST on a transport error or 5xx, with the identical body and key, makes the outcome unambiguous (the server replays a committed request with 200, `status_service.py:268-273`). This resolves addition (5).
- Treat 409 `idempotency_key_reused` as "already published this lease" (exit 0, reason `already_published`) instead of `publish_failed`. This resolves addition (6).
- Log the HTTP status and the server's error code (validated against `[a-z_]{1,40}`) on `publish_failed`. Today `not_newer`, `not_your_turn` and a 5xx look the same, and a persistent clock problem loses every turn silently.
- The gate takes its clock from the host. The waiter already provides `AGENTBOARD_SERVER_TIME`; using the offset (or warning when |local - server| exceeds the skew) removes the NTP dependency.

### F12. P3 (documentation accuracy), `GATE_HOOK.md`

- `:116-117`: "`64,99` is read as `6499` ... would then be published" is wrong. The gate only republishes a value equal to the queue's latest status, so a mis-scaled price is `changed` on every turn (all turns go to the LLM, no saving), not published. The real hazard is the stale-element case already described at `:109-113`.
- `:30`: `AGENTBOARD_API_KEY` is a fallback only for standalone use; under the waiter the key is stripped from the hook environment (`waiter.py:511`), so `--key-file` is required there. Say so.
- Nothing says the price regex should include the currency symbol or code: a page that switches currency (geo pricing) with the same number is republished under `--currency`.
- `:150-152` "Two tests run generated scripts": there are four (`run_program` x3 and the cancel test).
- F1, F4 and F7 corrections above.

## Judgement on the six additions beyond the spec

| # | Addition | Verdict |
|---|---|---|
| 1 | Baseline must be the latest `status_update` and match our platform (`platform_mismatch`) | Keep. Safe (only extra model calls). Optional saving later: compare with the gate platform's entry in `latest_by_platform`, noting that list holds only fresh updates. |
| 2 | Baseline with a promo goes to the LLM (`promo_present`) | Keep. The republish cannot carry a promo, and a stale promo must not be carried forward either. Cost: while a promo is live, no saving. Documented. |
| 3 | `latest_failed` | Keep. Consistent with fail-to-LLM. |
| 4 | Decision `error`, exit 64 | Keep for argparse and key configuration. Change for turn kind and identity problems (F3). |
| 5 | Publish transport error reported `publish_failed` | Acceptable; add one idempotent retry (F11). |
| 6 | Same-lease retry gets 409 `idempotency_key_reused` | Correct (`_replay_if_stored` runs before the assignee check and the hash includes `observed_at`); map it to success (F11). It is rare: the lease ends at the first successful publish. |

## Specific questions

- **Decimal, currency, stock.** Decimal comparison is right (`64.9 == 64.90`; NaN compares false; invalid operations are caught). Server and gate agree on the amount shape (`money.py:195` vs `_AMOUNT_RE`), trailing zeros are accepted by `to_minor` (`money.py:253`), so `64.990` republishes fine. Currency is compared upper-case against the server's. A baseline with `price = null` is `changed`. Stock mapping: F1.
- **Platform.** REST lower-cases `platform` (`schemas.py:241-244`); the gate lower-cases `--platform` and the server stores lower case, so the comparison is exact. The charset regex is identical to the server's.
- **Idempotency key.** `gate-<membership>-<int(lease epoch)>`: at most 48 characters for UUID ids, matches `^[A-Za-z0-9._-]{1,64}$`, scoped by the server to (queue, membership, key), so no cross-member collision; a membership's leases cannot share a second. `fromisoformat` handles the waiter's `Z` suffix on 3.13.
- **Status codes.** 200 and 201 are success; everything else is failure. Exit codes are consistent and documented; an LLM hook that itself exits 1, 64 or 143 is indistinguishable from the gate's own codes (minor).
- **Subprocess.** `create_subprocess_exec(program, env=...)`, no shell, no arguments; the key is stripped by name only (a denylist: a key placed in another variable would pass; acceptable because the hook needs its own model credentials).
- **Untrusted data.** Page text reaches only the two regexes; never a command, environment variable or log line (log fields are constants plus `_ID_RE`-validated ids). Server fields from other publishers are compared, never interpolated; a hostile publisher can only push gated members to the LLM, bounded by its own turn rate.

## Commands run

| Command | Result |
|---|---|
| `uv run pytest -q tests/test_waiter_gate.py` | 67 passed in 3.08 s |
| `uv run mypy examples/waiter/gate_hook.py` | Success: no issues found in 1 source file (also clean on the test file) |
| `uv run ruff check examples/waiter/gate_hook.py tests/test_waiter_gate.py` | All checks passed |
| `uv run ruff format --check` (both files) | 2 files already formatted |
| `pytest --cov=examples.waiter.gate_hook --cov-branch` | 91 % (363 statements, 28 missed; 84 branches, 10 partial) |
| Regex timing and SIGALRM probe (scratchpad `redos.py`) | quadratic: 0.37 s / 1.5 s / 6.0 s; SIGALRM interrupt at 1.0 s |
| Gzip bomb through `fetch_page` (`bomb.py`, 1 MiB -> 1 GiB) | `None`; RSS +48 MiB |
| `python -m examples.waiter.gate_hook` against a local server | exit 0; page requests (incl. after 302) carried no credentials, API request did; log line has no page text |
| SIGTERM to the gate with a non-exec wrapper hook | exit 143; wrapper's child still running |
| In-process probe: out-of-stock baseline + "Only 3 left" page | republished `in_stock: false`, exit 0, 0 LLM calls (F1) |
| 27 mutants on a scratch copy of the module (`mutate.py`) | 18 killed, 9 survived (F6) |
| `time` of a gate start to hook exec | 0.12 s |

Scratch files live in the session scratchpad only (`.../scratchpad/{redos,bomb,srv,mutate}.py`, `mut/`, `cso_src/`).

## Skills and graphify

- **gstack `review`** (scoped to the three files; auto-fix disabled; git-state steps skipped). Ran: preamble, checklist read, critical and informational passes with the sideways sweep, an exploratory probe set (mutation testing, in-process scenarios). Not run: base-branch diff and scope-drift steps (the files are untracked), Greptile (no PR), Review Army specialist dispatch, native adversarial pass (sequential self-challenge instead), review-log persistence. The skill's proactive-suggestion prompt was left unanswered (no human to ask).
- **gstack `cso`** (static, `--code`, `--offline`): the project repo is 95.6 MiB, over the helper's 64 MiB source cap, so the run used a 3-file scratch copy (`cso_src`, outside the repo; the project's `waiter.py` and the server were not in the snapshot). Run `1791944854421-4ed0561d91745aab`: finished, completeness **partial** (no scanners, no runtime profile, challenge by sequential fallback because no independent agent was available). Five supported findings were recorded: F2 (medium), F7 and F8 (low), F9 and F10 (informational). Phases 2 to 6 and 8 (secrets history, supply chain, CI/CD, infrastructure, webhooks, skills) were out of scope for these three files; phases 7, 9, 10 and 11 were assessed.
- **graphify** (CLI, read-only; `graphify update` not run, despite the hook's prompts): `graphify query "publish_status status/latest Idempotency-Key idempotency_key_reused not_newer observed_at" --budget 2000` located `status_service.publish/_publish/latest`, `IdempotencyKeyReused`, `TestIdempotency`; `graphify query "status_service corroboration consensus verification stale_observation clock skew" --budget 2000` located `policy.py`, `rotation/consensus.py`, `test_status_trust.py`; `graphify query "me/wait your_turn turn_kind lease_expires_at is_my_turn state entry" --budget 1500` was too broad. All three truncated, so I read the source for every claim (graph used for orientation only). Graph is stale for the new module (WP-D files are not in it).

## Not verified

- The consensus behaviour in F4 is from reading the code, not from a multi-member run.
- Interface with the real waiter was checked against `waiter.py` as it stands in the working tree (parallel WP-A work, may change).
- No live retailer, no real model hook.

---

# Re-review 1 (delta after "Fix round 1")

Reviewer: Sonnet 5.5. Date: 2026-10-14. Files re-read in full: `gate_hook.py` (946 lines), `GATE_HOOK.md` (252), `tests/test_waiter_gate.py` (1644, 133 tests). Review only; no product file edited, nothing committed, staged, stashed or reset.

## Verdict: APPROVE WITH FIXES

F1 (P1) and all four P2 items are fixed and verified. What remains is P3 only: one small regression introduced by the F9 fix (a FIFO key file hangs the gate), the F7 fix not engaging under the documented `exec uv run python` wrapper, three trust and documentation overclaims, and test gaps. None blocks the WP-C pilot (`run_pilot.sh` already launches `.venv/bin/python` directly, passes `--out-of-stock-value=false`, and `report.py` already accepts the new reasons and the `warn` decision). A short fix round 2 should still close them.

Evidence kinds: **run** (executed here), **static** (code read), **in-process** (real app via the test harness).

## Verification of each fix

| Finding | Result | Evidence |
|---|---|---|
| F1 three-valued stock | **Fixed** | `_classify` (`gate_hook.py:252-266`): equal to neither label raises `stock_unknown`; `--out-of-stock-value` is required (`:817-822`) and must differ from the in-stock label (`:842-843`). In-process test with the real app: out-of-stock baseline + "Only 3 left" -> LLM, no POST. My earlier probe scenario now routes to the model. Mutants "unknown read as out of stock" and "out-of-stock label not recognised" are killed. WP-C passes `--out-of-stock-value=false` (`run_pilot.sh:180`). |
| F2 SIGALRM bound | **Fixed** | `extract` (`:269-286`): handler installed, `setitimer` armed, `finally` disarms and restores. Run end to end: a 1.5 MB hostile page with the quadratic price regex through the real CLI took 2.18 s in total and logged `llm / extract_timeout`. The loop is blocked for at most the 2 s timer, and nothing else uses SIGALRM (asyncio ignores it: no handler is registered for it). The race the implementer names is real but harmless: an alarm landing inside the `finally` before the disarm escapes as `_RegexTimeout`, which `Gate.run` turns into `internal_error` -> LLM; the timer is one-shot, so nothing fires later. |
| F3 fail-open routing | **Fixed** | `Gate.run` (`:475-484`): `_decide` runs inside `except Exception`; the LLM call is outside it, so a failing hook cannot run twice (static; see test gap T2). Unknown or empty turn kind and malformed identity -> LLM with `bad_environment`, before any fetch (`:491-496`; in-process tests). Exit 64 remains only for argparse and key errors. `CancelledError` is a `BaseException` and is not swallowed. |
| F4 open claims | **Fixed, predicate right (conservative)** | See the analysis below. A status without a `consensus` object -> `_baseline` returns `None` -> `latest_failed` -> LLM (`:339-340`; tested). In-process test: a second member seated with an `in_stock` goal, latest `pending` -> `open_claim`. |
| F5 lease-aware deadlines | **Fixed** | `page_timeout` / `api_budget` (`:207-218`), one shared deadline for `latest`, POST and retry via `asyncio.timeout_at` (`:514,550,570`); retry only while `now + 0.5 s < deadline` (`:604-608`). Arithmetic in the doc matches the code (page L/4 + extraction 2 s + API L/4). |
| F7 process group | **Fixed for a leader, not engaged under the documented wrapper** | See N2. With the gate as group leader (`.venv/bin/python`), SIGTERM -> exit 143 and the hook's background child is gone (run). |
| F9 key file | **Fixed, with one regression** | `O_NOFOLLOW`, then `fstat` on the descriptor: regular file, no group/other bits, `st_uid == getuid()`, size cap (`:674-698`); symlink, directory and mode cases tested; the owner check is untested. Regression: N1. |
| F11 publish robustness | **Fixed** | One retry on transport error or 5xx with identical body and key (`:596-609`); 200/201 success; 409 `idempotency_key_reused` -> `already_published`, exit 0; `publish_failed` carries `http_status` and a validated `server_code`; skew warning. I checked the envelope against the real server (run): the 409 body is `{"error": {"code": "idempotency_key_reused", ...}}`, which is what `_server_error_code` reads. |
| `trust_env=False` addendum | **Fixed** | API client only (`:887-892`); the page client keeps the default. Test uses real sockets for a fake proxy and AgentBoard; mutant "API client trusts env proxies" is killed. Side effect: N3. |
| F8, F10, F12 | **Fixed** | Plain http only for loopback (mutant killed); log created 0600; page asks for identity encoding; the decimal-comma claim, key-fallback and currency notes are corrected in `GATE_HOOK.md`. |

### F4: is `pending` / `debated + rechecking` the right predicate? (static read of `policy.py`, `status_service.py`)

- The API fields come from `policy.consensus_state` and `consensus_rechecking` (`policy.py:479-502`, `consensus_view` `:522-541`). `pending` = unverified, has seats, undisputed, younger than **W**. `debated` + `rechecking` = debated, not closed, undisputed, younger than **W**.
- The server's `round_continues` (`policy.py:548-562`) is bounded by **min(F, W)** and also requires seats for debated claims, so the gate's predicate is a **superset** of it, not the same predicate; the code comment ("the server's round_continues predicate") and `GATE_HOOK.md:135-136` are loose on this.
- The superset is the right one for the question the gate asks, "would my republish be a vote on this claim?". Votes are accepted while the claim is unverified/debated, not closed, undisputed and within **W** (`_cast_votes`, `status_service.py:450-529`), which is exactly what `pending` and `debated + rechecking` encode. Using `round_continues` would have let republishes through between F and W (e.g. 90 s to 2 h after a claim whose round ended undecided), where a regex vote is still accepted. Conservative, correct.
- Consequence to state in the doc: in queues where claims stay `pending` until W (typically 2 members: one validator, quorum unreachable), the latest status is always open, so the gate republishes nothing there (static; matches DESIGN_ADDENDUM 18.3.3 S5). Where nobody's goal is met (`no_validators`, e.g. out-of-stock claims) the claim is settled and the gate republishes, which is right because no vote can be cast.
- Weak spot: an unknown future `state` string is read as settled (N4).

## New problems and remaining findings (all P3)

**N1. P3 (security, CSO low): a FIFO at the key path hangs the gate.** `gate_hook.py:679`: `os.open(path, O_RDONLY | O_NOFOLLOW)` runs before the `fstat` type check, and without `O_NONBLOCK` a FIFO blocks until a writer appears (run: hung until my 4 s timeout). The first version refused non-regular files with `stat` before opening. Effect: every turn is missed until the waiter's group SIGKILL, then quarantine; no key disclosure; needs write access to the key's directory. Fix: add `os.O_NONBLOCK | os.O_CLOEXEC` to the flags (the existing `S_ISREG` test then refuses the FIFO) and a test with `os.mkfifo`.

**N2. P3 (security/docs, CSO low): the F7 leader path does not engage under the documented wrapper.** `GATE_HOOK.md:147` uses `exec uv run python -m ...`; `uv run` is the group leader and python its child, so `_group_leader()` (`:906-908`) is false (run: `leader False` under `uv run`, `True` for direct python). Run: SIGTERM to the wrapper exits 143, but the hook's background child **survives** under `uv run` and is killed under `exec .venv/bin/python`. The waiter's group SIGKILL still backstops the managed path, and WP-C's `run_pilot.sh` already uses `.venv/bin/python`. Fix: change the wrapper example to `exec .venv/bin/python -m examples.waiter.gate_hook ...` (or `exec python`), and add one sentence to "Signals and process groups" that `uv run` makes the gate a non-leader. The group-leader test (`test_sigterm_to_a_group_leader_...`) launches python directly, so it cannot see this.

**N3. P3 (informational): `trust_env=False` also drops `SSL_CERT_FILE` / `SSL_CERT_DIR`** (httpx honours them only with `trust_env`, `_config.py:108`; static). A private-CA AgentBoard then fails verification on every call, the gate reports `latest_failed`, and every turn goes to the model (silent loss of the saving). Fix: keep `trust_env=False` and pass `verify=ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE"))` when the variable is set, or document the limit.

**N4. P3 (informational): an unknown consensus state is treated as settled.** `gate_hook.py:346` marks only `pending` and `debated + rechecking` as open; a state added later falls through to "republish", while everything else in the tool fails toward the model. Fix: whitelist the settled states (`corroborated`, `rejected`, `expired`, `no_validators`, `debated` with `rechecking` false) and treat anything else as open.

**N5. P3 (documentation overclaims).**
- `GATE_HOOK.md:19-20` and `:133-136`: "a vote on a claim is never a regex vote". Only the **latest** status is checked, so an older open claim that this member is seated on can still receive a gate republish as a vote when the latest is a settled status with a different value (rare: verification turns normally come first). Say "when the latest status is open".
- The code comment at `:344` and `GATE_HOOK.md:135-136` call the predicate the server's `round_continues`; it is the vote window (analysis above).
- State that the gate saves nothing where claims stay `pending` (2-member queues).

**N6. P3 (tests).** Mutation probe on the fixed module (36 hand-made mutants on a scratch copy, whole file run each time): **29 killed, 7 survived** (first round: 18 of 27).

| Survivor | Gap |
|---|---|
| SIGALRM handler not restored | `test_extract_times_out_...` reads `previous = signal.getsignal(...)` at its start; an earlier test already leaves `_alarm` installed under this mutant, so the assertion compares the handler with itself. Install a sentinel handler first. |
| LLM hook can run twice (call moved inside the guard) | No test makes `run_llm` raise and asserts exactly one call. This is the property F3 asked for. |
| API deadline not applied to `latest` | Only the page budget has a deadline test; add one with a slow AgentBoard read. |
| key file owner not checked | Needs a second uid; at least unit-test the predicate with a patched `os.getuid`. |
| SIGTERM not ignored in the leader / grace cancel not scheduled | The leader test passes because the hook exits on SIGTERM; add a hook that traps SIGTERM and assert the gate cancels it after the grace and does not re-signal itself. |
| retry pause ignores the deadline | Add a test with a deadline shorter than the 0.5 s pause. |

Also uncovered (93 % branch coverage, 30 statements, 18 branches missed): `_parse_instant` failure, `_decode` fallback, `lease_seconds_left` edge values, `_server_error_code` non-dict bodies, and `_supervised` signal installation on platforms without it.

**N7. P3 (theoretical).** If bookkeeping after a successful POST raises (only `print` to a closed stderr when `--log` is unset), the last-resort guard routes to the LLM although the republish already happened. Wrap the stderr fallback in `suppress(OSError, ValueError)`.

## Trust model after the fixes

- Unsettled latest status: the gate now defers to the model, so a regex vote on the claim it is looking at cannot happen. This closes the main passive-vote path from F4.
- Still true, and now documented: corroboration inheritance (up to W), shared extractor across members, and the rare older-open-claim vote (N5).
- Out-of-stock readings: the gate no longer guesses; an out-of-stock republish requires the page to carry the operator's out-of-stock label.

## Commands run (this round)

| Command | Result |
|---|---|
| `uv run pytest -q tests/test_waiter_gate.py -p no:cacheprovider` | 133 passed (7.6 s; three further runs in scratch copies also green) |
| `uv run mypy examples/waiter/gate_hook.py` and `tests/test_waiter_gate.py` | Success: no issues found in 1 source file (each) |
| `uv run ruff check` (both files) / `ruff format --check` | All checks passed / 2 files already formatted |
| `pytest --cov=examples.waiter.gate_hook --cov-branch` | 93 % (538 statements, 30 missed; 138 branches, 18 partial) |
| Hostile 1.5 MB page + quadratic regex through the real CLI | `llm / extract_timeout`, 2.18 s total, exit 0 |
| `python -m examples.waiter.gate_hook` leader vs `exec uv run python` wrapper, SIGTERM | leader: exit 143, hook's child gone; uv wrapper: exit 143, child **alive** (N2) |
| `os.getpgrp() == os.getpid()` under `start_new_session` | direct python: True; `exec uv run python`: False |
| FIFO at the key path | `_read_key_file` hung (killed after 4 s) (N1) |
| Real-app probe: same Idempotency-Key, different `observed_at` | first 201, second 409 `{"error": {"code": "idempotency_key_reused", ...}}` (envelope matches `_server_error_code`) |
| 36 mutants on a scratch copy (`mutate2.py`) | 29 killed, 7 survived (N6) |
| grep of WP-C `report.py` / `run_pilot.sh` | accepts `warn` and the new reasons; wrapper uses `.venv/bin/python` and `--out-of-stock-value=false` |

Scratch files are in the session scratchpad only.

## Skills

- **gstack `review`** re-run, scoped to the three files, review-only, same skipped steps as round 1 (no base diff, Greptile, specialist dispatch or review-log persistence). Findings above are from the critical and informational passes plus the mutation and scenario probes.
- **gstack `cso`** re-run (static, `--code`, `--offline`) on a fresh 3-file scratch copy (project repo is over the 64 MiB cap), run `1791946697564-704ba4113de096f0`: finished, completeness **partial** (no scanners, no runtime profile, sequential-fallback challenge). Four supported findings: N1 (low), N2 (low), N3 (informational), N4 (informational). The SIGALRM bound, the key-file checks, the plain-http refusal and `trust_env=False` were assessed and found sound apart from those items.
- **graphify**: no new query this round; the PreToolUse hook's `graphify update` prompts were ignored (read-only rule). I read `policy.py`, `status_service.py`, `app.py` and `schemas.py` directly for the F4 and F11 checks. Graph remains stale for the changed WP-D files.

## Not verified

- Multi-member consensus behaviour (the `pending` analysis and the 2-member consequence) is from reading the code and one in-process test, not a long run.
- `AGENTBOARD_SERVER_TIME` skew warning against a real waiter was not exercised.
- No live retailer, no real model hook.

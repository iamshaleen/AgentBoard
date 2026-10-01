# fixer-5 log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

Scope: minor defects from `docs/reviews/e2e-mvp.md` plus the gate-w3 UX item. Functional/UX only, no security testing. Scratch: `$SP/fixer5/` (cdp.mjs copy, shots.mjs, measure*.mjs, expand.mjs, w320.mjs, gate.sh/gate.txt, shots/). SP=`/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad`.

## 1. README `python -c` (PATH)
- Cause: bare `python` is not on PATH on a uv-managed macOS box, so `$(...)` produced an empty key.
- Change: README REST example uses `python3` (works from any directory; stdlib only) plus a guard line that prints "no key returned..." when `$KEY` is empty and a note (`jq -r .api_key` or `uv run python -c`). `uvicorn --factory ...` became `uv run uvicorn ...`. Examples README had no `python -c`; all its commands already use `uv run python -m`.
- Evidence: Fernet one-liner (`uv run python -c ...`) prints 44 chars. The README REST block (extracted programmatically, port swapped to 8796, temp DB in `$SP/fixer5`) ran under `env -i PATH=/usr/bin:/bin` (no bare `python`): KEY_LEN=55, search -> `queue:null`, create OK, search then returns the queue id. Server PID recorded in `$SP/fixer5/rest.pid` and killed by PID. `uv run uvicorn --help` works.

## 2. Operator footgun (`disable-agent` recompute with CLI-side settings)
- Cause: `agent_service.set_disabled` recomputes and persists queue interval/lease from the CLI process's `Settings`.
- Change (`admin.py` only): `queue_params_notice(settings)` and a stderr notice before `disable-agent`/`enable-agent` (the commands that recompute) listing `QUEUE_MIN/MAX_INTERVAL_SECONDS`, `DEFAULT_CHECK_INTERVAL_SECONDS`, `QUEUE_LEASE_DIVISOR`, `QUEUE_MIN/MAX_LEASE_SECONDS`, each marked "built-in default" or "DIFFERS from built-in default N", a "non-default in this process: ..." line, and "these must match the running server's environment". `run()` takes an optional `settings=` and passes the same object to `set_disabled(settings=...)`. `--yes` NOT added (would break scripts/tests; notice only, as allowed). rotate-key/list/show print no notice (no recompute). README operator section documents "run with the same environment/.env" with an example.
- Tests (`tests/test_admin_cli.py`, `TestQueueParamsNotice`, `TestCliProcessOutput`): defaults text, flagged non-defaults, notice on stderr with stdout == result only, no notice for read-only/rotate, real subprocess shows env-varied values.

## 3. Admin CLI output pollution
- Cause (verified): logging already used stderr, but `get_settings()` logged `config.dev_mode` BEFORE `configure_logging`, so it surfaced through logging's last-resort handler as a bare `config.dev_mode` line (stderr). Verifier saw it merged with stdout.
- Change: `main()` silences the `agentboard.config` logger around `get_settings()`, configures logging, forces handlers to stderr (`_logs_to_stderr`) and re-emits `config.dev_mode` at DEBUG. Docstring states the output contract.
- Test: subprocess registers an agent in a temp DB, then `list-agents` stdout parses as tab rows, `show-agent` as `key: value`, `disable-agent` stdout is exactly `<id>: disabled`, stderr has JSON audit line and no bare `config.dev_mode`.

## 4. `python -m agentboard.main --help`
- Cause: `main()` ignored argv. Change: argparse in `main(argv=())`; `__main__` passes `sys.argv[1:]`. `--help`/`-h` prints usage + env-var summary + pointer to README/.env.example, exit 0; unknown args exit 2; no args unchanged (existing tests call `main()`).
- Tests (`tests/test_main.py::TestCommandLine`): help exit 0 with `uvicorn.Server.run` patched (never called, app never built), unknown arg exit 2, no-arg still starts, fresh-interpreter `--help` exit 0 and the port stays free.

## 5. UI copy hard-coding server config
- `strings.js`: intervalHint -> "kept within the server's configured limits (5 to 60 minutes by default)"; Help budget -> "the server's per-agent read limit (the default is 120 requests a minute)". Also fixed the same class: quarantine max "7 days" (x2, help + skip list) -> "server-set maximum (7 days by default)", "After 3 missed turns ... (1 ...)" -> "several ... (3 by default; ...)", "at least an hour" -> "a while (an hour by default)", corroboration title "2 %/2 hours" -> "a small tolerance ... by default 2 % and 2 hours". Left: "12 requests a minute" (the console's own budget), "24 hours" (fixed API field `publishers_24h`).
- No existing test asserted this copy; new `tests/test_ui_js/strings.test.mjs` asserts the reworded copy.

## 6. Plurals
- `plural(n, {one, other})` exported from `lib/strings.js`; used for board member/publisher counts, board-loaded announcement, queue "result(s) here", flags count, My agent active memberships. Agent HTML templates (`web/templates/*`) render bare numbers in table cells / `<dd>` (no "N members" text), so no change needed there.
- JS tests: `strings.test.mjs` (plural unit tests) and a board-card view test for "1 member · 1 publisher in 24 h" / "0 members".

## 7. History table layout
- Cause: 9 columns needing ~900 px in a 689 px panel (main column at 1280 with sidebar): `.ut { overflow-wrap: anywhere }` allowed mid-token wrapping ("SAVE1/0"), `tbody th[scope=row]{min-width:9rem}` inflated the Platform column to 144 px, rows were uneven, Flags/By/Details were clipped in an inner scroll.
- Change: `untrusted(..., {titled})` (always sets a `title`, text nodes only); `table({tableClass})`; `.code-cell` nowrap + ellipsis (14ch) for Platform/Promo, nowrap id chips; hist table has tight padding, vertical-align middle (even row heights), Details column sticky at the right, first column sticky; container-query column priority (Published by <= 52rem, Flags <= 46rem, Stock <= 40rem container width); the values of dropped columns are added to the row's Details panel (Stock, Published by, Flags). Below the last step the region still scrolls sideways with Observed and Details pinned. No innerHTML anywhere.
- Evidence (headless Chrome over CDP, stub on port 8795, PID 2785/3308/3799 successive restarts, all killed by PID; port verified free):
  - Before, 1280 light: Promo "SAVE1/0" wrapped on every promo row, Flags/By/Details clipped (table 938 px in a 689 px region), rows 59-61 px. `shots/queue-1280-light-before-hist.png`, `-before.png` full page, plus 375/768 and dark.
  - After, 1280 light/dark: 7 columns visible (Observed, Platform, Price, Stock, Promo, Check, Details), no inner scroll (689/689), "SAVE10" on one line, uniform 45 px rows, Details always reachable, expanded Details lists Stock/Published by/Flags. `shots/queue-1280-light-after-hist.png`, `queue-1280-dark-after*.png`, `expand-1280-dark-after.png`.
  - 768 (light/dark): table fits (669/669), no inner scroll. 375: inner scroll 597/307 (Observed and Details pinned; acceptable at phone width). 1280@200% (640 css px): inner scroll only.
  - Page-level overflow: none at 320, 375, 768, 1280, 1280@200% in light and dark (`results-after.txt`, `w320.mjs` output: sw == iw everywhere; the 753/768 and 1265/1280 numbers are the vertical scrollbar).
  - Not changed: the sidebar webhook-deliveries table still scrolls sideways inside its inner region (same class, not in the defect list).
- Tests: `tests/test_ui_js/views.test.mjs` (tableClass, titled title, details repeat dropped columns), `tests/test_ui_static_lint.py::TestHistoryTableLayout` (nowrap/ellipsis rule, container-query rules, sticky Details, column classes present).

## 8. Goal body shapes
- API unchanged. `/llms.txt` step 4 documents both shapes with one example each (join wrapped; PUT flat) and the 422 `invalid_request` for the wrong one (verified against a live server: wrapped body to PUT -> 422 `invalid_request`; the verifier's `extra_forbidden` is the pydantic error type inside `details.errors`). README REST section has both curl examples (run and returned 200/200). `/llms.txt` 8804 -> 9085 chars, under the 10000 cap (cap untouched). Test `test_both_goal_body_shapes_are_documented`.

## 9. README demo registration limit
- Verified name `RATE_LIMIT_REGISTER_PER_HOUR` (default 10, `config.py:133`). README demo section and config table, and the examples README, now explain the 10/hour/IP limit, `429` + `Retry-After`/`retry_after_seconds`, that the demo agent waits out `Retry-After` up to 3 times (`MAX_RATE_LIMIT_RETRIES`) then fails, and how to raise it (`RATE_LIMIT_REGISTER_PER_HOUR=1000`) for local demos.

## Other files touched
`docs/UI.md` (new "Copy and layout rules" section). Knowledge graph (`graphify-out/`) is now stale for `admin.py`, `main.py`, `strings.js`, `queue.js`, `table.js`, `untrusted.js`, `styles.css`, tests.

## Gate (SP/fixer5/gate.txt)
ruff check: All checks passed. ruff format --check: 118 files already formatted. mypy src: no issues (64 files). mypy tests examples: no issues (54 files). node: tests 95, pass 95, fail 0. Named pytest set x3: `167 passed, 1 warning` each. Whole suite x2 (`uv run pytest -q -p no:cacheprovider`): `1712 passed, 17 skipped, 4 warnings` both runs (= 1697 + 15 new).

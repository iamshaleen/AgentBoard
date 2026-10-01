# fixer-6 log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

Tasks: T-104 (a-d), T-106, T-110 (docs part). SP=`/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad`, scratch dir `$SP/fixer6/`.

## T-104a retry removal
- Added `TestConcurrentAdvance` (tests/test_rest_api.py, replaces `TestConcurrentAdvanceRetry`): 8 members x 2 requests each race (`asyncio.gather`, `httpx.ASGITransport`, `file_sessionmaker` temp-file DB) to lazily advance the same queue, 4 rounds (round 0: IDLE+due after a publish; rounds 1-3: ASSIGNED with expired lease); asserts every response is 2xx and `rotation_version` moves exactly +1 per round.
- Removed the retry loop (and `asyncio`, `logging`, `OperationalError`, `logger`, `_ADVANCE_ATTEMPTS`) from `api/operations.py::load_queue`.

## T-104b coverage
- Baseline with the project's config (`uv run pytest --cov=agentboard ...`): operations 62 %, queues 78 %, status 79 %, admin 83 % (1712 passed).
- FINDING (measurement, not tests): `[tool.coverage.run]` has no `concurrency = ["greenlet", "thread"]`. SQLAlchemy's async layer switches greenlets, so the code that runs after the first `await session...` in a handler is not traced: queues.py lines 105-107 (`if not result.created: ...; return result`) show as missed although tests hit them on every create. Same suite files re-measured with an out-of-tree rc (`$SP/fixer6/covrc`, `concurrency = greenlet,thread`, no repo change): operations 96 %, queues 100 %, status 100 % BEFORE any new test; the only genuinely missing lines were 5 in operations (see below) and admin `main()`/default-engine path. `pyproject.toml` is outside my edit scope, so the project's own `uv run pytest --cov` number for those three modules cannot move; recommended one-line fix for the orchestrator: add `concurrency = ["greenlet", "thread"]` to `[tool.coverage.run]`.
- Real gaps closed with functional tests (new `tests/test_api_operations_paths.py`, 9 tests; `tests/test_admin_cli.py` +7):
  - create/join with a SAFE webhook returns `whsec_` secret once, `webhook_error` null, subscription really exists; join with an UNSAFE webhook still joins, `webhook_error.code == webhook_url_not_allowed`, nothing left behind.
  - `/v1/me` webhook summary: newest delivery wins over an older failure and reports `last_attempt_at`; a never-attempted delivery falls back to `created_at`.
  - browse `q` > 200 chars -> 422 `invalid_request` naming `q`; exactly 200 accepted.
  - `load_queue(advance=False)` leaves `rotation_version` unchanged while the default advances; unknown queue -> `QueueNotFound` both ways.
  - admin: `list-agents` newest-first / `--limit` / floor of 1 / empty output; `show-agent` disabled reason+time then `enable-agent` -> active; `admin.main()` in-process (default engine from `DATABASE_URL`, tables created on first run, stdout = result only, notice + JSON audit on stderr, unknown agent exit 1 with message on stderr, missing command exit 2).
- With the out-of-tree rc after the new tests (rest_api, parity, admin_cli, operations_paths): operations 100 %, queues 100 %, status 100 %, admin 98 %.

## T-104c Help wording
- The only "about 10 % of it at most" copy was `S.signin.handlingBody` (shown on the sign-in disclosure and in Help > key handling). Now: "...it makes at most 12 requests a minute (about 10 % of the default read limit of 120 a minute)". `strings.test.mjs` asserts the new text and that the old phrase is gone.

## T-104d / T-110 README
- Known limitations now lists: unused `WEBHOOK_HOST_MAX_INFLIGHT`/`WEBHOOK_HOST_RATE_PER_MINUTE` (verified defined in config.py:121-122, read nowhere), console size (measured: JS+CSS+html+svg = 227,925 bytes, i.e. ~225 KB vs 160 KB target, no build step), and the admin CLI recompute limitation. No code changed for these.
- T-110 accuracy correction: only `disable-agent` recomputes/persists queue interval+lease (agent_service.set_disabled; `enable-agent` only clears the flags and touches no queue, although the CLI prints the same stderr notice for both). README operator section previously said both recompute; corrected to say so.

Processes: stub wrapper PID 33410, stub listener PID 33411 on 8795 (to be killed by PID).

## T-106 sidebar webhook-deliveries table
- Cause: 8 columns (~925 px) in a ~319 px sidebar region (`Delivered` badge and everything right of Event clipped, 59-61 px rows, inner scroll).
- Change: `views/queue.js` builds the table with `tableClass: 'hooks'`: always Created (date stacked over time, `<time>` with full-date `title`), State, Details; container queries (`@container hooks`, `styles.css`) add Attempts (>= 26rem), Event (>= 34rem), Last response + Next/done (>= 48rem); at <= 17rem (320 px phone) the day line is dropped and cell padding tightens. Every field (Event, Created, Attempts, Last response, Last error, Next/done, Last attempt) is in the row's Details (`deliveryDetails`, exported; text nodes / `untrusted()` only, no innerHTML). The per-row toggle logic was extracted from `historyRow` into a shared `expandRow()` (history behaviour unchanged, JS tests green). `formatLocal(..., {dateOnly: true})` added. `docs/UI.md` documents the rule.
- Verification: headless Chrome over CDP against the stub on port 8795 (deliveries scenario already existed: `scenarios.deliveries`, 12 rows), scripts `$SP/fixer6/hooks.mjs`, `expand-hooks.mjs`. `results-hooks-before.txt` vs `results-hooks-after.txt`.
  - Before: table 925 px in 252/307/669/319/541 px regions at 320/375/768/1280/1280@200 %, rows 59-61 px, State badge clipped at every width but 768+.
  - After (light and dark identical): table width == region width at all five viewports (252/252, 307/307, 669/669, 319/319, 541/541), rows 45-50 px uniform; page-level scrollWidth == innerWidth everywhere (the 753/768 and 1265/1280 are the vertical scrollbar, as in fixer-5's runs). Expanded rows: no overflow at 1280/375/320.
  - Screenshots (`$SP/fixer6/shots/`): `hooks-{320,375,768,1280,1280x2}-{light,dark}-{before,after}.png`, `hooks-expand-{1280-dark,375-light,320-dark}-after.png`. Viewed (Read as images): after = 1280 light+dark, 375 light+dark, 768 light+dark, 320 dark, 1280@200 % light, expanded 1280 dark and 320 dark; before = 1280 light, 375 dark, 768 light (the other before shots are numerically identical in `results-hooks-before.txt`, not individually viewed).
- Tests: `views.test.mjs` (deliveryDetails lists all 7 fields, hostile `<img ...>` error shown literally / no `img` node, known error label, hooks tableClass), `format.test.mjs` (dateOnly), `tests/test_ui_static_lint.py::TestDeliveriesTableLayout`.
Killed leftover Chrome tree (leader PID 34113, port 9432) from a run whose output was piped to head.

## Gate (`$SP/fixer6/gate.txt`)
ruff check: All checks passed! | ruff format --check: 119 files already formatted | mypy src: no issues (64 files) | mypy tests examples: no issues (55 files) | node: tests 98, pass 98, fail 0 | `TestConcurrentAdvance` x20: 20/20 passed | coverage (project config) 1731 passed, 17 skipped: operations 67 %, queues 78 %, status 79 %, admin 98 % (TOTAL 94.92 %) | coverage (out-of-tree rc with `concurrency = greenlet,thread`): operations 100 %, queues 100 %, status 100 %, admin 98 % | whole suite x2 `-p no:cacheprovider`: `1731 passed, 17 skipped, 4 warnings` both runs (= 1712 + 19 new: 9 operations paths, 7 admin CLI, 3 deliveries-layout lint; net 0 for the replaced retry test).
Cleanup: stub (listener + wrapper PIDs) and every Chrome tree killed by PID; 10 temp Chrome profile dirs under `$SP/fixer6/profiles/` removed by literal path; ports 8795/8796 free; no process of mine alive.
Graph note: `graphify-out/` is stale for `queue.js`, `styles.css`, `format.js`, `operations.py`, `admin.py`, tests (not edited, per CLAUDE.md).

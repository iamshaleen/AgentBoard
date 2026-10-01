# verifier-g1 log — whole-tree gate G1 (functional scope; security phase deferred)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

SP=`/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad/g1/`. Port 8781 only (g2 owns 8782). Repo read-only (root `agentboard.db` renamed for T-119 and restored: 159744 bytes, mtime 1790762179 before and after).

## Part 1 (partial, saved mid-run)
- ruff check / ruff format --check / mypy src (68) / mypy tests examples (59) / node --test (99/99): all clean (`static.txt`).
- Fresh-interpreter import of all 68 `agentboard` modules: 0 failures.
- Whole suite x3 (`-p no:cacheprovider`): 1896 passed / 17 skipped / 0 failed each; the 17 skips are all `DEFERRED security phase: BL-1` in `tests/test_rotation_simulation.py` (`suite{1,2,3}.txt`).
- Coverage run (project config): TOTAL 97.28 %, `fail_under 85` met, no module below 85 % (lowest schemas/money 86 %, rotation/tick 88 %).
- Hygiene: TODO/FIXME 0; `except ImportError` in src 0; `innerHTML` in ui/static 0; zero-byte files = the legitimate markers only; `.env.example` covers all 67 Settings fields (3 are commented-out on purpose).
- T-109 quickstart in scratch copy: `uv sync`, `cp .env.example .env`, Fernet key pasted, `PORT=8781 uv run python -m agentboard.main`, `/healthz` 200; server stopped by PID.
- T-115 validators E-1..E-4 exact messages and `min_lease <= min_interval` removal: confirmed live by instantiating Settings; admin CLI refuses missing / in-memory / non-AgentBoard DB and creates no file.
- T-119 passes with root DB renamed; root DB restored unchanged.

## Part 2 progress (saved mid-run)
- T-104: `load_queue` has no retry (only a docstring mention); no `TestConcurrentAdvanceRetry`/`_ADVANCE_ATTEMPTS` anywhere; `TestConcurrentAdvance` x20 = 20/20 runs green; coverage config has `concurrency = ["greenlet","thread"]`; project-config coverage operations 100 %, queues 100 %, status 100 %, admin 96 %; README known-limitations lines present; strings.js help copy reworded. PASS.
- T-106/T-110: `tableClass: 'hooks'`, `@container hooks` rules (styles.css:251-262), Details via `deliveryDetails` text nodes; `innerHTML|insertAdjacentHTML|outerHTML` in ui/static = 0. README operator section matches post-T-116 behaviour. PASS (visual layout not re-measured: functional gate, no browser run; fixer-6's CDP numbers are owner-reported).
- T-116 live (port 8781, temp DB `t116.db`, PIDs 53701/53702, stopped): defaults 900/300; restart with DEFAULT_CHECK_INTERVAL_SECONDS=1200 QUEUE_LEASE_DIVISOR=2 -> detail 1200/600; CLI `disable-agent` with a different env (DEFAULT=300, QUEUE_MAX_INTERVAL=600, DIVISOR=3): stored stayed 1200/600, 1 `queue_param_refresh` row, no QUEUE_ text/notice on stderr; after one tick (60 s) 3600/600 (server rule; CLI env would have given 600/200), 0 refresh rows. PASS.
- T-115 live (PIDs 53994 + restart): `/v1/me?active_only=true` worker block + `server_time` + `poll_after_seconds`=100 (= lease 300 // 3); REST == MCP `whoami` (except time-derived fields); `active_only=maybe` -> 422; left membership: excluded by active_only, `worker: null` otherwise; heartbeat row written by tick and at graceful stop; restart after ~25 s downtime extended the running lease by 35 s with assigned_at unchanged (`rotation.downtime_recovered`). PASS.

## Final (see `docs/reviews/gate-g1.md`)
- Part 1: PASS (suite x3 1896/17/0; coverage 97.28 %, no module < 85 %; static gates clean; wheel 43/43 static).
- Part 2: T-104, T-110, T-115, T-116, T-117, T-119, T-109(partial) PASS; T-106 PASS (code/docs, no browser); T-114 PASS with 8 doc errors (stale §2 validator sentence, stale line refs, "20 operations", llms.txt auth heading, README size/T-118 note); T-118 numbers recorded (N=10/50/100 fast, N=100 default, N=100 stress 197 req/s: 0 non-2xx, 0 "locked", 0 5xx), README/ADDENDUM capacity note still to be written.
- Processes: none of mine alive, 8781 free; g2 processes only (8782). Root `agentboard.db` restored unchanged.
- Deviations: none from the brief; `.coverage`/`.mypy_cache` written by tooling in the repo tree.

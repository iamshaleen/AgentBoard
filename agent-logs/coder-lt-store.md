# coder-lt-store — T-196 live-test store

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Date:** 2026-10-07 · wave LT-1 · no commit, no push

## What I built
- `examples/live_test/__init__.py`, `examples/live_test/.gitignore` (`.secrets/`, `runs/*`, `!runs/*/summary.md`).
- `examples/live_test/store/`: `__main__.py` + `cli.py` (CLI), `app.py` (Starlette app, `create_app(StoreConfig, clock=, schedule_clock=, schedule_sleep=)`), `catalog.py` (`PRODUCTS`, `PRODUCTS_BY_SLUG`, `BLURBS`), `state.py` (thread-safe state + JSONL change log), `schedule.py` (`load_schedule`, `run_schedule` with injectable clock/sleep), `pages.py` (HTML + page weight), `operator_auth.py` (loopback check, bearer token, token file).
- `tests/test_livetest_store.py` (36 tests).
- Uses only existing deps (starlette, pydantic, uvicorn). No outbound network anywhere.

## How to run
`uv run python -m examples.live_test.store --host 127.0.0.1 --port 8100 --operator-token-file PATH --change-log PATH [--schedule FILE] [--page-weight-kb N]`
- Token file: read if present, else generated (`secrets.token_urlsafe(32)`, file 0600, dir 0700 if created); read it with `cat PATH`. The token is never logged, printed or echoed (a test asserts it is absent from caplog).
- `--page-weight-kb` default 40 (a 40 KiB page, about 10k tokens); 0 = minimal page. Pages are deterministic filler (nav, description, spec table, reviews, footer) after an offer block that holds price and stock near the top.
- `--host` must be loopback (non-loopback bind is refused, exit 2).

## Behaviour notes (within the contract)
- Operator: loopback check first (403, also for `GET /operator`), then token (401 + `WWW-Authenticate: Bearer`), then slug (404), body (413 > 4 KiB, 422 invalid / empty / unknown field / non-int, ints are strict and >= 0).
- Change log: `init` line per product at start; one line per actual state change (`operator`/`schedule`). A no-op update (same price and stock) returns 200 but is NOT logged. The file is opened in append mode, so use a fresh path per run.
- JSON `updated_at` = time of the last change (init time at start).
- Extra routes (harmless): `GET /` (index), `GET /healthz`. All responses `Cache-Control: no-store`.
- Catalog values: aurora-kettle 8999 / stock 12 / target 6999; nimbus-lamp 5999 / stock 5 / target 4499.
- Schedule entries are strict ints, `at_seconds` 0..7 days, slug must be in the catalog, at least one of price/stock; replayed in a lifespan task starting at app startup.

## Results
- `uv run pytest tests/test_livetest_store.py`: 36 passed (0.24s).
- `ruff check`, `ruff format --check`, `mypy` on my files: clean (10 source files).
- Real-server smoke (uvicorn on 8123, throwaway dir): pages 200 (~41 KB), unauthenticated POST 401, authenticated POST 200, schedule applied at t+2s, change log lines as per contract, token file 0600, token absent from server log.

## Deviations from the contract
None. (No pyproject / src / root .gitignore edits.)

## Mishap
I ran `ruff format examples/live_test` once on the whole directory (reported "1 file reformatted"); the other agents' files in that directory were present at the time, so one of them (probably mine, possibly `seed.py`) may have been reformatted. Format-only; later runs were restricted to my own paths.

## graphify
- Ran `graphify query "demo_agent mock_retailer" --budget 1500` for orientation: only confirmed `examples/demo_agent/` layout (noisy, truncated; little help). Fell back to Read of `examples/demo_agent/`, `pyproject.toml`, `docs/CODING_STANDARDS.md`.
- Graph stale (new files under examples/live_test/store).

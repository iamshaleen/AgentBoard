- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# verifier-q log (gate Q: T-152, T-148, T-159, T-162, T-165, T-163)

## 2026-10-01
- Scope: independent gate; read-only on source/tests/docs; no stash/checkout/reset/restore; old tree read through a scratchpad `git worktree add` of `80d9ec2` (removed afterwards).
- Servers: port 8781 only (smoke server, then the UI stub for the consensus spot-check); PIDs in scratchpad `vq/server.pids` and `vq/stub.pids`; all killed, none left running; never bound 8000. Throwaway DB `vq/vq.sqlite`; pre-§18 DB `vq/old.sqlite` (+ `.bak-*`).
- Commands run: `uv run pytest -q` x2 (2498 passed, 19 skipped each), `node --test tests/test_ui_js/*.test.mjs` (184/184), `ruff check`, `ruff format --check`, `mypy src tests examples` (all clean); live REST/MCP smoke scripts (sign-up, login, key create/reveal/rotate, scope walk over openapi, race x8, burst, enumeration/timing, re-entry buckets, disable/enable via admin CLI, prod-config refusals, pre-§18 refusal exit 3 and `db-reset-dev --force`, scrypt spy); Playwright headless Chromium UI run against the real server and the stub.
- Result: PASS on all 8 items; defects D1 (Medium, peek-then-record race: 34 of 120 parallel wrong reveal guesses verified vs limits 10/30) and D2-D7 (Low/Info) in `docs/reviews/gate-q.md`.
- Files written: `docs/reviews/gate-q.md`, `docs/reviews/gate-q/*.png` (8 screenshots, 1.1 MB), this log. Scripts are in the scratchpad only.
- Graph: `graphify-out/` untouched; it is stale for the accounts and UI packages (a graphify-runner must refresh it).

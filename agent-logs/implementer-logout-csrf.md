# Logout CSRF implementation evidence

2026-10-29. Acting as the requested implementer from the existing numbered plan,
approved by the separate r2 review in `plan-reviewer-logout-csrf.md`.
Requested implementation model: gpt-6.1-sol; runtime model identity unverified.
No model-selectable subagent interface is exposed; no model dispatch claimed.
No new planning/review delegation or concurrent agents. Read AGENTS.md, never CLAUDE.md.
Known source targets: no graph query/write; graph stale.

Applied gstack /investigate (supplied root cause, regression before repair),
/qa-only (verification), /browse (existing isolated headless native Chromium),
and /document-release (authorized status sync only, no publication).
Auxiliary global persistence omitted; no global memory writes.

Baseline: `/private/tmp/logout-csrf-baseline.json` holds SHA256 fingerprints of
2277 repository files, excluding CLAUDE.md and env files. Existing P1/P2A/Figma
and graph edits are preserved. Only the seven approved implementation/status
files plus the new implementer log may change; independent reviewer log remains unchanged.

Disposable mock-provider server launched with authorized require_escalated:
`env -i PATH=/usr/bin:/bin:/Users/shaleen/.bun/bin PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD/src $PWD/.venv/bin/python /private/tmp/logout-csrf.qHydMb/repro.py --serve`
Owned synthetic origin: http://127.0.0.1:55116; tool session 31846.
The script was read before execution. No real provider/user DB/session used.
Browser fallback launched successfully with existing bun PATH, no installs.

Production PID 56074/session 10470 restart: **DEFERRED** until independent
finished-work review and parent ownership verification; not touched here.

## Results (incremental)

RED: `env -u COLLECTIVE_TEST_DATABASE_URL .venv/bin/python -m pytest tests_collective/test_login.py -k referrer_policy -q`
exited 1: 2 failed, 21 deselected, both actual no-referrer vs expected same-origin.
RED natural browser: gstack fallback goto /__fixture/start, snapshot -i, click @e1.
Server observed Origin null, cookie present, actual HTML form token bound, HTTP 403.
Browser navigation to /auth/me after rejection returned 200 (session preserved).
Attempted fetch-based check was blocked by existing CSP; used navigation instead.
No forbidden headers injected and no policy override query used.

GREEN focused: `.venv/bin/python -m pytest tests_collective/test_login.py tests_collective/test_csrf.py -q`
34 passed in 0.72s. Sole production diff is login_page's same-origin policy plus
why-comment; strict CSRF, callback/global no-referrer, 204 contracts unchanged.
Type check initially rejected dynamic **kwargs in the new tests; replaced with
explicit data/json keyword arguments. No production adjustment needed.

SQLite acceptance: `env -u COLLECTIVE_TEST_DATABASE_URL UV_CACHE_DIR=/private/tmp/logout-csrf-uv-cache UV_NO_SYNC=1 UV_OFFLINE=1 uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q`
356 passed, 20 PostgreSQL-only skips in 7.40s, coverage 94.71% >=90%.
Initial uv invocation failed on sandboxed global cache; private temporary cache
resolved it without installs/sync. PG-enabled full run tracked separately below.

Static checks: `.venv/bin/mypy src tests examples tests_collective` — success,
276 files; `.venv/bin/ruff check .` — all passed;
`.venv/bin/ruff format --check .` — 276 files already formatted.
Canonical CI U2 body dedented and compared byte-for-byte to
`/private/tmp/p1-u2-production.sh`, then `sh /private/tmp/p1-u2-production.sh`
exited 0. No changes to CI, guard, base/pins or lock.

GREEN natural browser: stopped only ownership-verified disposable PID 62190;
fresh mock app via `/private/tmp/logout-csrf-green.py` (read before execution),
owned session 94138, source origin http://127.0.0.1:55193, synthetic destination
http://127.0.0.1:55192. Reused planner's mock, unique temporary SQLite DB.
Same clean-env launch as above, substituting green script. No policy override.
gstack goto /__fixture/start -> snapshot -i -> click @e1:
natural exact Origin http://127.0.0.1:55193, cookie present, HTML token bound,
application/x-www-form-urlencoded, same-origin Referer present, HTTP 204.
Browser retained /login document/form after 204 (expected existing contract).
Subsequent browser goto /auth/me -> 401; goto /login + snapshot -> only
Continue with Google link, signed out. No redirect added.
Synthetic same-origin link from actual /login -> Referer exactly /login;
synthetic cross-origin link -> Referer absent. No raw cookie/token/code printed.
Browser commands use existing `/Users/shaleen/.codex/skills/gstack/browse/dist/browse`
with `PATH=/Users/shaleen/.bun/bin:/usr/bin:/bin:/opt/homebrew/bin` and
`GSTACK_STATE_DIR=/private/tmp/logout-csrf-browser-state`; no user browser/cookies.

PostgreSQL: `docker run --pull=never --detach --name logout-csrf-pg17-20261029 --label codex.task=logout-csrf-20261029 -e POSTGRES_USER=collective -e POSTGRES_PASSWORD=collective -e POSTGRES_DB=collective_test -p 127.0.0.1::5432 postgres:17`
Owned container b815c68cac06, loopback port 55180. `pg_isready -U collective`
passed; `psql -U collective -d collective_test -Atc 'show server_version'`
reported 17.11 (Debian 17.11-1.pgdg13+2). Initial image-inspect returned
“No such image” despite image-list finding the local tag; no-download run
successfully used it, with no pull/install or alternate tooling.

Full PG command: `env COLLECTIVE_TEST_DATABASE_URL=postgresql+asyncpg://collective:collective@127.0.0.1:55180/collective_test UV_CACHE_DIR=/private/tmp/logout-csrf-uv-cache UV_NO_SYNC=1 UV_OFFLINE=1 uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q`
376 passed, zero skips in 10.10s, 94.71% coverage. This runs the full canonical
PG suite plus the original coverage gate; not merely the marked PG subset.
Final regression additionally replays the revoked synthetic session cookie to
/auth/me and requires 401; clearing a client cookie alone is insufficient proof.
Final suites rerun after this test-only addition; receipts below.

Status sync: appended fresh evidence to planner log, updated logout plan opening
status and implementation receipt, and added fresh top status to Collective
PROGRESS/WORKING_MEMORY. Historical P2A evidence retained explicitly as historical.
Independent finished-work review NOT performed by this implementer.
No full saved gstack multi-review or publication gate claimed; no global skill
state writes, versions/changelog changes, dependency audit/install or publication.

Baseline verification: exactly the seven pre-existing authorized files changed;
all other 2270 baseline fingerprints match, including graph/CI/uv.lock, strict
CSRF and all other production sources, existing P1/P2A/Figma files and independent
reviewer log. The eighth authorized file is this new implementer log.

## Final handoff receipts

Final consumed source/test revision: SQLite full 356 passed / 20 PG-only skips
in 7.22s; PG-enabled full 376 passed / ZERO skips in 9.84s; both 94.71% coverage.
Same commands as above, no new dependencies. Static checks/U2 rerun after final
test edit and status sync: pass. Final fingerprint comparison: all 2270
non-target baseline files unchanged. Final tested file SHA256:

- login.py: `0addc255640ac49f04ff9c352d72d6004f2f1f7b2c2d7eb157af986392ef56ef`
- test_login.py: `19d5b5d6a02a1d2c12ec8e49c68ffa0315fcca6085a46fde3baa8185f5fd8ee4`
- test_csrf.py: `99b394005aeba041e114bfca5b5199c958d73abedd451da7f5b9690622b044d3`

Closed only the synthetic gstack tab; stopped ownership-verified disposable
probe PID 62541 after evidence. No user-browser session was accessed. Temporary
scripts/DBs and baseline manifest retained for review, with synthetic data only.
Disposable PG cleanup recorded below. Production PID 56074/session 10470 remains
untouched; restart DEFERRED to parent after independent finished-work review.
Stable implementation/evidence ready for that review. Graph stale.

Owned cleanup complete: `docker stop logout-csrf-pg17-20261029` and
`docker rm logout-csrf-pg17-20261029` succeeded; no probe listener remains on
55192/55193. No production restart or shared process termination.

## Historical independent review/restart disposition — 2026-10-29

Independent reviewer APPROVE, no required changes: `agent-logs/reviewer-logout-csrf.md`. Fresh focused34 passed in0.72s; exact final three hashes match and 2270 non-target baseline files unchanged. Full acceptance/static/U2/browser receipts above attributed, not rerun by reviewer. Earlier DEFERRED restart is now **BLOCKED**: process inspection and loopback bind denied EPERM, approval never; no signal/new process. Private env/DB hashes unchanged; read-only aggregate one active session. Current parent likewise cannot escalate. Safe capable-parent handoff recorded in reviewer log. Graph stale; no planner/plan-reviewer changes.

## Completed startup/status step 7 — parent receipts, 2026-10-29

Sole delegated status implementer; explicit gpt-6.1-sol dispatch requested, runtime independently unverified. No delegation/concurrent agents. Read AGENTS.md and all five target files in full; never accessed CLAUDE.md. Existing numbered r2 plan and separate plan-reviewer APPROVE authorize this status step; no replanning, new review, tests or coding. Applied gstack /document-release narrowly to factual status and consistency. Startup helpers, telemetry, auxiliary global persistence and publication omitted under the user's exact write scope. Known-file edits require no orientation; no graph queries/stamp writes, graph stale, no graph writes.

Parent execution evidence, not rerun by this status implementer: lsof showed port 8000 free at 2026-10-29T15:31:19Z immediately before launch; historical PID 56074 absent per parent. No signals/kills. App launched on 127.0.0.1:8000, persistent exec session 14492, uv PID 3763, app PID 3767; lsof confirmed app listener. Server left running. These receipts supersede the historical blocked/pending startup status above.

Launch scrubbed ambient COLLECTIVE_* preserving existing .env.collective; existing frozen .venv via `uv run --frozen --no-sync python -m agents_collective.main --host 127.0.0.1 --port 8000`, UV_NO_SYNC=1, UV_OFFLINE=1, PYTHONDONTWRITEBYTECODE=1. /private/tmp/collective-p2-uv absent; private mkdtemp /private/tmp/logout-startup-uv-* cache used. No explicit migrations, dependencies or key changes.

Parent smoke at 2026-10-29T15:31:36.123280+00:00 used fresh http.client, no cookies, no redirect following: /healthz 200/no-referrer/no-store/CSP; /readyz 200/no-referrer/no-store/CSP; /login 200/same-origin/no-store/CSP. Boolean-only comparisons: env fingerprint matches reviewer=true; DB fingerprint matches reviewer=true; all three reviewed source/test hashes match=true. No private contents printed. No user login/logout/browser. Existing reviewer APPROVE unchanged; prior full-test/static/U2/browser receipts remain attributed and were not rerun; no new review.

First status CLI attempt failed in sandbox with app-server EPERM and made no edits; parent reports retry with authorized escalated metadata. This implementer did not independently attest runtime identity or repeat the launch/smoke. Human must reload http://127.0.0.1:8000/login BEFORE Logout to load the new policy; 204 may retain old UI until reload; no redirect added.

Changed only docs/collective/PROGRESS.md, docs/collective/WORKING_MEMORY.md, docs/collective/PLAN_logout_csrf_fix.md, agent-logs/implementer-logout-csrf.md and agent-logs/reviewer-logout-csrf.md. Historical blocked records retained. No source/config/tests/lock/graph/branch/commit/push/dependency changes. P1 CLOSED, P2 IN PROGRESS, P2B gated.

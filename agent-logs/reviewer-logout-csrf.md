# Independent logout CSRF finished-work review

2026-10-29. VERDICT: **APPROVE**, no required changes within the approved logout scope.
Requested native fallback dispatch: `gpt-6.1-sol`; runtime independently UNVERIFIED.
Installed CLI dispatch failed immediately with app-server Operation not permitted;
this native review supplies no outside CLI coverage or model attestation. No delegation.

Applied installed gstack `/review` (two-pass checklist), `/qa-only` bounded native
functional regression, and `/document-release` factual status synchronization.
User scope overrides auxiliary startup/persistence, saved gates and publication;
no full saved gstack gate claimed. Read AGENTS.md, never CLAUDE.md. Known files
supplied; no codebase orientation/graph command needed (queries also write stamps).
Graph stale. No global memory, graph, branch, commit, push or dependency writes.

## Review and acceptance

Source inspection confirms only login_page's Referrer-Policy changes to same-origin,
with a why-comment. Global apply_security_headers uses setdefault and retains
no-referrer; callback remains unchanged. Strict exact-Origin and session-bound-token
checks precede revocation; no parsing, cookie, session, CSP/no-store or 204 contract
changed. No new SQL/race, trust boundary, shell, enum, gate relaxation or performance
finding. Tests parse the hidden HTML token, cover signed-in/out policy, callback/global
policy preservation, null/missing/foreign Origin and wrong/empty/missing token in both
encodings, rejection session preservation, actual credential replay denial after success,
and an independent surviving session. No source/test/config fixes made by this reviewer.

Fresh command: `env -u COLLECTIVE_TEST_DATABASE_URL PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests_collective/test_login.py tests_collective/test_csrf.py -q -p no:cacheprovider --basetemp=/private/tmp/logout-review-focused-20261029`.
Result: **34 passed in 0.72s**, exit 0. Existing isolation fixtures ignore private
env and deny unexpected provider traffic; no real browser/logout/session access.

Current SHA256 independently matches implementer's final consumed revision:
- src/agents_collective/auth/login.py: `0addc255640ac49f04ff9c352d72d6004f2f1f7b2c2d7eb157af986392ef56ef`
- tests_collective/test_login.py: `19d5b5d6a02a1d2c12ec8e49c68ffa0315fcca6085a46fde3baa8185f5fd8ee4`
- tests_collective/test_csrf.py: `99b394005aeba041e114bfca5b5199c958d73abedd451da7f5b9690622b044d3`

Read-only comparison to `/private/tmp/logout-csrf-baseline.json`: 2277 files;
exactly seven named implementation/status files differ, all other 2270 match,
including CI, uv.lock, graph, strict CSRF and other production sources. No excluded
env or CLAUDE.md bytes were read by this comparison. Existing P1/P2A/Figma edits preserved.

Attributed to unchanged hashes and preserved baseline, **not rerun here**:
implementer final SQLite 356 passed/20 PG-only skips; owned PostgreSQL17.11 full
376 passed/zero skips; both 94.71% >=90%; repo-wide Ruff/format/mypy and exact
canonical U2 pass. Browser evidence is attributed, not independently replayed:
natural isolated null Origin/403 before (session retained), exact Origin/204 after,
then /auth/me401 and signed-out reload; same-origin Referer present, cross-origin
Referer absent. Synthetic sessions/destinations only. Existing 204 retains document;
no redirect added. Full/live user-session coverage is not inferred from these receipts.

## Historical authorized restart disposition

Independent APPROVE recorded before any restart attempt. Restart pending safe
ownership and restart-capability verification; no signal issued.

### Historical restart outcome: BLOCKED, server not signalled

Sandbox `ps -p 56074 -o pid=,ppid=,uid=,lstart=,args=` returned
`operation not permitted`. lsof supplied no ownership proof. Independent
socket capability probe `socket.bind(('127.0.0.1', 0))` returned
`PermissionError: [Errno 1] Operation not permitted`. Approval policy is never;
no escalation, bypass, repeated attempts, signal or replacement launch. Historical
server receipt identifies PID56074/session10470 and 2026-10-29T10:22:22Z, but is
not current ownership proof. There is no new PID/session or live post-restart smoke.

Read-only private fingerprint/aggregate checks before and after this disposition:
- .env.collective SHA256 `4df76d7952ffbfed815c159ac3ead81d2a4fad26349f9ce5b5ba86463892950b` unchanged.
- agents_collective.db SHA256 `e85c35ef8e3e0f83c090958ac075c40822d1963ebd8f0460bd743c0c1d1432ee` unchanged.
- SQLite URI mode=ro/query_only read transaction: users **1**, currently active
  unrevoked/unexpired sessions **1**. No IDs, PII, keys, cookies, tokens or env
  contents selected/output. No actual login/logout or external request made.

### Exact safe capable-parent handoff (not executed here)

Run only in a parent/tool context that permits ownership inspection and loopback
binding. The current parent also reports approval-policy never, so this is a
blocked handoff, not authorization to evade sandbox limits. First inspect:

```sh
cd /Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/plugin-idea-pivot-d74050
ps -p 56074 -o pid=,ppid=,uid=,lstart=,args=
id -u
lsof -a -p 56074 -d cwd -Fn
lsof -nP -a -p 56074 -iTCP:8000 -sTCP:LISTEN
command -v uv
```

Require current UID ownership, exact worktree, exact expected module/host/port,
and original start identity matching 2026-10-29T10:22:22Z (convert ps local time).
Verify the frozen runtime resolves existing .venv, uv.lock unchanged, existing
ignored config and keys unchanged, and ability to bind loopback before stopping.
Never print process environment/private settings. Hash private env/DB without values;
read only aggregate users and active sessions using mode=ro/query_only, as above.
If any prerequisite fails, STOP without signalling. Immediately re-run ownership,
start identity and listener checks before the following **conditional** action:

```sh
kill -INT 56074
```

Wait for that exact process/listener to exit (bounded timeout, no other kills).
Only after verified exit, launch in a persistent owned exec session:

```sh
python3 - <<'PY'
import os
clean = {k: v for k, v in os.environ.items() if not k.startswith('COLLECTIVE_')}
os.execvpe('uv', ['uv', 'run', '--frozen', 'python', '-m', 'agents_collective.main', '--host', '127.0.0.1', '--port', '8000'], clean)
PY
```

Use the same working directory/config and existing runtime; no sync/install/update.
Record new exec session/PID and verify ownership/listener before smoke. No-follow,
no-cookie requests must show /healthz200, /readyz200, /login200 same-origin/no-store/CSP,
and representative global no-referrer. Callback policy is covered by unchanged
source and focused tests; do not create a real callback merely for smoke. Recheck
private env/key fingerprints and read-only active-session aggregates (account for
natural expiry); preserve the DB, never restore a stale copy. Leave new server running.
Only then reload /login in the user's browser before Logout; a retained document
after successful204 needs reload. Real user logout remains the human's action.

Factual-only status sync updated PROGRESS, WORKING_MEMORY and logout plan active
status, and appended implementer disposition; prior history retained. No planner or
plan-reviewer log modified. P1 closed/P2 in progress/P2B gated unchanged. Graph stale.

## Completed startup — parent receipts, appended by status implementer, 2026-10-29

Existing independent review verdict **APPROVE** remains unchanged; this appendix is supplied parent execution evidence, not a new review or reviewer rerun. It supersedes the historical blocked/pending startup disposition above. Parent verified lsof port 8000 free immediately before launch at 2026-10-29T15:31:19Z; historical PID 56074 absent per parent, no signals/kills. App started on 127.0.0.1:8000 in persistent exec session 14492, uv PID 3763, app PID 3767; lsof confirmed app listener. Server left running.

Parent scrubbed ambient COLLECTIVE_* while preserving existing .env.collective and used existing frozen .venv: `uv run --frozen --no-sync python -m agents_collective.main --host 127.0.0.1 --port 8000`, with UV_NO_SYNC=1, UV_OFFLINE=1, PYTHONDONTWRITEBYTECODE=1. /private/tmp/collective-p2-uv absent; private mkdtemp /private/tmp/logout-startup-uv-* cache used. No explicit migrations, dependencies or key changes.

Actual parent smoke at 2026-10-29T15:31:36.123280+00:00: fresh http.client, no cookies, no redirect following. /healthz 200/no-referrer/no-store/CSP; /readyz 200/no-referrer/no-store/CSP; /login 200/same-origin/no-store/CSP. Boolean-only comparisons: env fingerprint matches reviewer=true; DB fingerprint matches reviewer=true; all three reviewed source/test hashes match=true. No private contents printed. No user login/logout/browser; full tests, static/U2 checks and synthetic browser receipts above remain attributed, not rerun. Human must reload http://127.0.0.1:8000/login BEFORE Logout to load new policy; 204 may retain old UI until reload; no redirect added.

Status implementer explicitly requested gpt-6.1-sol dispatch, runtime independently unverified. First CLI attempt failed with sandbox app-server EPERM and no edits; parent reports authorized escalated retry metadata. Applied gstack /document-release only to factual status in the five named files; no auxiliary global state/publication, replanning, review, tests or coding. Known files; no orientation/graph queries, graph stale, no graph writes. Historical evidence retained; planner/plan-reviewer logs untouched. P1 CLOSED, P2 IN PROGRESS, P2B gated.

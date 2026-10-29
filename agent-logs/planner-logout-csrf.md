# Logout CSRF document planner log

## Role, model, and scope

Acted as delegated document planner, without spawning or delegating. Requested model: `gpt-6.1-sol`; runtime model identity is unverified, not attested. Replaced only `docs/collective/PLAN_logout_csrf_fix.md` and this log. The replacement truncates the former draft and removes its probe appendix entirely. No source/config changes, research, browsing, tests, server restart, or global memory writes were performed during this document task. Never read `CLAUDE.md`.

## Evidence provenance and root cause

All technical receipts below were supplied in the task; none were freshly reproduced by this planner. Investigator read `/investigate` and its required sections; `/browse` was attempted. Separate Astra `/plan-eng-review` is planned, not completed. No skill rereads were performed here, as instructed. Known file locations and supplied facts made graph orientation, graph stamp reads, and graph queries unnecessary. Graph queries run: none. Documentation changed: graph stale; no graph writes.

Confirmed source plus Fetch-algorithm explanation: `src/agents_collective/auth/login.py`, `login_page`, line 134 sets `Referrer-Policy: no-referrer`. A native form POST to `/logout` therefore has `Origin: null`; `security/csrf.py` `require_csrf` requires exact Origin and rejects null even with the correct bound token. Source CSP has no sandbox. Callback, session handling, and parser were not the cause in the synthetic probe. Actual historical request `req_f8a4a396b10e49a084d25e805003354b` was not directly observed. This is source/spec causation, not an empirically measured browser roundtrip.

## Synthetic receipts

`/private/tmp/logout-csrf.qHydMb/repro.py` uses an isolated app, mock provider, and temporary DB, parsing the token from actual HTML. Do not copy the script or expose secrets, cookies, codes, or raw credential values.

- Valid token with null, missing, or foreign Origin: `403 csrf_failed`; session check remains `200`.
- Exact Origin with form or JSON request: `204`; subsequent session check is `401`.
- Wrong, empty, or missing token: `403`.
- Supplied focused run: `test_login.py` plus `test_csrf.py`, 24 passed in 0.54s.
- Supplied P2A baseline: 366 passed, 0 skipped, 94.71% coverage. Not freshly verified. Acceptance remains original `>=90%` gate, not exactly 94.71%.

Exact client reproduction command supplied by investigator:

```sh
env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/plugin-idea-pivot-d74050/src /Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/plugin-idea-pivot-d74050/.venv/bin/python /private/tmp/logout-csrf.qHydMb/repro.py
```

Browser server rerun uses the same clean-environment script with `--serve`, requesting `require_escalated` at the socket boundary where that capability is available:

```sh
env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/plugin-idea-pivot-d74050/src /Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/plugin-idea-pivot-d74050/.venv/bin/python /private/tmp/logout-csrf.qHydMb/repro.py --serve
```

`require_escalated` is execution metadata, not a shell argument. This planner did not execute either command. Current runtime disallows escalation; that runtime constraint does not create a new user permission requirement or negate prior authorization.

## Browser evidence limits and retry path

Browser roundtrip has not run successfully. Supplied attempts: temporary `127.0.0.1` socket bind returned `EPERM`; requested gstack browser install lacked Playwright; alternate Chromium launch closed; fallback compiled browse failed because bun was absent from restricted PATH. These do not empirically establish browser causation. Retry socket boundary with already authorized escalation in a capable runtime. Use gstack `/browse` only, working existing bun PATH, and unique temporary browser state. Degraded install recommendation: run `/gstack-upgrade`.

Prior authorization includes isolated disposable PostgreSQL, Docker, and local servers; no fresh permission is needed. Do not touch user browser state. Capture natural browser headers and cookies without printing their sensitive values. Verify signed-out UI on page load/reload and explicitly record any retained document after `204`; preserve both form `204` and API JSON `204`.

## Handoff and constraints

Compact seven-step plan is ready for separate Astra review; approval remains pending. Implement only the route-level `no-referrer` to `same-origin` change after approval and a failing regression. Keep exact-Origin and bound-token CSRF checks intact. No callback/global policy/session/cookie/parser changes, redirect, or P2B scope.

Implementation must update exact `PROGRESS.md`, `WORKING_MEMORY.md`, relevant plan status, and agent log; those updates are already authorized, not permission blockers. After approved code and tests, restart is authorized only for verified owned PID `56074` / session `10470` / localhost `8000`, preserving keys, environment, DB, and sessions. Reverify identity before restart. No restart occurred here. Never use `pkill`.

## Implementation follow-up — 2026-10-29

The separate reviewer r2 APPROVE supersedes the earlier pending-approval status. Requested implementer model gpt-6.1-sol; runtime identity unverified, no selectable subagent dispatch claimed. Approved numbered scope implemented: login_page same-origin policy only plus explanatory comment, and regressions in test_login.py/test_csrf.py. Full evidence and commands: `agent-logs/implementer-logout-csrf.md`.

Fresh deterministic red: two header-policy failures. Focused green: 34 passed. Full SQLite: 356 passed, 20 PG-only skips, 94.71%; full disposable owned PostgreSQL 17.11: 376 passed, zero skips, 94.71% (gate >=90%). Repo-wide lint/format/types and exact canonical U2 pass. Native-browser natural form red null Origin/403 then same-session /auth/me 200; green exact Origin/204 then /auth/me 401, signed-out reload. Same-origin Referer present; cross-origin synthetic Referer absent; retained document after 204 explicitly observed. Synthetic mock provider/temp DB only; strict CSRF, callback/global no-referrer and form/JSON 204 unchanged.

Progress, work memory and logout plan status synced from fresh evidence. Independent finished-work review pending; production PID 56074/session 10470 restart DEFERRED to parent after review and ownership verification, preserving env/keys/DB/user sessions. No restart occurred. Graph stale; no graph/global-memory writes. No dependencies, branch, commit or push. Earlier planner execution limits remain historical; implementation used authorized require_escalated successfully.

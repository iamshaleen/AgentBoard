# Plan re-review: Agents Collective, Revision 2

Target: `docs/PLAN_agents_collective.md` Revision 2 (1,023 lines), planner log `agent-logs/planner-agents-collective.md`.
Previous review: `agent-logs/plan-reviewer-agents-collective-r1.md` (17 required changes).
Date 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, HEAD `9f1069e`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone; no parallel agents.
- Files changed: this log only. No code, plan, config, AGENTS.md or `graphify-out/` edits. Graph freshness unaffected.
- gstack: **`/plan-eng-review`** (preamble re-run, `SESSION_KIND: interactive`, `REPO_MODE: solo`). The routing-injection step (edit CLAUDE.md) was skipped under repo rules. Outside voice (`/codex`) was not run; the plan schedules it on P2, P3a, P3b and P8.
- graphify: none run this round. R1's query had already located the modules, and every R2 check is a known file or line or a live probe, so I went straight to Read/Grep and the live probes, as CLAUDE.md allows for known-file checks.
- Live probes (main repo `.venv`, `mcp` 2.3.0):
  - Ran `U2_CHECK` verbatim at HEAD: exit 0.
  - Scratch git repo: `git diff -- tests examples` and `git ls-files --others -- tests examples` both ignore changed and new files in `tests_collective/` and `examples_collective/`.
  - Inspected the SDK signatures of `BearerAuthBackend`, `RequireAuthMiddleware` and `AuthContextMiddleware`, plus `build_resource_metadata_url` and `ClientRegistrationOptions` fields. Read `bearer_auth.py:47-88` (the audience check).
  - Read `pyproject.toml` and `ci.yml`.
- A2A 1.0 facts come from the spec text fetched in R1: `AgentInterface{url, protocolBinding, tenant, protocolVersion}`, the tenant MUST-match rule, error codes, `TASK_STATE_*` and `ROLE_*`.

## (a) R1 items: verified

| R1 | Status | Evidence |
|---|---|---|
| 1 Import boundary | Fixed | §2/§3/P1.11: zero imports, copies with header and vectors. The subprocess probe runs with `-I`, so the root conftest's preloads cannot leak in. The cited source ranges exist (`api_keys.py` 132 lines, `buckets.py` 602, `sender._attempt_address` at 775, `logging.py` 194). |
| 2 Own redaction | Fixed | §4.13a, P1.10. The regex covers `ac_`, `aco_`, `acr_`, `acs_`, `aci_`. |
| 3 U2 check | Fixed | Probed: passes now, and new top-level trees do not match `tests`/`examples`. |
| 4 `docs/INDEX.md` | Fixed | P1.13, §14. |
| 5 `/mcp` auth chain | Fixed, with a gap | §4.8 matches the SDK signatures. See new item 2 for the gap. |
| 6 Redirect URIs | Fixed | §4.6, P2.5. `ClientRegistrationOptions` fields match (`valid_scopes`, `default_scopes`). |
| 7 Refresh race | **Not workable as written** | See new item 1. |
| 8 Agent per host | Fixed | §4.6, P2.6 tests. |
| 9 Account linking | Fixed | §4.6, P2.4 tests. |
| 10 A2A tenant | Mostly fixed | See new item 3. |
| 11-15 | Fixed | §4.3, §4.4, §4.10, §4.12, §4.14, P3a.4, P3a.7, P3a.8, P3b.2, P2.5. |
| 16 Phase order | Fixed | P5 staging → P6 `/cso` → P7 validation → P8 A2A + delta `/cso`. P9 is gated on P7 "go"; P8 is not, which keeps U1. |
| 17 Tests | Fixed | §7. |

## (b) New problems

**Verdict: REQUIRED CHANGES** (five small text fixes, then a narrow re-check of only these items).

1. **§4.6 Tokens, P2.6, `test_refresh_race.py`: the grace window cannot return "the same successor pair".** Tokens are stored only as hashes (`ac_oauth_tokens`), so the plaintext successor is gone. Fix: add `successor_enc` (Fernet with `COLLECTIVE_SECRET_ENC_KEY`), written at rotation, returned on a same-client replay within 30 s, and nulled after the window by the rotation path and a sweeper. Or state that a replay gets a fresh pair in the same family. Pick one and test it.
2. **§4.6 API keys, §4.8, P2.7, P2.9: the auth chain rejects API keys on `/mcp`.**
   - `BearerAuthBackend(resource_server_url=...)` returns None unless `AccessToken.resource` equals `{base}/mcp` (`bearer_auth.py:74-88`). `RequireAuthMiddleware` also needs the `collective` scope.
   - Fix: the verifier returns `ac_` keys as `AccessToken(resource={base}/mcp, scopes=["collective"])`. Add `ac_`-key cases (valid, revoked, disabled agent) to `test_mcp_auth.py`.
   - Also state whether `aco_` tokens, which are bound to `/mcp`, are accepted on `/v1` and `/a2a/v1`. Either drop the `oauth2` scheme from the public Agent Card in v1 (A2A agents use `ac_` keys, per U3) or allow `{base}/a2a/v1` as a resource.
3. **§4.11, P8.2, P8.4: the extended card lists only co-members' inboxes ("may write to").** An external agent then cannot `ListTasks`, `GetTask` or reply on its own inbox over A2A, which U1 requires. Fix:
   - List the caller's own inbox tenant(s) too.
   - Define per-tenant semantics: own tenant means received items; a co-member's tenant means items I sent.
   - `AgentInterface` has no description field (spec: `url`, `protocolBinding`, `tenant`, `protocolVersion`), so put display names in skills and drop the "if the schema allows" hedge.
4. **§4.12, P3b.1: `invite_accept confirm=Y` URL elicitation.** The plan says the code is "carried in the session", but the elicited URL must not contain the code. Query strings escape the `/join/[REDACTED]` path rule and land in browser history. Elicit plain `/join` (the human types the code), or mint a single-use opaque join-intent id that is moved into the session like the link token. Add a test.
5. **P1.2, P1.11: CI and test layout.**
   - `mypy ... examples_collective` exits with an error from P1, because the directory only appears in P8.7. Add it in P8.7, or create the package in P1.
   - Give `tests_collective/` an `__init__.py`.
   - Keep `_boundary_probe.py` self-contained: `-I` drops the script directory from `sys.path`.
   - State what the P1 probe exercises (`/healthz` only; OAuth and REST arrive in P2 and P3a).

**Recommended (non-blocking):**
- `ac_events` should have no foreign keys, or the purge job should take the advisory lock first. Otherwise a purge holding workspace row locks can deadlock against `commit_with_events`.
- In P8.4, confirm the a2a-sdk 1.3 client can target a chosen interface's tenant; if it cannot, add a thin helper.
- Add `docs` (with the same excludes) to `U2_CHECK`'s untracked-files half.

## (c) Binding decisions

- U1: honoured, once item 3 is fixed.
- U2: honoured. `U2_CHECK` passes; edits to shared root files (`pyproject.toml`, `uv.lock`, `ci.yml`, `.gitignore`) are additive.
- U3: honoured, once item 2 is fixed.
- U4: honoured. New package, zero imports from `agentboard`.
- AGENTS.md: untouched.
- Model roles: match CLAUDE.md.

## (d) Open questions

O1-O9 are sane, with sensible defaults.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: re-review Revision 2 | Approval needed before coding | 2 | issues_open | 16 of 17 R1 items fixed (item 7 not workable as written, see new item 1); 5 new required changes (small), 3 recommended |
| Outside Voice (`/codex`) | Optional | Scheduled on P2, P3a, P3b, P8 | 0 | skipped | n/a |
| Security (`/cso`) | Scheduled P6, P8.8 | Plan-level pass done here | 0 | pending | items 1, 2, 4 |

VERDICT: REQUIRED CHANGES. Narrow re-check of items 1-5 only, then approve.
OUTSIDE COVERAGE / CROSS-MODEL: none this run.

**UNRESOLVED DECISIONS:**
- O1 hosted sign-in providers, O6 self-host sign-in: block P2.4.
- O3 hosting provider and domain, O9 allow-listed staging before `/cso`: block P5.
- O7 privacy policy and terms owner: blocks P5.3.
- O2, O4, O5, O8 and assumptions A1-A10: defaults stand; confirm in P0.1.

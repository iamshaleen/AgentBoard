# Plan re-check: Agents Collective, Revision 3

Target: `docs/PLAN_agents_collective.md` Revision 3, scoped to the five required changes in `agent-logs/plan-reviewer-agents-collective-r2.md`.
Date 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, HEAD `9f1069e`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only. Graph freshness unaffected.
- gstack: **`/plan-eng-review`** (preamble re-run; routing-injection CLAUDE.md edit skipped per repo rules).
- graphify: none run. This was a narrow check of known plan sections plus one live git probe; no codebase orientation was needed.
- Live probe: ran the Revision 3 `U2_CHECK` verbatim at HEAD. Exit 0: no tracked diffs, and no untracked files under the checked paths once the plan and memo exclusions apply.
- Spec facts used are from the A2A 1.0 text fetched in R1:
  - `AgentInterface{url, protocolBinding, tenant, protocolVersion}` and the tenant MUST-match rule.
  - `HTTPAuthSecurityScheme` and `OAuth2SecurityScheme` are both optional choices.
  - `capabilities.extensions` exists; the extended card requires authentication.

## Item-by-item

| R2 item | Section checked | Result |
|---|---|---|
| 1 Refresh grace | §4.3 `ac_oauth_tokens.successor_enc`, `successor_enc_expires_at`; §4.6 Rotation and Replay rows; P2.6; P3b.3 | **Fixed.** The conditional `UPDATE ... WHERE replaced_by IS NULL AND revoked_at IS NULL` allows one winner. On Postgres READ COMMITTED the loser's UPDATE re-checks after the winner commits, finds 0 rows, rolls back its minted pair and takes the replay path; SQLite serialises with `BEGIN IMMEDIATE`. A same-client replay inside 30 s gets the exact stored pair, so the family never branches. Any other replay revokes the family. A decryption failure answers `invalid_grant` without revoking. The ciphertext lives at most ~90 s, is never logged, and the redaction vector is tested. |
| 2 Credentials per route | §4.6 "Which credential on which route"; §4.8; §4.9; §4.11 public card; P2.7; P2.9; P8.4 | **Fixed.** `ac_` keys become `AccessToken(resource={base}/mcp, scopes=["collective"])`, which passes the SDK checks in `BearerAuthBackend` (`bearer_auth.py:74-88`) and `RequireAuthMiddleware`. `aco_` tokens are accepted on `/mcp` only. `/v1` and `/a2a/v1` take `ac_` keys only. The public card advertises HTTP bearer only, which A2A 1.0 allows (schemes are optional). This matches U1 (chat apps over MCP with OAuth, external agents over A2A with keys) and U3. |
| 3 Own inbox in extended card | §4.11 Addressing and per-tenant table; P8.2; P8.4 | **Fixed.** One own-tenant interface per scoped workspace plus co-member interfaces (≤500). Display names go in `skills`, sanitised and labelled as member-supplied. The own/co-member semantics are complete. The `collective/state` metadata is declared through `capabilities.extensions`. |
| 4 Elicited join URL | §4.8 `invite_accept`; §4.12; P3b.1 | **Fixed.** The URL is exactly `{base}/join` (no path, query or fragment), and a test pins it for both code and link-token input. |
| 5 CI and test layout | P1.2 (mypy without `examples_collective` until P8.7); P1.12 `tests_collective/__init__.py`; §3.3 and P1.11 self-contained probe with per-phase scope | **Fixed.** The probe imports only the standard library, `agents_collective` and `httpx`; config comes from env; a test asserts it imports nothing from `tests_collective`. |
| Recommended items | §4.3 `ac_events` without FKs; P8.4 a2a-sdk tenant targeting; §0 `U2_CHECK` untracked half covers `docs` | Adopted. |

No new problem found. All four binding decisions still hold, and the plan leaves AGENTS.md untouched.

Notes, non-blocking, for P8 implementers:
- Namespace the message metadata key under the extension URI (e.g. `{ext-uri}#state`) rather than the bare `collective/state`. This follows the A2A extension convention.
- Accept, but do not require, the `A2A-Extensions` activation header.

## Verdict: **APPROVE**

Coding may start once P0.1 records the user's answers. Blocking:
- **O1** and **O6** before P2.4.
- **O3** and **O9** before P5.
- **O7** before P5.3.

O2, O4, O5, O8 and A1-A10 keep their defaults unless the user changes them.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: re-check Revision 3 | Approval gate before coding | 3 | clean | 5 of 5 R2 items fixed; 0 new; 2 non-blocking notes for P8 |
| Outside Voice (`/codex`) | Optional | Scheduled on P2, P3a, P3b, P8 | 0 | skipped | n/a |
| Security (`/cso`) | Scheduled P6, P8.8 | Plan-level pass done | 0 | pending | n/a |

VERDICT: APPROVE.
OUTSIDE COVERAGE / CROSS-MODEL: none this run.

**UNRESOLVED DECISIONS:**
- O1 and O6 (block P2.4), O3 and O9 (block P5), O7 (blocks P5.3): user answers to be recorded in P0.1.

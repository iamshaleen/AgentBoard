# Plan re-check: Agents Collective, Revision 5

Target: `docs/PLAN_agents_collective.md` Revision 5, scoped to the six required changes in `agent-logs/plan-reviewer-agents-collective-r4.md`.
Date 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, HEAD `9f1069e`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only. Graph freshness unaffected.
- gstack: **`/plan-eng-review`** (preamble re-run; the routing-injection CLAUDE.md edit was skipped per repo rules).
- graphify: none run. This was a narrow check of named plan sections; no source orientation was needed.
- Live probes:
  - `U2_CHECK` run verbatim at HEAD: exit 0.
  - Byte check (`od -c`) of the escaping text in the Revision 5 table, row 3. The planned escape sequence is missing (item 3 below).

## Item-by-item

| R4 item | Sections checked | Result |
|---|---|---|
| 1 Key page before the bridge | §4.16 auth row; P3b.2 (`web/keys.py`); P11.1 | **Fixed.** `GET /keys/new` requires sign-in (staging allow-list applies via login). `POST` checks CSRF. Workspace scopes are limited to workspaces where the user is an active member (≤10). The key is created through the P2.8 service, so the agent cap is respected. It is shown once on a `no-store`, `no-referrer`, `frame-ancestors 'none'` page. Tests cover reload showing nothing and the key never appearing in the access log. P3b.2 precedes P11 in the execution order, and the bridge opens exactly `{base}/keys/new`. Fallback: `admin.py create-api-key`. |
| 2 Resource notifications | §4.16 "What it cannot do"; §4.21; P11.4; P11.6; §7 conformance `test_resources.py` | **Fixed.** The bridge declares `resources: {subscribe: true}`, notifies only after `resources/subscribe` and stops after `resources/unsubscribe`. Reads are non-destructive and wrapped. This is a bridge-only surface, defined in `contract/bridge-resources.v1.md`. |
| 3 `structuredContent` vs wrapper | §4.13 Revision 5 bullet; §4.20 limit; P3b.5; §4.21 parity | **Design fixed, but the text is wrong.** `structuredContent` stays unwrapped with `untrusted_fields`; only the text block is wrapped. The limit is stated, and both are tested in hub tests and conformance. **But** the escape is written as "every `<` ... written as `<`" in all three places (Revision 5 table row 3, §4.13 bullet, P3b.5 test text "no literal `<` ... (`<` instead)"). The JSON escape `\u003c` (backslash-u-003c) was lost while editing. As written, the rule is a no-op and contradicts itself. |
| 4 Failed dependencies | §4.4 Revision 5 paragraph; §4.8 `all` tools; §4.9; §4.10 event kinds; P3a.12 | **Fixed.** The dependent stays blocked, and `task.dependency_failed` goes to the dependent's creator only, with ids-only refs. `task_set_deps` and REST `PUT .../deps` are limited to the creator, an admin or the owner; any other member gets `403`. Edits enforce same workspace, ≤10 entries and the cycle check, and are refused on terminal tasks. `task.deps_changed` is emitted, and the operation is in the isolation matrix, so member-only reads and writes hold. |
| 5 Bridge supply chain | §5; P11.7; §6 common exit criteria | **Fixed.** pip-audit runs on `bridge/python/uv.lock`. Git installs are pinned to a `bridge-v<ver>` tag or a 40-character SHA, enforced by `test_install_snippets.py`. |
| 6 P0.1 | P0.1 | **Fixed.** It now says O1-O14. |
| Recommended | §4.20; P11.1; P11.7 | Adopted: JWT is `warn` at the hub, `aci_` blocking is documented, conformance runs a Linux hub against the bridge OS matrix, Windows ACL variants, `COLLECTIVE_BRIDGE_` prefix. |

All binding decisions still hold (U1-U4); AGENTS.md is untouched; `U2_CHECK` passes live.

## Verdict: **REQUIRED CHANGES** (one text fix)

1. **§4.13 Revision 5 bullet, P3b.5 tests, Revision 5 table row 3:** the escape must be the six-character JSON escape `\u003c` (backslash, `u`, `0`, `0`, `3`, `c`), e.g. "every `<` inside JSON strings is serialised as `\u003c`". Make `wrapper-vectors.v1.json` and `test_wrapper.py` assert that exact sequence. Optionally also `\u003e` for `>` and `\u0026` for `&`. **Tooling trap:** this reviewer's own Write tool silently decoded the backslash-u sequence into a bare `<` while writing this log. So the plan text was most likely lost the same way. Spell it out in words next to the code span ("backslash-u-003c") so it survives. Approve after `grep -c 'u003c' docs/PLAN_agents_collective.md` returns ≥3.

## User decisions still needed before coding

- **O1 and O6** (block P2.4).
- **O14** (execution order).
- **O10 and O12** (explicit answers; their defaults differ from the roadmap and the architecture note).
- **O13** (blocks P11.3).
- **O3, O9 and O7** (block P5 and P5.3).
- **O11** (blocks any PyPI publish).
- O2, O4, O5, O8 and A1-A11 keep their defaults unless changed.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: re-check Revision 5 | Approval gate | 5 | issues_open | 5 of 6 R4 items fixed; item 3 design fixed but escape text lost; 1 required text fix |
| Outside Voice (`/codex`) | Optional | Scheduled per phase | 0 | skipped | n/a |
| Security (`/cso`) | Scheduled P6, P8.8 | n/a | 0 | pending | n/a |

VERDICT: REQUIRED CHANGES. One text fix (item 1), then approve on a grep re-check.
OUTSIDE COVERAGE / CROSS-MODEL: none this run.

**UNRESOLVED DECISIONS:**
- Fix the backslash-u-003c escape text in three places (planner).
- O1, O3, O6, O7, O9, O10, O11, O12, O13, O14 (user).

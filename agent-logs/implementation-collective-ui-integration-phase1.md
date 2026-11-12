# Implementation log: Collective UI integration, Phase 1 (asset pipeline)

- Date: 2026-11-12. Role: implementer. Model: **Sonnet 5.5 (`claude-sonnet-5-5`)**. Ran alone; no sub-agents, no parallel tasks.
- Plan: `docs/collective/PLAN_collective_ui_integration.md` rev 3, sha256 `4881b0a315ac610a297360112446d5d051de604bebc07c2814fcd8b393d7f941` (re-checked: match). Phase 1 only (steps 1.1-1.5). No Phase 2+. No commit, push, branch or PR. `AGENTS.md` not read/written. `graphify-out/` not edited; `graphify update` not run. `docs/collective/design/` not edited.
- gstack: `/verify` content run by hand (lint, format, types, targeted then full suite, wheel check, U2). Skill not invoked. graphify: no query this phase (all files named in the plan).

## User decisions recorded (from the coordinator, "Accept defaults")
D1 adopt Ledger as designed (monospace + hatch for peer text). D2 system font stacks only (no Google Fonts, no `@font-face`, no outside requests). D3 one fingerprinted same-origin stylesheet at `GET /console/_assets/{asset_name}` from package data via `importlib.resources` (`style-src 'self'` only; `default-src 'none'` kept; no `'unsafe-inline'`, nonce or `img-src`). D4 top bar + phone tab bar + Privacy entry only when the export/erasure flags are on. D5 no sign-out in nav. D6 delete popover sheets yes, `motion.js` not shipped. D7 existing copy for erasure and consent, new copy elsewhere as the plan lists. D8 keep the agents grant form for every active workspace. D9 HTML error pages, erasure status page, login error banner and Google mark out of this round. D10 consent restyle last and optional (not now). D11 join-page `role=status` fix approved (Phase 9.3). D12 visual-QA helper yes (gate F). Gate wording: mypy must show no NEW errors beyond the recorded `866d233` baseline of 16 errors in 7 files.

## Changes
- NEW `src/agents_collective/console_static/console.css` (34,991 bytes). Built by a one-off script (not kept) from `docs/collective/design/tokens.css` + `collective.css` (sources unchanged). Edits only as 1.1 lists: (a) the three named font families removed from `--font-display`, `--font-body`, `--font-mono`, fallback stacks kept as written; (b) closed list appended in a final section: `[data-result] p` (like the `.secret` value) and `[data-result] p + p`, `.page form + form`, and the alias `.nav-item, .row-item, .audit-timeline { margin: 0; }` (no visual change: lists are already reset); (c) header comment with the source file names, the combined sha256 `6fd3bb522aa79ea8e1bd94e059af527b836f64110cff304a3776b28eb97e0909` (tokens.css bytes then collective.css bytes), the individual hashes, and the date 2026-11-12. `[hidden] { display: none !important; }` kept. The file contains none of `url(`, `@import`, `@font-face`, `expression(`, `http:`, `https:` (checked by script and by a test). It is not git-ignored.
- NEW `src/agents_collective/api/console_ui.py`: `STYLESHEET_NAME` (`console.<16 hex of sha256>.css`), `STYLESHEET_HREF`, `_ASSETS`, `router`, and `console_asset` (200 with `Cache-Control: public, max-age=31536000, immutable`; any other name raises `HTTPException(404)`). Imports only stdlib and fastapi; does not import `agents_collective.app`.
- EDIT `src/agents_collective/app.py`: import and `app.include_router(console_ui_router)` after the erasure router.
- EDIT `src/agents_collective/services/audit_service.py`: `"/console/_assets/{asset_name}"` added to `HTTP_EXEMPT` next to the restore script. This is the one plan-approved `services/` edit (registry constant, no runtime effect). **Flag for the reviewer.**
- NEW `tests_collective/test_console_ui.py` (7 tests on sqlite; Postgres variants not applicable, they use `_migrated_app`/sqlite): 1.5(a) headers (200, body equals packaged bytes, `text/css; charset=utf-8`, nosniff, immutable cache, `cross-origin-resource-policy: same-origin`, CSP `default-src 'none'; frame-ancestors 'none'`); 1.5(b) R7 404 non-disclosure for `nope.css`, `console.css`, `%2e%2e` (404, `not_found`, same message as an unmatched route `/console/_nope`, name not echoed, `no-store`, never `immutable`); 1.5(c) POST gives 405; 1.5(d) forbidden constructs absent and `[hidden]` rule present; 1.5(e) name matches `^console\.[0-9a-f]{16}\.css$`.
- EDIT `tests_collective/test_app_edge.py`: `("/console/_assets/{asset_name}", ("GET",))` added to the route inventory. `test_workspace_api.py` and `test_audit_registry.py` needed no edit (the new router is not in the former's set; `HTTP_EXEMPT` satisfies the latter, and it passes).
- Not in Phase 1 (scheduled for Phase 2.9): the class-coverage test machinery. Nothing in the pages changed, so no page output changed.

## Gate 1 results
| Check | Result |
|---|---|
| `uv run ruff check .` | pass |
| `uv run ruff format --check .` | pass (425 files) |
| `uv run mypy src tests examples tests_collective` | 16 errors in 7 files (425 files checked): identical to the `866d233` baseline, no new errors; none in `console_ui.py`, `test_console_ui.py`, `test_app_edge.py` |
| Targeted: `test_console_ui.py`, `test_app_edge.py`, `test_audit_registry.py` | 53 passed, 4 skipped |
| E: `uv build --wheel` then `python3 -I -m zipfile -l ... \| grep` | wheel contains `agents_collective/console_static/console.css` (34,991 bytes) and `agents_collective/api/console_ui.py` |
| D: U2 boundary (full CI command incl. untracked-files check) | pass (rc 0); the harness did not block it |
| C: full Collective suite + coverage gate | pass: **2212 passed, 1505 skipped, 1 warning, 17m49s; coverage 91.43%** (gate 90%). Prior (Phase 0) run: 2205 passed, 1505 skipped, 91.45%. Delta +7 passed = `test_console_ui.py` |

## Deviations
None from the plan. The alias declaration `margin: 0` is my choice of a no-visual-change body for the closed alias list.

## Needs a decision
None for Phase 1. The 16 mypy errors are still the unfixed baseline (CI most likely red on them already).

## Graph
Graph stale: new `api/console_ui.py`, `console_static/console.css`, `tests_collective/test_console_ui.py`; edits to `app.py`, `audit_service.py`, `test_app_edge.py`. Only a graphify-runner agent should refresh `graphify-out/`.

## Fixes after review
Review log: `agent-logs/reviewer-collective-ui-integration-phase1.md`. Model Sonnet 5.5. Edits only to `console.css` (closed-list section) and `test_console_ui.py`.
- A. `.page form + form {...}` is now `:where(.page) form + form { margin-top: var(--sp-5); }` (zero specificity, so it no longer out-specifies the design's `.btnrow form` / `.grants form` margin rules).
- B. The alias is now `:where(.nav-item, .row-item, .audit-timeline) { margin: 0; }`, so it cannot override `.page > * + *` spacing. The three class tokens stay in the file for the class-coverage test.
- S1. Added `STYLESHEET_NAME.upper()`, `STYLESHEET_NAME + "."` and `"..%2f" + STYLESHEET_NAME` to the parametrized 404 cases. S2. New test: `console.css` names none of Bricolage Grotesque, Source Sans 3, JetBrains Mono. S3. Dropped the redundant `"immutable" not in` assertion (the `== "no-store"` check covers it).
- The stylesheet fingerprint is computed from the file at import, and the header's sha256 covers the design sources (unchanged), so no hash-dependent assertion needed updating. The new stylesheet size is 34,991 bytes plus the `:where(` wrappers.
- Re-run: ruff check and `ruff format --check` pass (425 files); mypy on `console_ui.py` and `test_console_ui.py`: no issues; `test_console_ui.py` + `test_app_edge.py`: 46 passed, 3 skipped. The full-suite numbers above predate these edits (CSS and one test file only) and were not re-run.

# Implementation log: Collective UI integration, Phase 2 hardening, D12 helper, Phase 3 (workspaces pages)

- Date: 2026-11-12. Role: implementer. Model: **Sonnet 5.5 (`claude-sonnet-5-5`)**. Ran alone; no sub-agents. The full test suite ran in the background only while I wrote this log.
- Plan: rev 3, sha256 `4881b0a315ac610a297360112446d5d051de604bebc07c2814fcd8b393d7f941` (re-checked: match). Phase 3 only; Phase 4 not started. No commit/push/branch. `AGENTS.md` not read/written; `graphify-out/` and `docs/collective/design/` not edited. Servers stopped by PID (no `pkill`).
- gstack: `/verify` run by hand; `/browse` replaced by the built-in browser pane tools (`mcp__Claude_Browser__*`) as the coordinator directed. graphify: no query (files named in the plan).

## (1) Phase 2 hardening (test-only)
- S1: in `test_page_sweep_shell_csp_and_headers`, every swept page that loads `/join/_forms.js` must have its first `role='status'` (when present) after `<main`, and every `form[data-kind]` after `<main` with a `<button` inside it. Pins hard rule 8 against chrome changes. (`/join` signed-out has no status element, so "when present".)
- S3: `test_audit_history._assert_timeline` now compares the CSP to the literal string `default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; style-src 'self'` (import of `with_styles` removed).
- S4: the sweep now also covers `/console/privacy`, `/console/privacy/erasure` (flags on, interactive session) and the task history page `…/tasks/{t}/history`.
- S2 (tab bar after `</main>`) left alone as instructed.

## (2) D12 visual-QA helper: `tests_collective/ui_preview.py`
- Not collected (no `test_` prefix), mypy-checked and ruff-clean, never run in CI. Run: `uv run python -m tests_collective.ui_preview [--port N]`. It prints its PID and URLs; stop with `kill <pid>` (never `pkill`); the scratch directory is removed on exit.
- Boots the real `create_app` on a scratch SQLite DB on a free loopback port (uvicorn, real lifespan), with the privacy flags on in dev, then seeds via the real services and JSON routes: owner Maren Okafor, admin Dev Patel, viewer Sam Rivera (interactive sessions); workspace "Lisbon offsite planning" (members, an invitation), "Reading group: distributed systems" (owner is a plain member), and a workspace whose name holds markup (`Peer <b>bold</b> & "quotes" 'tick'`); two demo agents (rows inserted directly, so shown as disconnected) with a workspace-read grant; tasks open, claimed, submitted (awaiting the owner's review), approved with feedback, and one deleted (so deleted history has an entry).
- Sign-in without Google: the helper adds `GET /__preview/signin/{owner|dev|viewer}` to its own app object only; it sets that user's console cookie and redirects to `/console/workspaces`. This route is not in the product.
- It imports a few private helpers from existing test modules (`_joined`, `_invite`, `_interactive_session`).

### Phase 2 chrome on signed-in pages (browser pane, signed in as the owner)
- 375 px: top bar is brand-only (nav hidden at phone width), sticky, 56 px; the fixed tab bar (61 px) shows Workspaces, Agents, API keys, Privacy with icons, the current item highlighted (`aria-current`), also on the task page. `main` has 64 px bottom padding; on the long task page scrolled to the end, the last element's bottom (476 px) is above the tab bar's top (539 px of a 600 px viewport): the tab bar does not cover the page end. No horizontal scroll. Keyboard Tab from the top focuses the skip link and it slides into view ("Skip to content"). 
- 1280 px: top bar shows the nav (Workspaces, Agents, API keys, Privacy) with the current item highlighted; no tab bar. Light and dark both render correctly. Zero console messages (no CSP violations) on every page visited.
- No defects found in the Phase 2 chrome.

## (3) Phase 3 changes (`src/agents_collective/api/console_workspaces.py` only)
- `_list_html` (3.1): `<h1>Your workspaces</h1>`; `legend()` when there are items; `<ul class='rows'>` of `row_link(...)` rows (`href='/console/workspaces/{id}'` kept; `peer_inline(name)`; `badge(role)` and a warn badge "Content scan flagged" when suspected); empty state with the design copy (D7: "You are not in any workspace yet", "Create one on this page, or join one with an invitation link or code."); the `rel='next'` "Next page" link unchanged, wrapped in `<div class='pager'>` and emitted only with a cursor; `<p><a href='/join'>Join a workspace</a></p>` byte-identical; layout `split` / `col` / `rail`; the create form's tags are unchanged (same `<form method='post' action='/console/api/workspaces'>`, hidden csrf input, `name` and `brief` fields with their attributes), with `class='field'` only on the two `<label>`s, `class='btn'` on the button, and `<section class='section'>` + `<div class='form--well'>` wrappers. The in-page "Your agents" link is removed (the chrome carries it).
- `workspace_page` (3.2): `crumbs(("/console/workspaces","Workspaces"), (None, peer_inline(name)))`; `<header class='title'><h1>{peer_inline(name)}</h1><div class='meta'><span>Your role</span>{badge(role)}</div></header>`; the flagged notice keeps `role='status'` and the text "Content scan flagged" (inside a warn badge); `ws_nav(id, "overview")` replaces the dot-separated nav (same hrefs); `legend()`; `<h2>Brief</h2>` plus `peer_block("Untrusted peer text · workspace brief", brief)` (D7 label); for the owner, a rail section "Delete workspace" with `sheet_trigger("del-workspace", "Delete workspace")` and one `sheet("del-workspace", "Delete this workspace?", …, _delete_form(...), "Keep workspace")` (design copy; D6). `_delete_form` is unchanged. Non-owners get no rail, no sheet, no form. Restore script and `refresh_on_restore` unchanged.
- Not done (optional design extras): field hints under the create form; the "Your agents here" rail block (the chrome has Agents).

## Tests (Phase 3)
- New `test_workspace_pages_render_peer_text_inert_and_the_delete_sheet` in `test_console_form_contract.py`: empty state; a peer name containing `<b>`, `&`, quotes renders escaped inside `.pi` on the list, breadcrumb, `<h1>` and sheet text with no raw `<b>`/`<script>` anywhere; brief escaped inside `<figure class='peer'>`; `href='/console/workspaces/{id}'` row link; role badge; legend; `ws_nav` and crumbs present, no `<ol`; one sheet with two matching `popovertarget` references and the Keep button after the form; a non-owner sees no sheet, no delete text and no form.
- The existing seven 0.4 snapshot tests (owner and non-owner workspace pages, list create form, etc.) pass UNCHANGED, as do `test_workspace_api.py`, `test_isolation_matrix.py` and the page sweep (class coverage included).

## Gate 3
| Check | Result |
|---|---|
| `uv run ruff check .` / `ruff format --check .` | pass / pass (426 files) |
| mypy `src tests examples tests_collective` | 16 errors in 7 files (426 checked), identical to the 866d233 baseline; none in any touched file (`ui_preview.py` alone: no issues) |
| Targeted: form contract, workspace api, isolation matrix, console ui | 290 passed, 260 skipped (Postgres variants) |
| C: full Collective suite + coverage gate | pass: **2236 passed, 1508 skipped, 3 warnings, 17m50s; coverage 91.52%** (gate 90%). Phase 2: 2235 passed, 1507 skipped, 1 warning. The coverage run showed 3 warnings (the summary was not kept); an immediate re-run of the full suite without coverage showed 1 warning (the known aiosqlite datetime-adapter `DeprecationWarning`) and the same 2236 passed, 1508 skipped, so the 2 extra warnings did not reproduce and are unattributed (not in any file this phase touches, as far as the focused re-runs showed) |
| D: U2 boundary (full CI command incl. untracked-files check) | pass (rc 0), not blocked |
| F: browser via the helper | list and workspace page at 375 px light, and workspace page with the delete sheet open at 375 px; list and workspace page at 1280 px light, workspace at 1280 px dark. Zero console messages. Dark at 375 px checked for the list in the Phase 2 pass (the list in dark at 375 px after Phase 3 was not re-screenshotted). |

## Observations / deviations / decisions
- Observed, not changed: inside the delete sheet the submit button "Delete workspace" is an unstyled default button, because the plan keeps `_delete_form` output unchanged (and the design's `btn btn--danger` class is not in it). Decision for Phase 4/6 (which reuse `_delete_form`): allow `class='btn btn--danger'` on that button (hard rule 1 allows classes on buttons; the 0.4 snapshots ignore classes), or leave as is. Not done now because the plan says unchanged.
- The create form's two fields are styled via `class='field'` on their `<label>`s (the design's `.field` expects label/input siblings and `class='form form--well'` on the `<form>`, which hard rule 1 forbids); the visual result matches closely (labels above bordered inputs, a well around the form).
- The deviation-free parts follow the plan. D7 copy used: legend, empty state, peer-frame label, sheet copy, "Your role" and rail note (all from the design). Field hints and the rail "Your agents here" block omitted.

## Graph
Graph stale: `api/console_workspaces.py`, new `tests_collective/ui_preview.py`, test edits. Only a graphify-runner agent should refresh `graphify-out/`.

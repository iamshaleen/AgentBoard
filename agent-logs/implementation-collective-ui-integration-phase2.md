# Implementation log: Collective UI integration, Phase 2 (shared shell, CSP, chrome)

- Date: 2026-11-12. Role: implementer. Model: **Sonnet 5.5 (`claude-sonnet-5-5`)**. Ran alone; no sub-agents. A background pytest run overlapped only with test-file writing (collection had finished).
- Plan: rev 3, sha256 `4881b0a315ac610a297360112446d5d051de604bebc07c2814fcd8b393d7f941` (re-checked: match). Phase 2 only. No Phase 3. No commit/push/branch. `AGENTS.md` not read/written. `graphify-out/` and `docs/collective/design/` not edited.
- Decisions applied (user accepted defaults): D2 system fonts (so `with_styles` adds no `font-src`), D4 top bar + phone tab bar + Privacy entry only when the export/erasure flags are on, D5 no sign-out in nav, D6 no `motion.js` (no `.grab` handle emitted), D7 default `legend()` sentence.
- gstack: `/verify` run by hand (lint, format, types, targeted tests, full suite, U2). Skill not invoked. graphify: no query (files named in the plan).

## Changes (all under `src/agents_collective/`, `tests_collective/`, `agent-logs/`)
- `api/console_ui.py` (2.1): added `with_styles`, `privacy_links`, `privacy_href`, `document`, `peer_inline`, `peer_block` (four R5 cases), `mono`, `badge`, `legend`, `crumbs`, `ws_nav`, `sheet`, `sheet_trigger`, `row_link`, `row_item`. Module docstring states the HTML-argument contract (N3). Still imports only stdlib and fastapi; settings are typed `Any` to avoid importing config. `document()` emits, in the plan's order: doctype and `lang='en'`, charset, viewport, `noindex`, `<title>{title} · Collective</title>`, the stylesheet link, `<body class='has-tabbar'>` only when `nav` is set, skip link, the chrome (brand + `<nav aria-label='Console'><ul>` of `<li class='nav-item'>` links, Privacy item only with `show_privacy`, `aria-current='page'`, then the phone `<nav class='tabbar'>` with inline SVG icons), `<main id='main' class='page'>` (`page page--narrow` when narrow), the body, one `<script src defer>` per entry. No sign-out, account label, input, option or `<ol>` in the chrome.
- `api/console_workspaces.py` (2.2): `_page(body, *, status, refresh_on_restore, title="Workspaces", nav="workspaces", show_privacy=None)` builds via `document()`; CSP = `with_styles(base + "; script-src 'self'" when refresh_on_restore)`. Deleted `_HISTORY_STYLE`, `_HISTORY_STYLE_HASH`, the `<style>` element and the now-meaningless `history` parameter (and the `b64encode`/`sha256` imports). `<ol class='audit-timeline'>` kept (covered by the alias). Restore `<script>` byte-identical. Callers `_html_list`, `workspace_page`, `_history_page` pass literals plus `show_privacy=privacy_href(request.app.state.settings)`.
- `api/console_tasks.py` (`tasks_page`, `task_page`), `api/console_agents.py` (`agents_page`, `nav="agents"`), `api/console_privacy.py` and `api/console_erasure.py` (`nav="privacy"`): pass title/nav/show_privacy. Page bodies untouched, so form markup is byte-identical.
- `api/console_members.py` (2.3): `_page(body, *, show_privacy=None)` via `document(..., nav="workspaces", scripts=("/join/_forms.js",))`; `with_styles` applied to the CSP inside `_page` only (redirect/JSON users of `_HEADERS` unchanged).
- `api/join.py` (2.4): `_page` via `document(nav=None, scripts=("/join/_forms.js",), narrow=True)`, CSP with `with_styles`. No chrome, no new hidden inputs.
- `api/console_keys.py` (2.6): `_page(body, *, status_code, show_privacy)` via `document(title="API keys", nav="keys")`, CSP with `with_styles`; `keys_page` and the form branch of `create_key` pass `show_privacy`.
- `auth/login.py` (2.7): the three bodies and the join variant use `document(nav=None, narrow=True)`; CSP is `with_styles("default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")`, i.e. `...; style-src 'self'` replaces `style-src 'none'`. Every link, form and sentence kept. Titles: "Sign in", "Join workspace", "Account".
- `app.py` (2.5): `SecurityHeadersMiddleware` computes `is_html` from the response `content-type` and applies `with_styles(...)` to both override CSP strings only for `text/html`; `/join/_forms.js` and the JSON invites API keep today's policy.
- Consent untouched (2.8). `HTTP_EXEMPT`, `console_ui` route unchanged from Phase 1.

## Tests (2.9)
- Updated `test_login.py:373-376` (new exact login CSP) and `test_audit_history.py:_assert_timeline` (no `<style`, CSP equals `with_styles(...)`; timeline and actor assertions kept; unused `b64encode`/`sha256` imports removed).
- `test_console_ui.py` (now 28 tests, +21): peer helper escaping (`<script>`, `'`, `"`, `&`), the four `peer_block` cases, the N3 escaping contract through `crumbs` and `sheet` (exactly one `&lt;script&gt;x&lt;/script&gt;&amp;`, no raw `<script>`, no `&amp;lt;`), a `'` in a crumb href becoming `&#x27;`, Keep button after `</form>` and the form keeping its single button, matching sheet/trigger ids and `'` in `sheet_id` escaped everywhere (M1), `with_styles` double application, `privacy_links`/`privacy_href` over all env and flag combinations, `document` structure and the forbidden-token list, narrow/has-tabbar/bare variants, `ws_nav`, row helpers, and the class-coverage test (hard rule 10) over every helper output (`class_tokens`, `assert_classes_in_stylesheet`).
- `test_console_form_contract.py` (existing 7 tests unchanged, +2): `test_page_sweep_shell_csp_and_headers` for `/login` (signed in, signed out, `?join=1`), `/join`, workspaces list, workspace, tasks, task, members, invites, history, deleted history, agents, keys: CSP has `style-src 'self'` once, no `unsafe-inline`, body links `STYLESHEET_HREF`, no `style=` or `<style`, exactly one `<main`, `cache-control: no-store`, expected `referrer-policy`; `/join/_forms.js` and the JSON invite-create response carry no `style-src`; class coverage over all swept pages. `test_chrome_privacy_entry_follows_the_flags`: Privacy absent with flags off, present (top bar and tab bar, `aria-current` on the privacy pages) with export or erasure on; no sign-out.
- `test_join_pages.py` untouched this phase.

## Gate 2
| Check | Result |
|---|---|
| `uv run ruff check .` | pass |
| `uv run ruff format --check .` | pass (425 files) |
| mypy `src tests examples tests_collective` | 16 errors in 7 files (425 checked), identical to the 866d233 baseline; none in any file touched this phase (no new errors) |
| Targeted (form contract, login, join, audit history, workspace api, task api, keys, agents, lifecycle, isolation matrix, erasure, app edge, privacy exports, oauth consent, messaging, task mcp) | 664 passed, 571 skipped (Postgres variants), run before the two new sweep tests were added; the form-contract module then passed alone (9 passed, 8 skipped) |
| C: full Collective suite + coverage gate | pass: **2235 passed, 1507 skipped, 1 warning, 17m54s; coverage 91.52%** (gate 90%). Phase 1 run: 2212 passed, 1505 skipped, 91.43%; delta +23 passed (21 in `test_console_ui.py`, 2 sweep tests), +2 skipped (their Postgres variants) |
| D: U2 boundary (full CI command incl. untracked-files check) | pass (rc 0), not blocked |
| F: manual | Limited to `/login` and `/join` (no approved session helper yet): started the app on a scratch sqlite DB, loaded both in the browser pane: stylesheet applied under the CSP (1 stylesheet, 232 rules, system font stacks resolved), zero console messages/CSP violations; `/join` at 375 px is styled and bare (no chrome). Signed-in pages, the tab bar at 375 px and the asset route were not checked in a browser (needs a session; covered by the page-sweep tests). Server stopped by PID. |

## Phase 0.4 snapshot tests
The seven original tests in `test_console_form_contract.py` pass unchanged (no edit to their code or expectations).

## Deviations
- The plan calls the settings-to-href helper `_privacy_href`; it is imported by other modules, so it is the public `privacy_href`.
- Removed the `history` parameter of `console_workspaces._page` (dead after the `<style>` removal); the plan does not mention it.
- The tab bar is emitted right after the top bar and before `<main>` (the plan's chrome order), whereas the design mock-ups place it after `</main>`; both are fixed-position in the stylesheet, so no visual difference is expected, not browser-verified for signed-in pages.
- `legend()`, `ws_nav`, `sheet`, `sheet_trigger`, `crumbs`, `row_*` are not used by any page yet (Phase 3+); they are unit-tested and class-covered.

## Needs a decision
None. Open items: browser check F for signed-in pages needs the D12 preview helper (a later, separate step); the 16-error mypy baseline remains.

## Graph
Graph stale: edits in `api/console_*.py`, `api/join.py`, `auth/login.py`, `app.py` and tests. Only a graphify-runner agent should refresh `graphify-out/`.

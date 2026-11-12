# Plan review: Agents Collective console UI integration

- Date: 2026-11-12. Role: plan reviewer (not the planner). Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone; no sub-agents, no parallel work.
- Target: `docs/collective/PLAN_collective_ui_integration.md` (269 lines, DRAFT), planner log `agent-logs/planning-collective-ui-integration.md`. Base `866d233`, branch `claude/project-pivot-plan-2afb77`.
- Writes: this log only. No edits to the plan, product code, tests, `docs/collective/design/`, `graphify-out/` or `AGENTS.md` (not read). No commit, push, branch or PR.

## gstack / graphify
- gstack: `/plan-eng-review` is not in the session skill list (Skill tool: "Unknown skill"). I read `~/.claude/skills/gstack/plan-eng-review/SKILL.md` and `sections/review-sections.md` and followed their structure by hand (scope, architecture, code quality, tests, performance, failure modes, decisions). Interactive steps (AskUserQuestion, telemetry, review-log command) skipped: spawned, non-interactive reviewer with a single permitted write.
- graphify: `graphify query "SecurityHeadersMiddleware HTTP_EXEMPT console_workspaces _page" --budget 1500`. It confirmed the module set (`app.py`, `console_workspaces.py`, `operations.py`, `audit_service.py`) but was truncated and mixed with AgentBoard nodes, so I verified everything with Read/Grep on `src/agents_collective/` and `tests_collective/`. Source wins. Graph not modified (the CLI touches `graphify-out/cache/last_query_stamp`, already dirty before this task).

## What I verified against source

**Design inventory (`docs/collective/design/`).** 32 files (plan says 31), 289,168 bytes. All 16 screens + index/preview/variants load Google Fonts (`fonts.googleapis.com` stylesheet + 2 preconnects), `../review.css`, `../review.js`; 16 screens carry a `data:image/svg+xml` favicon; `agents.html`, `task.html`, `workspace.html` load `../motion.js` and use `popover`. No inline `<script>` blocks and no `style=` attributes in any screen; the three `variants/*.html` do contain `<style>` blocks (not shipped, not mentioned). `tokens.css`/`collective.css` contain no `url(`, `@import`, `@font-face`, `http`. `collective.css` has `[hidden] { display: none !important; }`, `@supports selector(:popover-open)` around `.sheet[popover]`, fixed `.tabbar` with `body.has-tabbar` padding, timeline classes `.is-agent`/`.is-system`/`.is-delete`.

**Data flow (spot-checked 13 routes).** `/login` (login.py:96-160: inline bodies, no `lang`, CSP `style-src 'none'`, Referrer split by join mode), `/join` + preview (join.py), `/join/{aci_token}` (303 redirect only, not a page), `/console/workspaces` + `/{id}` (`_list_html`, `workspace_page`, `_page`), tasks list (second `workspace_get` on a query-less request, confirmed), task detail (`task_page`, `_task_forms`), history (`_history_page`, `_HISTORY_STYLE` hash), members + invites (`console_members._page` shared, `_HEADERS`), agents (`_agents_html`, two ops), keys (`list_api_keys`, raw JSON `<pre>`, `create_key` 201 page), privacy, erasure. All table rows match source.
- `run_console_operation` (operations.py:1022): opens `AuditAttempt`, `_retry_task`, records failed attempts; confirms "every extra op = audit + limiter cost".
- `SecurityHeadersMiddleware` (app.py:240-278) overwrites `Cache-Control`/`Referrer-Policy`/CSP on `/join`, `/join/*` (this includes `/join/_forms.js`), `/console/api/workspaces/*/invites*`, and `Cache-Control`/CSP on `/console/workspaces/*/invites`. Confirmed.
- `apply_security_headers` is set-if-absent; API CSP `default-src 'none'; frame-ancestors 'none'` only on non-HTML. An asset route setting its own `Cache-Control` keeps it.
- `HTTP_EXEMPT` (audit_service.py:559) and `install`/`_audit_route` (line 704-711): a route with no `CONSOLE_ENDPOINTS` name and no `HTTP_ACTIONS` entry is never wrapped, so adding the asset path to `HTTP_EXEMPT` is behaviour-neutral (only `test_audit_registry.py:30-45` needs it). No new audit or rate-limit cost from the asset route.
- `_http_exception_handler` (app.py:569): `HTTPException(404)` → `not_found`, message "Not Found", same as an unmatched route; name not echoed. Body contains a request id (see R7).
- Packaging: `pyproject.toml` hatch `packages = ["src/agentboard", "src/agents_collective"]`; I built a wheel into the scratchpad (`uv build --wheel`): `agents_collective/contract/*.json` ship, so a non-ignored `console_static/console.css` will ship. `git check-ignore` confirms the new path is not ignored. Worktree unchanged by the build.
- CI (`.github/workflows/ci.yml`): commands A-D in plan section 6 exist verbatim (ruff, format, mypy over `src tests examples tests_collective`, the two coverage runs 85/90, U2 check with `docs/collective` excluded, untracked-files test, postgres job). `docs/collective/README.md:305-306` run commands exist.
- Point 14 / D11 is real: join preview renders `<p role='status'>Content scan flagged</p>` before the live `<p role='status'></p>`; `_FORMS_JS` uses `document.querySelector('[role="status"]')`, so on submit it blanks the flagged notice and writes errors into it.
- Gaps G1-G19: all checked against payloads (`TaskDetail` has no self member id or workspace name; `AuditHistoryItem` = at/action/task_id/actor; `KeyMetadata.as_dict()` has no prefix and `expires_at` is never null; `/logout` returns 204; login comment confirms `Origin: null` concern). None invented; none needs a new fetch.

## Verdict: REQUIRED CHANGES

The plan is accurate on data flow, CSP mechanics, packaging and security rules, and the phase design is sound. It misses one test that breaks in Phase 2, several markup-sensitive assertions, an under-specified helper contract, wrong CSS class names in Phase 7, and a missing body class that breaks phone layout. All fixes are small edits to the plan.

### Required changes
1. **Section 4 test list + 2.9 + 5.2.** `tests_collective/test_join_pages.py:147` takes the first `href='…'` on the invites page as the Next link. From Phase 2 the first href is the stylesheet `<link>` (or the skip link), so the follow-up GET 404s. Fix: rewrite to `re.search(r"rel='next' href='([^']+)'", page.text)` (invites Next is `<a rel='next' href='?…'>`). Remove ":145-151 unchanged" from 5.2.
2. **Section 4, "text assertions that must keep passing".** Add these, with the constraint each one puts on markup:
   - `test_task_api.py:81`: `"Create task" not in` the viewer tasks page. Any "Create task" heading or section must stay inside the existing `state == "active" and role != "viewer"` gate; say this in 4.2.
   - `test_task_api.py:62` and `test_login.py:618`: no `<script>` literal.
   - `test_workspace_api.py:269`: `"rel='next'" not in` the last list page. No `rel='next'` anywhere else.
   - `test_lifecycle.py:47,141`: `"task.deleted" not in` a history page. No static action-code text or legend.
   - `test_audit_history.py:137`: `"<ol" not in` an empty history page. No `<ol>` in chrome, crumbs, `ws_nav` or the empty state; the `.life` strip appears only on the task page.
   - `test_join_pages.py:1022,1141`: the hidden-input set of the whole join page must stay exactly `{csrf_token, confirmation}`. No hidden inputs in chrome on join.
   - `test_join_pages.py:257,535,908,909`: no `<option value=…>` or `name='member_id'` on a members page with no transfer candidates.
3. **Hard rule 1.**
   - Add: no newline characters inside `<form>…</form>`. `test_join_pages.py:820` and `:1327` match `(.*?)</form>` without `re.DOTALL`.
   - Make the transfer-form markup mandatory, not "prefer" (5.1): `<label>New owner <select name='member_id' required>…</select></label>` and `<input type='checkbox' data-confirm required> Confirm transfer` (regexes at `:824-832`). Rule 1 currently says label inner structure may change, which contradicts these tests.
4. **Hard rule 2.** Extend the literal-name rule to `_run(…, "<literal>")`, `_mutate(…)` and `_history_page(…)` calls. `test_workspace_api.py:1129-1138` collects `args[1]` literals of those names too. Phase 7 must keep the `_history_page(request, "<literal>", …)` call shape.
5. **2.1 `peer_block` contract.** Today `task_page` treats `result is not None` (renders `<pre>`) and `tombstoned` (renders "Result text removed.") as independent conditions. Review feedback is often `None` with no tombstone, and then nothing renders. Specify:
   - text None and removed None → return `""`;
   - text present → `<pre>`;
   - removed present → append `<p class='removed'>`;
   - both present → both, which keeps today's output.

   Never call `escape(None)`. Add unit tests for all four cases.
6. **7.1 and 2.1 class names must exist in the stylesheet.**
   - Timeline: `collective.css` styles `.timeline > li` with `.is-agent`, `.is-system`, `.is-delete` (member = no class) and children `.what`, `.code`, `.when`. Use those instead of `tl-*`/`deleted`.
   - `document()` must emit `<body class='has-tabbar'>` when chrome is rendered. Otherwise the fixed `.tabbar` covers the end of every page on phones.
   - Narrow pages use `class='page page--narrow'`; skip link is `<a class='skip' href='#main'>`.
   - Add a general rule: every emitted class exists in `console.css` or is added in 1.1(b).
7. **1.5(b) 404 test.** The error envelope carries a request id, so "identical 404 body" cannot pass. Instead assert:
   - status 404 and `json()["error"]["code"] == "not_found"`;
   - the message equals that of an unmatched-route 404 (e.g. `GET /console/_nope`);
   - the requested name is absent from the body;
   - `cache-control` is `no-store` (never `immutable`).
8. **Phase ordering.** Add a decision-free **Phase 0.4**, run before Phase 2 (which rewrites every page shell):
   - (a) Form-contract snapshot tests on the untouched code. For each swept page, with existing fixtures, record per form: the opening tag, the sorted hidden inputs, each field name and its validation attributes, and the button labels/`disabled`. Compare against literal expected values. 4.4 and 6.1 then reuse these instead of "capture before editing".
   - (b) Make `test_join_pages.py:147` (R1) and `:152-153` (bare `<li>` count) markup-neutral now, so Phases 2-5 do not each touch them.
9. **G10 / D4 (if Privacy is in the chrome).** Specify the plumbing:
   - Add `document(..., show_privacy: bool = False)` and a matching kwarg on `console_workspaces._page`.
   - The value is `settings.personal_export_enabled or settings.erasure_acceptance_enabled`.
   - Name every caller that passes it. `_page` has no `request` today, and neither do the members, join or keys `_page` functions or login.

   Without this an implementer cannot build G10.
10. **Section 1 accuracy.**
   - 32 files, not 31.
   - `variants/*.html` contain `<style>` blocks (reference only).
   - `/join/{aci_token}` is a 303 redirect to `/join`, not a rendered page: fix the `screens/join.html` row.

### Optional suggestions
- S1 (2.5): the middleware override branch also applies to `/join/_forms.js` and the JSON invites API. Appending `style-src 'self'` there is harmless. Applying it only when `content-type` is `text/html` keeps those CSPs minimal.
- S2 (1.1): the design is untracked, so there is no commit. Put the sha256 of `tokens.css` + `collective.css` in the header comment.
- S3 (1.5): assert `console.css` keeps `[hidden] { display: none !important; }`. The restore script (`main.hidden`) and `<section data-result hidden>` depend on it.
- S4 (all phases): ruff `PL` is selected, so restructured `_agents_html`/`_task_forms` may hit PLR0912/0915. Prefer small private helpers over new `noqa`. The new module needs `from __future__ import annotations` (isort required import). `== "suspected"` needs `# noqa: S105` as elsewhere.
- S5 (D6): if sheets ship without `motion.js`, omit the `.grab` handle (non-functional control).
- S6 (gate F): the opt-in visual-QA helper is acceptable as a non-collected file in `tests_collective/` (no `test_` prefix), type-checked by mypy, using existing synthetic-auth fixtures, never run in CI. Record it as D12 or as reviewer-approved.
- S7 (1.5): name the fixture: reuse the `_migrated_app` pattern from `test_app_edge.py`.
- S8 (3.1, 4.2, 5.x): mirror the design row structure (`a.row > .main` + `.end`). The `.row` grid assumes those children.
- S9 (3.2): the default peer-frame label "Untrusted peer text" is new copy under D7's "source copy only" default. Either list it as an approved security label or keep today's `<h2>Brief</h2>` + `<pre>` caption.

## Security rules check
- Peer text escaped in shared helpers (`peer_inline`, `peer_block`, `badge`, meta): correct design; unit tests with `<script>`, quotes and `&` are planned. Titles are literals. `<option>` text stays escape-only.
- Form field names stay byte-for-byte (hard rule 1 + R3 + R8). No inline scripts or styles (rule 4; screens verified clean). No external requests: Google Fonts, `review.*`, favicon and `motion.js` are all dropped.
- CSP: `style-src 'self'` is sufficient for one same-origin `<link rel=stylesheet>`. Inline SVG presentation attributes and `popover`/`@view-transition` need no directive. With `X-Content-Type-Options: nosniff` (set-if-absent, so present on all responses), a same-origin non-CSS response cannot be applied as a stylesheet. Peer text cannot inject `<link>` because it is escaped. Safe.
- Asset route:
  - exact dict lookup and `{asset_name}` without `/`, so no traversal;
  - `text/css; charset=utf-8` with nosniff, CORP same-origin and the API CSP from the middleware;
  - `public, max-age=31536000, immutable` is fine for a fingerprinted, user-independent file; 404s get the `no-store` default;
  - auth-less access exposes only public CSS (same as `/join/_forms.js` today);
  - RestoreGate and HostCheck still apply;
  - not wrapped by audit, no limiter cost.
- `services/audit_service.py` edit is a registry constant with no runtime effect (verified in `install`).

## Decisions D1-D11
- All recommended defaults are safe: D2 system fonts, D3 option A, D5 no chrome sign-out, D6 no `motion.js`, D7 source copy only (especially erasure/consent), D8 keep, D9 out of scope, D10 last/optional, D11 approve the fix. D1 and D4 are product choices; either answer is safe given R6/R9.
- Not listed but non-blocking: the gate-F visual-QA helper (S6).

## Phases that may start before the user answers
- **Phase 0 only:** 0.3 baseline gate run, plus the new 0.4 (R8: form-contract snapshots and test hardening, test-only, no product change).
- Phase 1 waits for D1-D3 (D3 decides whether the route exists at all; D1/D2 set the CSS content). Phase 2 waits for D4/D5. Phases 3-9 depend on Phase 2's helpers. Phase 9.3 waits for D11. Phase 10 waits for D10.
- If the user accepts all recommended defaults in one answer, the phases then run in order 1 → 9 (10 optional), one at a time.

## Graph
No code changed by this review; graph state unchanged (stale for the new plan and logs only).

---

# Re-review 1 (plan revision 1, sha256 `6d3f591967eb1b1e9f76dd3f423c767df7180be710a162ab943a19382ca56704`, 896 lines)

- Date: 2026-11-12. Same reviewer, **Opus 5.5 (`claude-opus-5-5`)**, alone, no sub-agents. Workflow: gstack `/plan-eng-review` structure, followed by hand (not in the session skill list). graphify: no new query; the questions were exact file and line checks, so I used Read and Grep (the graph is stale for these files). Write: only this appended section.

## R1-R10 against source
- **R1. Resolved.** 0.4(b) switches `test_join_pages.py:147` to the `rel='next' href=` regex, and section 4 explains why.
- **R2. Resolved.** Section 4 lists the missed assertions and hard rule 9 turns them into markup limits; 4.2 states the "Create task" gate.
  - Nit: `test_lifecycle.py` cites the wrong lines. Line 46 is the positive `"task.deleted" in`. Line 47 is `"late-claim" not in`, not a negative `task.deleted` check. Line 141 is the negative `task.deleted` check. The meaning in the plan is still right.
- **R3. Resolved, but see N2.** The mandatory transfer and leave markup is now in hard rule 1 (`test_join_pages.py:820-832,1326-1330` verified), and the no-newline rule was added.
- **R4. Resolved.** Hard rule 2 covers `_run`, `_mutate` and `_history_page` (`test_workspace_api.py:1129-1138`).
- **R5. Resolved.** The `peer_block` four-case table matches `task_page`, where `result is not None` and `tombstoned` are independent conditions. 4.3 uses the contract.
- **R6. Resolved, but see N1.** Every class the plan names exists in `collective.css` (checked one by one with grep): `.is-agent/.is-system/.is-delete`, `.what/.code/.when`, `body.has-tabbar`, `.page--narrow`, `.skip`, `.row > .main/.end`, `.badge--warn/--outline`, `.banner--warn`, `.life--ended`, `.col`, `.rail`, `.meta`, `.title`, `.section`, `.removed`, `.peer-input`. `.nav-item` and `.row-item` do not exist in the design CSS; they are added through the closed list in 1.1(b). Hard rule 10 and its coverage test were added.
- **R7. Resolved.** 1.5(b) asserts the error code, message parity with an unmatched-route 404, that the name is absent, and `no-store`.
- **R8. Resolved, but see N4.** Phase 0.4 is decision-free and test-only. 4.4, 5.1, 6.1 and 9.2 reuse it.
- **R9. Resolved.**
  - `privacy_links(settings)` mirrors `privacy_service.require_enabled` (line 45-47) and `erasure_service.require_enabled` (line 76-78): `flag and env == "dev"`.
  - `show_privacy` is threaded through `document()`, `console_workspaces._page`, `console_members._page` and `console_keys._page`.
  - Every `_page` caller found by grep is named. All of them have `request`.
- **R10. Resolved.** 32 files, the variants contain `<style>`, `/join/{aci_token}` is a 303, and section 2 has its own row for it.

## S1-S9
- S1 (`style-src` only on `text/html` in the middleware, plus a test that `/join/_forms.js` and the JSON invites API carry none): correct. The response `content-type` is available on the `http.response.start` message.
- S2, S3 (exact string `[hidden] { display: none !important; }` matches `collective.css:38`), S4 and S5: fine.
- S6: became D12. S7: `_migrated_app`/`_client` exist at `test_app_edge.py:40,52`. S8 and S9: fine.
- No new security problem from any of them.

## New issues found in revision 1

**N1. Legacy class versus the Phase 2 class-coverage test.**
- 2.2 keeps `<ol class='audit-timeline'>` until Phase 7.
- The 2.9 class-coverage test sweeps `…/history` from Phase 2 onward.
- `.audit-timeline` is not in the design CSS, and it is not in the closed 1.1(b) list.

So Gate 2 fails. Fix: add `.audit-timeline` to the 1.1(b) alias list ("alias, no visual change; removed in Phase 7 with the `_assert_timeline` rewrite"). Alternatively, rename it to `timeline` in 2.2 and update `test_audit_history.py:23` there.

**N2. The no-newline rule conflicts with user-supplied textarea content.**
- `members_page` pre-fills `<textarea name='note'>` with `html.escape(own_note)`.
- The note is a `StrictStr` (`schemas.py:108-112`), so it can contain newlines.
- Hard rule 1 and the 0.4 "no newlines inside any form" assertion could therefore push an implementer to strip newlines from the note. That would be a data change.

Fix: limit the rule to markup the code emits. State that peer and user values are never altered to satisfy it, and make the 0.4 assertion mask textarea contents (or use fixtures whose notes have no newlines, with that exemption stated).

**N3. The escaping contract for `crumbs(*parts)` and `sheet(sheet_id, heading_html, body_html, form_html)` is not defined.**
- 3.2 passes `peer_inline(name)`, which is HTML, into `crumbs`.
- If `crumbs` escapes, the name is double-escaped. If it does not, a caller passing a raw name produces an XSS hole.

Fix: define `crumbs(*items: tuple[str | None, str])` as `(href or None for the current item, label_html)`:
- `href` is escaped with `quote=True`;
- `label_html` must be a string literal or helper output (`peer_inline`, `badge`), and the docstring says so;
- `sheet`'s `*_html` arguments get the same rule;
- add a unit test passing a `<script>` peer name through `peer_inline` into `crumbs`.

**N4. The 0.4 snapshot does not prove the byte format that hard rule 1 promises.**
- Rule 1 promises `<input type='hidden' name='…' value='…'>`: single quotes, attributes in order type, name, value.
- 0.4 parses with `html.parser` into attribute tuples, which normalizes quoting and attribute order.

Fix: for every `<input>`, `<select>`, `<textarea>` and `<option>` start tag inside a form, record the raw `get_starttag_text()` with per-render values masked by regex (csrf token, uuids, ids). Keep the parsed form for `<button>` only, since classes may be added there.

### Optional
- Name `key_app` (`conftest.py:287`) as the fixture for `/console/keys` in 0.4.
- 2.1 `sheet`: say explicitly that the "Keep…" `popovertargetaction='hide'` button sits **after `</form>`**, outside the form. The 0.4 button list would otherwise change.

## Verdict: REQUIRED CHANGES (N1-N4)
All four are small edits to the plan text. R1-R10 are otherwise correctly resolved, and S1-S9 introduce no new problem.

## Phases that may start before the user decides
- **Phase 0 only.**
  - 0.3 (baseline gate run) may start now.
  - 0.4 may start once N2 and N4 are folded into its text. Both change what 0.4 asserts.
- Phase 1 still waits for D1-D3, Phase 2 for D4 and D5, Phases 3-9 for Phase 2, 9.3 for D11, 10 for D10, and gate F's helper for D12.

---

# Re-review 2 (plan revision 2, sha256 `42b72597bf32b330347208262cbe61b4665de74f1f0b007b3e7288b60aaca025`, 941 lines)

- Date: 2026-11-12. Same reviewer, **Opus 5.5 (`claude-opus-5-5`)**, alone, no sub-agents. gstack `/plan-eng-review` structure, followed by hand. No graphify query: these were exact text and line checks, done with Read and Grep. Write: only this appended section.

## N1-N4 and the optional items
- **N1. Resolved.** 1.1(b) adds the `.audit-timeline` alias, 2.2 says the class-coverage test passes at Gate 2, and Phase 7 removes the alias in the same change as the `<ol class='timeline'>` rename and the `_assert_timeline` rewrite.
- **N2. Resolved.**
  - Hard rule 1 now covers only markup the code emits, and never allows a stored value to be altered.
  - 0.4 removes textarea contents and option text before its no-newline check.
  - The fixture exemption for the two non-DOTALL regex tests is stated.
- **N3. Resolved for `crumbs`.**
  - The HTML-argument contract is defined.
  - `href` is escaped with `quote=True`.
  - The 3.2, 4.2 and 4.3 call sites pass only literals or `peer_inline(...)` output.
  - Unit tests cover `<script>`, no double escaping and the escaped `'` in an href.
  - For `sheet`, see M1.
- **N4. Resolved, but see M2.** 0.4 records the raw `get_starttag_text()` for form, input, select, textarea and option start tags, with regex masks. Key ids are uuid4 (`api_keys.py:217`), so the generic uuid mask covers them. Composite idempotency values such as `delete:{id}`, `console-submit:{attempt}` and `console-review:{artifact}` become `delete:{ID}` and similar, which is deterministic. Buttons are parsed, with class ignored.
- **Optional items. Resolved.**
  - `key_app` is named for `/console/keys`.
  - The `test_lifecycle.py:46/47/141` references are correct.
  - The sheet's "Keep" button sits after `</form>`. It is therefore outside the snapshot's per-form scope, and the form's submit stays its only `<button>`. That matches hard rules 1 and 8, since `_delete_form` is not a `data-kind` form, and a unit test asserts it.

## New inconsistencies in revision 2

**M1. A single fixed `sheet_id` cannot serve the agents page.**
- 2.1 says ``sheet_id` is a fixed literal such as "del-task"``.
- 6.1 puts the delete form in a sheet for every agent: "the Disable form and the delete form (a sheet if D6)".

With one literal, every agent's sheet and `popovertarget` share one id. Each trigger then opens the **first** agent's sheet, so the user would confirm deleting the wrong agent.

Fix:
- 2.1: `sheet_id` is `"<literal prefix>"` or `"<literal prefix>-" + server id`, for example `f"del-agent-{agent_id}"`. The server id comes from the payload and is escaped with `quote=True`; it is never peer text.
- 6.1: name `f"del-agent-{aid}"` explicitly.
- 2.9 or 6.1: add a test that every `id` and every `popovertarget` on the agents page is unique, and that each trigger's target sheet contains that agent's `/console/agents/{aid}/delete` form.

**M2. Step 4.4 contradicts the 0.4 raw start-tag snapshot.**
- 4.4 says "Adding `class='peer-input'` to the textarea is allowed."
- 0.4 records the raw `<textarea …>` start tag and states that "Any change to a form, input, select, textarea or option start tag fails them."
- Hard rule 1's "may change" list (wrappers, labels, buttons) does not include textareas.

Fix, either one:
- (a) delete the `peer-input` allowance from 4.4 (recommended, as it keeps the byte-identical promise); or
- (b) add textarea to hard rule 1's class allowance, and have 0.4 strip one trailing ` class='[^']*'` from textarea start tags before comparing.

## Verdict: REQUIRED CHANGES (M1, M2)
Both are small edits to the plan text. N1-N4 and the optional items are correctly resolved, and nothing else new was found. That covers the `crumbs` call sites, the masks against the existing form regex tests, the Keep-button placement against hard rules 1 and 8, and the class coverage of the new sheet and trigger classes (`btn`, `btn--secondary`, `btn--danger-outline`, `sheet`).

## Phases that may start before the user decides
- **Phase 0:**
  - 0.3 (baseline) now.
  - 0.4 now as well. Neither M1 nor M2 changes what 0.4 asserts, and 0.4 is test-only.
- Everything else waits as before: Phase 1 for D1-D3, Phase 2 for D4 and D5, Phases 3-9 for Phase 2 (sheets for D6), 9.3 for D11, Phase 10 for D10, and the gate-F helper for D12.

---

# Re-review 3 (plan revision 3, sha256 `4881b0a315ac610a297360112446d5d051de604bebc07c2814fcd8b393d7f941`, 950 lines)

- Date: 2026-11-12. Same reviewer, **Opus 5.5 (`claude-opus-5-5`)**, alone, no sub-agents. gstack `/plan-eng-review` structure, followed by hand. No graphify query: these were exact text and line checks, done with Read and Grep. Write: only this appended section.

## M1. Resolved
- **Source.** `grep "_delete_form("` finds exactly three callers:
  - `console_workspaces.py:236`, the workspace page (one form, owner only);
  - `console_tasks.py:147`, task detail (one form);
  - `console_agents.py:107`, one form per agent.

  So the agents page is the only page that needs per-row sheets. The workspaces list, tasks list, members, invites, keys, history, privacy and join pages have no delete form, and the plan proposes no sheets on them. Members and invites revoke forms stay inline.
- **2.1.**
  - `sheet_id` must be unique on the page.
  - It is a literal prefix, or a literal prefix plus `-` plus a server id. It is never peer text.
  - It is escaped with `quote=True` in `id`, `popovertarget`, `aria-labelledby` and `{sheet_id}-h`.
  - The trigger and its sheet receive the same value.
- **Call sites.** 3.2 `sheet("del-workspace", …)` and 4.4 `sheet("del-task", …)` are single-instance pages. 6.1 `sheet(f"del-agent-{aid}", …)` and `sheet_trigger(f"del-agent-{aid}", …)` take `aid` from `data["items"]`.
- **Tests.**
  - The 2.9 unit test checks that `id`, `popovertarget` and `aria-labelledby` match and that `sheet_id` is escaped.
  - The 6.1 page test, with at least two agents, checks: unique ids; unique `popovertarget` values; each target resolves to exactly one sheet; and that sheet holds the same agent's `/console/agents/{aid}/delete` form.
  - This test belongs to Phase 6 and is added only if D6 approves sheets. It lives in the 0.4 file but is not part of the 0.4 baseline, which matches the text.

## M2. Resolved
- 4.4 removes the `peer-input` allowance and says that no attribute is added to any `<textarea>`, `<input>`, `<select>` or `<option>`. Styling goes through wrapper classes.
- This is consistent with:
  - hard rule 1, whose "may change" list covers only buttons, labels and wrappers;
  - the 0.4 raw start-tag snapshot;
  - the rest of the plan, which has no remaining instruction to add a class or attribute to a form control. 3.1 adds `class='btn'` to a button only.
- The design CSS rule `.field textarea.peer-input` simply goes unused, which is harmless.

## Contradiction scan
- **Hard rule 8:** the sheet trigger and the Keep button sit outside forms, and `_delete_form` is not a `data-kind` form.
- **Hard rule 1:** form start tags are unchanged.
- **Hard rule 9:** sheets add no `<ol>`, `<input>`, `<option>` or `rel='next'`.
- **Hard rule 10:** `sheet`, `btn`, `btn--secondary` and `btn--danger-outline` exist in the CSS.
- **0.4 snapshots:** buttons are compared parsed, with class ignored. Sheet buttons are outside the forms.

No new inconsistency.

## Verdict: APPROVE
The plan (revision 3) is approved for implementation, phase by phase, with each phase gated on the user decisions it names.

## Phases that may start before the user decides
- **Phase 0:** 0.3 (baseline gate run) and 0.4 (form-contract snapshots plus test hardening, test-only) may start now.
- Everything else waits:
  - Phase 1 for D1-D3;
  - Phase 2 for Phase 1 plus D4 and D5;
  - Phases 3-9 for Phase 2, with sheets also waiting for D6, copy for D7, the 6.1 grant visibility for D8, and 9.3 for D11;
  - Phase 10 for D10;
  - the gate-F helper for D12.

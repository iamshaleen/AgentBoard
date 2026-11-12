# Agents Collective console: UI integration plan ("Ledger" design into the Python pages)

- Date: 2026-11-12. Planner: Opus 5.5 (`claude-opus-5-5`). Status: **Approved plan, revision 7.** Revision 7 records the retired-workspace routing correction: the history service denies `history` for retired workspaces, so retired pages link only to the workspace list and surviving `deleted-history` routes, including detail links to deleted-task history. Revision 6 records the Astra amendments approved before implementation. Phase 5 requires JavaScript only for invitation creation and join; member mutations and invitation revocation keep native form fallback, and the no-candidate owner-transfer button remains disabled. Navigation uses `invites` and `deleted`. API-key expiry is UTC-aware and uses `expires_at <= now`, with Revoked taking precedence and an equality-boundary test. Phase 9 adds flagged invitation-preview coverage. Revision 5 applies the Opus reviewer's Phase 4 rulings (`agent-logs/reviewer-collective-ui-integration-phase4.md`), accepted by the orchestrator. It covers the 4.3 captions, the 4.4 heading order, the 4.5 note and the status update. Revision 4 follows. Revision 4 is a small amendment approved by the Opus reviewer (`agent-logs/reviewer-collective-ui-integration-phase3.md`, decision 1) and accepted by the orchestrator. It covers the presentation classes on `_delete_form`, the recorded decisions and status, and the mypy baseline wording. Earlier: revision 3. Revision 3 applies the "Re-review 2" findings: M1 (unique per-row sheet ids) and M2 (no textarea class). The Opus plan review is in `agent-logs/reviewer-collective-ui-integration-plan.md`.
  - Revision 1 applied required changes R1-R10 and the optional suggestions S1-S9.
  - Revision 2 applies the "Re-review 1" findings N1-N4 and its optional notes: the `key_app` fixture, the position of the sheet's "Keep" button, and the `test_lifecycle.py` line numbers.
  - Astra approved revision 6 before phases 6–9 implementation.
- Base: branch `claude/project-pivot-plan-2afb77`, commit `866d233`. Design input: `docs/collective/design/`. That folder is untracked and unapproved; it was produced by Fable 5.2. The earlier design plan `docs/collective/PLAN_collective_ui_design.md` was never approved (its review said REQUIRED CHANGES). This plan judges the design by the files as they are.
- Log: `agent-logs/planning-collective-ui-integration.md`.

## 0. Scope, non-goals, hard rules

### Scope
Make the server-rendered console HTML in `src/agents_collective/` use the design's tokens, components and page structure under a strict CSP. Change nothing about what any route accepts, authorizes, audits or returns as data.

### Non-goals
Each of these needs its own plan if it is wanted:
- HTML error pages, or content negotiation for domain errors.
- An HTML erasure status page.
- Changing `/logout`, which returns 204 today.
- Self-hosted fonts.
- `motion.js`.
- Any change to service, model, migration, schema, operation, rate-limit, CSRF, cookie or audit-policy behaviour.
- Anything under `src/agentboard`, `tests`, `examples`, or under `docs` outside `docs/collective`. The CI "U2 check" fails on any of these.

### Hard rules
Implementers and reviewers check every step against these rules.

**1. The form contract is byte-stable.** For every form, these stay exactly as they are today:
- the opening tag `<form method='post' action='…'>`, with no added attributes (except `data-kind` where it already exists);
- every `<input type='hidden' name='…' value='…'>` tag, in that exact format: single quotes, attributes in the order `type`, `name`, `value`;
- every field `name` and every validation attribute (`required`, `maxlength`, `min`, `max`, `type`);
- every `<option value>`;
- `data-kind`, and `data-confirm` (a checkbox with no name);
- `disabled` on script-submitted buttons;
- every button label.

**Markup the code emits** between `<form` and `</form>` must contain no newline characters. This covers literals, helper output and joins. The regexes at `test_join_pages.py:820` and `:1326` use `(.*?)</form>` without `re.DOTALL`.

The rule never applies to escaped user or peer values. Examples are the pre-filled `<textarea name='note'>` on the members page (`MemberNote.note` is a `StrictStr` and may contain newlines; `schemas.py:111-112`) and `<option>` labels. **Never alter, strip or normalise a stored value to satisfy this rule.** Those two regex tests use fixtures whose values have no newlines; that is the stated exemption.

The following markup is **mandatory, byte for byte**:
- Members transfer form: `<label>New owner <select name='member_id' required>…</select></label>`, `<input type='hidden' name='confirmed' value='true'>`, and `<input type='checkbox' data-confirm required> Confirm transfer` (regexes at `test_join_pages.py:823-832`).
- Members leave form: `<input type='hidden' name='expected_member_id' …>` and `<input type='checkbox' data-confirm required> Confirm leaving` (`:1326-1330`).
- Options inside the transfer select: `<option value='{id}'>{escape(label + " · " + role)}</option>`.

Elsewhere you may change wrapping elements, the inner structure of labels, and classes on buttons, labels and wrappers.

The reasons for this rule:
- The parsers are strict. `_parse_create_input` allows at most 32 fields and no duplicates. `_parse_key_input` allows at most 4 fields, only `name`, `expires_in_days` and `csrf_token`. Consent `_form` requires exactly `{flow, csrf_token, decision}` or exactly `{pending, bootstrap}`.
- Tests read these tags with regexes: `test_agent_mcp.py:213`, `test_join_pages.py:820-833,1022,1141,1326-1329` and `test_workspace_api.py:1440`.

**2. No new data fetches.** Do not add a `run_console_operation` call, a service call or a DB read to render a page. Every extra operation writes an audit attempt and spends rate-limit tokens. Reading `request.app.state.settings` flags is allowed.

Keep every existing call in place, with its operation name as a **string literal in the second positional argument**. This applies to `run_console_operation(request, "<literal>", …)`, `_run(request, "<literal>", …)`, `_mutate(request, "<literal>", …)` and `_history_page(request, "<literal>", …)`. `test_workspace_api.py:1110-1139` finds operations by walking the AST over exactly these call shapes. Do not rename, wrap or table-drive these calls.

**3. Untrusted text.**
- Every peer-written value goes through `html.escape`, with `quote=True` inside attributes, and is rendered as text.
- It is never markup and never a link target. It never appears inside `<title>`, `<style>` or a URL.
- Peer blocks use `<pre>` inside the peer frame.
- A peer name may stay the label of a navigation link to its own page, as it is today.
- `untrusted_fields` in each payload is the source list of which fields are peer-written.

**4. CSP stays strict.**
- `default-src 'none'` stays.
- The only additions are `style-src 'self'` on HTML responses, and `font-src 'self'` only if decision D2 adopts fonts.
- Not allowed: `'unsafe-inline'`, nonces, `img-src`, third-party origins, `style=` attributes in markup, `<style>` elements, inline scripts.

**5. Controls appear exactly where source shows them today.** Visibility follows role, `console_actions`, workspace state, connection state and `messaging_enabled`. A control that source hides is absent, not disabled. The only `disabled` controls are the ones source renders as `disabled` today.

**6. Non-disclosure is unchanged.**
- 404 and 403 answers stay the existing JSON envelopes from `errors.py`, produced by the `app.py` handlers.
- Pages add no detail that reveals membership, erasure state, or which invitation check failed.
- The asset route answers every unknown name with the generic unmatched-route 404.

**7. Fixed source sentences stay verbatim.** These are:
- "Claiming coordinates ownership; it does not execute work."
- "Untrusted peer result text"
- "Untrusted peer review feedback"
- "Result text removed."
- "Review feedback removed."
- "Content scan flagged"
- "No-JavaScript submission is disabled."
- "Joining grants access only to this shared workspace."
- "JavaScript is required to create an invitation; other forms submit normally."
- the limits and revocation sentences on the agents page
- the empty-state sentences on the history pages
- the paragraphs on the erasure confirmation page
- "Copy this key now. It is shown once."
- "No other active members are available for ownership transfer."
- "Outcome unknown. Do not retry automatically; reload to inspect the current state." (in `_forms.js`)

**8. Script contracts are unchanged.** `_FORMS_JS` (join, invites, members) and `_RESTORE_SCRIPT` (workspaces list and workspace page) are not edited. The pages they run on keep:
- exactly one `<main>`;
- the submit button as the **first** `<button>` inside each `form[data-kind]`;
- `<section data-result hidden aria-live='polite'>`;
- the live status `<p role='status'></p>` as the **first** `[role="status"]` element in the document. Step 9.3 fixes the one place where the join page breaks this today.

**9. Markup limits that existing tests depend on.** These hold on every page; section 4 gives the reasons.
- No bare `<script>` literal. Script tags are always `<script src='…' defer></script>`.
- No `<ol>` except the history timeline and the task lifecycle strip. That means none in chrome, breadcrumbs, `ws_nav` or empty states.
- `rel='next'` appears only on the pager link of a page that has a next cursor.
- No static text that equals an audit action code. No legend or help text may contain strings like `task.deleted`.
- The chrome contains no `<input>` and no `<option>`.
- Script tags and the restore `<script>` stay byte-identical.

**10. CSS classes.** Every class the Python code emits must exist in `src/agents_collective/console_static/console.css`. That file is the design CSS plus the additions listed in step 1.1(b). A unit test enforces this (step 2.9).

**11. Untouched paths.** Do not change:
- `docs/collective/design/` (the design source, kept as reference);
- `AGENTS.md`;
- `graphify-out/`.

Do not commit, push, branch or open a PR unless the user asks.

## 1. Design inventory (`docs/collective/design/`, 32 files, 289,168 bytes)

| File | Kind | Maps to | Ships to product? |
|---|---|---|---|
| `DESIGN.md` | Design system spec ("Ledger"): tokens in front matter, rules, motion, do and don't | all | No, reference only. Adopting it as the project design system is decision D1 |
| `SCREENS.md` | Screen map, states, "Proposed" items P1-P9, invariants, CSP notes, 12 open questions | all | No, reference only |
| `tokens.css` (233 lines) | Custom properties: light and dark colours (via `prefers-color-scheme` and `[data-theme]`), type scale, spacing, radii, durations, `--spring` `linear()` curves, font stacks naming Bricolage Grotesque, Source Sans 3 and JetBrains Mono | all | Yes, merged into the product stylesheet (font names per D2) |
| `collective.css` (441 lines) | Components. See the class list below the table | all | Yes, merged. It has no `url()`, `@import` or `@font-face`. It uses `color-mix()`, `linear()`, `:popover-open` and `scale` |
| `motion.js` | Optional drag-to-dismiss for `.sheet` (pointer capture, CSSOM `style.transform`) | agents, task, workspace | No by default (D6) |
| `review.css`, `review.js`, `gallery.css`, `gallery.js`, `specimen.js`, `index.html`, `preview.html`, `variants/index.html`, `variants/task-detail-{a-ledger,b-control-room,c-minutes}.html` | Review harness, gallery, specimen, and the three design directions. The three `variants/task-detail-*.html` contain `<style>` blocks | none | No |
| `screens/login.html` | `/login`, `/login?join=1` | `auth/login.py:login_page` | Markup reference |
| `screens/consent.html` | `/oauth/consent`, plus the bootstrap, failure and completion states | `auth/consent.py:show_consent`, `bootstrap_consent`, `_local_failure` (`_completion_html` is not restyled) | Markup reference |
| `screens/join.html` | `/join`. `/join/{aci_token}` is not a rendered page: it stages a cookie and answers 303 to `/join` | `api/join.py:join_page` | Markup reference |
| `screens/workspaces.html` | `/console/workspaces` | `console_workspaces.py:_list_html` | Markup reference |
| `screens/workspace.html` | `/console/workspaces/{id}` | `console_workspaces.py:workspace_page` | Markup reference |
| `screens/invites.html` | `…/invites` | `console_members.py:invites_page` | Markup reference |
| `screens/members.html` | `…/members` | `console_members.py:members_page` | Markup reference |
| `screens/agents.html` | `/console/agents` | `console_agents.py:_agents_html` | Markup reference |
| `screens/tasks.html` | `…/tasks` | `console_tasks.py:tasks_page` | Markup reference |
| `screens/task.html` | `…/tasks/{task}` | `console_tasks.py:task_page`, `_task_forms` | Markup reference |
| `screens/history.html` | `…/history`, `…/tasks/{task}/history` | `console_workspaces.py:_history_page` | Markup reference |
| `screens/deleted-history.html` | `…/deleted-history`, `…/deleted-history/{task}` | `_history_page` | Markup reference |
| `screens/privacy.html` | `/console/privacy` | `console_privacy.py:privacy_page` | Markup reference |
| `screens/erasure.html` | `/console/privacy/erasure`, plus status | `console_erasure.py:confirm_erasure` | Markup reference |
| `screens/keys.html` | `/console/keys`, plus the created page | `console_keys.py:keys_page`, `create_key` | Markup reference |
| `screens/states.html` | Error, skeleton and reduced-motion states | `errors.py`, `app.py` handlers | Not buildable without D9 |

Component classes in `collective.css` that this plan relies on:
- Base: `[hidden] { display: none !important }`, `.vh`, `.skip`.
- Chrome: `.chrome` (with `.brand`, `nav`, `.acct`), `.tabbar`, `body.has-tabbar`.
- Layout: `.page`, `.page--narrow`, `.split`, `.col`, `.rail`, `.crumbs`, `.title`, `.meta`, `.section`, `.wsnav`.
- Peer text: `.peer` (with `figcaption`, `pre`, `.removed`), `.pi`, `.legend`.
- Lists and labels: `.rows`, `.row` (with `.main` and `.end`), `a.row`, `.badge` with `--ok`, `--warn`, `--danger`, `--accent` and `--outline`, `.dl`.
- Buttons: `.btn` with `--secondary`, `--quiet`, `--danger`, `--danger-outline`, `--small`, `--block`.
- Forms: `.form`, `.form--well`, `.field`, `.hint`, `.check`, `.btnrow`.
- Feedback: `.banner` with variants, `.note`.
- Task and history: `.life`, `.timeline > li` with `.is-agent`, `.is-system`, `.is-delete` and children `.what`, `.code`, `.when`.
- Other: `.secret`, `.sheet[popover]` with `.grab`, `@view-transition`.

**External requests in the design. All must be dropped.**
- All 16 screens, plus `index.html`, `preview.html` and the variants, load Google Fonts: a stylesheet from `fonts.googleapis.com` and two preconnects. They also load `../review.css` and `../review.js`.
- All 16 screens have a `data:image/svg+xml` favicon. That needs `img-src data:`, which hard rule 4 forbids.
- `agents.html`, `task.html` and `workspace.html` load `../motion.js` and use `popover` / `popovertarget`.

What the screens do not contain: no inline `<script>` blocks and no `style=` attributes. Icons are inline `<svg>` with presentation attributes, which `default-src 'none'` allows. All data in the mock-ups is sample data.

**Where the design departs from the unapproved design plan:** named web fonts; monospace for all peer text, including `<h1>`; `motion.js`; popover sheets; a persistent nav with sign-out; new helper copy. These are decisions D1, D2 and D4-D7, not facts to build silently.

## 2. Current data flow per page (verified against source at `866d233`)

The common path for workspace-family pages:
1. The route calls `_security()` in `console_workspaces.py`. That runs `workspace_limiter.check_workspace_auth`, then `read_workspace_security_inputs`, then `reject_query_credentials`.
2. The route calls `run_console_operation(request, name, security, …)` in `api/operations.py`. It opens an `AuditAttempt`, retries, validates the cookie session (and CSRF for writes), calls the service, and returns `(data, csrf_token)`.
3. A string builder produces the HTML.
4. The route returns an `HTMLResponse` with its own headers.
5. `SecurityHeadersMiddleware` adds headers if they are absent: nosniff, `Referrer-Policy`, `X-Frame-Options`, COOP, CORP, `Permissions-Policy`, `Cache-Control: no-store`.
6. The same middleware **overwrites** some headers on some paths:
   - CSP, cache and referrer on `/join`, `/join/*` (including `/join/_forms.js`) and `/console/api/workspaces/*/invites*`;
   - CSP and cache on `/console/workspaces/*/invites`.

| Page | Auth / limiter | Operation(s) → data available | Builder | Headers today |
|---|---|---|---|---|
| `GET /login` | Cookie via `require_console_user` (errors suppressed); `read_browser_security_inputs` | principal: `display_name`, `email`, `csrf_token`; `settings.supabase_url` | Inline in `login_page`: 3 bodies plus the join variant; no `lang`, no viewport | CSP `default-src 'none'; style-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`; `no-store`; Referrer `same-origin` (join: `no-referrer`) |
| `GET /oauth/consent` | `OAuthConsentFlow`; HostCheck enforces a strict host for `/oauth/consent*` | client `client_name` / `client_id`; principal `email` / `display_name` / `user_id` / `csrf_token`; row `id`, `redirect_uri`, `resource`; loopback flag | Fragment without doctype in `show_consent`; `bootstrap_consent` fragment; `_local_failure` text; `_completion_html` (meta refresh) | `_HEADERS` CSP `default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'` |
| `GET /join` | `_security`; signed-out users get the landing page | `invite_preview` → `{preview: {name, brief, role, inviter_label, sharing_rules, expected_contribution, secret_scan, untrusted_fields} or None, confirmation}` | `join_page`, `_page` (script `/join/_forms.js`) | Middleware CSP `default-src 'none'; script-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'`; `no-referrer` |
| `GET /join/{aci_token}` | `_security` | `join_stage` → `browser_token` (set as a cookie when signed out) | none: 303 to `/join` | Middleware override |
| `GET /console/workspaces` | `_security`; no credential or `Unauthorized` → 303 `/login` | `workspace_list` → `{items[id, name, state, role, secret_scan, created_at], next_cursor, untrusted_fields}` | `_list_html` + `_page(refresh_on_restore=True)` | `_PAGE_HEADERS` + `script-src 'self'` |
| `GET /console/workspaces/{id}` | same | `workspace_get` → `{id, name, brief, brief_version, state, role, secret_scan, created_at, untrusted_fields}` | `workspace_page`, `_delete_form` (owner only) | same |
| `GET …/tasks` | `_security`; no credential → 303; `Unauthorized` from the operation → JSON 401 (unchanged) | `task_list` → `{items[TaskOut], next_cursor}`, and `workspace_get` on a request with no query string → role, state, name | `tasks_page`, `_form` | `_PAGE_HEADERS` |
| `GET …/tasks/{task}` | same | `task_get` → `TaskDetail`. Fields listed below the table | `task_page`, `_task_forms` | `_PAGE_HEADERS` |
| `GET …/history`, `…/tasks/{t}/history`, `…/deleted-history`, `…/deleted-history/{t}` | `_security`; the operations raise JSON errors | `workspace_history` / `task_history` / `deleted_history` / `deleted_task_history` → `{items[at, action, task_id, actor ∈ Member/Agent/System], next_cursor, workspace_retired}` | `_history_page(history=True)` | `_PAGE_HEADERS` + `style-src 'sha256-<_HISTORY_STYLE>'` |
| `GET …/members` | `_run` → `_security`; `Unauthorized` → 303 | `member_list` → `{items[id, role, label, participation_note, joined_at, secret_scan], self_member_id}` | `members_page`, the members `_form` (`data-kind='mutation'`) | Members `_HEADERS`: CSP with `script-src 'self'; connect-src 'self'`, Referrer `same-origin` |
| `GET …/invites` | same | `invite_list` → `{items[id, role, max_uses, uses, expires_at, revoked_at, created_at, state], next_cursor}` | `invites_page` (`kind='invite-create'`, disabled button) | Middleware override (`no-store`, CSP) |
| `GET /console/agents` | `_control_security` (`check_agent_control_auth`); strict query, allowing only `limit`, `cursor`, `connections_cursor` | `agent_list` and `connection_list`. Fields listed below the table | `_agents_html` | `_PAGE_HEADERS` |
| `GET /console/privacy` | `_security` | `privacy_page` → csrf only (service requires `personal_export_enabled` and `env == "dev"`) | `privacy_page` | `_PAGE_HEADERS` |
| `GET /console/privacy/erasure` | `_security` | `erasure_confirm` → `{request_id, challenge}`. The challenge goes only into the path-scoped cookie. The service requires `erasure_acceptance_enabled` and `env == "dev"` | `confirm_erasure` | `_PAGE_HEADERS`; sets `ERASURE_COOKIE` |
| `GET /console/privacy/erasure/{id}/status` | `_security` | `erasure_status` → JSON | none (JSON) | `_PAGE_HEADERS` |
| `GET /console/keys` | `console_key_limiter`; `require_console_user`; `Unauthorized` → 303 | `list_api_keys` → `KeyMetadata.as_dict()`: `{id, name, created_at, expires_at, last_used_at, revoked_at}`; `owner.csrf_token`; `settings.api_key_max_ttl_days` | `keys_page`; `create_key` (201 page with `full_key`) | `_HTML_HEADERS` (no `lang`, no viewport) |

`TaskDetail` fields:
- Task: `title`, `description`, `state`, `version`, `attempt_id`, `expires_at`, `brief_version`, `creator_member_id`, `creator_agent_id`, `claimant_member_id`, `claimant_agent_id`, `created_at`, `latest_version_no`, `accepted_version_id`, `accepted_brief_version`, `reclaim_member_id`, `reclaim_until`, `attempt_brief_version`.
- `latest_artifact`: `id`, `version_no`, `brief_version`, `attempt_id`, `author_member_id`, `author_agent_id`, `created_at`, `tombstoned`, `result`.
- `latest_artifact.review`: `id`, `decision`, `reviewer_member_id`, `created_at`, `tombstoned`, `feedback`.
- `console_actions`: `claim`, `renew`, `release`, `submit`, `review`, `cancel`, `delete`, `redact_review_feedback`.

Agents page data:
- `agent_list` returns `{items, next_cursor, workspaces, task_controls, …}`:
  - `items[]`: `id`, `name`, `created_at`, `disabled`, `connected`, `grants[workspace_id, expected_member_id, permission, workspace_name]`, and `messaging_grants` when present.
  - `workspaces[]`: `id`, `name`, `expected_member_id`.
  - `task_controls`: `workspaces[…]` and `items[id, task_grants[workspace_id, expected_member_id, permission]]`.
  - When messaging is on: `messaging_enabled`, `messaging_keys[id, name, expires_at]`, `messaging_workspaces`.
- `connection_list` returns `{items[id, label, created_at], next_cursor}`.

Write routes (all POST) are not changed by this plan:
- Native form posts answer 303 to a page.
- JSON clients get JSON.
- `data-kind` forms use `fetch` with `Accept: application/json`.

## 3. Design elements whose data does not exist (omit or stub; never invent)

| # | Design element | Status | Integration rule |
|---|---|---|---|
| G1 | Account label (email) in the top bar | Not returned by `run_console_operation` | Omit |
| G2 | Sign-out form on every page | A csrf token exists on most pages, but: `/logout` returns 204, so the browser stays on the page; a native POST from a `Referrer-Policy: no-referrer` page sends `Origin: null` and fails CSRF; `test_join_pages.py:498` asserts there is no "Sign out" on `/login?join=1` | Omit from the chrome (D5). Keep the existing sign-out form on the signed-in `/login` page |
| G3 | Workspace name in the header or breadcrumb on members, invites, history, deleted-history and task detail | Those operations do not load it | Omit the name. Breadcrumb and section-nav links say "Workspace" (generic) |
| G4 | "Your role" on invites, history and task detail | Not loaded | Omit. On members, derive it from `self_member_id`. On the tasks list, take it from the page's existing `workspace_get` |
| G5 | "(you)" after the claim owner | `TaskDetail` has no self member id | Omit. Show `claimant_member_id` as today |
| G6 | Short author or reviewer ids ("Author 7f3a09c2"), member names | Only full ids exist | Show full ids in mono, as today. Do not resolve names |
| G7 | API key prefix (`k_8f2c1d`) | Not in `as_dict()` | Show `id`. Derive the status word from `revoked_at`, `expires_at` and the current time. Show "Never used" when `last_used_at` is null |
| G8 | Human labels for audit actions | New copy | Default: show only the raw action code (`.code`). Add labels only if D7 approves a mapping table |
| G9 | Hide "Grant workspace read" for workspaces that are already granted | Code shows the grant form for every active workspace | Keep source behaviour unless D8 says otherwise |
| G10 | A Privacy nav entry; a link from Personal export to Account erasure | Neither is linked today | Only with D4. Plumbing is in step 2.1 (`show_privacy`) |
| G11 | Erasure "What happens" list, absolute status URL as text, "24 hours" | New copy. Erasure copy is governed by `docs/collective/ERASURE_COPY_MATRIX.md` | Keep only the source paragraphs unless D7. Any duration must be computed from `STATUS_SECONDS` |
| G12 | Error banners on task, members and other pages (`claim_conflict`, `stale_attempt`, …) and `states.html` | Native POST errors return JSON envelopes, not pages | Omit (D9 is a non-goal) |
| G13 | Login error banner for `?error=sign_in_failed` | Not rendered today | Omit unless D9 |
| G14 | Erasure HTML status page | JSON today | Omit (D9) |
| G15 | Invitation link and code shown as a `.secret` block | `_forms.js` appends two `<p>` elements via `textContent` | Style `[data-result] p` in CSS. No JS change |
| G16 | Skeleton on back-forward restore | The restore script hides `main` and reloads | Omit |
| G17 | Favicon | Needs `img-src` | Omit |
| G18 | Fonts | No font files and no `font-src` | Use system stacks unless D2 |
| G19 | New copy: lead sentences and field hints (login, workspace create, task result, consent "Approving creates a connection…"), peer-frame labels beyond source (for example "Untrusted peer text · workspace brief") | New copy | Only with D7. Otherwise omit, or keep today's heading-plus-`<pre>` form |

**Available and allowed:**
- role badges, state badges, and the lifecycle strip derived from `state`;
- "Content scan flagged" badges;
- a "You" badge on members, from `self_member_id`;
- invite dates and use counts;
- a result caption with `author_member_id`, "via agent" when `author_agent_id` is not null, and `created_at`;
- the review decision badge and reviewer id;
- "No access granted" (agent workspaces minus grants);
- the timeline item class derived from the actor word and from an action ending in `.deleted`;
- a note from `workspace_retired`;
- item counts on the current page.

## 4. Gap analysis: design vs code

### CSP
HTML policies today allow no styles: login sets `style-src 'none'` explicitly, and history allows one sha256 hash. Every HTML page needs `style-src 'self'`.

Every place that sets an HTML CSP has to change, per page family:
- `console_workspaces._page`. Do not edit `_PAGE_HEADERS` itself: it also covers redirects, the restore script and the export download.
- `console_members._HEADERS` / `_page`.
- `join._HEADERS`.
- `console_keys._HTML_HEADERS`.
- `login.login_page`.
- `consent._HEADERS`.
- **The two override strings in `app.py` `SecurityHeadersMiddleware`.** They replace the route's CSP on `/join*` and the invites paths, so editing only the route has no effect there. Apply `style-src` in the middleware only when the response `content-type` is `text/html` (S1). That keeps the CSP minimal on `/join/_forms.js` and on the JSON invites API.

What needs no directive: inline SVG, `popover` and `@view-transition`. `motion.js` would fit only on pages that already have `script-src 'self'`, or it would need that added (D6).

### Static serving: recommended approach (D3 option A)
Serve one same-origin, fingerprinted stylesheet:
- Route: `GET /console/_assets/{asset_name}`.
- Source: a fixed in-memory allow-list built at import from package data, via `importlib.resources.files("agents_collective") / "console_static" / "console.css"`. This is the same mechanism `security/secret_scan.py` uses for `contract/*.json`.
- Name: `console.<sha256[:16]>.css`.
- Response: `text/css; charset=utf-8` with `Cache-Control: public, max-age=31536000, immutable`. The middleware adds nosniff, CORP same-origin and the API CSP.
- Unknown names: `HTTPException(404)`, which gives the same `not_found` envelope and message as an unmatched route, with `Cache-Control: no-store` from the middleware. The requested name is never echoed.
- Path traversal: `{asset_name}` cannot contain `/` and the lookup is an exact dict hit, so traversal is not possible.
- Audit: the route is not wrapped by the audit layer and costs nothing against rate limits. It still has to be listed in `HTTP_EXEMPT` for the registry test.

Why not `StaticFiles`: it is a `Mount`, so it escapes the route and audit registry tests; it serves a whole directory; and it adds ETag/Last-Modified handling we do not need.

Option B is inline `<style>` with a per-page sha256. It repeats about 34 KB on every `no-store` page and leaves no route for fonts later. It is acceptable if the reviewer prefers zero new routes. In that case, skip steps 1.3-1.5 and use `style-src 'sha256-…'`.

### Escaping and untrusted text
Today's builders escape every peer field. The integration moves this into helpers (`peer_inline`, `peer_block`) that escape internally, so callers pass raw text. Values inside `<option>` stay escape-only, since no markup is possible there. `<title>` is always a fixed string.

### Form field names that must not change
See hard rule 1. The full list:

| Form | Fields |
|---|---|
| Workspace create | `name`, `brief` |
| Task create | `idempotency_key`, `title`, `description` |
| Claim, renew, release, cancel | `idempotency_key`, plus `attempt_id` where present |
| Submit | `idempotency_key`, `attempt_id`, `expected_brief_version`, `base_version_no`, `result` |
| Review | `idempotency_key`, `expected_version_no`, `expected_brief_version`, `decision`, `feedback` |
| Redact | `review_id` |
| Delete | `idempotency_key`, `confirmed` |
| Agents | `family_id`, `name`, `expected_member_id`, `permission`, `task_read`, `task_write`, `api_key_id` |
| Members | `role`, `note`, `expected_member_id`, `member_id`, `confirmed` |
| Invites | `role`, `max_uses`, `expiry_days` |
| Join | `code`, `confirmation`, `note` |
| Keys | `name`, `expires_in_days` |
| Erasure | `confirmed` |
| Consent | `flow`, `decision`, `pending`, `bootstrap` |

`csrf_token` stays on every form that has it today.

### JS-free fallback
- Plain forms keep working without JS.
- `data-kind` forms stay disabled until `_forms.js` runs, with today's notes.
- Popover sheets degrade safely. Without popover support, the CSS `@supports selector(:popover-open)` guard leaves the sheet in the page flow, so the form shows inline. Without the stylesheet, browsers that support popovers hide `[popover]` and the trigger still opens it natively.

### 404 non-disclosure
Unchanged: JSON envelopes. The asset route adds one generic 404. No page gains detail.

### Packaging
Hatch `packages = ["src/agentboard", "src/agents_collective"]` includes non-Python files that are not git-ignored; `contract/*.json` already ships this way. A new `src/agents_collective/console_static/console.css` ships the same way. The reviewer confirmed this with a wheel build and `git check-ignore`. Gate 1 checks it again.

### Tests that will need rewriting
Implementers re-express each assertion in the new markup and keep its meaning. Negative assertions must not become vacuous.

- `test_login.py:373-376`: the exact login CSP.
- `test_audit_history.py:22-35`, `_assert_timeline`: checks `<ol class='audit-timeline'><li><strong>`, the actor `<p>` regex, the `<style>` hash and the exact CSP.
- `test_audit_history.py:198`: `"<strong>task.deleted</strong>" not in …`. This is negative; rewrite it against the new `.code` element.
- `test_join_pages.py:147`: takes the **first** `href='…'` on the invites page as the Next link. From Phase 2 the first href is the stylesheet `<link>` (or the skip link), so the follow-up GET would 404. Rewrite to `re.search(r"rel='next' href='([^']+)'", page.text)`. Done in step 0.4 (R1).
- `test_join_pages.py:152-153`: `text.count("<li>") == 1`. It breaks when rows become `<li class=…>` or when any bare `<li>` is added. Rewrite to count invite revoke forms (`/invites/{id}/revoke`). Done in step 0.4.
- `test_join_pages.py:143`: `<button>Save note</button>`. Change only if the button gets a class; then use a regex `<button[^>]*>Save note</button>`.
- `test_join_pages.py:907`: `<button disabled>Transfer ownership</button>`. Same treatment if it gets a class; the text "No other active members are available for ownership transfer." stays.
- `test_join_pages.py:93`: exact `<a href='/join'>Join a workspace</a>`. Keep this markup exactly; that is the simplest path.
- `test_workspace_api.py:1394`: the exact restore tag `<script src='/console/_workspace-restore.js' defer></script>`. Keep it exact.
- Route inventories:
  - `test_app_edge.py`, around lines 700-735: `inventory(app.routes) == expected`.
  - `test_workspace_api.py`, around lines 1040-1105: only if the new router is in its set. It should not be, because `console_ui.router` is separate.
  - `test_audit_registry.py:30-45`: passes once `HTTP_EXEMPT` lists the asset path.
- Consent (Phase 10 only):
  - `test_oauth_consent.py:84,105,120,222` compare against `_HEADERS`, so they follow the constant automatically.
  - `browser_consent_acceptance.py:237` has a literal `static_csp`. This is an opt-in browser test; update the literal.
  - `CompletionDocument` (`test_oauth_consent.py:56-76`) allows only the tags `html, head, meta, body, p, a` on the completion page. **Do not restyle `_completion_html`.**

### Assertions that must keep passing unchanged, and the markup limit each one imposes
- `test_task_api.py:81`: `"Create task" not in` the tasks page for a viewer. Any "Create task" heading, section or button must sit inside the existing `workspace["state"] == "active" and workspace["role"] != "viewer"` gate (step 4.2).
- `test_task_api.py:62` and `test_login.py:618`: `"<script>" not in` the page. No bare `<script>` anywhere (hard rule 9).
- `test_workspace_api.py:269`: `"rel='next'" not in` the last list page. `rel='next'` appears only on a pager with a cursor (hard rule 9).
- `test_lifecycle.py:46` (positive) and `:141` (negative): `"task.deleted"` in or not in a history page. Line 47 checks that `"late-claim"` is absent. No static action-code text, legend or help copy (hard rule 9).
- `test_audit_history.py:137`: `"<ol" not in` an empty history page. No `<ol>` in chrome, breadcrumbs, `ws_nav` or the empty state. The `.life` strip is an `<ol>` and appears only on the task page.
- `test_join_pages.py:1022,1141`: the set of hidden inputs on the whole join page must be exactly `{csrf_token, confirmation}`. No hidden inputs in the chrome or anywhere else on join.
- `test_join_pages.py:257`: `"<script>Join UI</script>" not in` the page. Escaping of the brief is kept.
- `test_join_pages.py:535`: `"Review invitation" not in` the code-entry page. That heading appears only in the preview branch.
- `test_join_pages.py:908-909`: no `<input name='member_id'` and no `<option value=…>` on a members page with no transfer candidates. The role `<select>` for other members uses bare `<option>admin</option>`, as today. No other `<option value=…>` may appear.
- Other text assertions:
  - `test_task_api.py:338,394,509,510` (`:510`: "peer result" must be absent once the result is removed, so the "Untrusted peer result text" caption is shown only with text; rev 5)
  - `test_agents.py:127-130,159,400,705`
  - `test_console_keys.py:25,41,54`
  - `test_login.py:177,616-619`
  - `test_isolation_matrix.py:116,143,743,750`
  - `test_erasure_acceptance.py:90-91`
  - `test_join_pages.py:96-102,145-146,205,241,250-256,496-499,536,820-833`
  - `test_audit_history.py:45,155,200`. These match `<a href='(\?[^']+)'>Next</a>`, so keep that exact Next-link markup on history pages.

## 5. Integration plan

Each phase can be verified on its own and leaves the app releasable. Run phases one at a time (repo rule: one task at a time).

The "Impl" tag on each phase says who may implement it after approval:
- **[Sonnet]** means Sonnet can implement it (Haiku is acceptable for purely mechanical parts, per the repo's model split).
- **[Decision Dn]** means the step is blocked until the user answers Dn.

### What can start before the user decides

| Phase | Can start | Waits for |
|---|---|---|
| 0 (0.1-0.4) | Now. 0.4 is test-only and decision-free | Plan approval (0.1) |
| 1 Asset pipeline | After D1, D2, D3 | D3 decides whether the route exists; D1 and D2 set the CSS content |
| 2 Shell, CSP, chrome | After Phase 1 and D4, D5 | |
| 3-9 Page phases | After Phase 2 (they use its helpers) | 3.2 and 4.4 sheet: D6. Copy items: D7. 6.1 grant visibility: D8. 9.3: D11 |
| 10 Consent | After Phase 2 and D10 | |
| 11 Extras | Each needs its own plan | D2, D5, D6, D7, D8, D9 |
| F helper (S6) | Optional, after Phase 2 | D12 |

If the user accepts every recommended default in one answer, the phases run in the order 0 → 1 → 2 → … → 9, with 10 optional.

### Lint rules for every phase (S4)
- Every new module starts with `from __future__ import annotations` (isort required import).
- ruff `PL` is selected. Restructured builders (`_agents_html`, `_task_forms`, `_history_page`) may hit PLR0912 or PLR0915. Split them into small private helpers instead of adding new `noqa` comments. The literal operation-name calls stay in the route functions (hard rule 2).
- Comparisons of the form `== "suspected"` keep `# noqa: S105`, as in the existing code.

### Phase 0. Preconditions
0.1 The Opus plan reviewer approves this plan (`/plan-eng-review`), and the outcome is recorded in an agent log.

0.2 The user answers D1-D5 at least, since they shape Phases 1-2. D6-D12 only block the steps that name them.

0.3 Baseline: run the gate commands (section 6) on the untouched tree. Record pass and fail counts in the implementer log, so later failures can be attributed.

0.4 **Form-contract snapshots and test hardening. Test-only, no product change, no decision needed. [Sonnet]**

(a) Create `tests_collective/test_console_form_contract.py`. It reuses the existing fixtures (`workspace_app` from `conftest.py`, the `agent_world` fixture from `test_agents.py`, and the task world used by `test_task_api.py`). Against the **untouched** code, fetch these pages:
- `/console/workspaces`
- `/console/workspaces/{id}` (as owner and as non-owner)
- `…/tasks` (as an active member and as a viewer)
- `…/tasks/{t}` in the open, claimed-by-you, submitted, reviewed-with-feedback and owner-can-delete states
- `…/members` (as owner with candidates, and as owner without candidates)
- `…/invites`
- `/console/agents`, with messaging off and with messaging on if a fixture exists
- `/console/keys`
- `/console/privacy` and `/console/privacy/erasure`, under the flags the existing tests use
- `/join` (code entry and preview)
- `/login` (signed in)

Fixture for `/console/keys`: `key_app` (`conftest.py:287`).

For each `<form>` on each page, walk the page with an `html.parser.HTMLParser` subclass and record the following.

**Raw start tags, byte for byte (N4).** Record the raw text from `get_starttag_text()` for:
- the `<form …>` opening tag;
- every `<input …>`, `<select …>`, `<textarea …>` and `<option …>` start tag inside the form, in document order.

Before comparing, mask the values that change per render. Use regex substitutions on the raw text only, never on parsed attributes:
- the csrf token value becomes `{CSRF}`;
- uuid4 idempotency keys become `{UUID}`;
- workspace, task, member, agent, invite, key, attempt and review ids become `{ID}`;
- `confirmation` values become `{CONF}`.

This proves quoting style, attribute order and the exact `<input type='hidden' name='…' value='…'>` format.

**Parsed data for buttons only.** For `<button>`, record the parsed text and whether it is `disabled`. Ignore `class`, because later phases may add classes there.

**Textarea and option contents.** Do not record textarea contents (masked; N2). Record `<option>` text only for the transfer select, which uses newline-free fixture labels.

Compare everything against **literal expected values** written in the test. Also assert there are no newlines in the emitted markup of any form. Remove textarea contents and option text before that check, so user and peer values are exempt (N2).

Steps 4.4, 5.1, 6.1 and 9.2 reuse these tests unchanged as their form-equality proof. Adding a class to a `<button>` keeps them passing. Any change to a form, input, select, textarea or option start tag fails them.

(b) Harden `test_join_pages.py:147`: switch to the `rel='next' href=` regex (R1).

(c) Harden `test_join_pages.py:152-153`: count `/invites/{uuid}/revoke` form actions instead of `<li>`.

**Gate 0:** commands A-D in section 6. Ruff check and format are green; mypy reports no new errors versus the `866d233` baseline (16 errors in 7 files, all in untouched test files); the tests pass. All of this holds on the untouched product code.

### Phase 1. Asset pipeline (no page changes) [Sonnet; needs D1, D2, D3]

1.1 **Create `src/agents_collective/console_static/console.css`.** Content: `docs/collective/design/tokens.css` followed by `docs/collective/design/collective.css`, with only these edits:

(a) Per D2, replace the three named families in `--font-display`, `--font-body` and `--font-mono` with their existing system fallbacks. Keep the fallback stacks as written.

(b) Add the few selectors the product markup needs that the mock-ups did not. Keep this list closed:
- `[data-result] p`, styled like the `.secret` value;
- `.page form + form` spacing, if needed;
- `.nav-item` (an alias with no visual change, used by the chrome `li`);
- `.row-item` (an alias for row `li`);
- `.audit-timeline` (N1). This is an alias with no visual change. It exists only because 2.2 keeps `<ol class='audit-timeline'>` on the history pages until Phase 7, and the Phase 2 class-coverage test sweeps those pages. Phase 7 removes it, in the same change that renames the `<ol>` to `class='timeline'` and rewrites `_assert_timeline` (`test_audit_history.py:23`).

(c) A header comment stating the source file names, their combined sha256 (S2: the design is untracked, so there is no commit to cite), and the date.

The file must not contain `url(`, `@import`, `@font-face`, `expression(`, `http:` or `https:`. Keep `[hidden] { display: none !important; }`: the restore script (`main.hidden`) and `<section data-result hidden>` depend on it (S3). Risk: low.

1.2 **Create `src/agents_collective/api/console_ui.py`.** This is a new module. It imports only the stdlib, `fastapi` and `importlib.resources`, and must not import `agents_collective.app`. It defines:
- `_CSS = files("agents_collective").joinpath("console_static/console.css").read_bytes()`
- `STYLESHEET_NAME = f"console.{sha256(_CSS).hexdigest()[:16]}.css"`
- `STYLESHEET_HREF = "/console/_assets/" + STYLESHEET_NAME`
- `_ASSETS = {STYLESHEET_NAME: (_CSS, "text/css; charset=utf-8")}`
- `router = APIRouter()`
- `@router.get("/console/_assets/{asset_name}", include_in_schema=False) async def console_asset(asset_name: str) -> Response`. It returns the bytes with `Cache-Control: public, max-age=31536000, immutable`, or else `raise HTTPException(status_code=404)`.

Risk: low.

1.3 **`src/agents_collective/app.py` `create_app`.** Add `from agents_collective.api.console_ui import router as console_ui_router` at module top, with the other router imports, and `app.include_router(console_ui_router)` next to the other console routers. Risk: low.

1.4 **`src/agents_collective/services/audit_service.py` `HTTP_EXEMPT`.** Add `"/console/_assets/{asset_name}"` next to `"/console/_workspace-restore.js"`. This is the only `services/` edit in the whole plan. It is a registry constant with no runtime effect: the audit layer only wraps routes listed in `CONSOLE_ENDPOINTS` or `HTTP_ACTIONS`. Flag it for the reviewer. Risk: low.

1.5 **Tests.** Create `tests_collective/test_console_ui.py`. It uses the `_migrated_app(collective_settings, tmp_path)` and `_client(app)` pattern from `test_app_edge.py` (S7); import those helpers, or copy them as local helpers if importing would pull in fixtures.

(a) GET `STYLESHEET_HREF` returns:
- status 200, with a body equal to the packaged bytes;
- `content-type: text/css; charset=utf-8`;
- `x-content-type-options: nosniff`;
- `cache-control: public, max-age=31536000, immutable`;
- `cross-origin-resource-policy: same-origin`;
- CSP `default-src 'none'; frame-ancestors 'none'`.

(b) For `/console/_assets/nope.css`, `/console/_assets/console.css` and `/console/_assets/%2e%2e`, assert (R7):
- status 404;
- `json()["error"]["code"] == "not_found"`;
- `json()["error"]["message"]` equals the message of an unmatched-route 404 (`GET /console/_nope`);
- the requested name does not appear in the body;
- `cache-control` is `no-store`, never `immutable`.

Do not compare whole bodies: they contain a request id.

(c) POST to the stylesheet URL returns 405.

(d) The CSS contains none of `url(`, `@import`, `@font-face`, `expression(`, `http:`, `https:`. It does contain `[hidden] { display: none !important; }` (S3).

(e) `STYLESHEET_NAME` matches `^console\.[0-9a-f]{16}\.css$`.

Also update the expected set in the `test_app_edge.py` inventory with `("/console/_assets/{asset_name}", ("GET",))`. Risk: low.

**Gate 1:** section 6 commands A-D, plus the wheel check E. Expected: all green. `git diff` shows only the files above plus tests; no page output changed.

### Phase 2. Shared shell, CSP and chrome on every page family (no per-page redesign yet) [Sonnet; needs D4, D5]

2.1 **Helpers in `console_ui.py`.** All are pure functions with unit tests.

- **`with_styles(policy: str) -> str`.** Returns `policy + "; style-src 'self'"`, plus `"; font-src 'self'"` if D2 adopts fonts. It raises `ValueError` if `policy` already contains `style-src`, so double application is caught.

- **`privacy_links(settings) -> tuple[bool, bool]`.** Returns `(export_on, erasure_on)`, where:
  - `export_on = settings.personal_export_enabled and settings.env == "dev"`
  - `erasure_on = settings.erasure_acceptance_enabled and settings.env == "dev"`

  These mirror the service gates in `privacy_service.py:46` and `erasure_service.py:78` read-only. A test pins the flag combinations so that drift is caught.

- **`document(*, title: str, body: str, nav: str | None = None, show_privacy: str | None = None, scripts: tuple[str, ...] = (), narrow: bool = False) -> str`.** It emits, in order:
  - `<!doctype html><html lang='en'>`;
  - `<meta charset='utf-8'>`, viewport `width=device-width,initial-scale=1`, and `<meta name='robots' content='noindex'>`;
  - a fixed `<title>{title} · Collective</title>`. `title` is always a literal, never peer text;
  - `<link rel='stylesheet' href='{STYLESHEET_HREF}'>`;
  - `<body class='has-tabbar'>` when `nav` is not None, else `<body>` (R6);
  - the skip link `<a class='skip' href='#main'>Skip to content</a>`;
  - when `nav` is not None, the chrome:
    - `<header class='chrome'>` with a `.brand` link and `<nav aria-label='Console'><ul>`, whose items are `<li class='nav-item'>` links to Workspaces, Agents and API keys;
    - a Privacy item only when `show_privacy` is not None. Its value is the href: `/console/privacy` if export is on, else `/console/privacy/erasure`;
    - `aria-current='page'` on the current item;
    - **no sign-out form, no account label, no `<input>`, no `<option>`** (G1, G2, hard rule 9);
    - the phone `<nav class='tabbar' aria-label='Console sections'><ul>` with the same items and inline SVG icons;
  - `<main id='main' class='page'>`, or `class='page page--narrow'` when `narrow` (R6), then the body, then `</main>`;
  - one `<script src='…' defer></script>` per entry in `scripts`;
  - `</body></html>`.

  There is exactly one `<main>`, and no `<ol>` in the chrome.

- **`peer_inline(text: str) -> str`.** Returns `<span class='pi'><span class='vh'>Peer-written: </span>{escape(text)}</span>`.

- **`peer_block(label: str, text: str | None, *, meta: tuple[str, ...] = (), removed: str | None = None) -> str`.** The contract (R5):

  | `text` | `removed` | Returns |
  |---|---|---|
  | None | None | `""` (nothing rendered, as today when feedback is absent) |
  | not None | None | `<figure class='peer'><figcaption><strong>{escape(label)}</strong>{''.join(f'<span>{escape(m)}</span>' for m in meta)}</figcaption><pre>{escape(text)}</pre></figure>` |
  | None | not None | the same figure with `<p class='removed'>{escape(removed)}</p>` in place of `<pre>` |
  | not None | not None | the same figure with `<pre>` followed by `<p class='removed'>` |

  The last case matches today, where `result is not None` and `tombstoned` are independent conditions. Never call `escape(None)`.

- **`mono(text)`, `badge(word, tone="")`, `legend()`.** `legend()` renders one fixed sentence; D7 decides its wording, and the default is the design's sentence. That sentence contains no action codes.

- **HTML-argument contract (N3).** Every helper parameter whose name ends in `_html`, and the label part of each `crumbs` item, is **trusted HTML**. Its value must be one of:
  - a string literal written in the code;
  - the output of a helper that escapes internally (`peer_inline`, `badge`, `mono`, `peer_block`, `_delete_form`, `_form`);
  - a concatenation of the two.

  It must never be a raw payload value. The helper inserts it without escaping, so there is no double escaping; it escapes only the plain-text parameters it owns (hrefs, ids, plain labels). Each such helper states this rule in its docstring.

- **`crumbs(*items: tuple[str | None, str]) -> str`.** Each item is `(href, label_html)`. `href` is None for the current item. The helper renders:
  - `<nav class='crumbs' aria-label='Breadcrumb'>`;
  - for each item with an href, `<a href='{escape(href, quote=True)}'>{label_html}</a>`;
  - for the current item, `<span aria-current='page'>{label_html}</span>`;
  - `<span aria-hidden='true'>/</span>` between items.

  There is no `<ol>`. Example: `crumbs(("/console/workspaces", "Workspaces"), (None, peer_inline(name)))`.

- **`ws_nav(workspace_id, current)`** renders `<nav class='wsnav' aria-label='Workspace sections'><ul>` with the links Overview, Tasks, Members, Invitations, History and Deleted task history. Its current keys are `invites` for Invitations and `deleted` for Deleted task history. Ids are escaped with `quote=True`. Link text is generic; there is no workspace name and no `<ol>`.

- **`sheet(sheet_id: str, heading_html: str, body_html: str, form_html: str, keep_label: str)` and `sheet_trigger(sheet_id: str, label: str)`** (D6).
  - The three `*_html` arguments follow the HTML-argument contract above.
  - `sheet_id`, `label` and `keep_label` are plain text and are escaped. `sheet_id` must be unique on the page (M1). It is either a literal prefix (`"del-workspace"`, `"del-task"`) on pages that render exactly one sheet, or a literal prefix plus `"-"` plus a server-generated id from the payload. An example of the second form is `f"del-agent-{agent_id}"`, used on any page that renders one sheet per row. The id part is never peer text. The helper escapes the whole `sheet_id` with `quote=True` wherever it is used: `id`, `popovertarget`, `aria-labelledby` and the heading's `{sheet_id}-h` id. The trigger and its sheet must receive the same `sheet_id` value.

Per-row sheets occur only on the agents page (6.1). The workspaces list and the tasks list render no delete forms. The workspace page and the task detail page each render exactly one sheet.
  - The sheet renders as `<div class='sheet' id='…' popover role='group' aria-labelledby='…-h'>`, then `<h2 id='…-h'>{heading_html}</h2>`, then `{body_html}`, then `{form_html}`, then the "Keep …" button `<button type='button' class='btn btn--secondary' popovertarget='…' popovertargetaction='hide'>{escape(keep_label)}</button>`.
  - The "Keep …" button sits **after `</form>`, outside the form**, so the form's markup stays byte-identical and its submit stays its only `<button>`.
  - The `.grab` handle is emitted only if D6 also ships `motion.js` (S5).
  - The trigger is `<button type='button' class='btn btn--danger-outline' popovertarget='…'>`.

- **`ROW` helpers (S8).** These mirror the design's row structure: `<li class='row-item'><a class='row' href='…'><div class='main'>…</div><div class='end'>…</div></a></li>` for rows that navigate, and `<li class='row-item'><div class='row'>…</div></li>` for rows that manage.

2.2 **`console_workspaces._page`.**
- New keyword-only params: `title: str = "Workspaces"`, `nav: str | None = "workspaces"`, `show_privacy: str | None = None`.
- Build the page with `document()`.
- CSP = `with_styles(_PAGE_HEADERS[CSP] + ("; script-src 'self'" if refresh_on_restore else ""))`.
- **Delete `_HISTORY_STYLE`, `_HISTORY_STYLE_HASH` and the `<style>` element.** The timeline rules now come from the stylesheet. Keep `class='audit-timeline'` on the `<ol>` until Phase 7. That class is covered by the 1.1(b) alias, so the 2.9 class-coverage test passes at Gate 2 (N1).
- Keep the restore `<script>` tag byte-identical.

The callers pass literals plus `show_privacy=_privacy_href(request.app.state.settings)`, where a module-level helper in `console_ui.py` turns `privacy_links()` into the href or None, and returns None when D4 has no Privacy entry. The callers are: `_html_list`, `workspace_page` and `_history_page` in `console_workspaces.py`; `tasks_page` and `task_page` in `console_tasks.py`; `agents_page` in `console_agents.py` (`nav="agents"`); `privacy_page` in `console_privacy.py`; `confirm_erasure` in `console_erasure.py` (`nav="privacy"` if D4 includes it, else `"workspaces"`). Today `_page` has no `request`; every one of these callers does (R9).

Risk: medium, because `_page` is shared by 12 routes.

2.3 **`console_members._page(body, *, show_privacy: str | None = None)`.** Build with `document(title="Workspace members", nav="workspaces", show_privacy=…, scripts=("/join/_forms.js",))`. Apply `with_styles` to the CSP inside `_page` only. Callers `invites_page` and `members_page` pass `show_privacy=_privacy_href(request.app.state.settings)`. Risk: low.

2.4 **`join._page`.** Build with `document(title="Join workspace", nav=None, scripts=("/join/_forms.js",), narrow=True)`. There is no chrome: this is a no-referrer page, the signed-out variant exists, and the hidden-input set must stay `{csrf_token, confirmation}`. Apply `with_styles` to `_HEADERS`. Risk: low.

2.5 **`app.py` `SecurityHeadersMiddleware`.** In both override branches, build the CSP string and apply `with_styles(…)` (imported from `console_ui`) **only when the response `content-type` starts with `text/html`** (S1). `/join/_forms.js` and the JSON invites API keep today's policy. Risk: medium: this is security middleware, covered by the existing join and invites tests plus a new header test in 2.9.

2.6 **`console_keys._page(body, *, status_code=200, show_privacy=None)`.** Build with `document(title="API keys", nav="keys", show_privacy=…)`. Apply `with_styles` to the `_HTML_HEADERS` CSP. Callers `keys_page` and the form branch of `create_key` pass `show_privacy`. Risk: low.

2.7 **`login.login_page`.** Render the three bodies and the join variant with `document(nav=None, narrow=True)`. The CSP becomes `default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; style-src 'self'`, replacing `style-src 'none'`. Keep every link, form and sentence. Risk: low.

2.8 Consent is **not** touched in Phase 2.

2.9 **Tests.**

Updates to existing tests:
- `test_login.py:373-376`.
- `test_audit_history.py:_assert_timeline`: assert the CSP equals the `with_styles(…)` result and that no `<style` appears; keep the timeline and actor assertions.

`test_join_pages.py:147` and `:152-153` were already hardened in 0.4.

New unit tests in `test_console_ui.py`:
- `peer_inline`, `badge`, meta values and `peer_block` escape `<script>`, `'`, `"` and `&`;
- the four `peer_block` cases (R5);
- the escaping contract (N3). Pass a peer name `<script>x</script>&'"` through `peer_inline` into `crumbs((None, …))` and into `sheet(heading_html=…)`. Assert:
  - the output contains `&lt;script&gt;x&lt;/script&gt;&amp;` exactly once per insertion;
  - it contains no raw `<script>`;
  - it contains no `&amp;lt;` (no double escaping).
- an href containing `'` passed to `crumbs` comes out escaped as `&#x27;`;
- the "Keep" button of `sheet` appears after `</form>`;
- `sheet("del-agent-<uuid>", …)` and `sheet_trigger` with the same id produce matching `id`, `popovertarget` and `aria-labelledby`/`-h` values. A `sheet_id` containing `'` comes out escaped (M1);
- `with_styles` raises on double application;
- `privacy_links` over the flag and env combinations;
- `document` has one `<main`, `lang='en'`, the stylesheet link, `class='has-tabbar'` exactly when `nav` is set, `page--narrow` exactly when `narrow`, no `style=`, no `<style`, no `http://` or `https://`, no `<ol`, no `<input`, no `<option`, and no bare `<script>`;
- a class-coverage test (hard rule 10): parse every `class='…'` token emitted by the helpers and by the pages in the page sweep below, and assert each one appears as `.token` in `console.css`.

New page sweep, in the 0.4 module, reusing its fixtures. For `/login`, `/join`, `/console/workspaces`, `/console/workspaces/{id}`, `…/tasks`, `…/tasks/{t}`, `…/members`, `…/invites`, `…/history`, `/console/agents` and `/console/keys`, assert:
- the CSP contains `style-src 'self'` and not `unsafe-inline`;
- the body contains `STYLESHEET_HREF`;
- no `style=` and no `<style`;
- exactly one `<main`;
- `cache-control: no-store` is unchanged;
- `referrer-policy` is unchanged for each route.

Also assert that `/join/_forms.js` and a JSON invites API response carry **no** `style-src` (S1). The 0.4 form-contract tests must still pass unchanged.

**Gate 2:** commands A-D. Manual check F: one page per family in a browser, confirming the stylesheet loads under CSP with zero CSP violations in the console, and that the tab bar does not cover the page end at 375 px.

### Phase 3. Workspaces list and workspace overview [Sonnet; D6, D7 for the sheet and copy]

3.1 **`console_workspaces._list_html`.**
- `<h1>Your workspaces</h1>`.
- `legend()` when there are items.
- `<ul class='rows'>` with one row per item, using the row helper: `<li class='row-item'><a class='row' href='/console/workspaces/{id}'><div class='main'>{peer_inline(name)}</div><div class='end'>{badge(role)}{badge("Content scan flagged","warn") if suspected}</div></a></li>`. This keeps the substring `href='/console/workspaces/{id}'` that `test_isolation_matrix.py:743` checks.
- Empty state: copy only with D7. Otherwise render the empty `<ul class='rows'>`, as today.
- The `rel='next'` "Next page" link is unchanged and still emitted only when there is a cursor.
- `<a href='/join'>Join a workspace</a>` stays byte-identical.
- The create form is unchanged except for its wrapper and `class='btn'` on its button.
- Remove the in-page "Your agents" link only if D4 adds the chrome (it then lives in the nav).

Tests: the existing ones, plus an assertion that a peer name containing `<b>` renders escaped inside `.pi`. Risk: low.

3.2 **`workspace_page`.**
- `crumbs(("/console/workspaces", "Workspaces"), (None, peer_inline(data["name"])))`. The label is helper output, per the N3 contract; never pass `data["name"]` raw.
- `<header class='title'><h1>{peer_inline(name)}</h1><div class='meta'>{badge(role)}</div></header>`.
- The flagged notice keeps the text "Content scan flagged" and `role='status'`; this page has no `_forms.js`.
- `ws_nav(id, "overview")` replaces the `·`-separated nav. The hrefs are the same, plus "Your agents" only if there is no chrome.
- The brief keeps today's `<h2>Brief</h2>` and is rendered as `peer_block("Brief", brief)` (a source word). A label like "Untrusted peer text · workspace brief" is D7 copy (S9).
- Owner delete (rev 4, approved in `agent-logs/reviewer-collective-ui-integration-phase3.md`, decision 1): "`_delete_form` output is unchanged except for presentation classes: its `<button>` carries `class='btn btn--danger'` and its `<label>` may carry `class='check check--danger'`. The form start tag, both hidden inputs, the checkbox `<input type='checkbox' name='confirmed' value='true' required>`, the label text 'Confirm {resource} deletion' and the button text 'Delete {resource}' stay byte-identical. The change applies to all three callers (workspace, task, agent) at once, and the 0.4 snapshot tests must pass unchanged." Both classes exist in `console.css`: `.btn--danger` at line 497 and `.check--danger` at line 537. With D6, the form sits inside `sheet("del-workspace", …)` with a `sheet_trigger`; otherwise it is inline, as today.

Tests: `test_workspace_api.py:1380-1395` keeps passing. The 0.4 snapshots cover owner and non-owner. Risk: low.

**Gate 3:** A-D. Manual check F for `/console/workspaces` and one workspace at 375 px and 1280 px, in light and dark.

### Phase 4. Tasks list and task detail [Sonnet; D6]

4.1 **`console_agents._form`.** Add a keyword-only `button_class: str | None = None`. When it is None, the output stays byte-identical (`<button>{label}</button>`); otherwise it is `<button class='{escape(button_class)}'>`. Callers outside Phase 4 are unchanged. Risk: low.

4.2 **`tasks_page`.**
- Header from the already-loaded `workspace`: `crumbs(("/console/workspaces", "Workspaces"), (f"/console/workspaces/{workspace_id}", peer_inline(workspace["name"])), (None, "Tasks"))`, a role badge, and `ws_nav(workspace_id, "tasks")`.
- The fixed sentence.
- Rows: `<a class='row' href='…/tasks/{task_id}'><div class='main'>{peer_inline(title)}</div><div class='end'>{badge(state word)}</div></a>`.
- The Next link is unchanged.
- The create-form gate is unchanged (`state == "active" and role != "viewer"`), and so are its fields. **Any "Create task" or "New task" heading or section lives inside that same `if`.** `test_task_api.py:81` asserts that "Create task" is absent for viewers.

Risk: low.

4.3 **`task_page`.**
- Breadcrumbs: `crumbs(("/console/workspaces", "Workspaces"), (f"/console/workspaces/{item.workspace_id}", "Workspace"), (f"/console/workspaces/{item.workspace_id}/tasks", "Tasks"))`. The link text is generic per G3, and the links are built from ids.
- `<header class='title'><h1>{peer_inline(title)}</h1>` followed by the lifecycle strip `<ol class='life'>` derived from `state`:
  - `open` → Open is current;
  - `claimed` → Claimed is current;
  - `submitted` → Submitted is current;
  - `changes_requested` → "Changes requested" in the Claimed slot, as the design shows;
  - `accepted` / `rejected` → that word in the final slot;
  - `cancelled` → `<ol class='life life--ended'>` with a single item.
- The fixed sentence, verbatim.
- `legend()`.
- A two-column `<div class='split'>`:
  - The left column `<div class='col'>` contains, in order:
    - the description as `<h2>Description</h2>` plus `peer_block("Description", description)` (the source has no label; any "Untrusted peer text · …" caption is D7);
    - a `<dl class='dl'>` with Claim owner (`claimant_member_id` or "None", in mono) and expires (`expires_at` or "None");
    - the result section (rev 5): `<h2>Result version {n}</h2>` plus `peer_block(label, artifact.result, meta=(author_member_id, "via agent" if author_agent_id else skipped, created_at), removed="Result text removed." if artifact.tombstoned else None)`, where `label` is "Untrusted peer result text" when `artifact.result is not None` and "Result" otherwise;
    - the review decision badge plus `peer_block(label, review.feedback, meta=(reviewer_member_id, created_at), removed="Review feedback removed." if review.tombstoned else None)`, where `label` is "Untrusted peer review feedback" when `review.feedback is not None` and "Review feedback" otherwise. Per the R5 contract, this renders nothing when both are absent, which matches today.

      The "Untrusted peer …" captions appear only while peer text is shown, as in the source. `test_task_api.py:510` (`"peer result" not in` the page once the text is removed) stays unchanged;
    - the "Task history" link.
  - The right column `<aside class='rail'>` contains the `_task_forms(item, csrf)` output.

**Exact strings to keep:** "Untrusted peer result text", "Untrusted peer review feedback", "Result text removed.", "Review feedback removed."

Risk: medium, because this page carries the most peer text.

4.4 **`_task_forms`.** Keep the same conditions, the same forms, the same hidden fields and the same order of evaluation.
- Wrap groups in `<section class='section'>` with fixed headings. Each heading is emitted only when at least one form in its group is emitted. The headings, in emission order, are "Claim" (claim, renew, release), "Other actions" (cancel, delete sheet), "Submit a result" and "Review this result" (redact, review) (rev 5).
- Pass `button_class`: `btn` for the single main action, `btn btn--secondary btn--small` for the others, and `btn btn--danger-outline btn--small` for redact.
- Delete: the `_delete_form` output follows the 3.2 owner-delete rule (rev 4): presentation classes only, everything else byte-identical, the same for all three callers. With D6 it goes inside `sheet("del-task", …)`; the page has exactly one task, so it has exactly one sheet.
- The submit `<textarea name='result' required maxlength='65536'>` and the review `<select name='decision' required>` keep their start tags byte-identical, as hard rule 1 and the 0.4 raw start-tag snapshot require. Do not add `class='peer-input'` or any other attribute to any `<textarea>`, `<input>`, `<select>` or `<option>` (M2). Style them through wrapper classes such as `.form` and `.field`.

Proof of form equality: the 0.4 task-state snapshots pass unchanged. Other tests: `test_task_api.py:62,81,338,394,509,510` unchanged. Risk: medium.

4.5 **Note (rev 5).**
- State badges on the tasks list and task detail show the raw state word (for example `changes_requested`), as the source does.
- A map from state to human label is deferred. Before adding one, grep the tests for state words they assert.
- The design's field hints stay out; D7 allows new copy but does not require it.

**Gate 4:** A-D. Manual check F for the open, claimed-by-you, submitted and tombstoned states.

### Phase 5. Members and invitations [Sonnet]

5.1 **`members_page`.**
- `ws_nav(workspace_id, "members")` (G3: no name).
- The own-role badge.
- Rows built with the manage-row helper. Each row has `peer_inline(label)`, a role badge, a "You" badge when `id == self_member_id`, the flagged badge, and the note via `peer_inline`. An empty note is omitted, or shown as "No participation note" only if D7.
- Forms: the members `_form` output is unchanged except for an optional `button_class` param, added the same way as in 4.1 (the default stays byte-identical).
- **The transfer and leave form bodies keep the exact markup required by hard rule 1.** The options are `<option value='{id}'>{escape(label · role)}</option>`. The role `<select>` keeps bare `<option>admin</option>` style.
- The "no candidates" branch keeps its sentence and its disabled button, without a `name='member_id'` input and without `<option value=`.
- Keep `<p role='status'></p>` and `<section data-result hidden aria-live='polite'></section>` as the only status and result elements, ahead of any other `role='status'`.

Tests: `test_join_pages.py:143` and `:907` change only if those buttons get a class; switch them to `<button[^>]*>…</button>` regexes and keep the `disabled` check for `:907`. `:820-833,908-909,1326-1330` stay unchanged. Risk: medium, because these are JS-driven forms.

5.2 **`invites_page`.**
- `ws_nav(workspace_id, "invitations")`.
- Rows:
  - a role badge;
  - `uses/max_uses uses`;
  - a state badge;
  - the relevant date (`expires_at`, `created_at` or `revoked_at`), formatted `YYYY-MM-DD`, in mono;
  - the revoke form, unchanged and shown for every item, as today.
- The create form is unchanged (`data-kind='invite-create'`, disabled button).
- The JS note stays verbatim.
- The status and result elements are as in 5.1. The CSS rule `[data-result] p` gives the shown-once look (G15).
- The Next link stays `<a rel='next' href='?…'>Next page</a>`.

Tests: `test_join_pages.py:96-102,145-146`. Lines 147 and 152-153 were already rewritten in 0.4. Risk: low.

5.3 **New test:** on the members, invites and join pages, the first element matching `[role="status"]` is the empty live status. Parse with `html.parser`. Risk: low.

**Gate 5:** A-D, plus manual check F with JS on and off:
- creating an invitation shows the link and code in the result block;
- saving a note redirects;
- with JavaScript off, invitation creation and join buttons stay disabled; member mutations and invitation revocation still submit through native forms;
- an owner-transfer placeholder stays disabled when no eligible candidate exists.

### Phase 6. Agents [Sonnet; D6, D8]

6.1 **`_agents_html`.** Keep every loop, condition and form; restructure the presentation only.
- The fixed intro sentences stay verbatim.
- The register form section.
- Per agent, a row group containing:
  - `peer_inline(name)`;
  - a state badge: Disabled, Disconnected or Connected;
  - per workspace, a sub-group (`peer_inline(w["name"])`) containing exactly the forms the current loops emit for that workspace: the workspace grant, the task-permission grant, the messaging grant, and the revoke forms from `a["grants"]`, `task_agent["task_grants"]` and `a.get("messaging_grants")`. Stale grants keep the `workspace_id` fallback text;
  - the Disable form and the delete form. The delete form follows the 3.2 owner-delete rule (rev 4): presentation classes only, everything else byte-identical. With D6, the delete form goes in `sheet(f"del-agent-{aid}", …)` with `sheet_trigger(f"del-agent-{aid}", "Delete agent…")`. Here `aid` is the agent's server id from `data["items"]`, never its name. This prevents every trigger from opening the first agent's sheet (M1).

  New test, in the 0.4 module, using the `agent_world` fixture with at least two agents and D6 enabled:
  - every `id` attribute on the page is unique;
  - every `popovertarget` value is unique among the triggers;
  - each trigger's `popovertarget` resolves to exactly one sheet;
  - that sheet contains the `<form method='post' action='/console/agents/{aid}/delete'>` for the same agent as the trigger's row.
- The two Next links stay verbatim.

If grouping by workspace makes the form set hard to prove equal, keep the current order and only add wrappers and classes. Split into private helpers per S4 instead of adding `noqa`.

Proof: the 0.4 agents snapshot passes unchanged. Other tests: `test_agents.py:127-130,159,400,705`, `test_task_grants.py`, `test_messaging_grants.py` and `test_agent_mcp.py:213` are unchanged. Risk: medium-high: this is the largest builder and draws on three data sources.

**Gate 6:** A-D. Manual check F with messaging enabled and disabled.

### Phase 7. History pages [Sonnet; D7 for labels]

7.1 **`_history_page`.** Keep its signature and the literal-name call shape in the four route functions (hard rule 2).
- `ws_nav(workspace_id, "history" | "deleted")`.
- A fixed `<h1>`: "Audit history" or "Deleted history".
- The empty-state sentences, verbatim, with no `<ol>`.
- For retired workspaces, the service denies `history`. Render navigation only to the workspace list and surviving `deleted-history` routes. Apply this to populated and empty deleted-history pages. Deleted-task detail links remain only when the current page is `deleted_history` and the returned item has a `task_id`.
- `<ol class='timeline'>` with one `<li>` per item. The `li` class comes from the design's classes (R6):
  - `is-agent` when the actor is "Agent";
  - `is-system` when it is "System";
  - no class for "Member";
  - `is-delete` added when `action.endswith(".deleted")`.
- Each item's children:
  - `<div class='what'>{label}</div>`, only when D7 approves a label mapping;
  - `<div class='when'>{badge(actor, "outline")}<time datetime='{escape(at, quote=True)}'>YYYY-MM-DD HH:MM:SS UTC</time><span class='code'>{escape(action)}</span></div>`;
  - for deleted_history items with a `task_id`, the "Task history" link with an unchanged href.
- The Next link stays byte-identical: `<a href='?{page}'>Next</a>`.

Tests:
- In the same change, remove the `.audit-timeline` alias from `console.css` (N1, 1.1(b)). The `<ol>` becomes `class='timeline'`.
- Rewrite `test_audit_history.py:_assert_timeline` (line 23 onward) to check: `<ol class='timeline'>`, the actor badge word, `<time datetime='…'>… UTC</time>`, and `<span class='code'>`.
- Rewrite `:198` as `"<span class='code'>task.deleted</span>" not in …`, which keeps the negative meaning.
- Add a retired-workspace regression that checks rendered navigation omits `/history`, includes `/deleted-history`, and follows rendered deleted-task detail links successfully.
- Keep `:137` (`<ol` absent when the page is empty) and `:45,155,200` (the Next regex) unchanged.
- `test_lifecycle.py:46` (positive `task.deleted`), `:47` (`late-claim` absent) and `:141` (negative `task.deleted`) stay unchanged. Line 141 passes only because no static action-code text exists.

Risk: low.

**Gate 7:** A-D. Manual check F for one populated and one empty history.

### Phase 8. API keys, personal export, erasure confirmation [Sonnet; D4, D7]

8.1 **`keys_page`.** Replace the raw JSON `<pre>` for each key with a manage row containing:
- the name, in mono and escaped;
- `id`, in mono (G7);
- the created and expires dates;
- "Last used …" or "Never used";
- a status badge: Revoked if `revoked_at` is set, else Expired if UTC-aware `expires_at <= now`, else Active.

The revoke form is unchanged and still shown for every key, as today. The create form keeps its fields and limits. Add no new form fields: `_parse_key_input` allows only `name`, `expires_in_days` and `csrf_token`.

Tests: `test_console_keys.py:25-54` keep passing. Add an escaping test for a key name containing `<script>` in the row and an expiry equality-boundary case. Risk: low.

8.2 **The 201 page in the form branch of `create_key`.**
- `document(title="API key created", nav="keys", show_privacy=…)`.
- A `.secret` block with the header "Shown once" and the key in `<pre>`.
- The sentence "Copy this key now. It is shown once." verbatim.
- The metadata line is unchanged.
- Never put the key in an attribute, a link or the title.

Risk: low.

8.3 **`privacy_page`.** The same copy and form. If D4 approves, add a link section to `/console/privacy/erasure`, shown only when `privacy_links(settings)[1]` (erasure on) is true. Risk: low.

8.4 **`confirm_erasure`.**
- The two source paragraphs, verbatim. They match `ERASURE_COPY_MATRIX.md`.
- The status link `<a href='{status_path}'>request status link</a>` with the same relative href. A test regex matches `href='(/console/privacy/erasure/[a-f0-9-]+/status)'`.
- The form is unchanged (the `confirmed` checkbox plus csrf), and the cookie code is unchanged.
- Extra "What happens" copy only with D7, after a copy review against the matrix.

Tests: `test_erasure_acceptance.py` unchanged. Risk: low.

**Gate 8:** A-D, with `COLLECTIVE_PERSONAL_EXPORT_ENABLED` and `COLLECTIVE_ERASURE_ACCEPTANCE_ENABLED` set only as the existing tests set them.

### Phase 9. Sign-in and join [Sonnet; D7, D11]

9.1 **`login_page`.**
- Auth-page layout (`narrow=True`) with the brand.
- The `<h1>` texts, verbatim.
- "Continue with Google" as a styled link. The hrefs `'/auth/google'` and `'/auth/google?join=1'` are unchanged; `test_join_pages.py:499` uses the regex `href='(/auth/google[^']+)'`, and the stylesheet `<link>` href does not match it.
- "Google sign-in is not configured." verbatim.
- The signed-in variant keeps its sign-out form (csrf), "Manage API keys" and "Manage workspaces".
- The join variant has no sign-out.
- No bare `<script>` (`test_login.py:618`).
- Lead sentences only with D7.

Risk: low.

9.2 **`join_page`.**
- The signed-out landing page, verbatim.
- The code-entry form, unchanged, with no "Review invitation" text.
- The preview:
  - a `<dl class='dl'>` with `peer_inline` for name, inviter_label, sharing_rules and expected_contribution, and plain `role`;
  - the brief via `peer_block("Workspace brief", brief)`, keeping the existing heading text;
  - the accept form and cancel form, unchanged: `data-kind='join'`, disabled buttons, hidden `confirmation`, `note`, and the nameless `data-confirm` checkbox;
  - **no other hidden inputs on the page**;
  - the fixed sentences, verbatim;
  - the status `<p role='status'></p>`, kept.

Proof: the 0.4 join snapshots pass. Risk: medium, because the page is JS-driven and covered by security tests.

9.3 **Existing defect (D11).** On the preview page, the flagged notice `<p role='status'>Content scan flagged</p>` comes before the live status, so `_forms.js` writes errors into it. Fix by rendering the notice as `<div class='banner banner--warn'>` without `role='status'`, with the text unchanged. Add a flagged-preview case to the first-status regression test. Risk: low.

**Gate 9:** A-D. Manual check F, with JS on and off, for:
- `/login`, signed out and signed in;
- `/login?join=1`;
- `/join`: landing, code entry, and preview with the flag set.

### Phase 10. OAuth consent (optional, last) [Decision D10; Sonnet if approved]

10.1 **`consent._HEADERS`.** Apply `with_styles` to the CSP. This also covers `_local_failure` and the completion page, which is harmless: it is a CSS directive only.

10.2 **`show_consent`.**
- Wrap in `document(nav=None, narrow=True)`.
- `<h1>Authorize untrusted client: {peer_inline(label)}</h1>`, with the prefix verbatim.
- Account (not peer-written), Redirect as `peer_inline(uri)`, Resource, and Scope.
- The loopback warning, verbatim, as a warning banner.
- The form, byte-identical: hidden `flow` and `csrf_token`, and two `<button name='decision' value=…>`, which may gain classes.
- No other `<input>` anywhere on the page: the `Inputs` test parser collects every input.

The signed-out branch keeps its "Continue with Google" link unchanged.

10.3 **`bootstrap_consent`.** Wrap the existing form in `document(nav=None, narrow=True)`; the form is unchanged.

10.4 **`_local_failure`.** Optionally wrap it; the text stays verbatim.

10.5 **`_completion_html`.** No change, because of the `CompletionDocument` tag allow-list.

10.6 **Tests.** `test_oauth_consent.py` and `test_oauth_flow.py` stay unchanged. Update the `static_csp` literal at `browser_consent_acceptance.py:237`, and run the opt-in browser test if the environment allows.

Risk: high. This is an auth surface: HostCheck enforces a strict host for `/oauth/consent*` and applies Origin rules. The reviewer must re-verify the CSRF and consent invariants.

**Gate 10:** A-D, plus G (the opt-in browser consent acceptance test, if it can run).

### Phase 11. Decision-gated extras
Each of these needs its own plan; they are listed so nothing is built silently.
- Chrome sign-out (D5).
- HTML error pages and banners, and `states.html` (D9).
- The erasure HTML status page (D9).
- The login error banner (D9).
- Self-hosted fonts, with `font-src 'self'` and OFL licence files in the package (D2).
- `motion.js` with `script-src 'self'` on the agents, task and workspace pages, plus the `.grab` handle (D6).
- The audit action label table (D7).
- Hiding grant forms for workspaces already granted (D8).
- The Google brand mark, which needs an inline SVG (D9).

### Phase 12. Close-out
12.1 An Opus review of the finished work (`/review`, plus a `/codex` second opinion if available) against the hard rules and this plan.

12.2 Visual QA with gstack `/qa-only` or `/design-review` via `/browse`: 375 px and 1280 px, light and dark, and a check of the browser console for CSP violations on every page.

12.3 Implementer logs note "graph stale". Only a graphify-runner refreshes `graphify-out/`.

12.4 An entry in `docs/collective/MVP_STATUS.md` / `PROGRESS.md`, written via `/document-release` by a docs agent, not by the coders.

## 6. Verification commands (from `.github/workflows/ci.yml`)

Run everything from the worktree root.

- **A. Lint, format, types:** `uv run ruff check . && uv run ruff format --check . && uv run mypy src tests examples tests_collective`. Pass means ruff is green and mypy shows no new errors versus the `866d233` baseline of 16 errors in 7 files.
- **B. Targeted tests for the phase**, for example: `uv run pytest tests_collective/test_console_ui.py tests_collective/test_console_form_contract.py tests_collective/test_login.py tests_collective/test_join_pages.py tests_collective/test_audit_history.py -q`
- **C. Full Collective suite with the coverage gate:** `uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q`. CI also runs it against Postgres when `COLLECTIVE_TEST_DATABASE_URL` is set; run that too if a local Postgres is available. In the final phase, also run `uv run pytest --cov=agentboard --cov-fail-under=85 -q`; the AgentBoard suite must be unaffected.
- **D. U2 boundary:** the "U2 check" step in `.github/workflows/ci.yml`. That is `git diff --exit-code --stat 9f1069e -- src/agentboard tests examples docs AGENTS.md README.md ':(exclude)docs/collective' …` plus the untracked-files check. All changes must be under `src/agents_collective/`, `tests_collective/`, `docs/collective/` or `agent-logs/`.
- **E. The wheel contains the stylesheet:** `uv build --wheel --out-dir <scratch>/wheel && python3 -I -m zipfile -l <scratch>/wheel/*.whl | grep agents_collective/console_static/console.css`
- **F. Manual page check.** Start the app as described in `docs/collective/README.md`: `uv run python -m agents_collective.admin db-upgrade`, then `uv run python -m agents_collective.main --port 8000`. Then use gstack `/browse`. Signed-in pages need a test session, and Google sign-in is not available locally. Without an approved helper (D12), limit F to `/login`, `/join` and the asset route, and rely on the page-sweep tests for the rest.

  The optional helper (S6, D12) is `tests_collective/ui_preview.py`. It is not collected by pytest (no `test_` prefix), mypy type-checks it, and CI never runs it. It is modelled on `tests_collective/browser_consent_acceptance.py`: it boots `create_app` with the existing synthetic-auth fixtures, seeds one owner, workspace, task, member and agent, and serves on `127.0.0.1` for visual QA.
- **G. Opt-in browser consent test:** run as documented at the top of `tests_collective/browser_consent_acceptance.py`. Phase 10 only.

## 7. Risks

| Risk | Where | Mitigation |
|---|---|---|
| The CSP is edited in the route but overwritten by the middleware | join, invites | Step 2.5; the page-sweep test asserts the header actually sent |
| Form markup drifts and breaks strict parsers or test regexes | every form | Hard rule 1; the 0.4 snapshots from untouched code; no newlines inside forms |
| A test that reads the first `href` breaks on the stylesheet link | invites | 0.4(b), using the `rel='next'` regex |
| `_forms.js` writes status to the wrong element, or clicks the wrong button | members, invites, join | Hard rule 8; test 5.3; no buttons before the submit button inside `form[data-kind]` |
| Negative test assertions become vacuous after markup changes | history, members, tasks, lifecycle | Hard rule 9; the section 4 lists; rewrite each against the new markup |
| Peer text is rendered as markup through a new helper | all pages | Helpers escape internally; unit tests with `<script>`, quotes and `&`; the explicit `peer_block` contract |
| An emitted class does not exist in the CSS, causing broken phone layout | all pages | Hard rule 10; the class-coverage test; `has-tabbar`, `page--narrow`, `skip` |
| An extra data fetch adds audit rows or rate-limit spend | breadcrumbs, headers | Hard rule 2; G3 and G4 omitted |
| The AST operation discovery breaks after a refactor | route modules | Hard rule 2, which covers `_run`, `_mutate` and `_history_page` |
| Coverage drops below 90% | new helpers | Unit tests for every helper branch |
| `services/` is touched | `HTTP_EXEMPT` | One constant; reviewer sign-off; option B avoids it |
| The Privacy nav drifts from the service flag gates | chrome | `privacy_links` plus a flag-combination test |
| Consent regresses | Phase 10 | Last, optional, with a separate reviewer pass |
| The stylesheet is stale after a deploy | asset route | Fingerprinted name; HTML is `no-store` |

## 8. Decisions needed from the user

### Recorded status (rev 4, 2026-11-12)
- **Decisions:** the user answered "Accept defaults", so D1-D12 are accepted as the recommended defaults:
  - D1 Ledger as designed.
  - D2 system font stacks.
  - D3 fingerprinted stylesheet route.
  - D4 top bar and tab bar, with Privacy shown per its flags.
  - D5 no sign-out in the chrome.
  - D6 popover sheets, no `motion.js`.
  - D7 source copy only for erasure and consent. Other new copy is allowed but optional.
  - D8 keep the grant forms.
  - D9 extras out of scope.
  - D10 consent last and optional.
  - D11 apply the join-page fix.
  - D12 preview helper allowed.
- **Progress (rev 5):** Phases 0-4 are implemented and reviewed. Phases 2, 3 and 4 each end with Verdict: APPROVE (`reviewer-collective-ui-integration-phase4.md` line 110). Logs:
  - `agent-logs/implementation-collective-ui-integration-phase{0,1,2,3,4}.md`
  - `agent-logs/reviewer-collective-ui-integration-phase{0,1,2,3,4}.md`

  The phase 0 and phase 1 reviewer logs end with REQUIRED CHANGES (small: test-only and CSS-only). The orchestrator verified the fixes, and the later phase reviews (2-4) exercised them, since they ran the 0.4 snapshot tests and the stylesheet.
- **Create forms:** they use `label.field` plus a wrapper `div.form--well`. The design's classes on `<form>` and `<input>` are forbidden by hard rule 1.
- **"Your agents here" rail:** it stays out of the workspace page, because it would need a new data fetch (hard rule 2).
- **Gate 0 wording for mypy:** "no new errors versus the `866d233` baseline of 16 errors in 7 files". The baseline errors are all in untouched test files; see `agent-logs/reviewer-collective-ui-integration-phase0.md`. This applies to command A in section 6 and to every later gate.
- **`_delete_form` presentation classes:** per 3.2 (rev 4), referenced from 4.4 and 6.1.

### Original decision list (kept for reference)

- **D1:** Adopt the "Ledger" direction as designed? That includes monospace and the hatch mark for all peer text, even in `<h1>`. The earlier, unapproved plan ruled that out.
- **D2:** Fonts: system font stacks now (recommended), or self-host Bricolage Grotesque, Source Sans 3 and JetBrains Mono? Self-hosting is OFL-licensed, but adds binary files, licence files and `font-src 'self'`.
- **D3:** CSS delivery: a fingerprinted same-origin stylesheet route (recommended; it touches `HTTP_EXEMPT` and the route-inventory tests), or inline `<style>` with a per-page sha256 hash (no new route)?
- **D4:** Add a persistent top bar and phone tab bar? Include a Privacy entry, shown only when the export or erasure flags are on?
- **D5:** Sign-out in the chrome: no (recommended), or yes, accepting that `/logout` answers 204 and the page does not change? A 303 redirect would be a separate change to a security route.
- **D6:** Use confirmation sheets (native popover, same forms) for deleting a workspace, task or agent? Ship `motion.js` (recommended: no)?
- **D7:** New copy, including lead sentences, field hints, peer-frame labels beyond source (such as "Untrusted peer text · …"), empty states, audit action labels and the erasure "What happens" list: approve it as designed, or ship only the source copy (recommended for erasure and consent)?
- **D8:** Agents page: keep showing "Grant workspace read" for every active workspace (current behaviour, recommended), or hide it where access is already granted?
- **D9:** Keep HTML error pages, the erasure HTML status page, the login error banner and the Google brand mark out of this integration (recommended)?
- **D10:** Restyle the OAuth consent page in this round (recommended: last, and optional)?
- **D11:** Approve the join-page fix, so the "Content scan flagged" notice no longer carries `role='status'` ahead of the live status?
- **D12:** Approve the optional non-collected visual-QA helper `tests_collective/ui_preview.py` for gate F?

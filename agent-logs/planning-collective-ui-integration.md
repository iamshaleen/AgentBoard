# Planning log: Agents Collective console UI integration

- Date: 2026-11-12. Role: planning agent. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone; no sub-agents, no parallel work.
- Output: `docs/collective/PLAN_collective_ui_integration.md` (269 lines, sha256 `53ba2818c19958a612496a2cf030213a2a38af44e7d09fb4dbdd808c49a6e903` at hand-off). Status DRAFT: needs the separate Opus plan reviewer (`/plan-eng-review`) before any coding.
- Writes: the plan and this log only. No product code, no tests, no edits to `docs/collective/design/`, `AGENTS.md` (not read) or `graphify-out/`. No commit, push, branch or PR.

## gstack / graphify
- gstack: `/plan-eng-review` is not in this session's skill list; followed its structure by hand (scope, inventory against source, data flow, failure modes, test plan, risks, phased gates). No other skill fit (design skills would call paid providers or write files).
- graphify: `graphify query "collective web pages html render csp" --budget 2500` and `graphify query "_page _delete_form _history_page SecurityHeadersMiddleware HTTP_EXEMPT" --budget 1200`. Both returned mostly unrelated AgentBoard and docs nodes (graph built 2026-11-12, stale for these files). They confirmed the module set but not the details, so I fell back to Read/Grep on `src/agents_collective/` and `tests_collective/`. Source wins. Note: the CLI touches `graphify-out/cache/last_query_stamp` (already modified before this task); I made no other change there.

## What I verified in source (base `866d233`)
- HTML builders: `auth/login.py:login_page`, `auth/consent.py` (`show_consent`, `bootstrap_consent`, `_local_failure`, `_completion_html`), `api/join.py`, `api/console_workspaces.py` (`_page`, `_list_html`, `workspace_page`, `_delete_form`, `_history_page`), `api/console_tasks.py` (`tasks_page`, `task_page`, `_task_forms`), `api/console_agents.py` (`_form`, `_hidden`, `_agents_html`), `api/console_members.py`, `api/console_keys.py`, `api/console_privacy.py`, `api/console_erasure.py`. Data shapes from `api/schemas.py`, `services/agent_service.py:list_for_user`, `services/audit_history_service.py`, `auth/api_keys.py:KeyMetadata.as_dict`.
- Reviewer facts re-checked: login CSP `style-src 'none'`; logout 204; consent fragment without doctype; keys raw JSON `<pre>`; history style hash; `default-src 'none'` CSPs; strict form parsers; task page shows member ids only; one-click Revoke/Disable/Cancel/Release today.
- New findings that shape the plan:
  1. `app.py:SecurityHeadersMiddleware` **overwrites** CSP on `/join*` and invites paths, so a route-only CSP edit has no effect there.
  2. `services/audit_service.py:HTTP_EXEMPT` plus `tests_collective/test_audit_registry.py` require every route to have an audit policy; a new asset route needs an `HTTP_EXEMPT` entry (only `services/` touch; option B avoids it).
  3. `tests_collective/test_workspace_api.py` discovers operations by AST over literal `run_console_operation` calls; refactors must keep them.
  4. Each extra `run_console_operation` writes an audit attempt and spends rate-limit tokens, so names missing from a payload (workspace name on members/invites/history/task pages, account email) are omitted, not fetched.
  5. `_FORMS_JS` targets the first `[role="status"]` and the first `<button>` in a `form[data-kind]`; the join preview already places a "Content scan flagged" `role='status'` ahead of the live status (existing defect, decision D11).
  6. A native form POST from a `Referrer-Policy: no-referrer` page sends `Origin: null`, which fails strict CSRF; with logout's 204 this is why chrome sign-out is a decision, and `test_join_pages.py:498` forbids "Sign out" on `/login?join=1`.
  7. Consent `CompletionDocument` test parser allows only `html, head, meta, body, p, a`: the completion page must not be restyled.
  8. Packaging precedent: `src/agents_collective/contract/*.json` ships via hatch and loads with `importlib.resources`.
  9. CI U2 check forbids changes outside `src/agents_collective`, `tests_collective`, `docs/collective` (and logs).
- Design files: all screens load Google Fonts, `review.css`/`review.js` and a `data:` favicon; three load `motion.js` and use popovers; no inline scripts or `style=` attributes; CSS has no `url()`/`@import`/`@font-face`.

## Plan shape
Phases: 0 preconditions, 1 asset pipeline, 2 shared shell + CSP + chrome, 3 workspaces, 4 tasks, 5 members/invites, 6 agents, 7 history, 8 keys/privacy/erasure, 9 login/join, 10 consent (optional), 11 decision-gated extras, 12 close-out. Each phase lists file/function, change, tests, risk, implementer tag and a gate with the CI commands. 11 user decisions (D1-D11).

## Revision 1 (2026-11-12, after review REQUIRED CHANGES)
- Input: `agent-logs/reviewer-collective-ui-integration-plan.md` (R1-R10, S1-S9). Model: Opus 5.5, alone. Edited only the plan and this log.
- Verified each item in source before editing:
  - `test_join_pages.py:147` takes the first `href` (R1).
  - Confirmed `test_task_api.py:62,81`, `test_login.py:618`, `test_workspace_api.py:269`, `test_lifecycle.py:47,141`, `test_audit_history.py:137` and `test_join_pages.py:257,535,908-909,1022,1141` (R2).
  - `:820`/`:1326` regexes lack DOTALL; the exact transfer and leave markup is at `:823-832`/`:1326-1330` (R3).
  - AST `routed` set at `test_workspace_api.py:1129-1138` (R4).
  - `task_page` treats `result` and `tombstoned` as independent conditions (R5).
  - `collective.css` defines `.timeline > li.is-agent/.is-system/.is-delete`, `.what/.code/.when`, `body.has-tabbar`, `.page--narrow`, `.skip`, `[hidden]{display:none !important}`, `.row > .main/.end`, `.sheet .grab` (R6, S3, S5, S8).
  - The 404 envelope carries a request id (R7).
  - The privacy and erasure services gate on flag and `env == "dev"` (`privacy_service.py:46`, `erasure_service.py:78`) (R9).
  - 32 files; the three `variants/task-detail-*.html` have `<style>`; `/join/{aci_token}` is a 303 (R10).
  - `test_app_edge.py:40,52` `_migrated_app`/`_client` (S7).
- Changes:
  - Hard rules: rule 1 tightened (no newlines in forms, mandatory transfer/leave markup); rule 2 extended to `_run`/`_mutate`/`_history_page`; new rule 9 (markup limits from tests) and rule 10 (class coverage).
  - Section 4 test lists rewritten.
  - New decision-free Phase 0.4 (form-contract snapshots + hardening of `:147`, `:152-153`).
  - "What can start before decisions" table.
  - `peer_block` four-case contract; `document()` body class, narrow page, skip link and `show_privacy` plumbing with named callers and a `privacy_links` helper.
  - Middleware `style-src` only on text/html (S1); CSS header sha (S2); `[hidden]` assertion (S3); lint notes (S4); `.grab` only with `motion.js` (S5); visual-QA helper as D12 (S6); named fixtures (S7); row `.main`/`.end` (S8); brief label under D7 (S9).
  - Phase 7 uses the design timeline classes.
  - 4.2 states the "Create task" gate.
  - The 1.5(b) 404 test asserts code, message, absent name and `no-store`.
- New plan sha256: `6d3f591967eb1b1e9f76dd3f423c767df7180be710a162ab943a19382ca56704` (896 lines). Needs re-review.

## Revision 2 (2026-11-12, after "Re-review 1" findings N1-N4)
- Model: Opus 5.5, working alone. No graphify query: the questions were exact file and line checks. Edited only the plan and this log.
- Verified against source:
  - `.audit-timeline` is absent from the design CSS (N1).
  - `MemberNote.note` is a `StrictStr`, `members_page` pre-fills the textarea with it, and a `StrictStr` can carry newlines (N2).
  - Revision 1 called `crumbs` and `sheet` with HTML arguments but defined no escaping contract (N3).
  - `html.parser` attribute tuples lose quoting and attribute order, so they cannot check form markup byte for byte (N4).
  - `key_app` is at `conftest.py:287`.
  - `test_lifecycle.py:46` is the positive `task.deleted` check, `:47` is the `late-claim` check, and `:141` is the negative `task.deleted` check.
- Changes:
  - **N1:** the 1.1(b) alias list gains `.audit-timeline`; Phase 7 removes it in the same change as the `_assert_timeline` rewrite. 2.2 says so.
  - **N2:** hard rule 1 now covers only markup the code emits. Stored values are never altered to satisfy it. The 0.4 snapshot masks textarea contents and option text before the no-newline check.
  - **N3:** a trusted-HTML argument contract, and `crumbs(*items: tuple[str | None, str])` with `href` escaped `quote=True`. The `sheet` signature now takes `keep_label`, and the "Keep" button sits after `</form>`. A unit test checks `<script>`, no double escaping and href quoting. The call sites in 3.2, 4.2 and 4.3 are written out explicitly.
  - **N4:** 0.4 records the raw `get_starttag_text()` for form, input, select, textarea and option start tags, with regex masks for csrf, uuid, id and confirmation values. Parsed data is kept for buttons only.
  - The 0.4 fixtures name `key_app`, and the `test_lifecycle` line numbers are corrected.
- New plan sha256: `42b72597bf32b330347208262cbe61b4665de74f1f0b007b3e7288b60aaca025` (941 lines). It needs re-review.

## Revision 3 (2026-11-12, after "Re-review 2" findings M1-M2)
- Model: Opus 5.5, working alone. No graphify query: these were plan-text checks. Edited only the plan and this log.
- Verified:
  - `_agents_html` emits one `_delete_form` per agent (`console_agents.py:107`).
  - The workspaces list and tasks list emit no delete forms.
  - The workspace page and task detail page each emit one.
- **M1:**
  - 2.1 now defines `sheet_id` as a literal prefix, or a literal prefix plus `-` plus a server id. It must be unique on the page, is escaped with `quote=True` in `id`, `popovertarget` and `aria-labelledby`, and is never peer text.
  - 2.1 also states that per-row sheets occur only on the agents page.
  - 6.1 names `f"del-agent-{aid}"`.
  - New tests:
    - agents page: every `id` and `popovertarget` is unique, and each trigger's sheet holds that agent's `/console/agents/{aid}/delete` form;
    - 2.9 unit test: id, `popovertarget` and `aria-labelledby` match, and `sheet_id` is escaped.
  - 4.4 names `sheet("del-task", …)`.
- **M2:** 4.4 no longer allows `class='peer-input'`. Textarea, input, select and option start tags stay byte-identical; styling goes through wrapper classes.
- New plan sha256: `4881b0a315ac610a297360112446d5d051de604bebc07c2814fcd8b393d7f941` (950 lines). It needs re-review.

## Revision 4 (2026-11-12, small amendment approved in `reviewer-collective-ui-integration-phase3.md` decision 1, accepted by orchestrator)
- Model: Opus 5.5, working alone. Edited only the plan and this log.
- Verified in `src/agents_collective/console_static/console.css`:
  - `.btn--danger` exists (line 497).
  - `.check` exists (line 535).
  - `.check--danger` exists (line 537).
  - The label clause is therefore kept.
- Changes:
  - The 3.2 owner-delete bullet now carries the exact approved wording on `_delete_form` presentation classes. 4.4 and 6.1 reference it.
  - Section 8 gains a "Recorded status" block with:
    - D1-D12 accepted as the defaults ("Accept defaults");
    - Phases 0-3 implemented and reviewed, with the log paths;
    - create forms use `label.field` plus `div.form--well`;
    - the "Your agents here" rail stays out (hard rule 2);
    - the mypy gate wording.
  - The mypy gate wording is "no new errors versus the `866d233` baseline of 16 errors in 7 files". It is applied to Gate 0 and to command A.
  - The status line reads "Approved plan, revision 4".
- Discrepancy flagged:
  - `reviewer-collective-ui-integration-phase0.md` ends with "Verdict: REQUIRED CHANGES"; `-phase1.md` does too.
  - I found no re-approval recorded in those files.
  - The plan records APPROVE for phases 0-1 as the orchestrator's acceptance and notes this.
- New plan sha256: `a7b4adc873505b94e9af4845491eca304e813334ed99a7c3e9cb3dc7730fcf57` (976 lines).

## Revision 5 (2026-11-12, Phase 4 reviewer rulings in `reviewer-collective-ui-integration-phase4.md`, accepted by orchestrator)
- Model: Opus 5.5, working alone. Edited only the plan and this log.
- Verified:
  - `test_task_api.py:510` asserts `"peer result" not in` the page once text is removed.
  - The phase4 reviewer log ends "Verdict: APPROVE" (line 110).
- Changes:
  - 4.3 result and feedback captions are conditional: the "Untrusted peer …" label appears only while text is shown; otherwise the label is "Result" or "Review feedback".
  - `:510` is added to the section 4 must-keep list and to 4.4's "Other tests".
  - The 4.4 heading order is now Claim, Other actions, Submit a result, Review this result.
  - New 4.5 note: state badges show the raw state word, a label map is deferred until the tests are grepped for state words, and field hints stay out.
  - Section 8 status updated:
    - Phases 0-4 done, with the phase4 log paths.
    - The phase 0/1 reviewer logs end REQUIRED CHANGES; the orchestrator verified the fixes, and the phase 2-4 reviews exercised them.
- New plan sha256: `524e4d6a146070da7fd713aa42ea12fd9838394cb6e8b0db90de1a76b9d2c03a` (983 lines).

## Graph
This task changed only docs and logs. Code is unchanged; the graph is stale for the new plan document only.

# Chrome feedback independent review

**REQUIRED CHANGES** · 2026-11-13 · GPT-6.1 Sol assignment · gstack `/review`

1. **Revalidate restored history pages.** `src/agents_collective/api/console_workspaces.py:318` and `:362` render the newly exposed retired workspace context and member IDs. Both `_history_page` render branches (`:338`, `:376`) omit the existing back-forward cache guard (`:49`, enabled for the overview at `:276`). A persisted page can display those fields after the reader loses membership or the affected user is disabled by erasure acceptance. Use the existing restore guard for both branches and cover the history routes in the mounted restore-script assertion. This finding is based on source and the repository’s documented Chrome behavior.
2. **Keep confirmed invitation rows consistent.** `src/agents_collective/console_static/invite-batch.js:105` changes the badge to `revoked` but leaves the server-rendered `Expires …` caption (`src/agents_collective/api/console_members.py:83`, `:157`). The endpoint confirms the postcondition even if another request already revoked the invite (`src/agents_collective/services/invite_service.py:368`). Hide the stale caption until reload or refresh it from authoritative state. Cover the confirmed row in the existing script test.

Fresh-request checks passed source review. History requires active membership or retained ownership, and `workspace.get` is filtered before pagination. Affected IDs require an allowlisted action, same-workspace membership and an enabled user. Erasure acceptance sets `disabled_at` and revokes credentials. Retired names require a clean scan and are escaped. The batch preserves native forms, submits their CSRF tokens sequentially, stops on authorization, CSRF, rate limits and ambiguous outcomes, and keeps unattempted requests separate. Effective CSP allows same-origin assets without inline scripts or styles. Theme persistence, system mode and Agents Collective branding match the approved summary.

Graphify query `audit_history_service invites_page confirm_erasure` located the service and routes. Source and existing tests supplied the evidence. Graphify updated the already-dirty query stamp as a side effect. The orchestrator reported 80 PostgreSQL tests and seven Node tests passed. This review used no duplicate suites or browser automation. Prior Ledger work was outside scope.

## Follow-up verdict

**APPROVE** · 2026-11-13 · Independent GPT-6.1 Sol · gstack `/review`

1. Both empty and populated history branches enable the restore guard in `console_workspaces.py:340` and `:379`. The same-origin deferred script hides the main content on persisted pagehide and reloads on persisted pageshow. Mounted history tests assert the script and exact CSP for empty and populated responses. The policy permits same-origin scripts and styles, keeps the default source at none, and the middleware preserves it on history routes.
2. Only the confirmed revoke branch hides the stale expiry caption in `invite-batch.js:110`. The mixed Node case combines a confirmed revoke, a 409 refusal, a 503 unknown outcome and an unattempted row. It checks that the confirmed form and caption are hidden, the other forms and captions remain visible, and the outcome counts and request order are correct.

Graphify query `history restore revoked Content-Security-Policy render_scope` surfaced the workspace console module. The current source and targeted test assertions supplied the verdict. Graphify refreshed its already-dirty query stamp during the lookup. The gstack update check failed during the preamble.

The user reported 306 SQLite and 80 PostgreSQL tests passed before the final narrow patch, and six focused SQLite and eight Node tests passed afterward. This follow-up was a source and test review without duplicate runs or browser verification.

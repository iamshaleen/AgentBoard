# Collective Ledger UI implementation, phases 6–9

- Model: GPT-6 Luna (`gpt-6-luna`), delegated implementation.
- Skills: Ponytail full; gstack `/qa` startup and focused pytest; Graphify query.
- Graphify query: `console_agents console_workspaces console_keys console_privacy console_erasure login join Ledger UI phases 6 7 8 9`. It located the console page modules and route/service boundaries.
- Plan: `docs/collective/PLAN_collective_ui_integration.md`, revision 7. Recorded Astra-approved amendments before coding and the retired-workspace route clarification during implementation.
- Scope: phases 6–9 only. Reused the existing console helpers, styles, response data, permissions, form contracts and handlers. No service operations, DB reads, schema changes or migrations were added. OAuth consent remains deferred.
- Phase 6: Agents page uses Ledger rows, explicit workspace-read, task-permission and A2A sections, status badges and per-agent delete sheets keyed by server agent ID. Registration form start tag and all form payloads remain unchanged.
- Phase 7: Audit history uses the Ledger timeline with actor/action markers, UTC timestamps, pagination, empty states and deleted-task links. Retired-workspace navigation links only to the workspace list and surviving deleted-history routes.
- Phase 8: API keys use metadata rows with escaped names, UTC expiry status (`expires_at <= now`) and Revoked precedence. The one-time key remains escaped in its response body. Privacy and erasure pages use existing feature gates and handlers.
- Phase 9: Sign-in and join use the existing stylesheet. Peer-provided invitation values use the existing escaping helpers. The flagged scan message is a warning banner without `role=status`, leaving the empty live status first.
- Regression fixes: unique multi-agent delete-sheet targets; flagged join-preview live-status ordering; API-key expiry equality and revoked precedence; retired workspace links omit denied `/history` and follow deleted-task detail links.
- Verification: 3 named regression tests passed, 2 skipped by the existing fixture matrix. Ruff check passed. Ruff format check passed for all 11 touched Python files. No broad suites were rerun, per user direction. The orchestrator ran the earlier PostgreSQL check that passed 232 tests.
- Browser: manual Chrome acceptance remains with the user. No browser automation or app restart was used.
- Review and release: ready for independent review. No commit was created.
- Graph: stale after plan and source changes. Only the graphify-runner may refresh it. The read-only query updated `graphify-out/cache/last_query_stamp`.

## Independent review follow-up

- Delegated implementation. The handoff specified the numbered GPT-6.1 Sol plan and independent GPT-6 Astra approval. The current session does not expose a selectable implementer model ID.
- Read the independent findings and used Graphify, gstack `/qa` for focused functional verification, and Ponytail full. Ran `graphify query 'ws_nav workspace_page join_page login_page keys_page _history_page'` before searching source. The query located the history renderer. Targeted source reads confirmed all eight production fixes were already in the dirty tree.
- Preserved those fixes. Documented the standalone brand flag and reused one task-workspace lookup per agents page. Confirmed the whole-response lifecycle denial assertion was already restored.
- Regression checks cover invitation links for all four roles and role-less pages, per-revoke workspace names and ID fallback, escaped labels, the Account link, the one-time API key and its response title, standalone login branding, join preview width and first flagged status, and timeline markup and stylesheet cleanup.
- Focused SQLite pytest run passed 18 cases with 128 deselected. Ruff lint and format checks passed for the 13 scoped Python files. No browser automation, service restart, commit, PostgreSQL rerun, or full-suite rerun. The graph is stale and ready for the graphify-runner when requested. Handing off for independent review.

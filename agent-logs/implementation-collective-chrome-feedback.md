# Collective Chrome feedback implementation

2026-11-13. Delegated implementation in the existing Ledger worktree. Session model identified as GPT-6. The dispatch supplied the GPT-6.1 Sol plan and GPT-6 Astra approval. This session made no additional agent calls.

## Approved plan and outcomes

1. History now shows “Member role changed” and “Workspace deleted” alongside their stored codes. Existing writes and the retirement redirect stayed in place. Mounted tests cover repeated role requests, a deletion replay, and deletion with a fresh key after retirement.
2. History projects a nullable affected member ID for the five verified member-target actions. A single bounded lookup joins Member to User for targets on the returned page. It limits disclosure to the same workspace and enabled users, including retained memberships after leaving or revocation. Tests exercise eligible revoked membership and suppression for foreign, missing, disabled, and unrelated targets.
3. History excludes `workspace.get` in SQL before pagination. The mounted test confirms successful workspace reads still append audit rows.
4. Retired workspace history uses the existing owner check. It displays the canonical workspace UUID and the current retained name when the content scan is clean. The peer markup escapes the name. The tests cover denial for a nonowner and UUID-only rendering for flagged content.
5. Active invitations have page selection and one enhanced top revoke button. The script hides each individual button on initialization, preserving its form for native fallback. It posts the original form token in sequence and checks the existing JSON response. It stops on authorization, CSRF, rate-limit and ambiguous outcomes and reports all four counts. The request timeout is 30 seconds and is treated as an unknown outcome. The create form stays visible and is disabled only while the batch runs. Mounted tests cover native and JSON revocation, CSRF refusal, active-only controls, and immutable assets. The JS tests exercise initialization, selection, locked controls, sequential requests and stop conditions.
6. The shared document adds system, light and dark controls backed by the existing Fable Ledger tokens. System clears the saved override and lets the CSS media query track OS preferences. Guarded local storage and versioned scripts use same-origin asset routes under the effective HTML CSP. Mounted and JS tests cover the asset, CSP and storage behavior.
7. Shared console and standalone titles and brand headers use Agents Collective.

## Verification and handoff

- Graphify query `audit_history_service` located the history service, operation callers and membership write paths. Source confirmed action strings and current contracts. Graph stale after implementation. No graph rebuild was run.
- gstack `/qa` used the functional API path with isolated pytest fixtures. Ponytail used the existing write paths, form endpoint, theme tokens and asset route.
- SQLite UI and edge sweep with PostgreSQL disabled passed 232 tests. Follow-up sweep with audit, form, lifecycle, membership, invitation and workspace contracts passed 119 tests with 17 skipped. The sweeps overlap. Ruff and `git diff --check` passed. `node --test tests_collective/test_console_scripts.cjs` passed seven tests.
- The orchestrator flagged a mypy error from reusing the workspace label variable for nullable action labels. Renamed the action label variable. `mypy src/agents_collective` passed across 118 source files.
- Independent review and PostgreSQL verification remain for the orchestrator. No browser automation, live database actions, app restart, migrations or commit.

## Independent review follow-up

2026-11-13. Astra approved the two fixes from Sol's independent review. Graphify query `_history_page` located the shared renderer and restore helper. Used gstack QA's functional path and ponytail's smallest scoped change. Graph stale.

1. Both history render branches now enable the existing restore script. Mounted assertions check one script tag and the effective CSP for workspace, task, deleted workspace, deleted task, and empty history pages.
2. Confirmed batch revocations hide only that row's stale expiration caption until reload. The mixed JS test confirms that refused, unknown, and unattempted rows keep their captions.

Targeted SQLite tests passed 6, Node tests passed 8, and Ruff and `git diff --check` passed. No network or auth changes, app restart, or browser automation. The orchestrator's earlier results were 306 SQLite passes with 17 skips, 80 PostgreSQL passes, and 7 Node passes.

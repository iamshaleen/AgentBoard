# Implementation log: Collective UI integration, Phase 0 (steps 0.3 and 0.4)

- Date: 2026-11-12. Role: implementer. Model: **Sonnet 5.5 (`claude-sonnet-5-5`)**. Ran alone: no sub-agents, no parallel tasks (a background pytest run overlapped only with my read-only reading and with small test-file edits made after pytest had finished collecting).
- Plan: `docs/collective/PLAN_collective_ui_integration.md`, revision 3, sha256 `4881b0a315ac610a297360112446d5d051de604bebc07c2814fcd8b393d7f941` (checked with `shasum -a 256` before starting: match). Review log read for context: `agent-logs/reviewer-collective-ui-integration-plan.md`.
- Scope: Phase 0 only (0.3 baseline, 0.4 snapshots + hardening). No Phase 1+, no product code, nothing under `src/`, `docs/collective/design/`, no migrations. No commit, push, branch or PR. `AGENTS.md` not read, written or deleted. `graphify-out/` not edited; `graphify update` not run.

## gstack / graphify
- gstack: `/verify` (check-and-test loop) is the closest fit; I did not invoke the Skill, but ran its content by hand: lint, format, types and the full test suite, and re-ran them after the change. `/test-audit` not run (the new tests are the contract snapshots the plan asks for, not a quality audit).
- graphify: ran `graphify query "console_ui html form pages key_app workspace_app agent_world" --budget 2000`. It returned mostly unrelated AgentBoard and docs nodes (graph is a stale snapshot), but it did point to `api/console_*.py`. I then read source directly (source wins).

## 0.3 Baseline on the untouched tree
Commands (from the worktree root), run before any test file was added or edited:

| Gate | Command | Result |
|---|---|---|
| A1 | `uv run ruff check .` | pass ("All checks passed!") |
| A2 | `uv run ruff format --check .` | pass (422 files already formatted) |
| A3 | `uv run mypy src tests examples tests_collective` | **FAIL, pre-existing: 16 errors in 7 files** (422 source files checked) |
| C | `uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q` | pass: **2198 passed, 1499 skipped, 1 warning, 17m52s; total coverage 91.41%** (gate 90%) |
| D | U2 boundary (the CI "U2 check" commands: three `git diff --exit-code --stat` plus the untracked-files check) | pass (rc 0) |

Notes on the baseline:
- The 16 mypy errors are all in existing `tests_collective` files, none in `src/`: `test_migrations.py:773`, `test_audit_integrity.py:79`, `test_audit_s3_sink.py:412`, `test_audit_checkpoints.py:219`, `test_db_posture.py:13,120,227` (asyncpg has no stubs; `admin.get_settings` not exported), `test_erasure_acceptance.py:285,300,303,313,316,385`, `test_lifecycle.py:320,375,452`. Correction after review: `uv.lock` pins mypy 1.20.2 with no asyncpg stubs and CI uses `uv sync --frozen --all-extras`, so these 16 errors most likely reproduce in CI; they are not a local stub quirk. I did not touch them. Later phases should require "no new mypy errors" rather than "zero mypy errors", unless the reviewer wants these fixed first (needs a decision, see below).
- The 1 warning is an aiosqlite `DeprecationWarning` (default datetime adapter), unrelated.
- The 1499 skips are the Postgres-parametrised variants: `COLLECTIVE_TEST_DATABASE_URL` is unset and no local Postgres (`postgres`, `pg_ctl`, `psql`) is installed. So the CI `collective-postgres` job could not be run locally; the new tests are skipped in the same way on that backend (they run on the `sqlite` variant here).
- Gate B/E/F/G are not part of Phase 0.

## 0.4 Changes

### (a) New file `tests_collective/test_console_form_contract.py` (7 tests, each also parametrised per backend by the existing fixtures; sqlite variants pass, postgres variants skip)
Method (as the plan specifies):
- An `html.parser.HTMLParser` subclass records, per `<form>`: the raw `get_starttag_text()` of the form tag and of every `input`, `select`, `textarea` and `option` start tag inside it, in document order; for `<button>` it records parsed text and whether `disabled` is present (class ignored).
- Only per-render values are masked, with regexes on the raw tag text: `csrf_token` value to `{CSRF}`; `confirmation` value to `{CONF}`; a uuid `idempotency_key` to `{UUID}`; every other uuid (workspace, task, member, agent, invite, key, attempt, review ids, in actions and values, also `delete:<id>`, `console-submit:<id>`, `console-review:<id>`) to `{ID}`.
- Expected values are literal strings in the test (`CSRF`, `IDEM` and per-form literals).
- A separate check, independent of the parser, finds each `<form ...</form>` with `re.DOTALL`, removes textarea contents and option text, and asserts no newline in the rest; it also asserts the count equals the parsed form count.
- Transfer select: option text is recorded only for `<select name='member_id'>` and asserted (`["Synthetic owner · member"]`).
- Also asserted verbatim where the plan or existing tests rely on it: `<label>New owner <select name='member_id' required>`, `<input type='checkbox' data-confirm required> Confirm transfer` / `Confirm leaving`, `<button disabled>Transfer ownership</button>`, bare `<option>admin</option><option>member</option><option>viewer</option>`, and "No other active members are available for ownership transfer.".

Pages covered, and the fixtures used:
- `test_workspace_pages` (`workspace_app`): `/console/workspaces` (create form), `/console/workspaces/{id}` as owner (delete form) and as a non-owner member (no forms).
- `test_tasks_pages_and_every_task_state` (`workspace_app`, author = owner, reviewer joined via `test_members._joined` and set to admin): tasks list as owner (create form), as non-admin member (create form), as viewer (no forms, no "Create task" text); task page in states open (claim, cancel, delete), claimed-by-you (renew, release, cancel, delete, submit), submitted (author: cancel, delete; admin reviewer: cancel, review), reviewed-with-feedback (reviewer: redact; author: delete), and viewer (no forms). The lifecycle is driven through the real JSON console routes with the helpers `test_tasks.submission` and `decision`.
- `test_members_and_invites_pages` (`workspace_app`): `/members` as owner without candidates, as owner with a candidate (role, revoke, note, leave, transfer), and as a plain member (note, leave); `/invites` with two invitation rows (two revoke forms) plus the `data-kind='invite-create'` form whose button is `disabled`.
- `test_agents_page_forms` (`agent_world` from `test_agents.py`): `/console/agents` fresh (register, disable, grant read, delete, task-permission grant); after workspace-read and task grants (revoke forms); with messaging on (`a2a_enabled = True`) before and after a messaging grant (`Allow messaging` with the `api_key_id` select, then `Revoke messaging`). Messaging off was covered by the first two stages.
- `test_keys_and_login_pages` (`key_app`, `conftest.py:287`): `/console/keys` with no keys (create form), after creating a key (revoke form + create form with `max='90'`), and signed-in `/login` (sign-out form).
- `test_privacy_and_erasure_pages` (`workspace_app`, flags `personal_export_enabled` and the erasure flags set as `test_erasure_acceptance._enable` does, interactive session from `test_privacy_exports._interactive_session`): `/console/privacy` and `/console/privacy/erasure`.
- `test_join_pages` (`workspace_app`, invitation from `test_invites._workspace/_invite`): `/join` code entry (preview form + cancel, both buttons disabled) and the preview (accept form with `confirmation` hidden input, note textarea, `data-confirm` checkbox, plus cancel).
- The plan names `_migrated_app/_client` as possible fixtures; I used `key_app`/`workspace_app` instead because they already provide signed-in sessions, and the `_migrated_app` app has no sessions.

I confirmed the helpers detect drift with a scratch check (double-quoted attribute in an input is reported as a different raw tag; a newline in a form is caught while a newline inside a textarea is exempt).

### (b) `tests_collective/test_join_pages.py:147`
`re.search(r"href='([^']+)'", ...)` became `re.search(r"rel='next' href='([^']+)'", ...)`.

### (c) `tests_collective/test_join_pages.py:152-153`
The two identical `next_page.text.count("<li>") == 1` assertions became one assertion that counts `<form method='post' action='/console/api/workspaces/{wid}/invites/<36-char id>/revoke'` occurrences on the next page and expects 1. (The plan says "count `/invites/{uuid}/revoke` form actions instead of `<li>`"; the duplicate line is collapsed into a single assertion, since the second was a byte-identical repeat.)

## Verification after the change
- `uv run pytest tests_collective/test_console_form_contract.py tests_collective/test_join_pages.py -q`: 89 passed, 81 skipped (the Postgres variants).
- `uv run ruff check .`: pass. `uv run ruff format --check .`: 423 files already formatted.
- `uv run mypy src tests examples tests_collective`: the same 16 pre-existing errors in the same 7 files (423 files checked, so +1 file); **no new errors**; `mypy` on the two changed files alone: no issues.
- U2 boundary: pass (the changed paths are all under `tests_collective/` and `agent-logs/`).
- Full Collective suite with the coverage gate, after the change: see "Gate 0 result" below.

## Gate 0 result
Run after adding the new tests and the two hardenings (product code untouched):
- ruff check: pass. ruff format --check: pass (423 files).
- mypy: 16 errors in 7 files, identical to the baseline; no new errors.
- `uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q`: **2205 passed, 1505 skipped, 1 warning, 17m53s; coverage 91.45%** (baseline 2198 passed, 1499 skipped, 91.41%). Delta: +7 passed (the new snapshot tests), +6 skipped (their Postgres variants).
- U2 boundary (full CI command incl. untracked-files check): pass.
- Verdict: Gate 0 is green on the untouched product code, except mypy, which was already red at baseline (see "Needs a decision").

## Deviations from the plan
- None blocking. Minor: fixtures chosen as above (`key_app` as the plan says for keys; `workspace_app`/`agent_world` elsewhere); the duplicate `<li>` assertion collapsed to one revoke-form count.

## Needs a decision
- mypy baseline is red on the untouched tree (16 errors in 7 existing test files, local environment). Gate 0 wording "commands A-D all green" cannot hold literally for command A until those are fixed or the gate is restated as "no new mypy errors". Fixing them is outside Phase 0's test-only brief for this task (they are unrelated to the UI work), so I left them.
- The Postgres backend could not be exercised locally (no local Postgres); CI's `collective-postgres` job will run the new tests there for the first time.

## Graph
Graph stale: `tests_collective/test_console_form_contract.py` is new and `tests_collective/test_join_pages.py` changed. I did not run `graphify update` or touch `graphify-out/`; only a graphify-runner agent should refresh it.

## Fixes after review
Review log: `agent-logs/reviewer-collective-ui-integration-phase0.md`. Test-only edits to `tests_collective/test_console_form_contract.py`; no product code. Model Sonnet 5.5.
1. Added `async def _html(client, url) -> str`: asserts status 200 and `text/html` in the content-type, returns the text. Every page GET in the module now goes through it (27 call sites plus the two status-only checks), including the viewer tasks list (and its "Create task" not-in check) and the viewer task page, so an empty-form check can no longer pass on a JSON 403/404. The one remaining `client.get` is the JSON task detail used to read the artifact id.
2. Replaced `"<button disabled>Transfer ownership</button>" in alone` with `re.search(r"<button\b[^>]*\bdisabled\b[^>]*>Transfer ownership</button>", alone)`, so a class on the button no longer breaks the test. `test_join_pages.py:907` left alone.
3. Tightened the csrf and confirmation masks from `[^']*` to `[^']+`.
4. Corrected the mypy explanation above (CI most likely reproduces the 16 baseline errors, so CI's type check is probably already red at `866d233`).
Re-run: ruff check and `ruff format --check` on both touched files pass; mypy on both: no issues; `pytest` on the new module plus `test_join_pages.py`: 89 passed, 81 skipped (Postgres variants). The full-suite and U2 numbers above predate these small test-only edits and were not re-run.

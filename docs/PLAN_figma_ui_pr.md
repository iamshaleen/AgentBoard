# Figma UI PR release plan

1. **Scope and handoff.** Release completed T238/T241/T242/T243 UI, regressions, docs, Figma Make sources, AGENTS.md and associated task logs. Planning only: this agent writes this plan and `agent-logs/ship-plan.md`; no application edits or publication. Use gstack `/ship` with `/plan-eng-review` architecture, scope, coverage and risk guidance. A separate GPT-6 Astra reviewer must approve this plan before the release executor proceeds; this planner does not claim independent review approval.

2. **Remote, branch and base.** Origin is `https://github.com/iamshaleen/AgentBoard.git`; default/base is `main` (parent verified, local origin/HEAD agrees). Keep `claude/figma-wireframes-agentboard-636ff3`, HEAD `812c0f3`. Fetch succeeded; `git rev-list --left-right --count HEAD...origin/main` returned `0 7`. `gh pr list --repo iamshaleen/AgentBoard --head claude/figma-wireframes-agentboard-636ff3 --state all --json number,url,state,baseRefName,headRefName` returned `[]`. Recheck before publication, using approved network escalation if needed. Fetch/assess only: no merge, rebase, branch rename or force push. Main overlaps README.md, docs/INDEX.md, lib/strings.js, views/me.js and views/queue.js under the static UI tree. Review these against fetched main and disclose conflicts/compatibility gaps in the PR; do not overwrite main's work or integrate it without authorization.

3. **Version policy: NO_VERSION.** The read-only command `bun --no-env-file --config=/dev/null run /Users/shaleen/.agents/skills/gstack/bin/gstack-version-bump classify --base main` returned `NO_VERSION`: no VERSION file or .gstack/version-path. No tracked VERSION/CHANGELOG or inspected release rule mandates a bump. pyproject.toml has 0.1.0; the private Figma source package has 1.0.0; neither is a configured release source. Exact version/changelog edits: none. Do not create release files or change manifests. Skip ship Steps 12 remainder and 13; use an unprefixed PR title and version:null.

4. **Freeze and stage exact scope.** Use the manifest below as an allowlist: `git add -- <each literal path below>` (or pass paths as an argv array). Do not use `git add .`, `git add -A`, broad directory adds, or `git commit -a`. Recheck status for concurrent work first; any new path needs classification. The manifest includes all currently visible relevant changes plus these two release planning files. Include `agent-logs/ship-plan-review.md` now. Add the execution log by its exact path once written, reviewed and checked for secrets; record that allowlist amendment before staging. Preserve CLAUDE.md byte-for-byte. Preserve and exclude `graphify-out/cache/last_query_stamp` and all graph outputs. Inspected `.codex/hooks.json`: local PreToolUse hooks invoke an absolute /Users/shaleen graphify binary; this is unrelated machine setup, so preserve and exclude `.codex/`. No hooks/setup edits. Exclude ignored build/dependency artifacts. Inspect `git diff --cached --name-status`, `git diff --cached --check`, and the full staged diff before commit; verify staged paths match the allowlist. Before commit/push, inspect the exact staged file contents (including new logs and Figma sources) and the proposed PR body for real tokens, private keys, passwords and credential-bearing URLs. Stop on a real or unresolved candidate; report only paths/lines, never credential values. No scanner installation or hook changes. Recheck changed payload bytes after any amendment; a prior narrow marker scan does not certify the final payload.

5. **Reuse verification honestly.** `agent-logs/qa-t243.md` records parent final-source results: `node --test tests/test_ui_js/*.test.mjs` (316 passed), `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/test_ui*.py --noconftest -p no:cacheprovider -q` (175 passed), and clean `git diff --check`. `reviewer-t243.md` round 2 approves R1–R3 repairs; QA records parent final dark-control contrast, screenshot and clean-console observations. Reuse as attributed evidence only when tested source/test bytes are unchanged. These logs lack machine fingerprint receipts; do not claim a current gstack verification gate solely from them. If current content identity cannot be established, rerun those two focused suites once and record counts/exit codes against frozen content. Reuse frontend evidence without repeating browser work; disclose unverified system-dark emulation, forced-colors, native 200% zoom and qualified T242 layout coverage. T238 Figma source build evidence is in its task logs; verify its applicability before claiming a build pass.

6. **Bounded review reuse and required checks.** Reuse applicable approved implementation/design reviews and the existing coverage, plan-completion and documentation findings against frozen content. The independent shipping-plan reviewer checked all five T243 repair SHA-256 prefixes against round-2 approval and found matches (app.js, styles.css, app-harness.mjs, app-lifecycle.test.mjs, test_ui_static_lint.py). Retain that approval. Reopen review only for changed reviewed bytes, a concrete release issue or contradictory evidence; absent helper receipts alone do not justify repeated code/design reviews or specialist delegation. Keep required test gates. Existing CI defines frozen sync, Ruff lint/format, mypy, full pytest coverage >=85%, frozen requirements export and strict pip-audit (commands below). Parent reports Ruff lint/format and mypy passed; attribute these results and verify applicability, without claiming missing receipts or audit success.

   Commands: `uv sync --frozen`; `uv run ruff check .`; `uv run ruff format --check .`; `uv run mypy src tests examples`; `uv run pytest --cov=agentboard --cov-fail-under=85 -q`; `uv export --frozen --format requirements-txt --no-hashes --no-emit-project -o <temporary requirements path>`; `uvx pip-audit --strict --no-deps --disable-pip -r <temporary requirements path>`. Reuse current applicable results; do not duplicate the parent's active full-suite run.

   **Current full-suite state (parent supplied, supersedes interrupted run):** escalated session 60226 passed with 3,528 passed, 17 skipped, four warnings and 96.65% coverage (>=85%). All six sandbox socket.bind failures disappeared; Ruff lint/format and mypy passed. This is the pre-dependency-update baseline; post-update required checks remain pending. Strict audit failed on the certifi finding in amendment 9 below.

   **Failure disposition:** collect terminal summary, failing cases, traceback and coverage before deciding. Environment-blocked required tests require an escalated rerun; do not silently waive them. Other unavailable checks stay pending. For suspected preexisting failures, obtain a matching clean-baseline reproduction or equivalent concrete source/test evidence with the same environment/command; record affected cases, baseline revision, evidence and disposition. Do not speculate or classify solely because a failing file was unchanged. In-branch or unclassified failures block publication. Classification does not waive a repository-required gate. An honest draft PR may be appropriate within the user's commit/push/PR authorization only after evidence supports the baseline classification and the executor confirms repository rules allow that disposition; use `gh pr create --draft`, explicitly list failed/pending checks and baseline evidence, and make no ready/green claim. The resolved environment failures do not authorize a draft fallback for the concrete strict-audit blocker. No new code without an approved repair plan and required review. Freeze writers before final checks; planning/log-only changes require scope, whitespace and secrets checks without repeating unchanged application reviews/suites. No paid evals, dependency changes beyond amendment 9, hooks, setup edits or graph refresh.

7. **Commit, push, PR (executor only, after review/gates or the evidenced draft disposition in step 6).** Commit the allowlisted completed work as `feat(ui): implement Figma screens and public account flow`; optional separate `docs: add Codex agent guidance` commit may isolate AGENTS.md and its task log, ensuring all allowlisted paths are ultimately committed. Verify `git show --stat HEAD`, intended content and remaining local-only dirt. Push normally: `git push -u origin claude/figma-wireframes-agentboard-636ff3`. Recheck existing PRs; update a matching open PR rather than duplicate it. Otherwise create with `gh pr create --repo iamshaleen/AgentBoard --base main --head claude/figma-wireframes-agentboard-636ff3 --title 'Implement Figma UI screens, public landing and account flow' --body-file <reviewed temporary body file>`. Body states T238/T241/T242/T243+AGENTS scope, actual checks and evidence attribution, NO_VERSION, base divergence and acceptance limits. Attach every created PR using the app artifact tool. Report PR URL, commit and check status; do not merge, deploy, tag or refresh graph.

8. **Sequence and failure handling.** Plan -> independent plan review -> frozen scope/source review -> verification -> explicit staging -> commit -> normal push -> existing PR recheck/create -> attach/report. All steps are sequential because they share this worktree/index. Main divergence or a non-fast-forward push never authorizes integration/force. Review/verification failures stop publication pending resolution or the explicitly evidenced, repository-permitted draft disposition in step 6; unresolved/environment-blocked checks remain pending. Existing implementation is reused; no new feature, refactor or test framework is planned.

9. **Certifi publication-gate amendment (independent Astra approval required before execution).** Accept one transitive lockfile update solely to clear the required strict dependency audit. This is release-gate resolution within the authorized PR task; it adds no backend feature. Primary recorded output `/tmp/agentboard-ship-audit.log` was read directly: exactly one finding, `certifi 2026.7.22`, `PYSEC-2026-4320`, fixed version `2026.10.19`. No exploitability or application-risk claim is inferred. Current `uv.lock` has certifi 2026.7.22. Installed uv 0.11.2 documents `--upgrade-package`; the exact argument `certifi==2026.10.19` was accepted by an offline `--dry-run` and reached resolution. That dry run could not resolve uncached aiosqlite, so it verifies argument acceptance, not target availability or a successful solve. No lockfile was changed. After approval, verify online resolution with `uv lock --upgrade-package certifi==2026.10.19 --dry-run`, escalating network/cache access when required, then execute exactly `uv lock --upgrade-package certifi==2026.10.19`.

   Allowed dependency edit: repository-root `uv.lock` only. Compare the entire lock delta: only certifi version and its distribution URLs/hashes/sizes/upload metadata may change. Verify certifi resolves exactly 2026.10.19 and all other package records, dependency edges, lock header, sources and resolution markers are unchanged. If uv changes anything else, stop and return the concrete delta for plan review; no blanket upgrade or manual hash invention. Keep pyproject.toml, all manifests, backend/UI source, CI and audit policy unchanged. Preserve the five reviewed repair hashes and existing implementation/design approvals. NO_VERSION remains in force; no project version/changelog edit or audit ignore.

   Once all parent tests have finished, run `uv sync --frozen`; inspect its actual environment delta and verify installed certifi is 2026.10.19. Re-export frozen requirements and rerun the identical strict audit commands in step 6; require exit 0. Because repository CI requires full coverage and the Python environment changed, rerun `uv run pytest --cov=agentboard --cov-fail-under=85 -q` once after sync, using escalation for temporary loopback binds; require >=85% coverage and record actual counts/skips. Confirm the prior lint/type tool versions are unchanged; reuse their passing evidence if unchanged, otherwise rerun the affected Ruff/mypy gate. Reuse the 316-JS pass and browser evidence for unchanged source/test bytes; no browser/design/code-review repetition. Record lock/environment deltas, command results and evidence attribution in `agent-logs/ship-execution.md`; full-suite/audit failures follow step 6, with no source fixes without an approved repair plan. Only after successful required gates, reviewed execution log and staged-content/PR-body secrets checks resume steps 7–8. Include the reviewed certifi lock delta and audit/coverage results in the PR rationale. No audit waiver or draft bypass is granted by this amendment.

## Exact staging manifest

```text
AGENTS.md
README.md
agent-logs/agents-md-2026-10-21.md
agent-logs/architect-t238.md
agent-logs/architect-t241.md
agent-logs/architect-t243.md
agent-logs/coder-t238.md
agent-logs/coder-t241.md
agent-logs/coder-t242.md
agent-logs/coder-t243-core.md
agent-logs/fixer-t241.md
agent-logs/fixer-t243.md
agent-logs/plan-reviewer-t238.md
agent-logs/plan-reviewer-t241.md
agent-logs/plan-reviewer-t242.md
agent-logs/plan-reviewer-t243.md
agent-logs/qa-t241.md
agent-logs/qa-t243.md
agent-logs/reviewer-t238.md
agent-logs/reviewer-t241.md
agent-logs/reviewer-t242.md
agent-logs/reviewer-t243.md
agent-logs/ship-execution.md
agent-logs/ship-plan-review.md
agent-logs/ship-plan.md
docs/INDEX.md
docs/PLAN_T238_figma_wireframes.md
docs/PLAN_T241_figma_eight_ui.md
docs/PLAN_T242_desktop_guide_overflow.md
docs/PLAN_T243_public_landing_account_dark.md
docs/PLAN_figma_ui_pr.md
docs/UI.md
docs/UI_SPEC.md
docs/wireframes/MAPPING.md
docs/wireframes/README.md
docs/wireframes/figma-make/index.html
docs/wireframes/figma-make/package.json
docs/wireframes/figma-make/public/favicon.svg
docs/wireframes/figma-make/src/App.tsx
docs/wireframes/figma-make/src/data.ts
docs/wireframes/figma-make/src/index.css
docs/wireframes/figma-make/src/main.tsx
docs/wireframes/figma-make/src/pages.tsx
docs/wireframes/figma-make/src/ui.tsx
docs/wireframes/figma-make/src/vite-env.d.ts
docs/wireframes/figma-make/tsconfig.json
docs/wireframes/figma-make/vite.config.ts
src/agentboard/ui/static/api.js
src/agentboard/ui/static/app.js
src/agentboard/ui/static/components/queue-summary.js
src/agentboard/ui/static/figma.css
src/agentboard/ui/static/index.html
src/agentboard/ui/static/lib/route.js
src/agentboard/ui/static/lib/strings.js
src/agentboard/ui/static/lib/trends.js
src/agentboard/ui/static/styles.css
src/agentboard/ui/static/views/about.js
src/agentboard/ui/static/views/account.js
src/agentboard/ui/static/views/asset.js
src/agentboard/ui/static/views/board.js
src/agentboard/ui/static/views/find.js
src/agentboard/ui/static/views/landing.js
src/agentboard/ui/static/views/mail.js
src/agentboard/ui/static/views/me.js
src/agentboard/ui/static/views/notfound.js
src/agentboard/ui/static/views/price-history.js
src/agentboard/ui/static/views/queue.js
src/agentboard/ui/static/views/shell.js
src/agentboard/ui/static/views/signin.js
src/agentboard/ui/static/views/task.js
src/agentboard/ui/static/views/trends.js
tests/test_ui_js/account-composition.test.mjs
tests/test_ui_js/account-views.test.mjs
tests/test_ui_js/api.test.mjs
tests/test_ui_js/app-harness.mjs
tests/test_ui_js/app-lifecycle.test.mjs
tests/test_ui_js/dom-shim.mjs
tests/test_ui_js/figma-views.test.mjs
tests/test_ui_js/public-core.test.mjs
tests/test_ui_js/route.test.mjs
tests/test_ui_js/trends.test.mjs
tests/test_ui_static_lint.py
uv.lock
```

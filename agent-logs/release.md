# release agent log

## T-164 - commit and push verified work (2026-10-01)
- Model: claude-sonnet-5-5 (Sonnet 5.5).
- Branch: claude/fervent-tesla-lpumyv. No stash/reset/checkout/restore/rebase/amend/force used. No PR opened.
- Pre-checks: `git status --porcelain` showed only files under src/, tests/, docs/, agent-logs/, examples/ and README.md (nothing unexpected). `graphify-out/` had no changes (not committed; graph remains stale w.r.t. this work). No .env/*.db*/secrets/scratch files untracked-and-unignored; __pycache__, .venv and caches are gitignored. `uv run ruff check .` -> All checks passed (full suite not run; gate already did: docs/reviews/gate-p.md).
- docs/reviews/gate-p/*: 9 PNGs, largest 812,575 bytes (stub-r1-queue.png), total ~2.5 MB (< 5 MB, each < 1 MB) -> committed.
- Commits: (1) feat(money) fc9c52d (tests/test_html_ui.py, a +1 line `price` field on a StatusOut fixture, was grouped here as it follows the money DTO change, not the UI timer fix); (2) fix(ui) 38d9dd6; (3) docs commit incl. this log (hash in final report).

## Later releases (2026-10-01)
- 4ac1f60: orchestrator.md + tasks.md only (cancelled launches note). Tree had ~100 other modified files at the time, left uncommitted then.
- WIP release: committed interrupted coder-ui (T-148) and coder-accounts (T-152) work as UNVERIFIED WIP in two commits, then orchestrator correction + this log. `uv run ruff check .` -> All checks passed. Nothing run beyond ruff. docs/reviews/ui-18/ (71 PNGs, ~20 MB total, one >1 MB) left out of git (over the 10 MB limit) and remains untracked. graphify-out untouched; graph is stale. Model: claude-sonnet-5-5.

- gate-q release: committed finished T-152 (29cd811) and T-148 (4e99fd4) (gate-q PASSED), then gate-q review + logs. Screenshots checked: docs/reviews/ui-18 20 files 4.76 MB, gate-q 8 files 1.08 MB, none > 1 MB. No secrets/.env/db files. graphify-out untouched; graph stale. Model: claude-sonnet-5-5.

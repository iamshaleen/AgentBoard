Model (actually ran): claude-sonnet-5-5

# verifier-s1: gate-s part 1 (T-149 static/suite half, T-157)

- Ran `uv run pytest -q` twice: both 3051 passed / 2 failed / 17 skipped (~150 s), same failures (no flakiness).
- Node suite 230/230 (Node v25.6.1); ruff check/format clean; mypy 48 errors in 7 test files (src clean).
- Bundle 354,875 B vs 358,400 B budget: PASS. llms.txt 13,443 <= 13,500. TOOL_NAMES 17.
- Schema: pre-§18 DB built from 3720805 on a scratchpad temp path; refused by db-check, CLI and app lifespan; `db-reset-dev --force` recovers.
- No `mail-outbox/` created by the suite. Untracked `qid`, `tok_alice` at the root are not from the suite (presumably verifier-s2).
- Failures: tests/test_admin_users.py:493 and :546 (stale vs agentboard-outbox subdir); mypy errors listed in docs/reviews/gate-s1.md.
- Graphify: not queried (orientation not needed; targets known from the task text and grep). Graph untouched; I changed no source, so nothing is stale because of me.
- Output: docs/reviews/gate-s1.md. Verdict: FAIL.

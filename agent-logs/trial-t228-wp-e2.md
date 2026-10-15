# Trial log: T-228 WP-E2 (first real chaos run)

Agent: trial runner (Haiku 5.5). Repo worktree: `agentmesh-agentboard-integration-ab6f30`. No commits, branches or pushes.

## gstack / graphify
- gstack: `/qa-only` loaded for the report structure. Its full procedure (browser setup, charters, surface selection, STOP gates) targets browser and functional QA of an app, not triage of an automated probe, so only its report discipline was applied: report only, no fixes, evidence and repro per finding. No product code changed.
- graphify: not used. Its PreToolUse hook asked for queries; the task needed only the runbook files and the run output. graphify-out/ not written. The graph is not touched by this run.

## Commands run (in order)
1. Read `examples/live_test/claude_code/README.md` (chaos section), `docs/PLAN_T227_T228_skill_and_chaos.md` (WP-E2, section 5), `docs/reviews/T228-WP-C2-review.md`, `agent-logs/coder-t228-wp-c2.md` (Fixes after review).
2. `lsof -iTCP:8794 -sTCP:LISTEN`: port free (rc 1).
3. Server start: removed `examples/live_test/runs/pilot.db*` and `.secrets/agents.json`; `set -a; source pilot30.env; set +a; perl -e 'setpgrp(0,0); exec @ARGV' -- uv run python -m agentboard.main` in the background. PGID 334. `/healthz` 200.
4. `CAP_USD=1.00 MAX_CALLS=200 MINUTES=15 examples/live_test/claude_code/run_chaos.sh` (MODEL not set, script default `claude-haiku-5-5`).
5. Result read: `summary.md`, `findings.jsonl` (empty), `chaos-calls.jsonl` (redacted). Greps for `ab_[A-Za-z0-9_-]{16,}` and `Bearer [A-Za-z0-9._~+/=-]{8,}` returned 0 matches in `summary.md`, `findings.jsonl` and `chaos-calls.jsonl`.
6. Server stopped with `kill -TERM -334` (no KILL needed). Port 8794 free. `ps -g 334` empty.
7. Secret files: both listed in `secret-files` are gone. `.secrets/` directory was empty and removed. `pilot.db*` removed.

## Results
- Session ended by itself at about 05:41 UTC (success, end_turn), not at the 15-minute stop. Spend US$ 0.983 of the 1.00 cap. Calls 39 of 200. No cap fired.
- 18 of 18 tools called. Findings: 0. Judge output empty.
- No reproduction was needed because there were no findings. I checked the 18 error envelopes by hand: all correct refusals, no 5xx, no foreign-queue mutation.
- Coverage gap: every `set_webhook` returned `webhook_encryption_not_configured`, so the SSRF guard was not exercised. The next run needs `WEBHOOK_SECRET_ENC_KEY` on the chaos server.
- Run record: `docs/live-test/runs/20261015T053902Z-chaos-trial/` (summary.md copy, meta.md, findings.md). Raw `chaos-1.jsonl` not copied; it stays in `~/agentboard-smoke/runs/20261015T053902Z-chaos` (0600).

## Status
- Agent-log note: the graph is stale for these docs and logs. Not refreshed (only a graphify-runner does that).
- `oauth.token` untouched. No new token file created.

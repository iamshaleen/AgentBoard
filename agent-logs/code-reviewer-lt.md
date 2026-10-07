Model (actually ran): claude-sonnet-5-5

# code-reviewer-lt — T-204 code quality + correctness (live test T-196..T-199)

- Commit reviewed: cd33b0d. Output: `docs/reviews/code-review-livetest.md` (24 findings: 1 High, 7 Medium, 11 Low, 5 Info). No source files changed, no commits.
- Ran `uv run pytest -q tests/test_livetest_*.py`: all passed. No servers, no API calls. ruff/mypy not run (gate).
- Checked against `src/agentboard` (`operations._membership_worker`/`queue_out`/`get_queue`, `schemas.WorkerOut`/`MembershipWorkerOut`/`StatusPublishBody`, `status_service._check_observation`, `schemas/text.py`, MCP tool list, rate limits) and the claude-api skill (Sonnet 5.5 params).
- Graphify: ran `graphify explain "MembershipWorkerOut"` (helped: confirmed single producer) and `graphify query "publish_status turn_kind is_my_turn lease_remaining_seconds" --budget 1500` (noisy; fell back to Read/Grep). Nothing written to `graphify-out/`.
- Limit: `anthropic` is not installed in the repo venv, so the real-call kwargs were checked against the skill docs, not the SDK 1.11.0 package.

## Re-check (T-205/T-206/T-207)
- Appended "Re-check" to `docs/reviews/code-review-livetest.md`: CR-LT-1..24 -> 19 CLOSED, 4 ACCEPTED, 1 OPEN by design (CR-LT-23, needs the smoke); 13 new findings CR-LT-25..37 (3 Medium: parallel-fetch guard bypass, `max_retries=0` brittleness, no MCP reconnect; 7 Low; 3 Info).
- Ran `uv run --group livetest pytest -q tests/test_livetest_*.py` (276 passed) and the full project suite in the livetest group (3308 passed, 17 skipped). One scratchpad script confirmed CR-LT-25 (12 parallel fetches, 12 store hits).
- Graphify: not used for orientation in this pass (read source directly). Nothing written to `graphify-out/`.

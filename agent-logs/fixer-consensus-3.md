Model (actually ran): claude-sonnet-5-5

# fixer-consensus-3 - T-186 backend consensus (DESIGN_ADDENDUM §18.11, with the plan-review B-1..B-3, S-1, S-4 amendments)

Graphify: `graphify query "consensus quorum status_service"` returned test-fixture noise (graph predates §18);
fell back to Read/Grep. Graph stale: policy.py, rotation/{consensus,state_machine}.py, services/*, models/*,
api/{schemas,operations}.py, webhooks/sender.py, web/{llms_txt,templates/queue.html}.

Done: SL-1 (strict majority, MIN_AGREE 2, debated + one re-verification, attempt columns), SL-2/B-1 (arc pin,
`policy.same_value`), SL-3, SL-8, CR-10, B-2 (attempt-guarded writes), B-3, S-1, `ConsensusRoundOut.rechecking`.
New module `rotation/consensus.py` (shared snapshot + `reverify_or_close`). Tests: test_policy.py,
test_consensus.py (rewritten examples), new tests/test_consensus_debate.py, test_status_trust.py,
test_consensus_api.py, test_demo_agent.py, test_llms_txt.py, schema-check counts (75 / 36), DDL.
Fresh-schema drift: needs `db-reset-dev --force`.

Model (actually ran): claude-sonnet-5-5

# fixer-tests-1 - T-188 (test-only)

Graphify: not used (graph stale for section 18); read source directly. Graph stale: n/a (no src change).

Added: tests/test_consensus.py::TestInheritanceBlocked::test_inheritance_chain_cannot_drift_from_root; tests/test_consensus_debate.py: TestReverificationSnapshot (3), TestInheritanceAndDebate (2 params), TestRechecking (1). Hops use prev*0.981 because prev*0.98 is 2.04% of the lower price, outside the 2% tolerance. busy covered via the one-publish-two-debated-claims path (older closes busy, newer takes pointer); the direct busy=True case already existed. Result: all pass, no xfail, no defect found.

## T-190
F1/F2: test_admin_users.py globs `box/agentboard-outbox`. F3: mypy src tests examples clean (typed `cast` for Settings/confirm_reset kwargs, GoalStatus from agentboard.models, asserts for Optional datetimes, reordered redundant enum asserts, specific `type: ignore[attr-defined]` for monkeypatched module attrs, dropped unused ignores). F4: added in test_consensus_debate.py: test_debates_from_step1_are_decided_after_rotation, test_no_miss_for_the_closed_attempt, test_pct_67_at_least_half_is_debated_not_expired, test_half_of_seats_not_half_of_votes. Bucket-name test already covered by test_t186_accounts.py::test_login_net_is_spent_and_refused_with_the_per_ip_bucket (asserts details["bucket"] == "login") and test_password_reset.py::test_reset_per_ip_bucket_429_with_bucket.

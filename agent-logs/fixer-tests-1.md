Model (actually ran): claude-sonnet-5-5

# fixer-tests-1 - T-188 (test-only)

Graphify: not used (graph stale for section 18); read source directly. Graph stale: n/a (no src change).

Added: tests/test_consensus.py::TestInheritanceBlocked::test_inheritance_chain_cannot_drift_from_root; tests/test_consensus_debate.py: TestReverificationSnapshot (3), TestInheritanceAndDebate (2 params), TestRechecking (1). Hops use prev*0.981 because prev*0.98 is 2.04% of the lower price, outside the 2% tolerance. busy covered via the one-publish-two-debated-claims path (older closes busy, newer takes pointer); the direct busy=True case already existed. Result: all pass, no xfail, no defect found.

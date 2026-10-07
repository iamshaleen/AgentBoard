# investigator-t219 (T-219) - read-only investigation, 2026-10-07

Skills: gstack `/investigate` (Phase 1 root cause + Phase 3 hypothesis test; no fix phase, repo rules override).
Graphify: `query "status_service publish pending corroborated verification goal_status"` (too broad, 593 nodes, only gave
file entry points), `explain can_inherit` (gave policy.py L565, helpful), `affected _consensus_on_publish|_cast_votes|latest_by_platform`
(small, helpful for blast radius). Then Read of source. Graph stale note: I changed no code.
Ran: `.venv/bin/python -m pytest tests/test_consensus.py tests/test_consensus_debate.py tests/test_status_trust.py tests/test_policy.py` = 459 passed.
Scratch repro (not in repo): /tmp/claude-inv-t219/test_repro_t219.py, run with
`.venv/bin/python -m pytest /tmp/claude-inv-t219/test_repro_t219.py -p tests.conftest --rootdir . -c pyproject.toml -s -q`.
Result: reproduces live pattern exactly (T pending; V1 non-deciding agree -> T's publisher met->unverified; V2 deciding ->
T, V1 (attestation, 1 agree of 3 seats), V2 (0 validators) all corroborated, all readers met).
No files under src/ or tests/ modified.

"""A standalone test store for the AgentBoard live test (T-196). Not part of `agentboard`.

Two products, public HTML + JSON product pages, a loopback-only operator control protected by a
bearer token, a JSONL change log (ground truth for detection latency) and an optional scripted
change schedule. Start it with `uv run python -m examples.live_test.store --help`.
"""

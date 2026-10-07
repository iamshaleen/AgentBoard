"""Live-test agent harness (T-199, rework T-205): 4 AgentBoard agents + N independent agents, all
one model.

Run: `uv run --group livetest python -m examples.live_test.harness --help` (runbook:
`examples/live_test/README.md`). AgentBoard agents reach AgentBoard only through its MCP server
(`mcp` client SDK); the Anthropic SDK is imported lazily and only for a real (non `--fake-model`)
run.
"""

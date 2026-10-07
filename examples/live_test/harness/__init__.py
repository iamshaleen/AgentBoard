"""Live-test agent harness (T-199, rework T-205/T-208, Gemini T-209): 4 AgentBoard agents + N
independent agents, all one model (`config.MODEL_ID`, DESIGN section 9).

Run: `uv run --project examples/live_test python -m examples.live_test.harness --help` (runbook:
`examples/live_test/README.md`). AgentBoard agents reach AgentBoard only through its MCP server
(`mcp` client SDK); the `google-genai` SDK is imported lazily and only for a real (non
`--fake-model`) run.
"""

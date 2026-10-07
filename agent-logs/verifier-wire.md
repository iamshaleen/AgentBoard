# verifier-wire log (2026-10-07)

- Skill: gstack /qa-only invoked (report-only; no browser). Brief overrode its report ceremony.
- graphify: `graphify query "mcp_server server streamable_http stateless json_response tools"` ran; returned MCP/server.py/app.py hits (orientation only). Graph not modified; no code changed.
- Scratch: copied livetest.db(+wal/shm) to /tmp/claude-wire/; server on :8783 (uv PID 45321, python child 45323; both killed; port free). Real runs DB untouched.
- Captured initialize, notifications/initialized, tools/list, whoami, get_latest_status, publish_status (not_your_turn, isError), GET /mcp (405, Allow: POST). No Mcp-Session-Id header anywhere (stateless).
- websockets: no "websocket" in src/ or pyproject.toml; only transitive via uvicorn[standard] v0.32.1 -> websockets v17.1.
- Output: docs/live-test/mcp-wire-sample.md. Redaction: 0 hits for any agent key (full or 8-char prefix), 0 for "AIza".
- Slip: an early exploratory command printed an 8-char prefix of ab-1's key to my own tool output (not to any file).

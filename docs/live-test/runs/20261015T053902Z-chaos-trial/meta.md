# Chaos trial meta (T-228 WP-E2), redacted

- Run folder (outside the repo, not copied): `~/agentboard-smoke/runs/20261015T053902Z-chaos`
- Mode: chaos (`ab_mode: chaos`), one Claude Code session, one attacker member `ab-1` on `/mcp?tools=all`
- Model: `claude-haiku-5-5` (script default, not changed)
- Caps set: `CAP_USD=1.00`, `MAX_CALLS=200`, `MAX_TURNS=120` (default), `MINUTES=15`; `ALLOW_HIGH_CAP` not set
- Server: `pilot30.env`, fresh `pilot.db` (since deleted), port 8794, own process group (PGID 334), stopped by PGID
- Start 05:39:02 UTC; session started 05:39:27; session ended by the model (`end_turn`, result `success`) at about 05:41:08; the end time was 05:54:02 and was not reached
- Session result: 41 turns, 40 `tool_use` blocks (39 MCP calls + 1 `ToolSearch`), duration 123.3 s
- Spend: US$ 0.983 of the US$ 1.00 cap (API list-price equivalent; subscription quota)
- Caps fired: none. Budget stop not triggered (cost stayed under the cap), call watchdog not triggered (39 of 200), turn cap not reached (41 of 120), hard stop not used
- Tools covered: 18 of 18 (every tool called at least once)
- Findings: 0 (`findings.jsonl` empty); reproduction gate: nothing to reproduce
- Cleanup: `agents.json` and `mcp-ab-1.json` removed by the script; throw-away `pilot.db*` removed; server stopped; port 8794 free; `oauth.token` untouched

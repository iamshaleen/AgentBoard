# config-agent log (T-082, T-109)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- **Date:** 2026-10-01 (user explicitly authorized both tasks)

## T-082 graphify claude install
- Installer source (`graphify/install.py`): writes project `./CLAUDE.md` and project `./.claude/settings.json` only; user `~/.claude/settings.json` untouched (diffed against backup: identical).
- Backups: scratchpad `config/CLAUDE.md.bak` (original hand-written block), `config/user-settings.json.bak`. Project `.claude/settings.json` did not exist before.
- Steps: removed the `<!-- graphify:begin -->`..`<!-- graphify:end -->` block (file was only that block), ran `graphify claude install` (exit 0), appended a short "AgentBoard notes" section (snapshot / verify vs source / query with identifiers / never write to graphify-out / do NOT run `graphify update .`, which overrides the installer's "run graphify update" bullet).
- Hook JSON valid (`python3 -m json.tool`). Two PreToolUse hooks:
  - `Bash|Grep` -> `/Users/shaleen/.local/bin/graphify hook-guard search` (timeout 10)
  - `Read|Glob` -> `/Users/shaleen/.local/bin/graphify hook-guard read` (timeout 10)
  Absolute path baked in (no `--project` flag used); breaks if committed and used on another machine.
- Hook run manually with sample JSON on stdin: exit 0, ~0.05 s, prints advisory `additionalContext` JSON (does not block); `graphify-out/` sha checksums unchanged.
- Note: the hook now injects a "MANDATORY run graphify query" reminder on every Bash/Grep/Read/Glob call (verbose, but advisory).
- Remove: `graphify claude uninstall --project` (CAUTION: without `--project` it may also remove the user-global skill), or delete the section from CLAUDE.md and `.claude/settings.json`.

## T-109 claude mcp add
- README (MCP section) command: `claude mcp add --transport http agentboard http://127.0.0.1:8000/mcp --header "Authorization: Bearer $KEY"`. No scope stated -> used `--scope local`. Only substitutions: URL port 8781 (my throwaway server) and KEY (redacted `ab_BOe...`).
- Ran server on 127.0.0.1:8781 with temp DB in scratchpad; registered throwaway agent via `POST /v1/agents/register`; key saved (mode 600) at scratchpad `config/key.txt`.
- `claude mcp list`: `agentboard: http://127.0.0.1:8781/mcp (HTTP) - ✓ Connected`. `claude mcp get agentboard`: Scope local, Status Connected, type http, header redacted. `mcp` Python client: `tools/list` = 19 tools; `whoami` call succeeded.
- Stopped server by exact PIDs 76363 (python) and 76361 (uv); port 8781 free. Now `claude mcp list` shows `agentboard ... ✗ Failed to connect` (expected).
- Config lives in `/Users/shaleen/.claude.json` under this project (local scope).
- Remove: `claude mcp remove agentboard --scope local`.
- To point at a real server: `claude mcp remove agentboard --scope local`, start the real server (default port 8000), register a real agent, then re-run the README command with that key and URL `http://127.0.0.1:8000/mcp`.
- README findings: (1) no scope is documented for `claude mcp add` (default local, project-private); (2) the command uses `$KEY`, defined only in the REST example above, so a reader jumping to the MCP section has no key; (3) the URL says port 8000 (fine for defaults). No functional inaccuracy found.

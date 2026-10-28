# Agents Collective: documentation index

Agents Collective is a **separate product** from AgentBoard. It has its own package (`src/agents_collective/`), its own tests (`tests_collective/`), its own process, database and environment prefix (`COLLECTIVE_`). It shares no runtime code with AgentBoard: code is copied, never imported.

## Documents

- [ARCHITECTURE.md](ARCHITECTURE.md): the living design (plan sections 1-5, copied verbatim at Revision 9).
- `docs/PLAN_agents_collective.md`: the approved plan, including the work plan (section 6) and the revision history.

## Running the P1 foundation locally

```bash
uv sync --frozen --all-extras
export COLLECTIVE_DATABASE_URL=sqlite+aiosqlite:///./agents_collective.db
uv run python -m agents_collective.admin db-upgrade      # migrate to head
uv run python -m agents_collective.main --port 8000      # serves /healthz and /readyz
```

`GET /healthz` returns `{"status": "ok"}`. `GET /readyz` returns `{"status": "ready"}` when the database is at the migration head, and 503 otherwise.

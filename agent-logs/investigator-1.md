- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# investigator-1 log: T-128 (register 500)

- 2026-10-01: Read-only investigation. Full report: `docs/reviews/investigation-register-500.md`.
- Result: root cause = stale pre-v1.1 `agentboard.db` (created 2026-09-28 by v1.0 code) used by the default `DATABASE_URL`; `create_all` adds tables, not columns; `agents.disabled_at` missing -> `OperationalError` on the register INSERT -> generic 500. Proven on a copy (old schema 500, fresh schema 201, +3 agents columns 201, +23 columns everything works).
- Same class hits 18/18 other `/v1` ops, HTML pages, MCP (18/19 tools), admin CLI (clean error), DR-2 recovery, T-116 recompute (swallowed), tick, webhook worker, maintenance (logged every pass). `/healthz` still says ok.
- Recommendation: startup schema check + admin `db-check`/guarded `db-reset-dev` + README note + healthz/log-flood fixes; defer Alembic/additive migration.
- Safety: one register probe + healthz to :8000 (user's server PID 83656 untouched, DB untouched: 167,936 bytes, mtime 2026-10-01 00:30:30). My servers: port 8783 only, six uvicorn processes (first PID 84205), all stopped; nothing listening on 8783. Scratch in `.../scratchpad/inv1/`.

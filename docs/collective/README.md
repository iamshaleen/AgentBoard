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

## P2A local Google sign-in

P2A uses Google through the configured Supabase Auth project and keeps user identity and browser
sessions in the local Collective database. Set `COLLECTIVE_SUPABASE_URL` to the hosted project
origin and `COLLECTIVE_SUPABASE_PUBLISHABLE_KEY` to the publishable key supplied by the project
owner. Also set a random `COLLECTIVE_TOKEN_PEPPER` of at least 32 characters and one valid Fernet
key in `COLLECTIVE_SECRET_ENC_KEY`; hosted login requires both even in development. Use the
configured `COLLECTIVE_PUBLIC_BASE_URL` as the exact browser origin (loopback HTTP is allowed for
local development), and register its `/auth/callback` URL in Supabase Auth. The app never derives
that callback from `Host` or forwarded headers.

Apply the migration and run the app:

```bash
uv run python -m agents_collective.admin db-upgrade
uv run python -m agents_collective.main --port 8000
```

Open `http://127.0.0.1:8000/`; `/` redirects to the Google sign-in entry at `/login`. The local
session lasts eight hours by default. `POST /logout` revokes the app session only; Supabase or
Google sign-out is not performed. The auth-entry implementation is not the P4 workspace console.

Pending login lifetime defaults to 300 seconds and cannot exceed 300. `COLLECTIVE_SECRET_ENC_KEY`
accepts an ordered comma-separated Fernet key ring: the first key encrypts new pending flows, and
all retained keys may decrypt unexpired, unconsumed flows. Add a new first key while retaining old
keys through the pending-flow window; changing the token pepper invalidates existing bindings and
sessions. Key rotation never revives an expired, replaced or consumed flow.

Current repair evidence: 366 tests passed with PostgreSQL enabled, zero skips, 94.71% coverage.
Independent post-fix review is APPROVE, with no required findings. Private ignored local env setup,
local DB head 0002 and pre-auth server/browser smoke passed; the owned app is ready at
http://127.0.0.1:8000/login. Real Google callback is confirmed from the human’s successful-login report
and read-only server-side success audit, linked Google identity and active session. Live authenticated
/auth/me, logout and old-session denial remain unverified; the user session is preserved. See `agent-logs/reviewer-collective-p2a-fixes.md` and
`agent-logs/verifier-collective-p2a-local.md`; P2B remains gated, graph stale.

# P2 planner log — 2026-10-29

Role: delegated P2 planner, parent explicitly selected GPT-6.1 Sol. Runtime model identity is not
independently exposed. No subagents spawned; parent owns separate Astra review then Luna coding.
Output: docs/collective/PLAN_P2_supabase.md. Status: ready for Astra; NOT implementation approval.

Used installed gstack plan-eng-review as proportionate planning framework, graphify query skill,
and Supabase skill at the requested installed path. Read plan-eng-review preamble/review sections;
formal independent review remains parent's task. Skill-start protocol 1 loaded; update check
crashed with unknown update status and live lease contention. Advised /gstack-upgrade; continued.
Routing-injection suggestion ignored because forbidden project file access and extra writes cannot
be authorized by a skill. No project CLAUDE.md or PROJECTCLAUDE.md read/write/delete.

Before code orientation ran:
`"$(cat graphify-out/.graphify_python)" -m graphify query "collective auth session models hub" --budget 2200`.
It found CollectiveSettings/app/db and P1 helpers; output mixed AgentBoard and docs, so source
verification narrowed to src/agents_collective, tests_collective and canonical plan.
Source confirms app has health/readiness routes, audit-only model, migration 0001, token/bucket
helpers, address-policy building blocks, no complete login. Official SDK installed/locked at 2.3.0;
inspected auth settings/provider/routes and existing read-only AgentBoard MCP usage.
Graph query may update its own cache/last_query_stamp; no explicit graph writes/refresh commands
were run. Existing dirty graph state was already present on first status inspection. Graph stale
because this plan/log are new; only graphify-runner may refresh. No cleanup of anyone else's edits.

Supabase search_docs verified hosted PKCE code-exchange semantics, server get_user, OAuth server
separation, standard scopes and default authenticated audience examples. No project mutation,
credential retrieval/output or SQL. Raw REST exchange body needs official contract check in first
adapter step; no guessed implementation claimed verified. Changelog /browse attempt returned
`Daemon busy — process 7687 is alive but did not answer /health within ~8s.` Did not force restart
or disturb parent's browser. Remaining changelog/API check recorded as narrow coder prerequisite.

Parent evidence incorporated: Google enabled/signup enabled via TLS-verified public probe; exact
callback allowlist user-reported; port 8000 free at preflight; modern key held privately; no local
.env.collective yet. Broken temporary Python stdlib is a runtime issue, not product failure.
Parent identified /usr/local/bin/python3.13 and proposed non-destructive uv --allow-existing repair.

Security decisions: browser-bound pending PKCE, server-verified stable UUID local mapping,
no email lookup/link, Google-only provider policy with explicit upstream auto-link trust boundary;
opaque hashed app sessions and CSRF/Origin checks; actual callback query/access/error log redaction;
no Supabase JWT-to-MCP shortcut. No provider secret/service_role needed. Existing helpers reused.
Hermetic tests must isolate both ambient settings and env-file defaults after real local wiring;
Postgres fixture retains COLLECTIVE_TEST_DATABASE_URL. Full isolated SQLite/Postgres evidence and
>=90% Collective coverage required; P1 210/0/95.39 figures remain historical only.

Plan maps old P2 remaining outbound, identity/API key/rate-limit and official stateless MCP work
into explicit future gates without pretending P2A closes P2. Rev12/progress/memory changes are
numbered future implementation tasks, not performed now. Preserved existing Figma/docs/source/
CI/graph work. No tests run for this planning-only change. No branch/commit/push/hosted changes.

Acceptance of this planner deliverable: two requested files written and read back; plan has ordered
file/function/model/migration tasks, security cases, acceptance commands, live human checkpoint,
and separate compatibility gates. Independent Astra verdict is pending in parent conversation.

## Revision 2 — five r1 blockers addressed (2026-10-29)

Only this log and PLAN_P2_supabase.md revised. Reused gstack /plan-eng-review planning checklist
and already-read Supabase skill; no new code orientation, graph query or broad research needed.
Read separate review agent-logs/plan-reviewer-collective-p2-r1.md. Separate Astra re-review is
pending; planner does not approve its own revision. Dispatch model provenance unchanged.

1. CSRF now domain-separated HMAC of verified session credential with required secret even in
   dev; hash only persisted, reconstructible after restart/across tabs. No bearer/hash returned.
2. Exact no-query callback, strict parsed public origin, lowercase wire s256; explicit hostile
   origin/headers/foreign browser/old flow cases. Parent official source proof resolves REST gate.
3. Bounded cleanup on admission and throttled auth reads/logout, 100 rows/table per operation;
   global pending cap and per-user active-session cap, conservative overload. Small seeded singleton
   admission row/table serializes caps across Postgres/SQLite; transaction lock order stated, no
   lock during remote calls. IP limits precede DB mutation. Caps/cleanup/races have tests.
4. Both autouse env isolation AND collective_settings.make preserve PG URL; existing prod test
   callers named. Actual HTTPX Location/header redirect/error logging cases added; any valid 2xx
   needs strict schema. FK policy, no-orphan identity race, migration/audit preservation clarified.
5. Setup instructions target docs/collective/README.md only; root README/U2 baseline unchanged.

Parent evidence supersedes r1 log's historical REST/changelog prerequisites: official auth
openapi.yaml and GoTrueClient.ts confirm exchange JSON, apikey+Bearer user check, lowercase s256,
no apikey query and no default flow append. Official changelog fetched 29 Oct; 12 Oct CBC notice
starts no earlier than 10 Nov, no modern OpenSSL blocker. Verified TLS/certifi retained. These
were parent fetches, not claimed independently repeated. Human live callback still unverified.

No implementation, runtime repair, tests, hosted mutation, branch/commit/push or extra file edit.
Graph stale for amended docs; no graph refresh. Read-back/content assertions verify r2 required
terms and removal of obsolete research/query/README instructions; coding awaits Astra approval.

### R2 minor auth-entry clarification

User requested browser entry at http://127.0.0.1:8000/ to work. Step 7 now specifies
`auth/login.py::router` GET / -> 303 /login; step 9 tests the fixed redirect and unauthenticated
login view after following it. Auth entry only, no P4 console scope. Parent's verified lowercase
s256/fixed callback contract unchanged. Only plan/log edited; no implementation or tests run.

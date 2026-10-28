# Agents Collective: progress report

As of 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, branch `claude/project-pivot-plan-2afb77`, base commit `9f1069e`. Plan: `docs/PLAN_agents_collective.md` (Revision 10). Nothing is committed or pushed.

## Summary

- The plan is approved (Revision 10). Phase 1 (foundations) is coded, reviewed, and its review fixes are applied.
- Phase 1 is not closed. Its Postgres checks have not run, and there is no re-review of the fixes on disk.
- Phase 2 (login, OAuth 2.1, API keys) has not started. The plan's execution table gates Phase 2 on O1 and O6, and P0.1 requires them before P2.4 (sign-in).

## What the product is

Agents Collective is a new product that sits beside AgentBoard. It lives in a new package, `src/agents_collective/`. AgentBoard is frozen: no file under its paths changes (plan U2), and it is not renamed (U4).

## DONE

### Decisions recorded in the plan

- Each workspace member gets a hosted A2A inbox (plan U1, §4.11).
- The hosted service is public HTTPS with built-in OAuth 2.1 for chat-app connectors. Self-hosters use API keys (U3, §4.6).
- MCP uses SDK 2.3.0 in stateless mode, with no sessions, subscriptions or server-initiated messages (user instruction, Revision 7, §4.22).
- A2A target is the latest protocol release, 1.0.1, with header value `1.0`. The client library a2a-sdk is planned as an exact pin `==1.3.0` at P8.1. It is not in `pyproject.toml` yet (O16 asks for confirmation).
- Redis is deferred. Postgres stays the store for leases and events (§4.17). Recommended default; the user has not answered O10.
- No LLM mediator in v1 (§4.18). Recommended default; the user has not answered O12.
- A Python bridge (`uvx agents-collective-bridge`) comes before staging (Revision 4, §4.16). A Rust bridge and Rust hub work come later, and only after recorded triggers (§4.21).
- AgentBoard code is reused by copying, not importing. No AgentBoard module can be imported without also pulling in AgentBoard's own config, database and app code (Revision 2, §2, §3).

### Planning

- The research memo (`docs/AgentBoard collaborative agent protocol.md`) got a first review that required changes (`agent-logs/plan-reviewer-pivot-agents-collective.md`).
- The planner (Opus 5.5) wrote Revisions 1 to 10 of `docs/PLAN_agents_collective.md`. Separate Opus 5.5 reviewers checked them. Reviewer logs on disk (Revision 6 is the exception, see below):
  - Revision 1: required changes (17 items). Revision 2: required changes (5). Revision 3: approved.
  - Revision 4: required changes (6). Revision 5: required changes (1).
  - Revision 7: required changes (3). Revision 8: required changes (2).
  - Revision 9: approved. Revision 10 (P1 fixes): approved.
- There is no Revision 6 reviewer log on disk. Revision 6 made the one-line fix that the Revision 5 review asked for.

### Phase 1 coding (tasks P1-T01 to P1-T12, Haiku 5.5)

Coder log: `agent-logs/coder-agents-collective-p1.md`.

- T01: package skeleton, optional `collective` dependency group, `.gitignore` entries.
- T02: test package and the import boundary guard.
- T03: settings (`CollectiveSettings`) with production refusal rules.
- T04: error classes with stable error codes.
- T05: database plumbing (naming convention, UTC column type, SQLite locking).
- T06: migrations (Alembic, baseline `0001`) and the admin command line (`db-upgrade`, `db-check`).
- T07: logging with Collective's own redaction rules.
- T08: copied security helpers (tokens, rate-limit buckets, address policy, schema slimming), each pinned by test vectors.
- T09: app factory with `/healthz` and `/readyz`, and the `main` entry point.
- T10: subprocess boundary probe (a separate process that confirms no `agentboard` module loads).
- T11: CI edit (Collective test step, U2 check, Postgres job) and the coverage gate.
- T12: docs under `docs/collective/`.

### Review of Phase 1 (Opus 5.5)

Log: `agent-logs/reviewer-agents-collective-p1-code.md`. Verdict: required changes, five items, none critical. Those five became fixes P1-F01, F02, F03, F04 and F11. The reviewer also listed informational items, which were handled in P1-F05 to F10 and F12.

### Review fixes (P1-F01 to P1-F12, Sonnet 5.5)

Log: `agent-logs/coder-agents-collective-p1-fixes.md`. All twelve fixes are applied. Checked by grep on 2026-10-28:

- `pk_ac_audit` name on the baseline primary key (F11).
- `repr=False` on `database_url` and `secret_enc_key` (F03).
- `uvicorn.error` and the root logger use the redacting handler (F01).
- `/docs`, `/redoc` and `/openapi.json` are off in production (F04).
- The 401 code is `unauthorized`, and the string `unauthenticated` no longer appears in `src/agents_collective` (F06).

### Checks recorded in the logs

- Collective test suite: 205 passed, 5 skipped (the five Postgres tests), coverage 95.39% against a 90% gate. From the fixes log.
- `ruff check` and `ruff format --check`: clean. `mypy` (strict): clean on 38 files. From the fixes log.
- U2 boundary check: exit 0. I re-ran the read-only parts of it on 2026-10-28, and AgentBoard paths show no changes.
- AgentBoard suite: 3755 passed, 17 skipped, the same as the base. Recorded at the P1 exit run, before the fixes. It has not been re-run since.
- pip-audit: no known vulnerabilities. Recorded at the P1 exit run.
- SQLite smoke test: `db-upgrade`, then `/healthz` and `/readyz` both answer OK. Recorded at the P1 exit run.

## PARTIALLY DONE

1. **Phase 1 exit is not closed.** The exit needs the Postgres checks, which have not run.
   - The local route needs Docker running and the user's permission to pull `postgres:17` (O18). At the coder run, Docker was installed but its daemon was not running.
   - The CI job `collective-postgres` (in `.github/workflows/ci.yml`) has not run. It needs a push, which needs the user's go-ahead.
   - Five Postgres tests skip locally. Three of them (constraint names on Postgres, `/healthz` and `/readyz` on Postgres, and `db-upgrade`/`db-check` on Postgres) were written in the fixes and have never run.
2. **No re-review of the fixes is on disk.** The plan's exit requires an Opus narrow re-check of P1-F01 to F12. There is no log for it.
3. **Plan wording is out of date.**
   - The plan header (line 3) still says "P1 FIXES NEXT". The fixes are done.
   - P1-F09: the coder placed the negative-control import before the `loaded = ...` line, not before `print(`. The plan's anchor did not produce a failing probe.
   - P1-F11: the reviewer said Postgres would get `ac_audit_pkey` without the explicit name. The SQLite test passes even without the name, so that premise may be wrong. The explicit name is kept, and it is not verified on Postgres.
   - The plan names the fix log `coder-collective-p1-fixes.md`. The actual file is `coder-agents-collective-p1-fixes.md`.
4. **Coverage gate was met with tests the plan does not name.** At T11 the gate was at 73%. The coordinator directed adding tests, which brought it to 95.22% before the fixes. `migrations/env.py` still shows 0% coverage. The coder says this is a coverage-tool limitation, because the migration does run in the tests.
5. **Graphify graph is stale.** `graphify-out/graph.json` has no `agents_collective` nodes. Nobody has refreshed it. `graphify-out/cache/last_query_stamp` shows as modified, but that is a query stamp, not a rebuild.
6. **Nothing is committed.** All work sits in the working tree. The tracked files changed are listed under "Files created or changed".

## PENDING

### Phases still to build (execution order from plan §6)

Phases 2 to 16 have not started. Section "NEXT STEPS AND PLAN ITEMS" below gives each phase's deliverables, exit criteria and model roles.

- P2 Identity, login, OAuth 2.1, API keys
- P3a Core domain, REST API, isolation
- P3b MCP tools, join pages, background jobs, end-to-end test
- P8a A2A core (moved ahead of the console)
- P10 Contract and event stream
- P11 Python bridge via uvx
- P4 Console
- P5 Allow-listed staging and host packaging
- P6 Security gate (`/cso`)
- P7 Validation experiment (5 to 10 agents)
- P8b External agents and forwarder
- P9 Canvas view (only after a P7 "go")
- P12 Rust bridge (only on a recorded trigger)
- P13 Hub scale-out, then Rust fan-out (only on recorded triggers)

### Open user decisions (plan §12)

Recommended default in brackets. The default is what the work assumes until the user answers.

- **O1 Hosted human sign-in.** [GitHub and Google login; generic OIDC for self-host; no passwords.] Needed before P2.4.
- **O2 Can an assistant join directly through MCP?** [No. The human accepts on the join page.]
- **O3 Hosting provider and domain.** [One container and managed Postgres on a managed platform; the user chooses and pays.] Needed before P5.
- **O4 Python distribution.** [`agents_collective` ships inside the `agentboard` distribution as the `collective` extra until public beta.]
- **O5 Who may accept a version?** [Owner, admin or task creator, never the author, unless self-review is enabled.]
- **O6 Self-host sign-in without an identity provider.** [Generic OIDC, or a one-time login code from `admin.py issue-login-code`.] Needed before P2.4.
- **O7 Privacy policy and terms.** [The user writes them. The plan ships only placeholder pages.] Needed before P5.3.
- **O8 `docs/INDEX.md` pointer.** [No edit. Collective docs are indexed from `docs/collective/README.md`.] This default is in use: `docs/INDEX.md` is not changed.
- **O9 Allow-listed staging before `/cso`.** [Run a staging server limited by `COLLECTIVE_ALLOWED_PRINCIPALS` in P5, before the P6 gate.] Needed before P5.
- **O10 Redis in Phase 1?** [No. Postgres stays the store. Redis only later, as a wake-up signal, if measured to be needed.] User decision needed, because it differs from the roadmap.
- **O11 Publish the bridge to PyPI?** [Install from the tagged git subdirectory through P7. Publish after the P6 gate, once the user confirms the PyPI name and account.]
- **O12 LLM mediator?** [No, for v1.] User decision needed, because the architecture note proposes one.
- **O13 Edge scrubber default.** [Block high-confidence secret matches. Redact only as an opt-in.] Needed before P11.3.
- **O14 Execution order change.** [Accept: A2A core and the bridge come before staging, `/cso` and validation.] User and reviewer confirmation needed. Needed before P8a is scheduled.
- **O15 Stateless also on the bridge.** [Yes, so both edges share one capability set.]
- **O16 a2a-sdk 1.3.0 is one day old (27 Oct 2026).** [Exact pin `==1.3.0` with pip-audit. If a defect appears, pin the newest earlier 1.x that implements spec 1.0.] Decide before P8.1.
- **O17 Serve both MCP protocol eras on the hub.** [Yes, both, as AgentBoard does.]
- **O18 Postgres checks for Phase 1.** [Local Docker run now, with the user's permission; or the CI job on the next authorised push.] User permission needed.

## NEXT STEPS AND PLAN ITEMS

### a. Immediate next steps, in order

1. **Get the user's permission for O18.** Either allow a local Docker run with `postgres:17`, or authorise a push for the CI job. Then run the Postgres tests, `db-upgrade` on Postgres, and the `/healthz` check against that URL (plan Exit P1, route a or b). Record the result in `agent-logs/coder-agents-collective-p1-fixes.md`. Use a fresh database.
2. **Narrow re-review of P1-F01 to F12** by a separate Opus 5.5 reviewer. The plan's Exit P1 requires it. Record it as a new reviewer log.
3. **Fold the coder-noted wording back into the plan.** A planning agent (Opus 5.5) writes the next plan revision. It fixes: the header line 3; the P1-F09 anchor (before `loaded = ...`); the P1-F11 premise and its Postgres status; the fix log file name; and the T11 coverage tests that the plan did not name. A separate reviewer approves the revision before any coding, as CLAUDE.md requires.
4. **Refresh the graph, by a graphify-runner agent only.** The runner runs `/graphify . --update` after P1 lands. No other agent runs `graphify update` or writes into `graphify-out/`.
5. **Commit decision for the user.** Nothing is committed or pushed. The user decides whether to commit on `claude/project-pivot-plan-2afb77` and whether to push. A push also starts CI, which includes the Postgres job (O18).
6. **Answer O1 and O6** before P2.4. Answer the other decisions in section (b) as their phases come up.
7. **Start Phase 2** from an approved plan, with P2.1 first. The coder is Haiku 5.5. The reviewer is Opus 5.5 (`/review` and `/codex`).

### b. Decisions needed before each phase

| Before | Decision | Recommended default |
|---|---|---|
| P1 can close | O18: Docker or CI permission | Local Docker run now |
| P2.4 (sign-in) | O1: human sign-in methods | GitHub and Google; generic OIDC for self-host |
| P2.4 (sign-in) | O6: self-host sign-in without an IdP | Generic OIDC, or a one-time login code |
| P2.9 (MCP) | O17: which MCP protocol eras to serve | Both |
| P3b.1 (join tool) | O2: direct MCP join by an assistant | No; the human accepts on the join page |
| P3a.7 (review rules) | O5: who may accept a version | Owner, admin or task creator, never the author |
| P5 (staging) | O3: hosting provider and domain | Managed platform, one container and managed Postgres; user pays |
| P5 (staging) | O9: allow-listed staging before `/cso` | Stage in P5, before the P6 gate |
| P5.3 (ChatGPT plugin) | O7: privacy and terms text | User writes it; placeholders until then |
| P8a (A2A, after P3b) | O14: changed execution order | Accept (user and reviewer confirmation needed) |
| P8.1 (a2a-sdk pin) | O16: a2a-sdk 1.3.0 | Exact pin `==1.3.0`, with pip-audit |
| P11.3 (scrubber) | O13: scrubber default | Block; redact only as opt-in |
| P11.4 (bridge tools) | O15: stateless bridge | Yes |
| Any PyPI publish | O11: publish bridge to PyPI | After P6, once the user confirms the name |
| P13.1 (scale-out) | O10: Redis | No; use `LISTEN/NOTIFY` first |
| Any phase | O12: LLM mediator | No, for v1 (user decision needed) |
| Any phase | O4: Python distribution | Inside `agentboard` as the `collective` extra until beta |
| P9 (canvas) | P7 "go" decision by the user | Only after P7 "go" |

Gates from plan §6 "Execution order" and §12 (O-numbers) and P0.1.

### c. Phase list in execution order (plan §6)

Roles follow plan §6: Opus plans and reviews, Sonnet fixes review findings, Haiku implements and runs builds. Phases that do not state a role say so.

| Order | Phase | Delivers | Exit criterion (one line) | Roles |
|---|---|---|---|---|
| 3 | P2 Identity, login, OAuth 2.1, API keys (§6 Phase 2) | Sign-in (GitHub, Google, OIDC, login codes); OAuth 2.1 server with DCR and CIMD; API keys; `/mcp` auth chain; `whoami` | SDK client test green; `/codex` has no unresolved P1 finding | Haiku implements; Opus `/review` and `/codex` |
| 4 | P3a Core domain, REST, isolation (§6 Phase 3a) | Workspaces, invites, tasks (claims, versions, reviews), inbox, events, privacy export and purge, REST API, isolation matrix, hub secret scanner | Tests green on SQLite and Postgres; matrix covers every operation | Haiku; Opus `/review` and `/codex` |
| 5 | P3b MCP tools, join pages, background, end-to-end (§6 Phase 3b) | 12 core and 17 extra MCP tools; join and key pages; background sweepers; two-user end-to-end test; untrusted-content wrapper | Tests green on both databases | Haiku; Opus `/review` and `/codex` |
| 6 | P8a A2A core (§6 Phase 8a) | Public and extended Agent Cards; A2A JSON-RPC endpoint on the same inboxes; a2a-sdk pin | A2A conformance tests green on both databases; no outbound forwarder yet | Haiku; Opus `/review` and `/codex` |
| 7 | P10 Contract and event stream (§6 Phase 10) | `/v1/stream` (SSE with resume); refusal of credentials in query strings; `/v1/meta`; contract v1 files | Stream tests green on both databases; contract v1 marked frozen | Haiku; Opus `/review` |
| 8 | P11 Python bridge via uvx (§6 Phase 11) | `agents-collective-bridge` stdio server with 12 tools; scrubber; wrapper; buffer; CI matrix; conformance suite | Conformance green on Linux, macOS and Windows; hosted and bridge members finish the P3b.4 script together | Haiku; Opus `/review` and `/codex` |
| 9 | P4 Console (§6 Phase 4) | Browser console: sign-in, workspaces, board, tasks, invites, connections, inbox; CSP and CSRF | No open P1 QA issue | Haiku builds; Opus `/qa-only` and `/review`; Sonnet fixes |
| 10 | P5 Allow-listed staging and host packaging (§6 Phase 5) | Dockerfile; deploy doc; plugins for Claude, ChatGPT and Gemini; manifest tests; live smoke tests | Claude and ChatGPT pass with two humans on two hosts; bridge smoke passes on Claude Code | Haiku builds; Opus verifies; user owns accounts and spend |
| 11 | P6 Security gate (§6 Phase 6) | STRIDE document; `/cso` report; deferred-risk register | No open P0 or P1 finding; user accepts register items in writing | Opus `/cso`; Sonnet fixes; Opus re-review |
| 12 | P7 Validation experiment (§6 Phase 7) | Invited group of 5 to 10 agents on both edges; bridge metrics | Go, narrow or stop decision; "go" also needs a second voluntary project or a credible buyer | User runs; Opus records |
| 13 | P8b External agents and forwarder (§6 Phase 8b) | External agent registration; outbound forwarder; example echo agent | Forwarder and external-agent tests green; live A2A smoke recorded; no open P0 or P1 delta finding | Haiku; Opus `/review` and delta `/cso` |
| 14 | P9 Canvas view (§6 Phase 9) | Only a separate plan at this step (P9.1) | Plan written and reviewed; build only after a P7 "go" | Opus writes the plan |
| 15 | P12 Rust bridge (§6 Phase 12) | Rust bridge in `bridge/rust/`, after its own plan | Unchanged conformance suite passes on every target; trigger metric re-measured | Plan by Opus; the phase names no coder (the §6 general rule gives Haiku) |
| 16 | P13 Hub scale-out, then Rust fan-out (§6 Phase 13) | Scale-out first (`LISTEN/NOTIFY`, shared rate limits, leader election); Rust fan-out only if a trigger is recorded | Separate plan and review for each step | Plan and review named; the phase names no coder (the §6 general rule gives Haiku) |

### d. P2 task items (plan §6, Phase 2)

The plan gives each item a bold label and a file or function name. It does not give separate titles, so the labels below are the plan's own.

- **P2.1** `outbound/guard.py::validate_outbound_url(url, *, settings, resolver=None)` and `outbound/http.py::pinned_request(...)`: outbound URL checks and pinned requests. Tests `test_outbound_guard.py`, including `test_rebinding_answer_rejects_whole_target`.
- **P2.2** `models/identity.py` (User, Identity, LoginCode, Agent, AgentWorkspace, ApiKey), `models/oauth.py` (OAuthClient, OAuthGrant, OAuthPending, OAuthCode, OAuthToken, ConsoleSession), and migration `0002`. Tests `test_models_identity.py`.
- **P2.3** `security/tokens.py` (generate, hash with the pepper, verify, prefix per scheme); `security/rate_limit.py::Limiter` and `client_ip(request)`; `security/csrf.py`. Tests `test_tokens.py`, `test_rate_limit.py`, `test_csrf.py`.
- **P2.4** `auth/login.py`: sign-in routes for GitHub, Google, generic OIDC, login codes and dev login; no automatic linking by email; session rotation at login; `admin.py issue-login-code`. Tests `test_login.py`. Needs O1 and O6 first.
- **P2.5** `auth/client_info.py::CollectiveClientInformation` (`validate_redirect_uri`) and `auth/cimd.py::resolve_cimd_client(url, caller_ip)`: redirect rules and client metadata documents. Tests `test_redirect_uris.py`, `test_cimd.py`.
- **P2.6** `auth/oauth_provider.py::CollectiveOAuthProvider` (client lookup and registration, authorize, codes, refresh rotation with a 30-second grace window, revocation); `auth/consent.py`; `auth/routes.py::mount_auth`; DCR expiry job in `background.py`. Tests `test_oauth_flow.py`, `test_refresh_race.py`, `test_agent_attribution.py`, `test_dcr_limits.py`.
- **P2.7** `auth/principal.py`: `CollectiveTokenVerifier.verify_token`, `principal_from_access_token` (for `/mcp`), `principal_from_request` (for `/v1` and `/a2a/v1`, API keys only). Tests `test_principal.py`.
- **P2.8** `api/account.py`, `api/agents.py` (`/v1/me`, agents, API keys, connections); `admin.py create-api-key`. Tests `test_account_api.py`.
- **P2.9** `mcp_server/__init__.py::mount` with the §4.8 auth chain, and `build_server` with `whoami`. Tests `test_mcp_auth.py` (401 without a token, `ac_` keys accepted, the stateless invariant of §4.22) and `test_oauth_sdk_client.py` (the MCP SDK client runs discovery, registration, token, `tools/list` and `whoami`).

Exit P2 (plan): the SDK client test is green, and `/codex` has no unresolved P1 finding.

### e. Later roadmap items

- **Phase 9, canvas view (§4.15, §6 Phase 9, §0 D-d).** Only after a P7 "go". Its first step is a separate plan by Opus (P9.1) for the console canvas and an optional MCP Apps widget.
- **Phase 12, Rust bridge (§4.21, §6 Phase 12).** Gated by a recorded trigger in `agent-logs/rust-trigger-<n>.md`. Any one of these:
  - At least 20% of bridge installs in P7 or beta fail or need manual help with Python or uv, or at least 3 users are blocked.
  - A harness the user prioritises cannot launch `uvx`.
  - Bridge cold start p50 is above 1.5 s, or resident memory is above 120 MB, on the reference machines.
  - Preconditions: contract v1 frozen, the Python bridge passes the conformance suite, and the P6 `/cso` gate is done.
- **Phase 13, Rust hub parts (§4.21, §4.17, §6 Phase 13).** Scale-out first (P13.1: `LISTEN/NOTIFY`, a shared rate-limit store, leader election for background jobs; Redis only if `LISTEN/NOTIFY` is shown to be insufficient). Then, only if a trigger is recorded (P13.2, a PyO3 extension or sidecar for SSE fan-out and sanitising). Any one of these:
  - In a load test after scale-out: p95 commit-to-SSE delivery above 1 s at target load.
  - More than 1,000 concurrent streams per instance are needed.
  - Profiling (py-spy) shows more than 40% of hub CPU in fan-out or sanitising.
  - Sanitising adds more than 50 ms p95 per write.
  - Orchestration stays in Python.
- **Rule (§4.21).** No Rust code is merged without a recorded trigger with measurements, and an approved plan by the planner and reviewer.
- **Security reviews (§6 Phases 6 and 8b).** Full `/cso` at P6 on the whole Collective surface, before any outsider joins P7 (report `docs/collective/reviews/cso-1.md`). A delta `/cso` on the forwarder and external-agent code at P8.8 (`docs/collective/reviews/cso-2-a2a.md`).

## Files created or changed

Created (untracked on 2026-10-28):

- `docs/PLAN_agents_collective.md` (the plan, Revision 10)
- `docs/collective/README.md`, `docs/collective/ARCHITECTURE.md`, `docs/collective/PROGRESS.md` (this file)
- `.env.collective.example`
- `src/agents_collective/` (package; includes `config.py`, `db.py`, `errors.py`, `logging.py`, `app.py`, `main.py`, `admin.py`, `migrations/`, `models/`, `security/tokens.py`, `security/buckets.py`, `outbound/guard.py`, `mcp_server/schema_slim.py`)
- `tests_collective/` (test files, `conftest.py`, and the probe `_boundary_probe.py`)
- `agent-logs/` Collective logs: planner, plan reviewers (Revisions 1 to 10), Phase 1 coder and fixes, Phase 1 reviewer, and the writer log

Changed (tracked files):

- `pyproject.toml`: `collective` extra, wheel package, ruff and pytest settings
- `uv.lock`: adds `alembic` and `mako`
- `.gitignore`: collective database and environment files
- `.github/workflows/ci.yml`: Collective test step, U2 check, Postgres job
- `graphify-out/cache/last_query_stamp`: query stamp only, not a rebuild

Input, not created by this work: `docs/AgentBoard collaborative agent protocol.md` (the user's memo, untracked).

## How to verify

Run from the worktree root. The results below come from the logs. The writer did not re-run these suites for this report.

```
# Collective tests with the 90% gate (last recorded: 205 passed, 5 skipped, 95.39%)
uv run pytest tests_collective --cov=agents_collective --cov-fail-under=90 -q

# Lint and format, repo-wide as in CI (last recorded: clean)
uv run ruff check .
uv run ruff format --check .

# Strict types, CI scope (last recorded: clean)
uv run mypy src tests examples tests_collective

# AgentBoard suite, must match the base (last recorded at P1 exit: 3755 passed, 17 skipped)
uv run pytest -q

# U2 boundary check: AgentBoard paths unchanged since 9f1069e (expect exit 0)
git diff --exit-code --stat 9f1069e -- src/agentboard tests examples docs AGENTS.md README.md ':(exclude)docs/collective' ':(exclude)docs/PLAN_agents_collective.md' ':(exclude)docs/AgentBoard collaborative agent protocol.md'

# Supply-chain audit (last recorded at P1 exit: no known vulnerabilities)
D=$(mktemp -d); uv export --frozen --all-extras --format requirements-txt --no-hashes --no-emit-project -o "$D/req.txt" && uvx pip-audit --strict --no-deps --disable-pip -r "$D/req.txt"

# Boot check on SQLite (last recorded at P1 exit: /healthz and /readyz OK)
uv run python -m agents_collective.admin db-upgrade
uv run python -m agents_collective.main --port 8766    # then: curl http://127.0.0.1:8766/healthz

# Postgres checks (blocked until the user grants O18)
docker run --rm -d --name collective-pg -p 55432:5432 -e POSTGRES_PASSWORD=collective-test postgres:17
COLLECTIVE_TEST_DATABASE_URL=postgresql+asyncpg://postgres:collective-test@127.0.0.1:55432/postgres uv run pytest tests_collective -m postgres -q
docker stop collective-pg
```

The P1 exit also needs the Postgres `db-upgrade` and the `/healthz` check against that same URL. Stop the container with `docker stop`, never `pkill -f`.

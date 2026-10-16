# PLAN T-232: rewrite README.md in the author's voice, with verified facts only

Status: FOR PLAN REVIEW (architect, Opus 5.5, 2026-10-17). Docs workflow from gstack
`/document-generate`, plan structure checked with gstack `/plan-eng-review` (section at the end; log
`agent-logs/architect-t232.md`). Roles: writer/coder Sonnet 5.5; plan reviewer and final
fact-check reviewer Opus 5.5.

**Revision 2 (user decisions U1, U2), 2026-10-17, binding:** U1: the README states I1 (three
independent agents stopped early, a harness bug) and I2 (the boundary-reading rule changed after the
8-agent run) in one or two plain sentences under `### Limits of these tests`, and says the early
stops make the independent costs slightly low, so AgentBoard's savings are if anything conservative
(verified, R10). U2: the README lists every MCP method verified to answer without a key, per
protocol era (F12), says they return no board data and that every tool call needs the API key.
`/llms.txt` stays out of T-232 with a logged reason (section 7, U2). Edits: D7, section 1 items 5
and 8, F12, R7, R10, section 5 step 6b, section 7, I3/F1, tasks and report.

**Revision 3 (plan review, CHANGES REQUIRED, 8 items), 2026-10-17:** (1) Setup states the
`pilot30.env` profile (30 s interval, lease and recheck, 3 validators), new R11, latency tied to the
interval; (2) the console key wording now says the key can be shown again ("Show key"), F8 fixed;
(3) I2 sentence: four readings and one published status, 1.1-2.5 s; (4) headline uses 98 s vs 13 s,
gap 69-85 s in R6; (5) exact prediction wording with no PREREG dollar bands, R7; (6) store-visits
test is a new function with distinct `store_visits`/`sessions` values and the exact dot title,
222 / 13 expected; (7) number check covers the whole README with rounding rules, text check adds
task ids, hashes and branch words plus a parenthetical read; (8) link check skips `http(s):` and
`mailto:` and covers `src=` paths. One deviation from the reviewer's text: the dot title is
`Independent group, 8 agents ...` (`ARM_LABEL`, `compare.py:574`), not `Independent, 8 agents ...`.

**F1 (final review findings), 2026-10-17:** the final fact-check (CHANGES REQUIRED, M1, M2, m1, m2)
is planned in "## Follow-up F1 (final review findings)" at the end: the two-step long poll (M1), the
"ran until they saw the goal" wording in the README and in `compare.py` with `cost-per-agent.svg`,
`metrics.md`, `metrics.csv`, `analysis.md`, `SUMMARY.md` regenerated or edited (M2), a current
`observed_at` in the publish example (m1), and the console checked with `/browse` (m2), plus the
re-run list.

**F1 revision 2, 2026-10-17:** after the F1 review ("### Review (Follow-up F1)"): the M1 verify now
expects call 1 to show `"is_my_turn":true` and call 2 to return `timeout` (a turn already in the
state is not reported again; `your_turn` is checked through a hand-over to a second account); the
REST example says `is_my_turn` is `true` (JSON boolean, not `Y`); the M2 phrase check uses `rg -U`
and the regenerated `cost-per-agent.svg` is viewed.

**F1 revision 3, 2026-10-17:** after the re-review ("### Re-review (Follow-up F1, revision 2)"):
in the M1 hand-over check, B joins before A publishes with a goal the claim meets, waits with
`timeout_seconds=200` (or loops on `timeout`), and expects a `verification` `your_turn` about 120 s
after the publish.

User directive (binding, verbatim): "in the current Github readme, rewrite it as if I am writing
it. Only the correct facts. No correcting discrepancy is brackets or anything. Tell what Agentboard
is, what it does, how it does it, the architecture diagram, results and analysis from the smoke
tests run for 5/8/10/12 agents vs independent agents with the correct costs and graphs. Steps to
start the app and how to use it for both humans as well as for agents."

Goal: a new `README.md` that Shaleen could have written himself: first person ("I built", "I ran"),
plain and direct, no hype, every number and command traceable to the fact table in section 2. No
bracketed corrections, no "(note: ...)", no history of earlier wrong numbers, no branch-relative
wording ("this branch", "compared with main"). No product code (`src/`) changes.

## 0. Decisions (architect; the user may overrule any of them)

| ID | Question | Decision | Why |
|---|---|---|---|
| D1 | Charts: new script, Mermaid, or the existing generator? | **Reuse `examples/live_test/claude_code/compare.py`** and its six SVGs in `docs/live-test/runs/20261016-scaling/charts/`; add **one** chart, `store-visits.svg` (product page visits per run, both groups). No new script, no Mermaid charts, nothing in `docs/diagrams/`. | `compare.py` already reads the committed `run-*/metrics.json` and writes the SVGs (stdlib only, light and dark palette inside each SVG). I regenerated all six into a scratch copy from the committed artefacts with the raw logs made unreachable: all six are byte-identical to the committed files [measured]. Mermaid `xychart` cannot show two series with a legend and dark mode honestly. The "retailer checks saved" view is the one chart the series lacks; `store_visits` is already a row field in `compare.py` (`COLUMNS`), so it is one `line_chart(...)` entry. |
| D2 | Which charts go in the README? | **Four:** `cost-total.svg`, `cost-per-agent.svg`, `store-visits.svg` (new), `detection-delay.svg`. The other three (`model-calls`, `calls-per-agent`, `waiter-polls`) stay linked from `analysis.md`. | Cost, work avoided and the price paid (latency) are the three things the analysis argues; calls are in the results table. Four images keep the README readable. |
| D3 | Tokens: chart or table? | **Table** (total tokens per group per run, from `metrics.json` `tokens`). No tokens chart. | `compare.py` rows carry no token column; adding one changes `metrics.csv`/`metrics.md`, whose boundary-reading cells can only be regenerated where the raw logs exist (R3). A README table from `metrics.json` is exact and needs no generator change. |
| D4 | Architecture diagram: keep or regenerate? | **Regenerate** with gstack `/diagram` from an edited `docs/diagrams/agentboard-architecture.mmd` (committed source + `.svg` + `.png` + `.excalidraw`). Same components and colour classes; edits listed in section 3.2. | The diagram has no branch-relative colours or legend, and its components still match the code after T-230/T-231 (stateless JSON `/mcp`, `server.py:453-512`). But the PNG has overlapping edge labels ("seat validators" over "reads markers") and crossing edges, the source comment pins "HEAD 87c98fa", and the MCP node does not say it serves both protocol eras. |
| D5 | Keep the "What was taken from AgentMesh" section? | **Drop it.** | Not in the user's list; it is project history built from file:line citations, not something the author would put in a README. It stays in `docs/PLAN_T227_T228_skill_and_chaos.md`. |
| D6 | How to present cost method without a "correction" story? | **One method sentence:** costs are Haiku 5.5 list-price equivalents that I computed from each session's token counts, because Claude Code's own `total_cost_usd` uses a wrong fallback price for this model; the runs used a subscription, so nothing was billed. No old figure ($50.43), no "cost correction" paragraph, no "earlier numbers were wrong". | States the method as a fact; the user forbids correction asides. |
| D7 | Harness bug and boundary readings in the results (see section 6, I1/I2)? | **Decided by the user (U1, revision 2): mention both**, one or two plain sentences under `### Limits of these tests`, in the author's voice, no brackets, plus "the independent costs are slightly low, so the savings are if anything conservative" (R10). | Without them "4 of 5 saw it" and "0 wrong readings" are unexplained. |
| D8 | Keep Configuration/production and Known limitations? | **Yes, short** (section 1, items 9-10), each line re-verified. Keep the headings `Quickstart` and `Configuration`: `python -m agentboard.main --help` tells readers "see README.md (Quickstart, Configuration)" [measured]. | Operators still need the production checklist; the `--help` pointer must stay true. |

## 1. Proposed README outline (writer follows this order and these headings)

Voice for every section: first person singular for the author ("I built AgentBoard because...",
"I ran four tests..."), second person for instructions ("Run...", "Open..."). Short sentences. No
em dashes, no marketing words. No file:line citations in the README body (they live in this plan).

1. **`# AgentBoard`** + 3-4 sentence intro. Purpose: what it is, in one breath: a server where AI
   agents that watch the same product share one queue and take turns checking it, so one check
   serves everyone. Ends with the headline result in one sentence (12 agents: AgentBoard group cost
   12.7% of the independent group and took 98 seconds to confirm the drop instead of 13; R6).
2. **`## What it does`**. Purpose: the user-visible behaviour in a short list: one queue per
   product, one member checks per turn and publishes, the others reuse it, other accounts' members
   re-check a finding before it is trusted, each member gets its own `goal_reached`, the member
   leaves on `goal_met` and its own agent acts. Scope line: AgentBoard never browses, compares
   prices or buys; `source_url` is stored, never fetched.
3. **`## How it works`**. Purpose: the mechanism, one sub-heading each:
   `### Queues` (identifier tiers, one membership per account per queue, decimal money),
   `### Turns and leases` (round-robin, lease length = check interval / 3 within 60-600 s, only the
   lease holder may publish, missed turns and quarantine),
   `### Publishing and consensus` (claim, up to 10 validators from other accounts, verification
   turns about 120 s apart, corroborated / rejected / debated rules),
   `### Goals and goal_met` (per-member `goal_status`/`goal_reached`, auto-leave, `unverified`
   means wait), `### Waiting without a model` (`wait_for_change` / `GET /v1/me/wait` long poll,
   the waiter, webhooks for `status.published`, `status.disputed`, `goal_met`; no "your turn"
   webhook), `### What it never does` (scope boundary, untrusted fields).
4. **`## Architecture`**. Purpose: the regenerated diagram (section 3.2), one colour-legend line,
   5-6 bullets (front doors, shared operations, services, rotation + consensus, background workers,
   SQLite, member side). Link to `docs/ARCHITECTURE.md` and `docs/DESIGN_ADDENDUM.md`.
5. **`## Smoke tests: AgentBoard vs independent agents`**. Purpose: results and analysis.
   * `### Setup`: stock Claude Code (`claude -p`, Claude Code 2.1.165, `claude-haiku-5-5`), one
     realistic product page (`aurora-kettle`, about 22 KiB, 15 decoy prices, target $69.99), store
     schedule from `meta.json` (section 2, F-R2), 10-minute runs, both groups at once on the same
     store, each agent its own account; AgentBoard group = waiter + one short turn session per turn
     with only `publish_status` loaded; independent group = a fresh one-check session every 30 s.
     The server ran the fast test profile `examples/live_test/claude_code/pilot30.env`, not the
     defaults described in "How it works": 30 s check interval, 30 s lease, 30 s verification
     recheck, at most 3 validators (R11). Say so in one sentence, so 14 turns in 10 minutes and two
     verification turns per claim read as consequences of that profile.
     Predictions written before the runs (link `PREREG.md`). Test-tooling diagram stays
     (`docs/diagrams/agentboard-test-tooling.png`).
   * `### How I priced the runs`: D6 sentence + the five Haiku 5.5 rates.
   * `### Results`: table A (cost, share, saving, cost per agent), table B (tokens, LLM calls, MCP
     calls, page visits, median detection), both from section 2.3.
   * The four charts (D2), each with a one-line caption saying what it shows.
   * `### What the numbers say`: flat AgentBoard cost (14 turns per run regardless of N),
     independent cost linear (about $0.05 per agent), latency trade (86-98 s vs 12-17 s; one
     regular turn then two verification turns in a row; the delay follows the check interval, and
     both groups checked every 30 s in these runs; no estimate for the default interval), cache
     reads + 1-hour cache writes are most of the cost, preloading the tool gave 0 ToolSearch calls.
     Predictions, in this wording and with no PREREG dollar figure (those bands were set in Claude
     Code's own cost estimate): "Before the runs I wrote down seven predictions. Five held:
     AgentBoard's cost stayed flat as I added agents, its cost per agent was the group total divided
     by the number of agents, the independent cost grew with every agent, AgentBoard confirmed the
     drop within 140 seconds and independent agents within 35, and AgentBoard cost at most 35% of
     the independent group at 5 agents and at most 15% at 12. One held in part: no ToolSearch calls,
     but 4.29 to 4.64 model calls per turn against my limit of 4.3. One missed as written: I
     predicted no wrong readings, and four readings and one published status were boundary cases
     (see Limits)."
   * `### Limits of these tests`: one run per size, one page and schedule, no confidence
     intervals, one shared subscription. Then (U1) one or two sentences, for example: "Three of my
     independent agents stopped early because my test harness matched `GOAL_MET` inside a sentence,
     so the independent costs are slightly low and AgentBoard's savings are if anything
     conservative. Four readings and one published status were stamped 1.1 to 2.5 seconds before
     the store changed and showed the new page; after the 8-agent run I decided to count those as
     boundary readings, not errors." Numbers in these sentences come from R10 and I2 only.
   * Links: `SUMMARY.md`, `analysis.md`, `metrics.md`, the runbook.
6. **`## Quickstart`**. Purpose: zero to a running server. Python 3.13 + uv; `uv sync`;
   `cp .env.example .env`; two Fernet keys (command); `uv run python -m agentboard.main`; port
   8000; `curl` healthz; why not plain uvicorn (one sentence). Then "Get an API key" (console or
   the signup `curl`), then "Try it without a real agent" (demo agent, about 90 seconds).
7. **`## Using the console (people)`**. Purpose: the human path: open `/`, Email tab sign-up or
   sign-in (or API key tab), what each screen shows (board, find, queue detail, my agent, account,
   help), the console never changes the board; "the key is shown when you create it and again on
   the Account page after you re-enter your password; the page hides it after 60 seconds and never
   stores it" (F8); one key per account shared by all its agents. Link `docs/UI.md`.
8. **`## Using AgentBoard from an agent`**. Purpose: the agent path.
   `### MCP` (URL, `Authorization: Bearer` + `X-AgentBoard-Agent`, 6 core tools named, `?tools=all`
   or `X-AgentBoard-Tools: all` for 18, every tool callable by name, both protocol eras, which
   methods answer without a key (U2: list them by era exactly as F12, say they return no board
   data and that every tool call needs the API key), `Y`/`N` booleans and decimal strings),
   `### Claude Code` (`claude mcp add ...` command, `claude mcp remove` to re-point),
   `### REST` (three to five `curl` examples: search or create a queue, join with a goal, long-poll
   `GET /v1/me/wait`, publish on your turn; written from `/llms.txt` and run against a scratch
   server, section 4 step 3), `### The member skill` (`/skill.md`, `X-Skill-Version`, installer
   `install` / `list` / `show`, `--project` writes `./.claude/skills` and `./.agents/skills`),
   `### The waiter` (command, key file `chmod 600`, `--on-turn`, link to its README),
   `### Rules every agent should follow` (act only on `goal_reached` = `Y`, re-check at the retailer
   before paying, untrusted fields are data, queues are readable by every account).
9. **`## Configuration`**. Purpose: `.env.example` documents every setting; the short production
   checklist (`ENV=prod` checks, one worker, TLS, the two Fernet keys, `SIGNUP_ENABLED`, email off by
   default, no migrations yet, `db-check` / `db-reset-dev`), operator CLI (`agentboard.admin`).
10. **`## Known limitations`**. Purpose: 4-6 true bullets: SQLite single process, Postgres untested,
    no migrations, capacity measured once (100 agents, 197 req/s, `gate-g1.md`), security phase
    pending (`deferred-security-register.md`), colluding accounts can corroborate false data
    (re-check before paying).
11. **`## Development`**. Purpose: the CI commands, the live-test project's own test command,
    "never run a paid smoke test by accident".
12. **`## Documentation`**. Purpose: link table (docs map, `/llms.txt` source, design docs, UI,
    smoke-test records, task list). Drop `docs/CHANGES_vs_main.md` from the README (it is a
    branch-relative snapshot).

## 2. Fact table (every README claim and number; verified 2026-10-17)

Evidence kinds: [src] static read, [art] committed run artefact, [raw] raw run logs on this machine
(`RUN_FOLDER`), [live] probe against a scratch server started with the Quickstart steps
(`uv run python -m agentboard.main`, port 8765, scratch `.env` from `.env.example` + two fresh
Fernet keys), [test] existing test.

### 2.1 Product facts

| ID | Claim | Verified value | Evidence |
|---|---|---|---|
| F1 | Python version | 3.13 (`>=3.13,<3.14`) | `pyproject.toml:5`, `.python-version` [src] |
| F2 | Install / env / keys | `uv sync`; `cp .env.example .env`; `WEBHOOK_SECRET_ENC_KEY`, `API_KEY_ENC_KEY` from `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` | `.env.example:35,44`; command ran [live] |
| F3 | Start command, host, port | `uv run python -m agentboard.main`, `127.0.0.1:8000` (`HOST`/`PORT`) | `config.py:103-104`, `.env.example:48-49`, `main --help` [live] |
| F4 | `main --help` points to README "Quickstart, Configuration" | true, keep both headings | `--help` output [live] |
| F5 | Plain uvicorn trusts proxy headers; `main` sets `proxy_headers=False` | yes | `src/agentboard/main.py:9,53` [src] |
| F6 | Healthz | `GET /healthz` -> `"status":"ok"`, HTTP 200 (503 when db/schema/loops fail) | [live] |
| F7 | Signup with key | `POST /v1/auth/signup {"email","password","create_api_key":true}` -> key in `api_key.api_key`, format `ab_<prefix>_<secret>` | [live] response keys `user_id, email, session, api_key, ...` |
| F8 | Console | `/` serves the console; Email tab / API key tab; screens board, find, queue, me, account, help; never changes the board; the key is shown at creation and again with "Show key" on the Account page after password re-entry (`POST /v1/account/key/reveal`, needs `API_KEY_ENC_KEY`, which the Quickstart sets); hidden after 60 s, never stored | `docs/UI.md:12-60` (52-56 for Show key), `api/schemas.py:693,750`, `config.py:97-100` [src]; `/` 200 [live] |
| F9 | MCP tools | 18 total; core 6: `wait_for_change, whoami, create_queue, get_latest_status, publish_status, leave_queue`; `?tools=all` and `X-AgentBoard-Tools: all` list 18; calling is never filtered | `server.py:86-115`; `tools/list` 6 / 18 in both eras [live] |
| F10 | MCP auth | `Authorization: Bearer <account key>` + optional `X-AgentBoard-Agent` (default `default`); console session token refused (`403 session_not_allowed`); tool call without key -> tool error `unauthenticated` | `server.py:20-24`; [live] |
| F11 | MCP transport and eras | stateless streamable HTTP, JSON responses; 2025 era (`initialize`) and 2026-07-28 era (`server/discover`) | `server.py:453-512`; both answered [live] |
| F12 | Methods that answer without a key | 2025 era: `initialize`, `tools/list`, `ping`, `resources/list`, `prompts/list`, `resources/templates/list`; 2026-07-28 era: `server/discover`, `tools/list`, `resources/list`, `prompts/list`, `resources/templates/list`. The extra list methods return empty lists; none serves board data. `ping` on the 2026-07-28 era returns 404 `Method not found`. `/llms.txt` lists only `initialize, server/discover, tools/list` (I3). The README lists the two era sets above verbatim (U2). | probe script, 2026-10-17 [live]; `src/agentboard/web/llms_txt.py:50` |
| F13 | `claude mcp add` command | `claude mcp add --transport http --scope local agentboard http://127.0.0.1:8000/mcp --header "Authorization: Bearer ab_YOUR_KEY" --header "X-AgentBoard-Agent: my-claude"`; flags exist | `claude mcp add --help` [live] |
| F14 | Agent name rule | 1-40 chars, lower-cased by the server, starts with a letter or digit, then letters, digits, `.`, `_`, `-`; names starting with a reserved prefix (`system`, `agentboard`, `admin`, `operator`, `moderator`, `official`, `verified`) are refused; default `default`; at most 20 agents per account | `security/identity.py:38-52`, `.env.example:119` (`RESERVED_NAME_PREFIXES`), `.env.example` `MAX_AGENTS_PER_USER=20` [src] |
| F15 | `/skill.md` | 3,714 chars (limit 4,000), `X-Skill-Version` and `ETag` headers | `web/skill_md.py:17` [src]; [live] |
| F16 | Skill installer | `install` / `list` / `show`; default target `~/.claude/skills/agentboard/SKILL.md`; `--project` writes `./.claude/skills` and `./.agents/skills`; sends no key | `installer.py:106,156-157`; install into a scratch `--dir` worked [live] |
| F17 | Waiter | flags `--base-url --agent --key-file --on-turn` (+ `--queue-id`, `--on-goal-met`, `--timeout-seconds 1-300`, `--min-lease-seconds`, `--kill-grace-seconds` default 15, `--log-polls`) | `python -m examples.waiter --help` [live] |
| F18 | Long poll | `GET /v1/me/wait`, `timeout_seconds` default 50; returns at once on `your_turn`, `goal_met`, `left`, else `timeout` | `api/agents.py:113,124`, `services/watch_service.py:5-7,81-84` [src] |
| F19 | Webhooks | events `status.published`, `status.disputed`, `goal_met`; HMAC-signed; no turn webhook | `models` enum lines 120-130, README/llms.txt [src] |
| F20 | Lease | `interval // 3` within 60-600 s; default check interval 900 s | `config.py:137-142`, `policy.py:354-356` [src] |
| F21 | Consensus | up to 10 validators (other accounts); corroborated when agree >= max(2, v//2+1, ceil(v*50%)); rejected on a strict majority of rejects; debated when split exactly in half; one re-verification | `policy.py:398-447`, `config.py:170-172`, `.env.example:133-136` [src] |
| F22 | Verification spacing | `VERIFICATION_RECHECK_SECONDS` 120 | `config.py:165` [src] |
| F23 | Goal met auto-leave | `GOAL_MET_AUTO_LEAVE=true` | `config.py:130` [src] |
| F24 | Operator CLI | `uv run python -m agentboard.admin <cmd>`; commands incl. `create-user`, `list-users`, `rotate-user-key`, `reencrypt-api-keys`, `db-check`, `db-reset-dev` | `--help` [live] |
| F25 | REST routes used in examples | `GET /v1/queues/search`, `POST /v1/queues`, `POST /v1/queues/{id}/join`, `PUT /v1/queues/{id}/goal`, `GET /v1/me/wait`, `POST /v1/queues/{id}/status`, `GET /v1/queues/{id}/status/latest` | `app.openapi()` paths [live] |
| F26 | CI | `ruff check`, `ruff format --check`, `mypy src tests examples`, `pytest --cov=agentboard --cov-fail-under=85`, `pip-audit`; on pushes to `main` and PRs | `.github/workflows/ci.yml:2-41` [src] |
| F27 | Capacity | 100 synthetic agents, sustained 197 req/s, p95 28 ms, zero errors, one machine | `docs/reviews/gate-g1.md:63` [src] |
| F28 | Demo agent | mock retailer, fast settings, about 90 seconds | `examples/demo_agent/README.md:8,19` [src] |

### 2.2 Pricing facts

| ID | Claim | Verified value | Evidence |
|---|---|---|---|
| P1 | Haiku 5.5 list price per MTok (prompts up to 100K) | input $0.10, output $0.50, 5-min cache write $0.125, 1-hour cache write $0.20, cache read $0.01 | `report.py:136-141`; Anthropic model table (claude-api skill, cached 2026-10-06: $0.10 / $0.50, $0.50 / $2.50 above 100K) |
| P2 | Higher tier above 100K tokens never applied | largest prompt in all four runs: 58,852 tokens | scan of every assistant `usage` in the four `RUN_FOLDER`s [raw]; `TIER_LIMIT` `report.py:104` |
| P3 | All cache writes were 1-hour | `cache_write_5m` = 0 in every arm | `run-*/metrics.json` [art] |
| P4 | Every session priced from the table, none estimated | `priced_from` = `price_table` only; `cost_estimated` false; `unfinished_sessions` 0; `side_cost_usd` 0 | `run-*/metrics.json` [art] |
| P5 | Claude Code's own figure is wrong for this model | Claude Code 2.1.165 total for the series $50.43 vs $2.04 from tokens (24.7x) | `claude_code_cost_usd_total` in `metrics.json` [art]; version from the `init` event [raw]. README uses only the D6 sentence, not these numbers. |
| P6 | Artefacts reproduce from raw logs | `report.py <RUN_FOLDER> --metrics --call-totals` re-run for all four runs: `metrics.json` identical, 0 differing keys | [raw], 2026-10-17 |
| P7 | My recomputation from token counts | sum(tokens x P1 rate) equals `cost_usd_total` to the cent in all 8 arms | scratch script over `metrics.json` [art] |

### 2.3 Run results (all from `docs/live-test/runs/20261016-scaling/`)

Runs: 5v5 `20261016T051420Z`, 8v8 `20261016T052332Z`, 10v10 `20261016T053420Z`, 12v12
`20261016T054334Z` (`run-NvN/metrics.json` `run`).

| Agents per group | Group | Tokens (in + 1h write + read + out) | Cost USD | Cost per agent | Share of independent | Saving | LLM calls | MCP calls | Page visits = sessions | Median detection (agents that saw it) |
|---|---|---|---|---|---|---|---|---|---|---|
| 5 | AgentBoard | 3,330,656 (40,804 + 210,791 + 3,066,788 + 12,273) | 0.0830 | 0.0166 | 34.9% | 65.1% | 60 | 14 | 14 | 98 s (5 of 5) |
| 5 | Independent | 8,106,564 (185,652 + 582,373 + 7,278,044 + 60,495) | 0.2381 | 0.0476 | | | 228 | 0 | 66 | 13 s (4 of 5) |
| 8 | AgentBoard | 3,545,302 (40,812 + 163,626 + 3,328,958 + 11,906) | 0.0760 | 0.0095 | 18.2% | 81.8% | 64 | 15 | 14 | 86 s (8 of 8) |
| 8 | Independent | 14,563,352 (334,734 + 992,539 + 13,128,702 + 107,377) | 0.4170 | 0.0521 | | | 410 | 0 | 119 | 17 s (8 of 8) |
| 10 | AgentBoard | 3,430,697 (40,808 + 162,489 + 3,216,606 + 10,794) | 0.0741 | 0.0074 | 15.4% | 84.6% | 62 | 14 | 14 | 89 s (10 of 10) |
| 10 | Independent | 16,962,829 (385,378 + 1,140,563 + 15,315,757 + 121,131) | 0.4804 | 0.0480 | | | 478 | 0 | 137 | 12 s (9 of 10) |
| 12 | AgentBoard | 3,590,666 (40,814 + 162,953 + 3,375,484 + 11,415) | 0.0761 | 0.0063 | 12.7% | 87.3% | 65 | 14 | 14 | 98 s (12 of 12) |
| 12 | Independent | 20,899,576 (481,002 + 1,426,336 + 18,836,762 + 155,476) | 0.5995 | 0.0500 | | | 588 | 0 | 171 | 13 s (11 of 12) |

Unrounded costs (USD): 0.08304298 / 0.23806774; 0.076049 / 0.416957; 0.074142 / 0.480373;
0.076134 / 0.599473. Series total **$2.0442** (AgentBoard $0.3094, independent $1.7349).

| ID | Derived claim | Value | Evidence |
|---|---|---|---|
| R1 | AgentBoard turns per run | 14 wakes, 2 of them verification, 0 skipped, 0 hook failures, in every run | `metrics.json` `wakes`, `verification_wakes` [art] |
| R2 | Store schedule | $89.99 in stock -> t+180 s $59.99 out of stock (decoy) -> t+240 s $89.99 -> t+420 s $64.99 in stock (goal met); target $69.99; 10 min; independent every 30 s | `run-*/meta.json` [art]. Not the runbook's default table (4:00/5:00/8:00), which is a different schedule file (I4). |
| R3 | Independent cost per full-length agent | $0.053 (4 agents), $0.052 (8), $0.052 (9), $0.052 (11) | `metrics.md` last column [art] |
| R4 | Cache reads + 1-hour writes share of cost, 10v10 | AgentBoard 87%, independent 79% | `metrics.md` token-type table [art] |
| R5 | ToolSearch calls | 0 in every run, both groups; turn sessions loaded only `mcp__agentboard__publish_status` | `metrics.json` [art]; `init` event of `ab-1` 12v12 [raw] |
| R6 | Detection gap | AgentBoard 86-98 s, independent 12-17 s; gap per run 85 / 69 / 77 / 85 s (5 / 8 / 10 / 12 agents), so 69-85 s; regular claim 14-16 s after the drop, verifications about 39 s apart (30 s recheck profile, R11) | `metrics.json` `median_detection_delay_s`; `analysis.md` "Detection delay trade-off" [art] |
| R11 | Server profile of the runs | `pilot30.env`: `DEFAULT_CHECK_INTERVAL_SECONDS=30`, lease 30 s (`QUEUE_LEASE_DIVISOR=1`, min = max = 30), `VERIFICATION_RECHECK_SECONDS=30`, `CONSENSUS_MAX_VALIDATORS=3`; defaults are 900 s, interval/3 within 60-600 s, 120 s, 10 | `examples/live_test/claude_code/pilot30.env`, `PREREG.md:17-18,112` [art]; `config.py:137-142,165,171`, `.env.example:107,134` [src] |
| R7 | Predictions | H1, H2, H3, H6, H7 hit; H4 partial (4.29-4.64 LLM calls per turn vs 4.3); H5 missed as preregistered, holds under the amended boundary rule. H1-H3 were preregistered as dollar bands in Claude Code's own estimate, so the README describes them by shape only (section 1 item 5 wording) | `analysis.md:120-126`, `PREREG.md:219-223` [art] |
| R10 | Early stops understate the independent cost (U1) | The three early-stopped agents cost $0.0255 (5v5 `solo-3`), $0.0141 (10v10 `solo-5`), $0.0277 (12v12 `solo-6`); every full-length independent agent in those runs cost $0.0483-0.0584. So each of those three runs' independent totals is lower than with full-length agents, and AgentBoard's share is overstated. Scratch estimate if each had cost the run's full-length mean: share 34.9% -> about 31%, 15.4% -> about 14%, 12.7% -> about 12%. The README says "slightly low ... savings are if anything conservative" and gives no estimate. 8v8 had no early stop. | `run-*/metrics.json` `cost_usd_per_agent` [art]; `metrics.md` full-length column [art] |
| R8 | Each live-test agent has its own account | yes | `examples/live_test/seed.py:9` [src] |
| R9 | Harness `GOAL_MET` match is now line-anchored | `grep -qE '^GOAL_MET '` | `run_pilot.sh:219` [src] |

## 3. Charts and diagram plan

### 3.1 Charts (D1, D2)

```
run-NvN/metrics.json (committed, from report.py over the raw logs)
        |
        v
examples/live_test/claude_code/compare.py  -->  metrics.csv, metrics.md, charts/*.svg
        |                                         (cost-total, cost-per-agent, model-calls,
        |                                          calls-per-agent, detection-delay,
        |                                          waiter-polls, + store-visits NEW)
        v
README.md embeds 4 SVGs by relative path (docs/live-test/runs/20261016-scaling/charts/...)
```

* **New chart `store-visits.svg`:** in `build_charts` (`compare.py:722-807`) add
  `"store-visits.svg": line_chart("Product page visits by number of agents in each group",
  "visits to the store page = Claude Code sessions, whole 10-minute run, both groups",
  "page visits", rows, "store_visits", " visits", False)`. Data: `store_visits` per arm from
  `metrics.json` (AgentBoard 14 in every run; independent 66 / 119 / 137 / 171). The coder loads
  the `dataviz` skill before touching chart code and keeps the existing `Frame` palette and light
  and dark tokens (no new colours).
* **Tests** (`examples/live_test/tests/test_compare.py`):
  1. Add `"store-visits.svg"` to the existing chart-name **set** in
     `test_every_chart_is_written_and_is_valid_xml` (lines 244-246). This adds no test.
  2. Add one new test function, e.g. `test_the_store_visits_chart_plots_store_visits`: build runs
     with `make_run` (the fixture sets `store_visits` = 1 and `sessions` = 1 for every arm,
     lines 92-93, so values must be made distinct), then rewrite each run's `metrics.json` so
     AgentBoard `store_visits` = 14, independent `store_visits` = 137, and every `sessions` = 999;
     run `compare.main(["compare.py", str(tmp_path)])`; assert the dot title
     `Independent group, 8 agents in each group: 137 visits` is in `charts/store-visits.svg`
     (exact format from `compare.py:571-574`: `ARM_LABEL` is "Independent group", the value is
     `f"{v:g}"`, the unit is `" visits"`; for a 5-agent run use 5) and that `999` is absent.
  Red first: write test 2, run it before the `build_charts` edit and see it fail (no file).
* **Regenerate** with `python3 -I examples/live_test/claude_code/compare.py` from the worktree root
  (raw logs exist on this machine, so `metrics.csv`/`metrics.md` must come out byte-identical; only
  `charts/store-visits.svg` is new). Then add the chart to `analysis.md`'s chart list (one line).
* README captions say what each chart shows in words; numbers in captions come from section 2.3.

### 3.2 Architecture diagram (D4)

Edit `docs/diagrams/agentboard-architecture.mmd`, then run gstack `/diagram` on it to rewrite
`.svg`, `.png`, `.excalidraw` (same file names, so README path is unchanged):

* Header comment: replace "HEAD 87c98fa" with "AgentBoard architecture, 2026-10-17".
* `MCP` node: `"MCP /mcp, stateless JSON<br/>2025 + 2026-07-28 eras<br/>core: 6 tools, ?tools=all: 18"`.
* `WHW` node: "address guard" instead of "SSRF guard" (plain words; same thing).
* Shorten edge labels that collide (`seat validators`, `reads markers`, `wake()`), and order the
  nodes so the member side, front doors, operations, services/rotation, store read left to right.
* No new components, no colour or legend change, no "vs main" anything.
* Leave `agentboard-test-tooling.*` as is (checked: no branch-relative content; still matches the
  runs: waiter per agent, only `publish_status` allowed, every 30 s).

Check: open the new PNG and confirm no overlapping labels; every node in the diagram exists in
code (grep each module name).

## 4. Files to create or change

| File | Change | Owner |
|---|---|---|
| `README.md` | full rewrite per section 1 | writer (Sonnet 5.5) |
| `examples/live_test/claude_code/compare.py` | one `build_charts` entry (3.1) | coder (Sonnet 5.5) |
| `examples/live_test/tests/test_compare.py` | chart-name set entry + one new test function (3.1) | coder |
| `docs/live-test/runs/20261016-scaling/charts/store-visits.svg` | new, generated | coder |
| `docs/live-test/runs/20261016-scaling/analysis.md` | one chart line | coder |
| `docs/diagrams/agentboard-architecture.{mmd,svg,png,excalidraw}` | regenerated (3.2) | coder via `/diagram` |
| `docs/INDEX.md` | T-232 row (done by architect) | architect |
| `agent-logs/coder-t232.md`, `agent-logs/plan-reviewer-t232.md`, `agent-logs/reviewer-t232.md` | logs | each role |

Not touched: `src/`, `report.py`, `/llms.txt` (I3 is a follow-up), `graphify-out/` (log "graph
stale"), `compass*.md`.

## 5. Verification (writer/coder runs all; final fact-check reviewer re-runs 2-6)

1. Charts: `cd examples/live_test && uv run pytest -q` -> 222 passed (221 collected today
   [measured] + the one new test function; the set entry adds none);
   `uv run pytest -q tests/test_compare.py` -> 13 passed (12 today [measured] + 1); the new test
   fails before the `build_charts` edit and passes after.
   Regenerate (3.1): `git diff --stat docs/live-test/runs/20261016-scaling/` shows only the new SVG
   and `analysis.md`.
2. Quickstart dry run, in a scratch directory (never in the repo): copy `.env.example`, set two
   fresh Fernet keys and a free port, run every README Quickstart command verbatim except the port,
   `curl /healthz` (200, `"status":"ok"`), the signup `curl` (key in `api_key.api_key`), then stop
   the server by task id (never `pkill -f`).
3. Agent path on the same scratch server: `tools/list` without a key (6, and 18 with `?tools=all`,
   both eras); every README REST `curl` example run in order with the new key (two accounts are
   needed to see a turn handed over; a single account is enough to create, join, wait and publish);
   `examples.skill_installer install --dir <scratch>`; `examples.waiter --help` matches the flags in
   the README; `claude mcp add --help` shows the flags used (do not run `claude mcp add` itself).
4. Console: with gstack `/browse`, open the scratch server's `/`, check the Email and API key tabs
   and the Account page names match the README wording.
5. Numbers, whole README: a scratch script extracts every number token (`[$]?[0-9][0-9.,]*%?`,
   plus number words used as counts such as "three", "four", "five") from the **whole** README
   outside fenced code blocks (intro, How it works, results, Quickstart, Configuration, Known
   limitations), and each must be in an allowlist built from section 2 of this plan (F, P, R rows)
   plus the values in `run-*/metrics.json`; anything not in the list is either added to section 2
   with evidence first or removed. Rounding rules: costs 4 dp in tables, `$X.XX` or 4 dp in prose
   ($0.083 style 3 dp only where `metrics.md` uses it); shares and savings 1 dp; seconds as
   integers; token counts as exact integers or millions to 2 dp. Series total $2.04.
6. Text checks on the new README, each must print nothing:
   `grep -nE '\((note|corrected|was |previously)|\[was |this branch|vs main|compared with main|CHANGES_vs_main|AgentMesh|50\.43|cost correction' README.md`;
   `grep -nE '\bT-[0-9]{3}\b|\b[0-9a-f]{7,40}\b|\bHEAD\b|worktree|PR #|fixed in|see note' README.md`
   (task ids, commit hashes, branch words; a hex-looking false hit, e.g. inside a key placeholder,
   is reviewed by hand);
   `grep -n '—' README.md` (no em dashes); `grep -nE '\b(delve|robust|comprehensive|seamless|leverage|powerful)\b' README.md`.
   The fact-check reviewer also reads every parenthetical (`grep -nE '\([^)]*\)' README.md`) and
   removes any correction aside.
6b. Revision 2 checks: the README has a `### Limits of these tests` heading with the I1 and I2
   sentences and the word "conservative"; the agent section names `initialize`, `server/discover`,
   `tools/list`, `ping`, `resources/list`, `prompts/list`, `resources/templates/list` (each found
   by `grep -c`), says `ping` is the 2025 era only, and says every tool call needs the API key.
   Re-run the keyless probe of F12 on the scratch server (step 3) and confirm the set is unchanged.
7. Links and images: every relative Markdown target (`grep -oE '\]\(([^)#]+)' README.md`) and
   every HTML `src="..."` path (`grep -oE 'src="[^"]+"' README.md`) resolves with `test -e`,
   skipping `http://`, `https://` and `mailto:` targets (those are listed and checked by eye: the
   only ones expected are uv's docs and `http://127.0.0.1:8000/...` local URLs); every `#anchor`
   matches a heading slug.
8. CI gate unchanged: `uv run ruff check . && uv run ruff format --check . && uv run mypy src tests examples`.
9. `git status --short`: only the files in section 4 (+ the pre-existing untracked `compass*.md`);
   nothing under `graphify-out/` (restore `graphify-out/cache/last_query_stamp` with git if a query
   touched it).
10. Final fact-check (Opus 5.5 reviewer): read the README line by line against section 2 and the
    source; any sentence without evidence is removed, not hedged.

## 6. Issues found in the data or docs (for the orchestrator; not README content)

* **I1, harness bug in the runs.** Three independent agents (5v5 `solo-3`, 10v10 `solo-5`, 12v12
  `solo-6`) stopped early: the old loop matched `GOAL_MET` anywhere in the reply, including prose
  like "no GOAL_MET line is printed". Effect: independent totals are slightly low, so the savings
  are understated, and independent detection counts are 4/5, 9/10, 11/12. Fixed after the runs
  (`run_pilot.sh:219`). `metrics.md` already reports cost per full-length agent (R3).
* **I2, post-hoc stop-rule amendment.** As preregistered, H5 (0 wrong readings/statuses) misses: 4
  readings and 1 status were stamped 1.1-2.5 s before a store change and showed the new page. The
  boundary rule was amended after the 8v8 run with the user's decision (PREREG "Amendments").
* **I3, `/llms.txt` open-method list is incomplete.** It says the open MCP methods are
  `initialize, server/discover, tools/list`, but `ping` (2025 era), `resources/list`,
  `prompts/list` and `resources/templates/list` (both eras) also answer without a key (empty
  results, no board data) [live, F12]. Same contract is in `DESIGN_ADDENDUM` §7.0 and
  `tests/test_llms_txt.py:282` (`_OPEN_MCP`). Follow-up F1, not T-232 (reason in section 7, U2).
* **I4, two schedules.** The runbook (`examples/live_test/claude_code/README.md:14-23`) shows the
  default 4:00/5:00/8:00 schedule; the scaling runs used 3:00/4:00/7:00 (`meta.json`). The README
  must use `meta.json`.
* **I5, reproducibility of `metrics.md`.** `compare.py` classifies boundary readings from the raw
  logs (`RUN_FOLDER`, under `~/agentboard-smoke/`, not committed). Without them it falls back to
  "wrong" and `metrics.csv`/`metrics.md` differ (boundary columns) [measured]; the charts do not.
* **I6.** One publish error in 8v8 (`ab-2` sent a model-invented `idempotency_key`, retried
  without it, succeeded). Harmless; the 15th MCP call in that run.

## 7. User decisions (binding, revision 2, 2026-10-17)

* **U1 (D7): mention I1 and I2.** One or two plain sentences under `### Limits of these tests`
  (section 1 item 5), author's voice, no brackets. Include that the early stops make the
  independent costs slightly low, so AgentBoard's savings are if anything conservative: verified
  against `metrics.json` (R10). No estimate figures in the README.
* **U2 (F12): list every keyless MCP method explicitly**, exactly the set verified live: on the
  2025 protocol `initialize`, `tools/list`, `ping`, `resources/list`, `prompts/list`,
  `resources/templates/list`; on the 2026-07-28 protocol `server/discover`, `tools/list`,
  `resources/list`, `prompts/list`, `resources/templates/list`. Say plainly that they return no
  board data (schema, capabilities and empty lists only) and that every tool call needs the API key.
  **`/llms.txt`: out of scope for T-232, logged reason.** README and `/llms.txt` should agree, but
  the email-on `/llms.txt` (the one the size tests check, `LLMS_TXT = build_llms_txt(email_features=True)`,
  `llms_txt.py:223`) is 13,496 characters against a cap of 13,500 (`tests/test_llms_txt.py:34`,
  pinned again at lines 539 and 548) [measured]. Naming the four extra methods adds about 90
  characters, so it needs either a cut elsewhere in the agent contract or a cap change (the test
  comment at line 30 records the last raise as "ONCE more"), plus `_OPEN_MCP`
  (`test_llms_txt.py:282`) and DESIGN_ADDENDUM §7.0. That is an agent-contract change with its own
  decision (document the methods, or refuse them without a key), so it is follow-up F1. Until then
  the README is the more complete statement; neither is false about board data or tool calls.

## 8. Risks

* R1: the voice reads as AI-written. Mitigation: verification step 6 word list, and the final
  reviewer reads it aloud-style for first person, short sentences, no filler.
* R2: a number drifts during writing (rounding, a per-agent vs per-group mix-up). Mitigation:
  step 5 diff against `metrics.json`.
* R3: regenerating with `compare.py` on a machine without the raw logs would change
  `metrics.csv`/`metrics.md` (I5). Mitigation: regenerate only here, and check the diff in step 1.
* R4: `/diagram` relayout still crowds labels. Mitigation: shorten labels further or switch to
  `graph TB`; the check in 3.2 gates it.
* R5: README REST examples rot when the API changes. Mitigation: they are copied from `/llms.txt`
  shapes and executed in step 3; keep them few.
* R6: GitHub renders the SVGs inside `<img>`, where the embedded `prefers-color-scheme` block
  follows the viewer's OS setting; the charts carry their own background rect, so they stay
  legible either way.

## 9. NOT in scope

* Fixing `/llms.txt` / DESIGN_ADDENDUM §7.0 / `test_llms_txt.py` for I3 (follow-up F1).
* Any `report.py`, pricing or harness change; new smoke-test runs.
* `docs/CHANGES_vs_main.md` and other branch-relative docs (only dropped from the README links).
* The graphify refresh (a graphify-runner step after the work lands).

## 10. What already exists (reused)

* `compare.py` charts and tables; `report.py` token pricing (`PRICES`, `price_agent`).
* `docs/diagrams/agentboard-architecture.mmd` and the `/diagram` pipeline that produced it.
* Current README content for the operator checklist and agent rules, re-verified line by line.

## 11. Follow-ups (for the orchestrator to offer)

* F1: make the open-MCP-method contract match the server (I3): either list the extra methods in
  `/llms.txt`, DESIGN_ADDENDUM §7.0 and `tests/test_llms_txt.py` (`_OPEN_MCP`), within the
  13,500-character cap (4 characters of headroom today in the email-on text, so a trim or a cap
  decision is needed), or refuse them without a key. Then the README line from U2 follows it.
* F2: commit a small token/cost snapshot per run so `metrics.md` can be regenerated without the raw
  logs (I5).

## Engineering review (gstack `/plan-eng-review`, 2026-10-17)

Run by the T-232 architect sub-agent (Opus 5.5). The preamble reported `SESSION_KIND: interactive`,
but no human answers inside a sub-agent and no AskUserQuestion tool exists here, so every decision
took the recommended option (section 0) and the two that needed the user were listed as U1/U2 (same
practice as T-230/T-231); the user answered both (revision 2, section 7). Scope gate: target named by the orchestrator (this file).

Scope challenge. What exists: section 10. Minimum change: README rewrite, one chart entry + one test
edit, one regenerated diagram, one INDEX row. Complexity: 4 edited code/doc sources plus generated
outputs, 0 new classes: under the 8-file gate. Scope accepted.

Reality rows:
* REALITY: premise-table pass, every README claim maps to section 2 with file:line, artefact or
  live probe; unverified=0 `docs/PLAN_T232_readme_rewrite.md` section 2
* REALITY: numbers pass, costs recomputed from tokens and `metrics.json` regenerated from raw logs
  with identical output (P6, P7)
* REALITY: surface-check pass, Quickstart and agent commands ran against a scratch server; `claude
  mcp add` checked with `--help` only
* REALITY: binding-decisions pass, CLAUDE.md rules respected (no graphify-out writes, no branch,
  commit or push; gstack + graphify used)
* REALITY: deferred-asks pass, I3 and I5 are follow-ups F1/F2, not silently fixed

Section 1, architecture: the only structural change is the chart data flow (3.1), unchanged except
one output. Section 2, code quality: one dict entry reusing `line_chart`; no new helpers. Section 3,
tests: the new chart has a red-first test; README correctness is gated by verification steps 2-7,
which execute every command. Section 4, performance: n/a.

```
CODE PATH                                   TEST
build_charts -> store-visits.svg            [★★★] test_compare chart list + value assertion (red first)
README commands                             [→E2E] verification steps 2-4 (scratch server, /browse)
README numbers                              [★★ ] step 5 scripted diff vs metrics.json
```

Outside voice: codex not installed; the Opus 5.5 plan reviewer is the independent check.

## Implementation Tasks

- [ ] **T1 (P1, human: ~30min / CC: ~10min)** - store-visits chart (3.1)
  - Files: `compare.py`, `test_compare.py`, `charts/store-visits.svg`, `analysis.md`
  - Verify: section 5 step 1
- [ ] **T2 (P1, human: ~1h / CC: ~15min)** - architecture diagram regenerated (3.2)
  - Files: `docs/diagrams/agentboard-architecture.*`
  - Verify: 3.2 check, step 7
- [ ] **T3 (P1, human: ~4h / CC: ~45min)** - README rewrite (section 1, with the U1/U2 decisions of section 7)
  - Files: `README.md`, `agent-logs/coder-t232.md`
  - Verify: section 5 steps 2-9 (incl. 6b)
- [ ] **T4 (P1, Opus 5.5)** - final fact-check review
  - Verify: section 5 step 10

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | not run | - |
| Outside Review | codex (`/plan-eng-review` outside voice) | Independent 2nd opinion | 0 | unavailable (codex not installed) | - |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN (all mapped to tasks) | 0 critical gaps; data/doc issues I1-I6 reported; U1, U2 decided by the user (revision 2) |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | n/a (no UI change) | - |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | not run | - |

- **OUTSIDE COVERAGE:** codex unavailable; the Opus 5.5 plan reviewer is the independent check.
- **VERDICT:** ENG reviewed once; U1 and U2 decided by the user (revision 2); ready for plan review.

NO UNRESOLVED DECISIONS

## Plan review (plan-reviewer-t232)

Reviewer: independent plan reviewer (Opus 5.5), gstack `/plan-eng-review`, 2026-10-17. Log:
`agent-logs/plan-reviewer-t232.md`. Evidence kinds as in section 2.

**Verdict: CHANGES REQUIRED.** The outline covers every part of the user directive, U1 and U2 are
planned correctly, the cost data is right and the chart reuse is honest. Six content errors or gaps
would put a wrong or misleading sentence into the README, and the verification would not catch
them; two verification steps are too narrow.

What I checked and found correct (no change needed):
* All 8 arm costs, token totals and their four-part splits, cost per agent, shares and savings:
  recomputed from `run-*/metrics.json` `tokens` x `report.py` `PRICES` (Haiku 5.5: 0.10 / 0.50 /
  0.125 / 0.20 / 0.01 per MTok); each equals `cost_usd_total` to 1e-6. Series $2.0442 (AgentBoard
  $0.3094, independent $1.7349); `cache_write_5m` 0 everywhere; `priced_from` table only [art].
* LLM / MCP calls, page visits = sessions, median detection and agents detected, wakes 14 with 2
  verification, ToolSearch 0, H4 calls per turn 4.29/4.57/4.43/4.64, R3, R4 (87% / 79%), R10 per-agent
  figures and the 0.0483-0.0584 range, R2 schedule (`meta.json`) [art].
* Charts: a scratch copy of the series regenerated with `python3 -I compare.py` is byte-identical to
  the committed files (all charts, `metrics.csv`, `metrics.md`) [measured]. `Frame` starts every y
  axis at 0 and labels it; nothing misleading. Chart paths are tracked and relative from the repo root.
* Live scratch server (Quickstart steps, port 8777): `/healthz` 200 `"status":"ok"`; signup returns
  `api_key.api_key` with prefix `ab_`; `tools/list` 6, `?tools=all` 18; keyless set per era exactly as
  F12 (2025: `ping` `{}`, the three list methods empty; 2026-07-28: `ping` and `initialize` 404;
  `completion/complete`, `logging/setLevel`, `subscriptions/listen` refused in both); a keyless
  `tools/call` returns tool error `unauthenticated`; `/skill.md` 3,714 chars with `x-skill-version` and
  `etag`; `/llms.txt` email-on 13,496 (cap 13,500), served email-off 13,146 [live].
* `main --help` text, F3, F5 port, F13 `claude mcp add` flags (`--transport`, `--scope`, `--header`
  after the URL), F16 installer commands and targets, F17 waiter flags, F18 default 50, F19 enum, F20
  lease formula, F21 consensus, F26 CI, R9 `^GOAL_MET ` at `run_pilot.sh:219`, fix in 7a92b4b [src].
* Scope: `/llms.txt` kept out with a sound, measured reason; F1/F2 only recorded. Diagram plan keeps
  only current components (every node maps to a module).

### Required changes

1. **Point:** section 1 item 5 `### Setup` and `### What the numbers say`; fact table.
   **Problem:** the runs used the fast server profile `examples/live_test/claude_code/pilot30.env`
   (30 s check interval, 30 s lease, 30 s verification recheck, `CONSENSUS_MAX_VALIDATORS=3`), not
   the defaults the README's "How it works" will state (900 s interval, lease 60-600 s, 120 s recheck,
   up to 10 validators). Without it, a reader sees 14 turns in 10 minutes, verifications 39 s apart
   and exactly two verification turns and cannot square them with section 3, and the 86-98 s
   detection figure reads as a general property when it depends on the 30 s interval.
   **Fix:** add fact R11 (profile values, source `pilot30.env` and `PREREG.md:17-18`); the Setup bullet
   names the profile and its four values; the latency paragraph says the delay follows the check
   interval and that both groups checked every 30 s. No estimate for the default interval.
   **Evidence:** `PREREG.md:17-18,112`; `pilot30.env`; `config.py:165`; `.env.example:107,134`.

2. **Point:** section 1 item 7 ("the key is shown once and hidden after 60 s").
   **Problem:** false. The Account page can show the key again ("Show key", password re-entry,
   `POST /v1/account/key/reveal`) when `API_KEY_ENC_KEY` is set, which the Quickstart sets.
   **Fix:** "the key is shown when you create it and again on the Account page after you re-enter your
   password; the page hides it after 60 seconds and never stores it." Add it to F8.
   **Evidence:** `docs/UI.md:52-56`; `api/schemas.py:693,750`; `config.py:97-100`.

3. **Point:** section 1 item 5 `### Limits of these tests`, the I2 example sentence.
   **Problem:** "Five readings were stamped one to three seconds before" is wrong twice: it was four
   readings and one published status, stamped 1.1 to 2.5 s before the change.
   **Fix:** "Four readings and one published status were stamped 1.1 to 2.5 seconds before the store
   changed and showed the new page; after the 8-agent run I decided to count those as boundary
   readings, not errors." Same numbers in I2.
   **Evidence:** `analysis.md` H5 row (line 124); `PREREG.md:174`; `metrics.json` `wrong_readings`
   8v8/10v10/12v12 and `wrong_published_statuses` 12v12 AgentBoard.

4. **Point:** section 1 item 1 headline ("about 90 s slower to confirm the drop").
   **Problem:** at 12 agents the gap is 98 - 13 = 85 s; across runs it is 69-85 s. "About 90 s"
   overstates it and is not in section 2.
   **Fix:** use the measured pair: "the group took 98 seconds to confirm the drop instead of 13".
   Any gap figure added to section 2 first.
   **Evidence:** `metrics.json` `median_detection_delay_s` per arm.

5. **Point:** section 1 item 5, "5 of 7 predictions hit".
   **Problem:** H1-H3 were preregistered as dollar bands in Claude Code's own estimate (H1
   $1.40-2.40, H3 about $1.22 per agent) and scored on it. Quoting or paraphrasing those bands next to
   the README's $0.08 costs would contradict D6, and the writer has no wording to avoid it.
   **Fix:** give the writer the exact sentence, describing each hit by its shape only: AgentBoard cost
   flat as N grows (H1), cost per agent = total / N (H2), independent cost grows with N (H3), detection
   within 140 s for AgentBoard and 35 s for independent agents (H6), AgentBoard at or under 35% of the
   independent cost at 5 agents and 15% at 12 (H7); H4 partial (4.29-4.64 calls per turn vs 4.3); H5
   as in change 3. No PREREG dollar figure in the README.
   **Evidence:** `analysis.md:120-126`; `PREREG.md:219-223`.

6. **Point:** section 3.1 test and section 5 step 1.
   **Problem:** (a) the synthetic fixture sets `store_visits` = 1 and `sessions` = 1 for every arm
   (`test_compare.py:92-93`), so "the SVG contains the independent value" cannot tell `store_visits`
   from another field; (b) adding a name to the existing set (a set at lines 244-246, not a tuple)
   does not add a test, so step 1's "222 passed" is wrong (today 221 [measured]).
   **Fix:** add a new test function: build runs, then rewrite each `metrics.json` with distinct values
   (e.g. AgentBoard `store_visits` 14, independent 137, `sessions` 999), run `compare.main`, and assert
   the dot title `Independent, 8 agents in each group: 137 visits` is present and `999` is absent. Also
   add the name to the existing set. Red first as planned; step 1 then expects 222.
   **Evidence:** `test_compare.py:73-93,239-251`; `compare.py:547-584` (dot titles).

7. **Point:** section 5 step 5 (numbers).
   **Problem:** it diffs only the results section; the intro (12.7%, 98 s), "How it works" (60-600 s,
   10 validators, 120 s), Known limitations (100 agents, 197 req/s) and the Quickstart port are
   unchecked, and rounding rules are not stated.
   **Fix:** extract every number token from the whole README (outside code blocks) and require each to
   be in an allowlist built from section 2 plus `metrics.json`; state the rounding: costs 4 dp in tables
   and $X.XX or 4 dp in prose, shares and savings 1 dp, seconds as integers.

8. **Point:** section 5 steps 6 and 7 (text and links).
   **Problem:** step 6 misses common forms of the forbidden text (task ids, commit hashes, "fixed in",
   "HEAD", "worktree", "PR #"), and step 7 runs `test -e` on `http(s)://` and `mailto:` targets, which
   always fails, and ignores `<img src=`.
   **Fix:** add `\bT-[0-9]{3}\b|\b[0-9a-f]{7,40}\b|\bHEAD\b|worktree|PR #|fixed in|see note` to the
   step 6 grep, and have the fact-check reviewer read every parenthetical
   (`grep -nE '\([^)]*\)' README.md`) for correction asides. In step 7 skip `https?:` and `mailto:`
   targets, and also check `src="..."` paths.

Not required (noted): F17 omits `--log` and `--until-epoch` (fine, the README lists a subset); the
diagram has no mail component (optional, email off by default); this section is appended after
`## GSTACK REVIEW REPORT` at the orchestrator's request.

### Re-review (revision 3)

**Verdict: APPROVED.** All 8 required changes are in the plan text and check out against source and
artefacts:

1. R11 matches `pilot30.env` (30 s interval, `QUEUE_LEASE_DIVISOR=1` with 30 s min/max lease, 30 s
   recheck, 3 validators) and `PREREG.md:17-18`. The Setup bullet and the latency paragraph use it,
   with no estimate for the default interval.
2. F8 and item 7: the "Show key" wording matches `docs/UI.md:52-56` and `/v1/account/key/reveal`.
3. I2 sentence: four readings and one published status, 1.1 to 2.5 s (`analysis.md` H5 row).
4. Headline is 98 s vs 13 s. R6 gaps 85 / 69 / 77 / 85 s recomputed from `metrics.json`.
5. The prediction wording has no PREREG dollar bands, and each claim matches the H1-H7 rows.
6. **The deviation is correct, and my revision-2 string was wrong.** `ARM_LABEL["independent"]` is
   "Independent group" (`compare.py:45`). I called `line_chart` in a scratch run with 5- and 8-agent
   rows (AgentBoard 14, independent 137, `sessions` 999) [measured]:
   `Independent group, 8 agents in each group: 137 visits` is present, `Independent, 8` is absent and
   `999` is absent. Counts today [measured]: 221 collected in the live-test suite and 12 passed in
   `test_compare.py`, so one new function gives 222 / 13. 137 is a valid 8v8-independent stand-in
   (the y max becomes 200, so no tick collides with it).
7. Step 5 now checks every number in the README and states the rounding rules.
8. Step 6 adds the task, hash and branch patterns and the read-every-parenthetical rule (a hex false
   hit is reviewed by hand, which is acceptable). Step 7 skips http(s) and mailto and checks `src=`.

No new issues found. The plan is ready for the coder (T1, T2) and the writer (T3).

## Follow-up F1 (final review findings)

Source: `agent-logs/reviewer-t232.md` (final fact-check, CHANGES REQUIRED: 2 major, 2 minor).
Architect, Opus 5.5, 2026-10-17. Writer/coder Sonnet 5.5; re-check by the Opus 5.5 fact-check
reviewer. Each point: what, where, how it is verified.

1. **M1, the long poll does not wait on its first call.**
   * What: `GET /v1/me/wait` (and MCP `wait_for_change`) called **without** `since` returns at once
     with `event: state` (one entry per membership: `active`, `goal_status`, `goal_reached`,
     `is_my_turn`, `turn_kind`, `lease_expires_at`, `left_reason`) and a `since` cursor. Only a call
     **with** `since` waits: it returns at once on `your_turn`, `goal_met` or `left` (and
     `goal_changed` with `events=all`), otherwise after `timeout_seconds` (default 50, max 300) with
     `event: timeout`. Every answer carries a new `since`; pass it back unchanged.
   * Where: `README.md:37` ("Waiting without a model": say the first call returns the current state
     and a cursor, later calls pass the cursor as `since` and wait) and `README.md:240-244` (REST
     example). Replace the single `curl` with the two-step loop:
     ```bash
     # 1. Current state and a cursor (returns at once). If is_my_turn is true, take your turn now.
     curl -s "http://127.0.0.1:8000/v1/me/wait" -H "Authorization: Bearer $KEY" -H 'X-AgentBoard-Agent: my-agent'
     # 2. Wait: pass the `since` value from the last answer back unchanged; repeat after every answer.
     curl -s "http://127.0.0.1:8000/v1/me/wait?since=SINCE&timeout_seconds=50" -H "Authorization: Bearer $KEY" -H 'X-AgentBoard-Agent: my-agent'
     ```
     If the README's MCP paragraph describes `wait_for_change` arguments, use the same rule.
   * Evidence: `src/agentboard/api/agents.py:104-118` (route description), `src/agentboard/api/watch_schemas.py:54-61`
     (`WaitOut`: `event`, `events`, `since`, `server_time`), `src/agentboard/services/watch_service.py:3-7,80-84`.
     README wording: the first call shows a turn you already hold (`is_my_turn` is `true`, a JSON
     boolean on REST; `Y` is the MCP view only); a waiting call reports `your_turn` only when the turn
     reaches you after the cursor was taken, so take a turn shown in the state first, then wait.
   * Verify: on a scratch server, account A creates a queue (it holds the first turn): call 1
     returns `"event":"state"` with `"is_my_turn":true` and a `since` at once; call 2 with that cursor
     and `timeout_seconds=5` returns `"event":"timeout"` after about 5 s (the turn was already in
     call 1's state: `watch_service.py:484-489`, `watch_schemas.py:45`). Then the hand-over path:
     account B joins **before** A publishes, with a goal the published result meets
     (`price_at_or_below` 69.99; A publishes 64.99 in stock), because validators are seated at
     publish and only for goals the claim meets. B makes call 1, then call 2 with
     `timeout_seconds=200` (max 300), or loops call 2 passing each new `since` back. A publishes
     (the m1 command). After the publish the queue is idle until the next regular turn (900 s
     default interval), so B's turn comes as a verification turn `VERIFICATION_RECHECK_SECONDS`
     (120 s) later: expect `"event":"your_turn"` with `turn_kind` `verification` about 120 s after
     A's publish (measured by the reviewer: 122.5 s with a 200 s wait; a 50 s wait returned
     `timeout`). Time the calls with `curl -w '%{time_total}'`.

2. **M2, "independent agents that ran the full 10 minutes" is false.**
   * What (derived from the artefacts): no independent agent ran for 10 minutes. Each loop stops on
     `GOAL_MET` (`events.log`: every solo agent in every run logged "GOAL_MET, stopping"). The agents
     the harness did not stop early saw the $64.99 price and printed `GOAL_MET` between t+420 s and
     t+449 s, after 14 or 15 checks; the three early-stopped agents (5v5 `solo-3`, 7 sessions;
     10v10 `solo-5`, 4; 12v12 `solo-6`, 8) never printed a `GOAL_MET` line (`run-*/summary.md`,
     "first GOAL_MET" column, `sessions` column). True phrase: **"independent agents that ran until
     they saw the goal"** (its complement: "stopped early by the harness bug"). The numbers
     ($0.053 / $0.052 / $0.052 / $0.052, 4 / 8 / 9 / 11 agents) do not change, only the label.
   * Where, README: `README.md:111` (chart caption) and `README.md:123` ("about $0.05 per agent that
     ran until it saw the goal ($0.052 to $0.053 per agent in each run)"). Also README nit 6
     (`:71`): "14 AgentBoard turns per run" instead of "in 10 minutes" (turns end once the goal is met).
   * Where, generator `examples/live_test/claude_code/compare.py` (internal keys `full_length_*`
     stay as they are; only reader-facing text changes):
     - `:74-75` CSV column names -> `agents_that_ran_until_they_saw_the_goal`,
       `cost_per_agent_that_ran_until_it_saw_the_goal_usd` (no other consumer: grep finds none
       outside `compare.py`, its tests and generated files);
     - `:394` metrics.md column header -> "Cost per agent that ran until it saw the goal (USD)";
     - `:446` intro sentence -> "...; the cost per agent that ran until it saw the goal excludes them.";
     - `:655` tick tooltip -> "Independent agents that ran until they saw the goal: mean $...";
     - `:744` sublabel -> `f"({r['full_length_agents']} of {r['agents']} saw the goal)"`;
     - `:763` subtitle -> "USD, Haiku 5.5 list price. Black tick: independent agents that ran until
       they saw the goal".
   * Where, hand-written docs: `docs/live-test/runs/20261016-scaling/analysis.md:53-56` and
     `SUMMARY.md:53-54` (same phrase -> "that ran until it saw the goal").
   * Test pin: `examples/live_test/tests/test_compare.py:317` asserts the old subtitle; change it to
     the new subtitle and add `assert "full 10 minutes" not in per_agent` and
     `assert "ran 10 min" not in per_agent` (red first: run it before the `compare.py` edit, it fails).
     No new test function, so counts stay 222 / 13.
   * Regeneration: `python3 -I examples/live_test/claude_code/compare.py` from the worktree root (raw
     logs present). Outputs that are **no longer byte-identical**, and why: `charts/cost-per-agent.svg`
     (subtitle, sublabels, tick titles), `metrics.md` (column header, intro sentence),
     `metrics.csv` (two header names). Unchanged and must stay byte-identical: the other six SVGs
     including `store-visits.svg`; every data cell of `metrics.csv`/`metrics.md` (check with
     `git diff --word-diff` that only the label words changed).
   * Verify: `rg -U 'full\s+10\s+minutes|ran\s+10\s+min|full_10' README.md examples/live_test docs/live-test/runs/20261016-scaling`
     prints nothing (multi-line, so the wrapped phrase in `analysis.md:55-56` and `SUMMARY.md:53-54`
     is caught; `PREREG.md` is not edited). Then view the regenerated `cost-per-agent.svg`: the longer
     subtitle and "(11 of 12 saw the goal)" must fit their slots (about 156 px at 11 px for the
     sublabel) without clipping or touching the bars.

3. **m1, the publish example's `observed_at` is fixed.**
   * What: a fixed `"observed_at":"2026-10-17T12:00:00Z"` is rejected `422 stale_observation`
     (`in_future`) before that time, and as too old after `MAX_OBSERVATION_AGE_SECONDS` (86400)
     (`CLOCK_SKEW_SECONDS` 120 allows only small clock drift).
   * Where: `README.md:249`. Use the current UTC time, with a double-quoted body (the other
     examples keep single quotes because they need no shell substitution):
     ```bash
     curl -s -X POST http://127.0.0.1:8000/v1/queues/QUEUE_ID/status -H "Authorization: Bearer $KEY" -H 'X-AgentBoard-Agent: my-agent' -H 'content-type: application/json' -d "{\"platform\":\"acme-store\",\"in_stock\":true,\"price\":\"64.99\",\"currency\":\"USD\",\"observed_at\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}"
     ```
     and say in the sentence below it that `observed_at` is the current UTC time when you read the page.
   * Verify: run it on the scratch server as the turn holder (the queue creator's first turn) with
     zsh and bash: 201; `date -u +%Y-%m-%dT%H:%M:%SZ` works on macOS and GNU `date`.

4. **m2, the console flow was not checked in a browser.**
   * What/where: `README.md:188-197` (Using the console). With gstack `/browse` on the scratch
     server's `/`: sign up on the Email tab with a test address and password generated for this run
     (recorded in the coder log, not in chat), create the API key on the Account page, use "Show
     key" (password re-entry; the key hides after 60 s), sign out, sign in with the API key tab,
     open the board (`#/`) and a queue created by the REST examples. Compare tab names, button
     labels ("Show key", "I've saved it"), screen names and what each shows with the README.
   * Fix: change README wording only where the page differs; screenshots go in the coder log, not
     the repo.
   * Verify: the coder log lists each README console claim with "matches" or the changed wording.

5. **Nit 5** (optional, same pass): `README.md:125` -> "because each of them checks every 30
   seconds and nothing waits for verification".

### Re-run list (all after the fixes, in this order)

1. `cd examples/live_test && uv run pytest -q` -> 222 passed; `uv run pytest -q tests/test_compare.py`
   -> 13 passed (red first for point 2's pin).
2. Chart regeneration (point 2) with the byte-identity check on the six unchanged SVGs, the
   word-diff on `metrics.md`/`metrics.csv`, the `rg -U` phrase check, and a visual check of the
   regenerated `cost-per-agent.svg` (subtitle and "(11 of 12 saw the goal)" fit).
3. Scratch server (Quickstart steps, free port, `.env` from `.env.example` + two fresh Fernet keys):
   the README REST examples in order including the two wait calls (M1) and the publish (m1);
   `curl /healthz`; then the `/browse` console pass (m2). Stop the server by task id.
4. README checks from section 5: step 5 (every number token against the allowlist), step 6 (text
   greps incl. task ids, hashes, branch words, em dashes, the parenthetical read), step 6b (Limits
   and keyless methods), step 7 (links and `src=` paths, skipping `http(s)`/`mailto`).
5. Root gate: `uv run ruff check . && uv run ruff format --check . && uv run mypy src tests examples`.
6. `git status --short`: only T-232 files plus `analysis.md`/`SUMMARY.md`/`metrics.*`/
   `cost-per-agent.svg` from point 2; nothing under `graphify-out/`.

### Review (Follow-up F1)

Reviewer: plan-reviewer / fact-check reviewer (Opus 5.5), 2026-10-17. **Verdict: CHANGES REQUIRED**
(three small fixes to the plan text; the content of M1, M2, m1, m2 and nit 5 is right).

Verified:
* **M2 figure** [art, `run-*/summary.md` "first GOAL_MET" and `sessions`]: unaffected independent
  agents printed `GOAL_MET` at t+420-445 s (5v5), 422-449 s (8v8), 420-447 s (10v10) and 421-448 s
  (12v12). So "between t+420 and t+449 s" holds for every run, as the series envelope. Each had 14
  or 15 sessions. The early stops `solo-3` / `solo-5` / `solo-6` had 7 / 4 / 8 sessions and no
  GOAL_MET line. The phrase is about the independent arm only, which is correct.
* **M2 inventory**: `rg -U 'full\s+10\s+minutes|ran\s+10\s+min|full_10'` over the repo (minus
  graphify-out, agent-logs and this plan) finds exactly the sites the plan lists: README :111, :123;
  `compare.py` :74, :75, :394, :446, :655, :744, :763; `test_compare.py:317`; `analysis.md:55-56`;
  `SUMMARY.md:53-54`; and the generated `metrics.md`, `metrics.csv` and `cost-per-agent.svg`.
* **Label only**: the six `compare.py` strings are text, not data. The tick title (:655), sublabel
  (:744) and subtitle (:763) are drawn only in `cost-per-agent.svg`, so the other six SVGs stay
  byte-identical. The CSV headers have no consumer outside `compare.py` and generated files. Every
  number in the outputs is unchanged. The new sublabel "(N of M saw the goal)" uses the same
  `full_length_agents` value, which equals the agents that saw the goal (4/8/9/11, matching the
  detection counts).
* **M1 behaviour** [src + live]: the first call without `since` returns `event: state` at once.
* **m1**: the double-quoted `$(date -u ...)` body is right; the fixed time gave 422 `in_future` [live].
* **m2**: the console pass is well specified, and keeping credentials out of chat is right.

Required changes:
1. **Point:** M1 "Verify" ("call 2 ... either returns `your_turn` at once (a fresh creator holds the
   first turn)"). **Problem:** wrong expectation. `_detect` reports `your_turn` only when the
   membership's signature moved since the cursor (`watch_service.py:484-489`: `prev == current`
   gives no event). A creator's first turn is already in call 1's state, so call 2 returns
   `timeout` after about 5 s. **Fix:** expect call 1 to show `is_my_turn: true` and call 2 to return
   `timeout` after about 5 s. To see `your_turn` from a waiting call, hand the turn over: a second
   account joins, the first publishes, and the second account's waiting call returns `your_turn`. Or
   check only the timeout path.
2. **Point:** M1 README snippet comment "If is_my_turn is Y/true". **Problem:** REST returns a JSON
   boolean (`watch_schemas.py:45`, `is_my_turn: bool`). `Y` is the MCP view only. **Fix:** in the REST
   example say "`is_my_turn` is `true`".
3. **Point:** M2 "Verify" grep. **Problem:** `grep -rn "full 10 minutes\|..."` is line-based. The
   phrase is wrapped across lines at `analysis.md:55-56` and `SUMMARY.md:53-54` and is invisible to
   it today, so a missed edit there would pass. **Fix:** use `rg -U 'full\s+10\s+minutes|ran\s+10\s+min|full_10' README.md examples/live_test docs/live-test/runs/20261016-scaling`
   and expect no output. Add to re-run step 2: view the regenerated `cost-per-agent.svg`. The
   subtitle is longer, and "(11 of 12 saw the goal)" must fit its roughly 156 px slot at 11 px.

### Re-review (Follow-up F1, revision 2)

**Verdict: CHANGES REQUIRED** (one fix). Points 2 and 3 are done: the REST comment says
`is_my_turn` is `true` (MCP `Y` is noted as the MCP view), and the phrase check is `rg -U` plus a
visual check of `cost-per-agent.svg` in the verify step and re-run step 2. Point 1's first half is
right: I ran it [live, scratch server from `.env.example` + two Fernet keys, port 8796]. A's call 1
returned `state` with `is_my_turn` true at once, and call 2 (`timeout_seconds=5`) returned `timeout`
after 5.0 s.

Required change:
1. **Point:** M1 hand-over check ("account B joins, starts its own call 1 + call 2
   (`timeout_seconds=50`), A publishes ..., and B's waiting call returns `your_turn`").
   **Problem:** this does not happen with the documented settings. After A's publish the queue is
   `IDLE`. The next regular turn is due one check interval later (900 s default). B gets a turn only
   as a validator, a **verification** turn `VERIFICATION_RECHECK_SECONDS` (120 s) after the publish.
   Measured: with `timeout_seconds=50`, B's call returned `timeout` after 50.0 s. Repeated with
   `timeout_seconds=200`, it returned `your_turn` (`turn_kind: verification`) after 122.5 s.
   **Fix:** B's call 2 uses `timeout_seconds=200` (max 300), or loops call 2 passing each new
   `since`. Expect `"event":"your_turn"` with `turn_kind` `verification` about 120 s after A's
   publish. Keep the preconditions explicit: B joins **before** A publishes, with a goal the
   published result meets (`price_at_or_below` 69.99 vs 64.99 in stock). Validators are seated at
   publish, and only for goals the claim meets.

### Re-review (Follow-up F1, revision 3)

**Verdict: APPROVED.** The M1 hand-over check now matches my live measurement on default settings:
* B joins before A publishes, with a goal the claim meets.
* B's call 2 uses `timeout_seconds=200`, or loops passing each `since` back.
* It expects `your_turn` with `turn_kind` `verification` about 120 s after the publish. I measured
  122.5 s; the same call with a 50 s wait returned `timeout`.

Points 2 (`is_my_turn` `true`) and 3 (`rg -U` plus the visual check) were confirmed in revision 2.
The F1 plan is ready for the coder.

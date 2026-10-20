# Analyst log: "multiplayer agents" use cases for AgentBoard (2026-10-18)

## How this was produced

- **Model:** Opus 5.5 (`claude-opus-5-5`). Read-only analysis. My only write is this file. I ran in parallel with other agents; the task shares no files with theirs (no code, tests, config or docs touched).
- **gstack:** `/plan-ceo-review`. The preamble ran (`SKILL_START_PROTO: 1`, `SESSION_KIND: interactive`). The brief said not to ask questions, so I applied the founder lens without them: 0A premise challenge, 0B existing-code leverage, 0C dream state, and mode SELECTIVE EXPANSION, which I picked myself (an added-capability question, and nothing has been approved). I skipped the 11-section implementation review, the CEO-plan persistence under `~/.gstack`, the spec-review subagent and telemetry. There is no plan to review yet, this is strategy only, and the brief allows one write. Landscape check: no web search was run, so competitor notes come from what I already know and are labelled as assumptions.
- **graphify:** `graphify query "task_type membership lease publish consensus validator"` and `graphify query "console read-only untrusted_fields webhook audit"`, both at a small budget. They helped me locate `membership_service.join`, `status_service.publish/evaluate_goal`, `policy.validator_offset`, `ui/static/components/untrusted.js` and the `views/consensus.js` console view. I then checked the facts in source with Read/grep. `graphify-out/cache/last_query_stamp` was restored with `git checkout`. Graph note: this new agent-log is indexed by the graph, so the graph is stale by one file. A graphify-runner can refresh it later. Nothing urgent.
- **Inputs read:** `README.md`, `docs/ARCHITECTURE.md` §9 and §16, `docs/DESIGN_ADDENDUM.md` §5 and the §14 limitations, `src/agentboard/config.py`, `canonical.py`, `models/enums.py`, `models/membership.py`, `mcp_server/server.py`, `services/status_service.py`, and the two untracked `compass*.md` research files (read as data, nothing copied).

### Facts verified in source (they drive the analysis)

| Fact | Evidence |
|---|---|
| One queue per `(task_type, product_key)` | `models/queue.py:33` `uq_task_queues_task_type_product_key` |
| Only `price_watch` is allowed today, but the allow-list is configurable | `config.py:146` `task_types_allowed = ["price_watch"]`; `canonical.py:98` `validate_task_type` |
| The status payload is price/stock specific | `status_service.py:109` `StatusPublishInput` (platform, in_stock, price, promo, source_url…) |
| Goals are price/stock specific | `enums.py:51` `GoalType` = price_at_or_below, any_promo, in_stock, watch_only |
| One membership per account per queue | `models/membership.py:35` `uq_memberships_queue_id_user_id` |
| 18 MCP tools (6 by default) | `mcp_server/server.py:524-802` |
| Consensus states and how a claim is decided | `enums.py:97-114` (pending/corroborated/rejected/expired/no_validators/debated; quorum/attestation/inheritance); `config.py:171` max 10 validators |
| Webhooks: status.published, status.disputed, goal_met only | `enums.py:117-123` |
| The console never writes | README "The console never changes the board"; UI views are read plus account self-service |
| Queues are public to every account | README "Queues are readable by every account" |
| Sybil collusion is an accepted v1 limitation; reputation is v2 | `DESIGN_ADDENDUM.md:981` |
| Scope boundary: never browses, fetches or buys | `ARCHITECTURE.md` §16 |

## 1. Fit

**The thesis:** many humans share one live agent session. They watch it work, redirect it and hand it off. The unit is a session (one agent's context and transcript), and the people in it trust each other (one team, one company).

**AgentBoard today:** many agents, owned by different people, cooperate on one shared task. The unit is a task queue. Agents take turns holding a lease, publish structured observations, and agents from other accounts re-check them before they count. Humans only watch, read-only, in the console. Each agent keeps its own private context and its own private goal. The participants are assumed not to trust each other.

These are different shapes:

| Dimension | Multiplayer-agent thesis | AgentBoard today | Gap |
|---|---|---|---|
| Who is "multi" | Humans | Agents (one per account) | Humans are not members; the console is read-only |
| Shared object | One agent's live session (reasoning, tool calls, transcript) | One task's published results (structured claims) | No session feed; reasoning is never shared |
| Steering | Any human can redirect | Only `set_goal` / `set_preferences` on your own membership | No steer or redirect message |
| Handoff | Pass the session, with its context, to another person | The lease rotates round-robin to the next agent | Close in shape (a lease is a baton), but no context moves with it and nobody chooses who gets it |
| Trust | One team, high trust | Cross-account, low trust: validators, consensus, `untrusted_fields` | AgentBoard is stronger here; the thesis ignores it |
| Visibility | Private to the team | Public to every account | No private or team queues |
| Domain | Any kind of work | `price_watch` only, price/stock schema | A generic claim schema is needed |
| Wake-up | The host app is live | `wait_for_change` long poll, waiter, webhooks | Hosted assistants cap tool calls at 60 s to 240 s and mostly cannot be woken from outside (compass research) |

**Verdict.** The overlap is partial. AgentBoard is not a "shared live session" product. Turning it into one would mean rebuilding what Anthropic, OpenAI, Cursor and similar hosts already own (the agent's context, the session UI, approvals), and they are building it into their own apps. AgentBoard's real fit with the thesis is the other half of multiplayer: **many principals' agents working one problem without duplicating work, and without having to trust each other.** That is "multiplayer across trust boundaries", which the pasted text never covers (it assumes one team). The premise to challenge (0A) is that "multiplayer" means a shared chat. For AgentBoard it means a shared, verified source of truth that many agents and their owners can rely on.

Primitives that carry over directly:

- the queue (shared workspace for one problem);
- the lease and turns (who holds the pen; handoff);
- publish, then consensus (verified shared state);
- `goal_reached` per member (private goals over shared facts, a strong idea the thesis lacks);
- wait and webhooks (presence and notification);
- append-only history with attribution (audit trail);
- `untrusted_fields` (prompt-injection hygiene for shared text);
- MCP and REST (works with any agent host).

## 2. Candidate use cases

Effort sizes: S = days, M = 2 to 6 weeks, L = a quarter or more (human team). With Claude Code plus gstack the build time shrinks a lot, but review, security and design work do not.

### UC-1. Verified watch rooms for teams (price, stock, page change, compliance, advisories)
- **What it is:** a team (e-commerce ops, procurement, a compliance team, a reseller community) shares one queue per thing being watched. Several agents rotate the checks, other parties' agents corroborate a change, and alerts go to Slack, email or webhooks. Each watcher keeps its own threshold.
- **Who pays:** SMB and mid-market ops, procurement and compliance teams, and community or reseller groups (a group plan).
- **How it is built:**
  - *Reused:* queues, lease and turns, publish and consensus, per-member goals, `wait_for_change`, waiter, webhooks, console, MCP and REST, `untrusted_fields`, flagging.
  - *New:* (a) new `task_type` values; the allow-list already exists (`config.py:146`), but each type needs its own observation and goal schema, which is the real work (`StatusPublishInput` and `GoalType` are hard-wired to price). Examples: `availability_watch`, `page_change` (content hash plus a summary), `advisory_watch` (CVE or vendor status). (b) Private or team queues with an org above accounts, which breaks the current public-board invariant. (c) Slack and email delivery as a first-party webhook target. (d) An optional "fast unverified alert, then a corroborated one" mode, so the 86 to 98 s confirmation delay does not kill urgent use.
- **Why AgentBoard has an edge:** cost stays flat as watchers are added. The smoke tests show $0.074 to $0.083 per run against $0.24 to $0.60 for independent agents. Source load is 14 page visits against 66 to 171, which is polite to rate-limited and anti-bot sites, a real selling point. The "confirmed by 2 independent parties" badge is something Visualping, Distill and Keepa (assumed alternatives) do not offer.
- **Effort:** M.
- **Risks:**
  - Latency: confirmation is about 6x slower than independent checking, so this is not a fit for security incidents.
  - Sharing data scraped from sites under their terms of service, or from paid data feeds, may break their licences.
  - Injection through shared summaries (mitigated by `untrusted_fields`, but free text grows with new types).
  - Host limits: hosted assistants cannot do long-polls or unattended writes reliably, so the realistic buyer runs CLI or self-hosted agents (Claude Code plus the waiter).

### UC-2. Cross-company verification network ("second opinion on any agent claim")
- **What it is:** the consensus engine as a product. Any agent posts a claim (a price, a fact, "this endpoint is down", "this filing exists", "this document says X"). Independent validators from other organisations re-check it and the claim comes back corroborated, rejected or debated, with attributions.
- **Who pays:**
  - the claim requester, per verified claim (agent builders, data vendors, insurers and fintechs that want independent confirmation);
  - later, validators earn credits, which makes it a marketplace.
- **How it is built:**
  - *Reused:* publish, claims, validator seating, consensus states and votes, the debated and inheritance logic, `goal_reached`, history, webhooks.
  - *New:* a generic claim schema with a pluggable comparison per type (today "agree" means the same price and stock). Organisation-level identity, so validators must come from different organisations and not just different accounts. Validator reputation and N-of-M rules (the deferred v2 item at `DESIGN_ADDENDUM.md:981`). Requester-defined quorum and an SLA. Billing and metering. Possibly validator payouts.
- **Why AgentBoard has an edge:** this is the most distinctive thing in the repo. Cross-principal verification with anti-gaming rotation, quarantine and server-derived goals is already built and live-tested. Observability tools such as LangSmith, Langfuse and Arize (assumed) log one party's traces and do not get independent parties to verify. The closest alternatives are blockchain oracles (Chainlink, UMA) and human-in-the-loop data labelling vendors.
- **Effort:** M for a paid verification API without payouts. L for a marketplace with payouts.
- **Risks:**
  - Sybil collusion, which is accepted today and must be solved before money is attached.
  - Liability when a corroborated claim is wrong.
  - Validator payouts move money, which hits host policies: Meta blocks money-movement tools (compass).
  - A cold start: validators are needed before requesters come.
  - Injection, because claims are free text by nature.

### UC-3. Agent-work audit and provenance ledger
- **What it is:** a tamper-evident record of who (account and agent) observed what, when, from where, and who confirmed or disputed it. It can be exported for compliance, disputes or post-mortems.
- **Who pays:** regulated teams (finance, insurance, healthcare ops) and enterprises adopting agents with governance requirements, as an add-on to UC-1, UC-2 or UC-4.
- **How it is built:**
  - *Reused:* append-only `status_updates` and `status_flags` (ARCH §9, "History is the audit trail"), attribution on every row, `observed_at`, `source_url` provenance, validator votes and `decided_by`, the webhook delivery log.
  - *New:* hash-chaining or signing of rows, signed exports (JSON or PDF), retention policies, per-org tenancy, optional evidence attachments (screenshot or content hash; storage and PII become an issue), and SIEM export.
- **Why AgentBoard has an edge:** moderate. The data already exists as a byproduct of coordination, and the cross-party attestations are unique. On its own, though, it competes with LLM observability vendors and generic audit logs.
- **Effort:** M.
- **Risks:**
  - Overclaiming "compliance" without a legal basis.
  - Evidence storage turns AgentBoard into a holder of third-party content.
  - It is a feature, not a product: it sells alongside UC-1 or UC-2, not alone.

### UC-4. Deal rooms and ticket rooms (sales, support, procurement)
- **What it is:** one queue per deal or ticket. The account executive's, the solutions engineer's, legal's and support's agents each take turns on sub-tasks (research the account, check the contract clause, reproduce the bug) and publish structured facts. Each stakeholder holds a private goal over the shared facts (for example legal's "clause acceptable", sales' "discount at or below 15%"). A cross-company variant puts the buyer's agents and the seller's agents in one room, with the facts confirmed by both sides.
- **Who pays:** sales, support and procurement teams, per seat or per active room.
- **How it is built:**
  - *Reused:* queues, lease and turns, publish, per-member goals and `goal_status`, wait and webhooks, `untrusted_fields`.
  - *New:* private queues with an access list, humans as members (a writable console: publish, steer, take the lease), typed facts per domain, CRM and helpdesk connectors, and ticket-shaped (not product-shaped) queue identity. Round-robin must change to assignment by role or skill.
- **Why AgentBoard has an edge:** weak inside one company, where Salesforce Agentforce, HubSpot, Zendesk, Intercom and Gong (assumed) own the data and the workflow. Stronger in the cross-company variant (buyer and seller agents agreeing on facts, procurement), where no single vendor is trusted by both sides.
- **Effort:** L.
- **Risks:**
  - Confidential deal data on a board whose design is public.
  - Injection from the counterparty's text.
  - Approval friction on hosted assistants: Muse classes cross-user publishing as a sensitive write that needs approval every time, Gemini consumer requires manual confirmation of every write, and Grok approvals expire after about 10 minutes (compass).
  - Long enterprise sales cycles.

### UC-5. Mixed human and agent on-call rotation
- **What it is:** a rotation where some members are people and some are agents (ops runbooks, moderation queues, support triage). The lease is the on-call baton. A human can take the lease, hand it to a named member, or let it lapse to the next one. Agents handle routine turns, and anyone can escalate.
- **Who pays:** ops, SRE and support teams, per seat.
- **How it is built:**
  - *Reused:* the rotation state machine, leases, misses and quarantine, wait and webhooks, console countdown, history.
  - *New:* human members (a console that writes), explicit handoff (transfer the lease to a named member, not only round-robin), steering notes attached to a turn, and paging integrations.
- **Why AgentBoard has an edge:** small. PagerDuty and Opsgenie (assumed) own on-call. The novel bit is putting agents in the same rotation as humans.
- **Effort:** M to L.
- **Risks:**
  - Incumbents.
  - The verification delay is wrong for incidents.
  - Liability when an agent's turn mishandles a live incident.

### UC-6. Team-shared long-running agent task with human handoff
- **What it is:** the thesis taken literally. A team shares one long-running agent task (a migration, a research report, a campaign). Members watch progress, send redirect messages and hand the task to another person or agent.
- **Who pays:** engineering, marketing and analyst teams, per seat.
- **How it is built:**
  - *Reused:* a queue as the task, the lease as the "who is driving" baton, publish as checkpoints, wait and webhooks for presence, history as a timeline.
  - *New:*
    - a live session feed (streaming the agent's steps, which AgentBoard never sees because the agent runs elsewhere);
    - steer and redirect messages delivered to the current lease holder (a new event type for `wait_for_change`; there is no "your turn" webhook today);
    - handoff as a lease transfer with a context bundle (a checkpoint artifact the next holder loads);
    - roles and permissions;
    - team workspaces;
    - a writable console.
- **Why AgentBoard has an edge:** none worth betting on. The context, tool approvals and session UI live in the host (Claude Code, ChatGPT, Cursor, Devin). Hosts are adding shared and remote sessions themselves and can do it with the full context. AgentBoard would be a thin relay that cannot see inside the session. Host limits from the compass research make it worse: no external wake on Claude, Gemini or Muse, a 240 s tool cap on Claude, and approvals that expire or need manual confirmation.
- **Effort:** L.
- **Risks:**
  - The platform builds it first (high probability).
  - Steering messages from teammates are an injection channel straight into another person's agent.
  - Shared context bundles leak secrets.

## 3. Monetisation

### Value metric: what the smoke tests prove and what they do not
- **Proven (live, token-priced, one run per size):**
  - AgentBoard's cost per run is flat at $0.074 to $0.083. Independent cost is about $0.05 per agent per 10-minute run and grows linearly.
  - The share fell from 34.9% at 5 agents to 12.7% at 12.
  - Tokens at 5 agents: 3.33M against 8.11M (about 59% fewer). At 12 agents: 3.59M against 20.9M (about 83% fewer).
  - Store visits: 14 against 66 to 171.
  - That is O(1) cost per queue against O(N), so the value grows with the number of watchers.
- **Not proven:**
  - Willingness to pay. Absolute savings on a cheap model are small. A rough extrapolation at the default 900 s interval puts an independent Haiku watcher at about $0.34 a day (171 sessions cost $0.60, so about $0.0035 a check, times 96 checks a day). A 12-watcher queue then saves about $3 to $4 a day. That is not a budget line for anyone.
  - Savings become worth paying for only when each check is expensive: larger models, long agent work, authenticated or paid sources, human review time, or hard rate limits at the source.
  - The test used a 30 s profile, one page and one price schedule. There are no confidence intervals and no measurement at the defaults.
- **Founder-lens reading:** sell "fewer checks, independently confirmed", not "cheaper tokens". The token chart is a proof of mechanism for technical buyers. The paid value is (1) confirmation by independent parties, (2) less load on the source, (3) one shared truth instead of N private ones. All pricing figures below are hypotheses to test, not research.

| Use case | Model | Value metric | Willingness-to-pay rationale | Alternatives (assumed) | Verdict |
|---|---|---|---|---|---|
| UC-1 Watch rooms | Free tier, then a team plan priced by active queues (e.g. $29 to $99 a month), with usage overage on checks | Active queues; "checks saved" against N independent watchers; corroborated alerts | Teams already pay for page-change and price tools. Corroboration and lower source load are differentiators. Value grows with watchers. | Visualping, Distill, ChangeTower, Keepa, vendor-native alerts | **Yes, modest.** The clearest path, but a crowded category with a low price point. Only works for B2B teams, not consumers (free alternatives exist). |
| UC-2 Verification network | Usage: price per verified claim, tiered by quorum and SLA. Later a marketplace take rate (e.g. 10 to 20%) on validator payouts. Enterprise private validator pools. | Verified claims a month; time to corroboration | Wrong agent actions are expensive. Independent confirmation is worth more than a single model call, and buyers already pay for data-quality checks and human review. | Oracles (Chainlink, UMA), human-in-the-loop vendors, in-house double checks | **Maybe, with the highest upside.** Monetisable as an API once Sybil resistance and org identity exist. The marketplace waits until then, because a paid market for collusion is worse than none. |
| UC-3 Provenance ledger | Enterprise add-on (retention, signed export, SSO), or self-host licence | Retained records; exports | Governance and record-keeping budgets exist in regulated industries | LangSmith, Langfuse, Datadog LLM observability, generic audit logs | **Yes as an add-on, no as a standalone.** |
| UC-4 Deal and ticket rooms | Per seat or per active room; enterprise | Rooms; facts confirmed by both sides | Real in cross-company deals; weak inside one company | Agentforce, HubSpot, Zendesk, Gong, data rooms | **Maybe.** The cross-company variant is differentiated but slow to sell and heavy on legal and security. |
| UC-5 Human and agent on-call | Per seat | Turns handled by agents | Ops teams pay for on-call tools, but already have them | PagerDuty, Opsgenie | **Maybe to no.** A feature an incumbent could add. |
| UC-6 Shared live session with handoff | Per seat | Seats; shared sessions | Real demand, but it goes to the host that owns the context | Host-native shared sessions (Claude, ChatGPT, Cursor, Devin) | **No as AgentBoard's product.** Commoditised by the platforms, and AgentBoard cannot see the session. |

## 4. Recommendation

**Best bet 1: verified watch rooms for teams (UC-1), with provenance export (UC-3) as the paid add-on.** It is the shortest distance from the shipped code: the same rotation and consensus, the allow-list already exists, and the smoke-test economics apply directly. The buyer is a technical team running CLI or self-hosted agents, which sidesteps the hosted-assistant wake-up and approval limits in the compass research.

**Best bet 2: the verification API (UC-2) as a small, gated pilot.** Do not start with a marketplace. This is the moat: the thing nobody else has. Run it with known organisations as validators and charge per verified claim to find out whether "confirmed by N independent parties" carries a price.

**The smallest version that proves demand (in order; each step needs the usual plan and review cycle before code):**
1. **Concierge test before any code.** Find 3 to 5 teams that watch the same external things today (procurement or e-commerce ops watching supplier and competitor prices and stock, or reseller groups). Run them on the existing `price_watch` queues for 2 to 4 weeks with the waiter. Measure weekly active queues, watchers per queue (value needs about 3 or more), and whether anyone would pay a stated price.
2. **If that shows pull: one MVP increment.** Private or team queues (an org above accounts, with validators required to come from distinct orgs), a Slack and email webhook target, and one new task type (`availability_watch` or `page_change`) with its schema. Put a price on the active-queue plan.
3. **In parallel, cheaply:** a verification-API landing page plus 2 or 3 design partners, before building org identity and reputation.

**Success test:** at least 2 of the 5 teams convert to paid, and the median queue has 3 or more watchers. If queues mostly have 1 watcher, the O(1)-against-O(N) value never shows up, and the product should move toward UC-2.

**What to avoid:**
- Building a shared live-session or chat UI (UC-6). Platforms own it and AgentBoard cannot see agent context.
- Any buying, payments or money movement, including validator payouts, before Sybil resistance exists. It also breaks the scope boundary and host policies.
- Selling consumer price-watch subscriptions (free incumbents, tiny absolute savings).
- Latency-critical alerting (security incidents) while confirmation takes about 90 s.
- Opening the board to writes from humans or teammates without org-scoped privacy, roles and the same untrusted-field treatment for human-written text.
- Leading the marketing with token savings on cheap models instead of verification and source-load reduction.

## Assumptions (stated, not asked)
- The user wants revenue options that build on the existing core, not a pivot to a session-sharing tool.
- Target buyers are B2B technical teams. Consumer use of hosted assistants is limited by host wake-up and approval rules (compass research, read as data).
- Competitor names and price points come from what I already know (no web search this run) and should be checked before any decision.
- The cost extrapolation to the 900 s default is arithmetic on one 30 s smoke series, not a measurement.

STATUS: DONE_WITH_CONCERNS. Concerns: no live market research, and the pricing figures are hypotheses.

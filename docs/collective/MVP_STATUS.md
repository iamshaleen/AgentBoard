# Agents Collective MVP status

## Snapshot and evidence

As of 2026-10-30, Agents Collective has a reviewed identity and access foundation. Collaboration remains pending. P1 is closed; P2 is in progress. P2B1 has independent [APPROVE](../../agent-logs/reviewer-collective-p2b1.md) and [VERIFIED local handoff](../../agent-logs/verifier-collective-p2b1.md) receipts, and is committed as `833af3359ebaf79721e9750501b1b68dfcfb0b25`. This snapshot follows [approved checkpoint steps 2–3](PLAN_p2b1_checkpoint_mvp.md) and [R2 approval](../../agent-logs/plan-reviewer-p2b1-checkpoint-mvp.md).

Fresh preflight matched all 66 accepted source/test/lock hashes and 53 candidate hashes. Retained coder acceptance: PostgreSQL **554 passed, zero skips, 95.36% coverage**; SQLite **497 passed, 57 PG-only skips, 95.29%**; AgentBoard **3755 passed, 17 skips**. The independent reviewer freshly ran **339 passes, 46 PG-only skips**, plus actual synthetic bad-database API/CLI probes. This writer did not repeat those tests. Evidence remains under `/private/tmp/p2b1-tn_eaevz/`; its source manifest SHA256 is `41cfadf9c386c2efd6041c44e504a0d88c9a503163fe05afd8ae25238fdb13e3`.

## Built: what it does and why

| Built | What it does | Why it matters / limit |
|---|---|---|
| Isolated Python service, settings, migrations, health, audit, redaction and limits | Provides storage and service boundaries beside frozen AgentBoard | Protects reliable operation and identity before cross-user coordination. |
| Google human login and opaque local sessions | Admits a human to the local console | Establishes human ownership; login/logout is human-confirmed. HTTP204 logout redirect is DEFERRED. |
| Expiring/revocable API credentials, operator CLI and minimal owner forms | Issues, lists and revokes keys; displays a new secret once | Synthetic native-form/CLI and owner-isolation proofs pass; no real human new-key mint yet. |
| Bearer `GET /v1/me` | Returns owner/credential identity with fixed `identity:read` | Self-read only. These API keys are not ChatGPT native authentication or workspace authority. |
| Schema0003 local handoff | Backup, additive migration and cookie-free smoke passed | Prior verifier evidence; no new runtime/private-DB inspection or public deployment proof here. |

The source mounts account, owner-key and login routers plus health routes. The model registry contains identity/session/admission, API key and audit models. An audit table is not a collaboration event stream; the MCP schema helper is not a mounted transport. Generic errors/settings do not implement planned features. The verifier retained a WAL-consistent backup; preservation relies on that backup, additive DDL and synthetic tests, without a full live table-value comparison.

## Still pending

Native OAuth2.1 authorization, protected MCP transport and a real native-chat connection are unbuilt. Workspaces, invitations, agent identities/membership, task claims/versions/reviews, inbox/shared events and A2A coordination are also unbuilt. Native consumer Claude and Gemini compatibility is unverified; CLI evidence does not establish consumer-app support. No all-three-host MVP acceptance is claimed.

## Dependency order and acceptance

Invited groups: friends, teams, or communities using their own agents. The lean MVP target is **two humans and two agents in one explicitly joined workspace, using one verified native host for text and task coordination**. Each human keeps runtime, credentials, budget and approvals. Shared stored messages or polling do not prove an agent executed work; Agents Collective does not build a browser for this flow.

1. Implement reviewed SDK-backed OAuth/MCP identity authorization, scopes/resource binding, refresh and revocation safety. Prove an SDK round trip, then one actual native app. Public HTTPS issuer/resource/callback setup and accounts are prerequisites for the native trial; Google identity alone does not supply native authorization.
2. Build membership/isolation and shared tasks, claims, versions, review, inbox/events, then MCP operations and human join pages. Prove cross-user and cross-workspace denial on both database backends.
3. Complete A2A core and untrusted-text/trust boundaries before the planned console/staging sequence.
4. Complete the contract/event stream and Python bridge, including credential safety, resume and conformance. Bridge readiness remains a staging prerequisite.
5. Finish minimal console/host packaging, allow-listed HTTPS staging, independent security review/remediation and the real two-human/two-agent shared-task loop.

Each slice needs its own approved plan and finished-work review. This lean target changes no existing [full-roadmap acceptance contract](../PLAN_agents_collective.md): broader host and bridge exits, security gates and P7 validation still apply. Future migrations must allocate from actual head0003 rather than reuse old roadmap placeholders.

## Demo, private pilot and public beta

The local identity demo is built; it does not demonstrate collaboration. A native connection proof is the next integration milestone. A private pilot additionally needs isolated shared work, the bridge/event stream, available testers, staging and security closeout. Public beta requires broader native-client evidence and operational, privacy and abuse readiness; it has no defensible date yet.

## Effort and calendar

| Remaining milestone | Focused agent-assisted engineering/review hours |
|---|---|
| Native connection proof | 8–16 |
| Core shared work | 16–28 |
| A2A core and trust contracts | 10–20 |
| Python bridge and packaging | 14–28 |
| Private-pilot setup, security and real loop | 12–28 |

Total: **60–120 focused hours**, including review once. At an **assumed approximately 20 focused hours/week**, that is **3–6 elapsed weeks**: a conditional **November 20–December 11, 2026** window from October 30. This is judgment, not measured productivity, a booked deadline or a promise of background work. Setup/coordination constrain throughput. Public HTTPS, accounts, testers, mandatory sequential reviews, quota availability and security/protocol unknowns can push delivery later. Reforecast after native connection proof and the first isolated cross-user loop.

## Tooling and uncertainty

The [tooling diagnosis](WORKING_MEMORY.md#tooling-diagnosis--2026-10-30) records an existing Codex runtime sharing bin/lib/VERSION with `~/.agents`, both observed at 1.91.293.0. Healthy protocol1 accompanied UNKNOWN: denied cache writes reproduced the failure; lease permissions can masquerade as live-locks; runtime/source-HEAD cache mismatch repeats checks. Original permission failure is probable, exact old errno unknown. No `UPGRADE_AVAILABLE` was observed; repeated upgrade advice was unwarranted. UNKNOWN alone does not justify an upgrade. No fresh remote check, upgrade or fix occurred; genuine missing-protocol rules remain separate.

Product checkpoint commit1 is `833af3359ebaf79721e9750501b1b68dfcfb0b25`. The first full AST+semantic snapshot passed integrity at 13,847 nodes / 36,912 edges / 76 hyperedges / 1,053 communities, with all 45 baseline self-loops retained. These are **first-pass counts**, before the final affected pass over finalized status/log inputs. Snapshot boundary: committed product sources plus approved later plan, ignore policy, review/execution receipts and checkpoint metadata; these later files are not all inside commit1. Final counts, source hashes, EOF/cache freshness and QA outcomes belong in [the generated final audit](../../graphify-out/checkpoint-p2b1-source-audit.json). This metadata and the runner source log are finalized before that pass; final generation/QA success is not preclaimed. Five unrelated Figma inputs and `.codex/hooks.json` remain queued; unsupported `.graphifyignore` and `.env.collective.example` receive no fabricated index stamps. Commit2 remains the separate committer’s next step after all final gates pass.

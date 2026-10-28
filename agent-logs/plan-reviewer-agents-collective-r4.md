# Plan review: Agents Collective, Revision 4

Target: `docs/PLAN_agents_collective.md` Revision 4 (1,591 lines), planner log `agent-logs/planner-agents-collective.md`.
Scope: what Revision 4 changed since the approved Revision 3, its seven listed departures, and §4.16-§4.21, P3a.12-13, P3b.5, P10, P11, P12, P13, §6 execution order, §12 O10-O14.
User inputs read: `fe37f11a-Multi-Agent_Shared_Workspace_Architecture.md`, `f47afd07-A2A-to-MCP_Workspace_Bridge_Plugin.ts`, and the roadmap as relayed by the coordinator.
Date 2026-10-28. Worktree `.claude/worktrees/plugin-idea-pivot-d74050`, HEAD `9f1069e`.

## Reviewer record

- Role: plan REVIEWER, not the planner. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone.
- Files changed: this log only. No code, plan, config, AGENTS.md or `graphify-out/` edit. Graph freshness unaffected.
- gstack: **`/plan-eng-review`** (preamble re-run, `SESSION_KIND: interactive`). The routing-injection CLAUDE.md edit was skipped per repo rules. Outside voice not run; `/codex` is scheduled on P11 among others.
- graphify: none run. The new material is plan text and user uploads, which are not in the graph. Source checks were single known lines (`src/agentboard/mcp_server/server.py:36`), so I read them directly.

### Evidence checked

- **Uploads vs the plan's description of them.** Grep of the sketch confirms:
  - custom methods `tasks/claimLock`, `tasks/publishArtifact`, `tasks/registerAgentCard`, `workspace/getHotState`, `workspace/publishEvent`, `workspace/queryColdState`;
  - a hard-coded default JWT (`A2A_AUTH_TOKEN || "eyJ..."`, line 36);
  - `X-A2A-Agent-ID`, `?agent_id=` in the `EventSource` URL (line 128), and the `splice` drain (lines 211, 348);
  - `wrapUntrustedContext` with no closing-tag escaping.

  The architecture note proposes a Mediator LLM, a Redis Streams + Redlock or NATS bus, topics, breakout rooms, 300 s leases, a turn cap and pgvector. §4.18 and §4.19 describe all of this accurately.
- **MCP SDK 2.3.0:** `Requires-Python >=3.10`, so the bridge's `>=3.11` is fine. `MCPServer(subscriptions=...)` exists.
- **AgentBoard MCP results.** `server.py:36` says results are returned as `structuredContent` plus a JSON text block. Collective copies this pattern, which matters for the wrapper (item 3).
- **`U2_CHECK`:** ran verbatim at HEAD, exit 0. The new top-level `bridge/` and `contract/` trees fall outside the checked paths.

## (a) Departures

| # | Departure | Verdict |
|---|---|---|
| 1 | A2A core (P8a) before console, staging, `/cso` and validation | Justified: the bridge uses A2A for messages, and validation covers both edges. The bridge could use the existing REST inbox routes instead (§4.9), so this is a choice, not a necessity. Correctly left to the user as O14. |
| 2 | `/cso` scope widened | Correct consequence of 1. |
| 3 | Wrapped `/mcp` text results | Sound idea; underspecified against `structuredContent` (item 3). |
| 4 | New tables, params, errors | They fit the 12 tools and migration `0003`, and P1.8 lists the new errors. One gap: failed dependencies (item 4). |
| 5 | `/v1/stream`, `/v1/meta`, credentials refused in query strings | Correct. The refusal list touches query strings only; `/revoke` and `/token` take credentials in form bodies, which stay untouched. |
| 6 | Hub refuses high-confidence secrets (`422`) | Reasonable. False-positive risk noted under Recommended. |
| 7 | No Redis, MCP SDK `MCPServer` as "FastMCP", no mediator | Honest and flagged (O10, A11, O12). |

The departures break none of the binding decisions:
- **U1:** inbox per member; MCP and A2A adapters; external agents use A2A from P8a.
- **U2:** check passes.
- **U3:** OAuth for chat apps, `ac_` keys for REST, A2A and the bridge.
- **U4:** the bridge imports neither `agentboard` nor `agents_collective` (§3.5). The subprocess probe gains a P10 stream read.
- **AGENTS.md:** untouched.

## (b), (c), (d) Checks on the new design

- **(b) Redis deferral is sound.**
  - Leases stay as conditional `UPDATE`s, and events stay on the approved advisory-lock cursor.
  - The in-process notifier only wakes readers, and the 2 s DB catch-up means a lost signal never loses an event.
  - `LISTEN/NOTIFY` comes before Redis, and only as a wake-up signal.
  - The plan explains the difference from the roadmap honestly (§4.17, O10).
- **(c) Mediator and topics.** No mediator, no topics and no breakout crews in v1 is reasonable. Each concept is mapped to a v1 tool or marked deferred (§4.18 table). The member-run facilitator is a good fallback.
- **(d) SSE and A2A.** The SSE design is correct: `Last-Event-ID` carries the signed cursor, `snapshot` and `reset` frames are defined, there are no peer text or tokens in URLs, and buffering is non-destructive with acknowledgement by `since`. A2A uses only real 1.0 operations, and identity comes from the bearer key only.
- **(e) Bridge layout.** Sound: separate distribution and lock, the `contract/` directory with byte-equal vendored copies, one scrubber rule file restricted to a regex subset shared by Python `re` and Rust `regex`, honest scrubber limits, closing-tag escaping, and a language-neutral conformance suite. Gaps are items 1, 2, 3 and 5.
- **(f) Data model and tools.** Fits the existing design, except item 4.
- **(g) Phase order.** The order is coherent, except item 1.
- **(h) Boundary.** No new leak.

## Verdict: **REQUIRED CHANGES** (six small items, then a narrow re-check)

1. **§4.16 "Auth for the bridge", P11.1, §6 execution order.**
   - The problem: `agents-collective-bridge login` opens the console's "new key for this machine" page, but the console (P4) now runs **after** P11.
   - The fix: pick one key source available at P11 and test it. Options:
     - `admin.py create-api-key` for P7 testers;
     - a small server-rendered key page added in P3b.2 beside `/join`, behind the session cookie and CSRF;
     - deferring `login` to P4.
2. **§4.16 "What it cannot do", P11.4: MCP resource notifications.**
   - The problem: under the MCP spec, `notifications/resources/updated` is only valid for a resource the client has subscribed to via `resources/subscribe`. The server must also declare the `resources.subscribe` capability.
   - The fix: the bridge lists and reads `collective://inbox`, advertises `resources: {subscribe: true}`, and sends updates only after a subscribe.
   - Also: the hub has no resources (`subscriptions=False`). State that this is a bridge-only surface outside `mcp-tools.v1.json`, and add resource-subscription cases to the conformance suite.
3. **§4.13 Revision 4 bullet, P3b.5, §4.21 conformance: wrapper vs `structuredContent`.**
   - The problem: the copied result pattern returns `structuredContent` plus a JSON text block (`agentboard/mcp_server/server.py:36`). The plan doesn't say what happens to `structuredContent`.
   - The fix:
     - state that `structuredContent` stays unwrapped JSON with `untrusted_fields`, and only the text block is wrapped;
     - the conformance suite compares both;
     - the honest-limits text notes that hosts feeding `structuredContent` to the model never see the delimiters.
   - Prefer JSON-level escaping (`<` → `<` inside strings) over `&lt;`, so the wrapped text still parses to exactly the `structuredContent` value.
4. **§4.4 Revision 4 task rules, P3a.12: failed dependencies.**
   - The problem: if a dependency ends `cancelled` or `rejected`, its dependents stay blocked forever.
   - The fix:
     - emit `task.dependency_failed` to the dependent's creator;
     - let the creator or an admin edit dependencies (an `all`-profile `task_set_deps` tool and a REST `PUT .../tasks/{id}/deps`, with the same cycle and workspace checks);
     - add the matching tests to `test_task_deps.py`.
5. **P11.7, §6 common exit criteria: bridge supply chain.**
   - The problem: pip-audit currently covers only the root lock, but the bridge runs on users' machines.
   - The fix: add `uv export --frozen` + `pip-audit --strict` on `bridge/python/uv.lock` to the bridge CI job. For the git-subdirectory install before PyPI (O11), pin installs to a tag or commit in the README snippets, never a branch.
6. **P0.1.** The text says the user answers "O1-O9", while the blocking list names O10-O14. Make it O1-O14.

### Recommended (non-blocking)

- §4.20: block JWTs at the edge only. At the hub, downgrade JWT-shaped strings to `warn`: example tokens (jwt.io and docs) are common in legitimate artifacts, and the hub `block` has no override.
- Document that `aci_` invite links cannot be posted in workspace content. The gatekeeper blocks them by design, and invites go human to human.
- P11.7: run the hub for conformance on Linux only, and the bridge on the OS matrix against it. Give the cursor and credentials permission tests a Windows ACL variant.
- Bridge env prefix `COLLECTIVE_BRIDGE_`, so it never collides with hub settings on a developer machine.

## User decisions still needed

- **O10** No Redis in Phase 1 (differs from the roadmap).
- **O12** No LLM mediator in v1 (differs from the architecture note).
- **O14** Execution-order change: A2A core and the bridge before staging, `/cso` and validation.
- **O11** PyPI publish of `agents-collective-bridge` (account and name).
- **O13** Scrubber default: `block`.
- Still open from before: **O1** and **O6** (block P2.4), **O3** and **O9** (block P5), **O7** (blocks P5.3).

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review (`/plan-eng-review`) | Coordinator: review Revision 4 | User inputs changed scope after approval | 4 | issues_open | 7 departures checked, none breaks a binding decision; 6 required changes (small), 4 recommended |
| Outside Voice (`/codex`) | Optional | Scheduled on P2, P3a, P3b, P8a, P8b, P11 | 0 | skipped | n/a |
| Security (`/cso`) | Scheduled P6 (widened), P8.8 | Plan-level pass done | 0 | pending | items 3, 5 |

VERDICT: REQUIRED CHANGES. Narrow re-check of items 1-6, then approve.
OUTSIDE COVERAGE / CROSS-MODEL: none this run.

**UNRESOLVED DECISIONS:**
- O10 Redis in Phase 1 (user).
- O12 LLM mediator (user).
- O14 execution-order change (user).
- O11 PyPI publish, O13 scrubber default (user).
- O1, O3, O6, O7, O9 (user; block P2.4, P5, P5.3).

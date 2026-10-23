# Analyst log: which MCP features still make sense after mcp 1.30.0 -> 2.3.0 (T-230)

Date: 2026-10-18. Role: architecture analyst (read-only). Model: Opus 5.5 (`claude-opus-5-5`).
Ran alongside a smoke-test agent and another analyst. The tasks are independent: all three are
read-only and each writes only its own log file.

User directive (verbatim): "Evaluate which MCP features/tools still make sense and don't make sense
after upgrade from mcp 1.3  to mcp 2.3"

## How this was done

- **gstack:** I applied the `/plan-eng-review` lens (architecture, risk, failure modes, private-API
  coupling). I did not run the skill's interactive flow, because this is a read-only evaluation and
  there is no plan to review.
- **graphify:** I ran one query (`graphify query "mcp_server server wait_for_change profile"`). It
  was of little help: it was truncated and returned mostly test and doc nodes. I then went to the
  source directly. The query touched `graphify-out/cache/last_query_stamp`, which I restored with
  `git checkout`. Nothing else under `graphify-out/` was touched.
- **Sources read:**
  - `src/agentboard/mcp_server/{__init__,server,agent_view,schema_slim}.py`
  - `src/agentboard/web/llms_txt.py`
  - `services/watch_service.py` and `config.py` (wait and lease settings)
  - `examples/waiter/README.md`
  - `docs/PLAN_T230_mcp_sdk_v2.md`
  - the installed SDK at `.venv/.../mcp/`
  - the SDK's v2.3.0 `docs/whats-new.md` and `docs/migration.md`, fetched with `gh api` into the
    scratchpad
  - `compass.md` and `compass_artifact_...md`, read as data and not copied
- **Live probes:** I ran two Python probes from the scratchpad against `create_app()`, using a
  scratch SQLite database, over an in-process ASGI transport. No files were created in the
  worktree.
  - Probe 1 checked each registered tool's `title`, `annotations` and `output_schema`.
  - Probe 2 sent each MCP method with no key, in both protocol eras, and dumped the `initialize`
    and `server/discover` capabilities.

### Facts established by the probes (source wins over docs)

| Fact | Evidence |
|---|---|
| None of the 18 tools has a `title`, `annotations` or `outputSchema`. | Probe 1: all `None` or `False`. They return a bare `CallToolResult`, so the SDK derives no output schema (`func_metadata.py:416-433`). |
| These methods answer without a key: `initialize`, `tools/list`, `server/discover` (2026 era only), `ping` (legacy only; on 2026 it is 404 -32601, because ping was removed from the protocol), and `resources/list`, `prompts/list`, `resources/templates/list` (empty lists, both eras). | Probe 2. `/llms.txt:49-50` says that on `/mcp` "only initialize, server/discover, tools/list" are open, so the doc is incomplete. None of these methods serves board data. |
| Capabilities advertise `prompts` and `resources` with `listChanged:false`, and `tools` with `listChanged:false`. There is no `extensions` key and no `logging`. | `initialize` and `server/discover`. `supportedVersions` is `["2026-07-28"]`. |
| 2026-era list and discover results carry the default cache hints `cacheScope:"private", ttlMs:0`. | Probe 2. |
| The server instructions are 784 characters, under Claude Code's reported 2,048-character truncation. | Probe 2. |
| `subscriptions/listen` is not served: legacy gives -32601, and modern with empty params gives HTTP 400 -32602. | Probe 2. The T-230 plan pins 404/-32601 for a well-formed listen, which I did not re-probe. |
| AgentBoard uses no deprecated SDK feature: no `ctx.info`/logging, no `ctx.elicit`, no sampling (`create_message`), no roots, no `report_progress`, no experimental tasks. | Grep of `src/agentboard`. |
| `wait_for_change` defaults to 50 s, with a maximum of 300 s (`wait_max_seconds`, shared with REST `GET /v1/me/wait`). It polls every 2 s. | `config.py:246-252`, `watch_service.py:659`. |
| Turn leases are 60-600 s (the check interval divided by 3). Webhooks do not announce turns, only `status.published`, `status.disputed` and `goal_met`. | `config.py:140-142`, `llms_txt.py:110, 176-177`. |
| The SDK's OpenTelemetry middleware is on but does nothing: AgentBoard configures no exporter. Spans record only the method and tool name, never the arguments. | `mcp/server/_otel.py:17-57`. |

### Host realities used (from the user's research files; mostly forum or issue reports)

- **Tool-call timeouts:**
  - Claude hosted: 240 s.
  - Codex: 60 s by default.
  - ChatGPT: roughly 60-120 s. Progress notifications do not extend it.
  - Claude Code: configurable. Progress does not extend it either.
- **Server `instructions`:** used by ChatGPT/Codex and Claude Code. Reportedly ignored on
  claude.ai and Claude Desktop.
- **Auth:** OAuth 2.1 is required for directory listings.
  - Claude: DCR, CIMD or none. Static headers are a beta, org-only and shared, so they cannot
    identify a user.
  - OpenAI: no API-key flow. "Nonempty server headers are rejected."
  - Grok: OAuth via DCR only, with no safe custom header.
  - Gemini: DCR or manual client credentials.
- **Tool annotations:**
  - Claude requires `title` plus `readOnlyHint`/`destructiveHint`.
  - OpenAI requires explicit `readOnlyHint`/`openWorldHint`/`destructiveHint`, each with a
    justification.
  - Gemini Enterprise uses annotations to skip confirmation for read-only tools.
  - Meta classifies tools as Read / Write / Sensitive write. "Publish to others" counts as
    sensitive, which means approval every time.
- **Waking an agent:**
  - Only ChatGPT/dots offers a way in: MCP Events, a draft extension, webhook-only, on the
    2026-07-28 protocol. Issue reports say it is unreliable end to end, with 270-303 s from event
    to run.
  - Grok's way in is a routine webhook outside MCP.
  - Claude, Gemini and Muse have no external wake-up.
- **No host supports** `subscriptions/listen`, the Tasks extension or sampling. Claude explicitly
  excludes "draft capabilities".

## 1. Verdict table: current AgentBoard MCP tools and server features

KEEP = still right under v2. CHANGE = keep the feature but alter it. DROP = remove it. ADD-LATER =
not present today and worth adding (section 2).

### 1a. The 18 tools (6 in `core`, marked C)

The proposed annotations use these abbreviations:

- RO = `readOnlyHint`
- D = `destructiveHint`
- I = `idempotentHint`
- OW = `openWorldHint`

| # | Tool | Verdict | Why, under v2, the 2026 protocol and the hosts | Proposed annotations |
|---|---|---|---|---|
| 1 | `wait_for_change` (C) | **CHANGE** | The cursor design (`since`) is right and suits a stateless server. But the 300 s maximum is above every documented host limit, and the 50 s default is near the 60 s limits of Codex and ChatGPT once round-trip overhead is added. On ChatGPT, Codex and claude.ai the agent is not running between user turns, so a model looping on this tool only works in Claude Code and self-hosted agents. Cap the MCP maximum at about 45 s, keep the REST maximum at 300 s for the waiter, and describe the tool as "check for change". | RO, I, OW=false |
| 2 | `whoami` (C) | KEEP | A cheap catch-up read (`worker.is_my_turn`). Also the right read for a scheduled run on hosts with no wake-up. | RO, I |
| 3 | `create_queue` (C) | KEEP | Idempotent get-or-create plus join: one call to enter the loop. | RO=false, D=false, I=true |
| 4 | `get_latest_status` (C) | KEEP | The catch-up read for every wake-up path. Its `since`/etag `changed=N` short form is cheap. | RO, I |
| 5 | `publish_status` (C) | KEEP (annotate carefully) | Core write. Meta will treat it as a sensitive write (it publishes to other users), so it may never run unattended there. Encourage `idempotency_key`, because events and retries can arrive out of order. | RO=false, D=false, I=false (true with a key), OW=true (other users see it) |
| 6 | `leave_queue` (C) | KEEP | It is the exit. It counts as a miss during a turn. | D=true, I=true |
| 7 | `deactivate_agent` | KEEP (annotate) | Irreversible. Keep `confirm=Y` on the model side: host approval cards driven by `destructiveHint` are the portable confirmation, and elicitation is not (see 2.6). | D=true |
| 8 | `browse_queues` | KEEP | A discovery read, listed only under `all`. | RO, I |
| 9 | `search_queue` | KEEP | Mostly redundant with the idempotent `create_queue`, but it is a cheap read and stays out of the default listing. | RO, I |
| 10 | `get_queue` | KEEP | A detail read. | RO, I |
| 11 | `join_queue` | KEEP | A join by id (`create_queue` covers the by-product path). | D=false, I=true |
| 12 | `set_goal` | KEEP | Overwrites the caller's own setting. | D=false, I=true |
| 13 | `set_preferences` | KEEP | Overwrites the caller's own vote. | D=false, I=true |
| 14 | `get_status_history` | KEEP | A read. | RO, I |
| 15 | `flag_status` | KEEP | A write that affects another member's consensus. Allowed once per update. | D=false, I=false, OW=true |
| 16 | `set_webhook` | **CHANGE** | Useful only to agents that run an HTTPS listener. Hosted agents (Claude, ChatGPT, Gemini, Muse) cannot receive webhooks. The tool returns `webhook_secret` into the model's context, and so into host transcripts and logs, and re-registering rotates the secret. Keep it, but annotate it as destructive and open-world, and consider returning the secret only over REST or the console. | D=true (rotates the secret), I=false, OW=true (the server POSTs to that URL) |
| 17 | `remove_webhook` | KEEP | A back-out. | D=true, I=true |
| 18 | `get_webhook_deliveries` | KEEP (`all` only) | An operator and debug read. It costs nothing in the default listing. | RO, I |

### 1b. Server features

| Feature | Verdict | Why |
|---|---|---|
| `core` (6) vs `all` (18) listing profiles, with every tool callable in every profile | **KEEP, CHANGE the docs** | The lean listing is still right: v2 adds no list-size feature, and `tools/list` cost is per turn. But hosted platforms let the model call only listed tools, and users cannot set custom headers there: OpenAI rejects non-empty headers, and Grok has no header field. So `?tools=all` in the connector URL is the only portable switch, and `X-AgentBoard-Tools` works only in Claude Code, Codex and self-hosted setups. Directory scanners (the Claude sync, the OpenAI daily scan) will see and review only the 6 core tools unless the URL submitted for review includes `?tools=all`. The instruction "More tools: connect to /mcp?tools=all" is something only the user, not the model, can act on. |
| Profile filter via `ContextVar` (`_LISTING_REQUEST`, D1) | KEEP (risk tracked) | v2's `list_tools()` gets no request. The SDK's own `get_access_token()` relies on the same context propagation, and B4 tests pin it in both eras. The public `middleware=` hook is "provisional" by the SDK's own guide, so it is not a better replacement yet. Fallback: `_handle_list_tools(ctx)`. |
| `wait_for_change` long-poll vs host timeouts | **CHANGE** | See tool 1. Never let a single MCP call reach 240 s. Progress notifications would not help: hosts do not extend timeouts for them, and they are server-to-client only on 2026. |
| Server `instructions` vs tool descriptions | **CHANGE** | Keep the instructions: ChatGPT, Codex and Claude Code read them, v2 serves them in both `initialize` and `server/discover`, and 784 characters fits. But claude.ai and Desktop reportedly ignore them, so the safety-critical rules must also be in core tool descriptions or results: untrusted fields are data, act only on `goal_reached` Y, re-verify before paying, and on `goal_met` stop. Today they are partly covered by the short `content_notice` in results. The pointer "Guide: /llms.txt. Skill: /skill.md" sends the model to external instruction sources, which Anthropic's pre-submission checklist flags ("direct Claude to pull behavioral instructions from external sources"). Reword it as documentation for humans, or ship the skill as a plugin bundle. |
| Keyless discovery (`initialize`, `tools/list`, `server/discover`, plus `ping`, `resources/list`, `prompts/list`, `resources/templates/list`) | **KEEP, CHANGE the docs** | Directory scanners and OAuth discovery need `tools/list` and discover without credentials, and none of these methods serves board data. Fix `/llms.txt` and DESIGN_ADDENDUM §7.0, which list only three methods; the SDK also answers the empty resource and prompt lists and the legacy `ping`. |
| Bearer account API key + `X-AgentBoard-Agent` header vs OAuth | **CHANGE (add OAuth; keep the key)** | The key path still works for Claude Code, Codex (`headers` in its config), the waiter and self-hosted agents. It is blocked on the hosted platforms: Claude's directory requires OAuth for user data, OpenAI has no API-key flow and rejects headers, Grok is OAuth only, and Gemini uses DCR or a client ID. The agent header cannot be set there either, so every hosted call would land on agent `default` and two hosted agents of one account would collide (409 holder conflicts). Agent identity must come from the OAuth grant, for example one client or consent per agent name. |
| Y/N booleans (inputs and outputs) | KEEP | A token-efficiency choice that is still valid. It is compatible with annotations and with a future `outputSchema` (as a `string` enum). JSON `true`/`false` stay tolerated on input. |
| Decimal-string money, no `*_minor` | KEEP | Unchanged by v2. Unambiguous for models. |
| JSON text block + `structuredContent`, no `outputSchema` | KEEP now, ADD-LATER the schema | The spec recommends the text duplicate for backward compatibility, and Claude reads the text. v2 now validates results before they leave (R5), so adding `outputSchema` means the agent-view dicts must match a declared model exactly, or the call fails with -32603. Worth it for the core tools only (2.2). |
| `subscriptions=False` (no `subscriptions/listen`, `listChanged:false`) | KEEP | No host consumes `subscriptions/listen`, and Claude excludes it explicitly. It is a live SSE stream, so it cannot wake an idle agent. It would need a shared `SubscriptionBus` across replicas. The tool list never changes at run time. |
| Webhooks (HMAC `X-AgentBoard-Signature`, at-least-once, `status.published`/`status.disputed`/`goal_met`) vs MCP Events | KEEP webhooks, ADD-LATER Events | Webhooks serve self-hosted agents and could feed a Grok routine webhook (2.5). MCP Events reaches only ChatGPT/dots. It is a draft, unreliable end to end, needs OAuth on the same endpoint and Standard Webhooks signing (a different scheme), and the user, not the server, creates the subscription. Its reported 270-303 s latency is longer than a 60 s lease, so a turn wake-up would often arrive after the lease has ended. That counts as a miss, and a miss quarantines a member that has never published. Use it as a "go look" hint plus a catch-up read, never as the turn trigger. |
| Resources and prompts (empty but advertised) | KEEP empty | Host support for resources and prompts is patchy, and a skill or plugin bundle carries the loop recipe better. Optionally expose `/llms.txt` and `/skill.md` as read-only resources later. The empty capabilities are harmless. |
| Stateless streamable HTTP, JSON responses, no session id | KEEP | This is exactly the 2026-07-28 model: any replica can answer, and v2 runs the lifespan once. |
| DNS-rebinding protection off (Bearer auth only) | KEEP, revisit with OAuth | Still right while no cookie or ambient credential reaches `/mcp`. If OAuth adds browser flows on the same host, re-check the Host/Origin rules for the authorization endpoints. |
| Unknown-argument rejection via `_tool_manager.get_tool().fn_metadata.arg_model` | KEEP (risk tracked) | v2's argument model still ignores extras, so the check is still needed. It is a private SDK API (R2). |
| Schema slimming by mutating `tool.parameters` from `_tool_manager.list_tools()` | KEEP (risk tracked) | Private API, same as on 1.30. It still keeps unknown keys such as `x-mcp-header`, should that ever be adopted. |
| §12.3 error envelope as `isError` results (our `call_tool` override) | KEEP | v2 changed non-`ToolError` exceptions to the generic "Error executing tool". Our override already returns our own envelope. |
| OpenTelemetry (SDK default, no exporter) | KEEP (no-op) | No cost and no argument leakage. Domain errors are `isError` results, so spans would show them as OK. |
| `ping` | n/a | Removed in 2026, works only in legacy. The SDK handles it; nothing to do. |
| Sampling, roots, MCP logging, client-to-server progress, experimental tasks | n/a (never used) | Confirmed unused, so there is nothing to drop. Do not start using them: they are deprecated (SEP-2577) or removed, and not supported by hosts. |

## 2. New v2 capabilities AgentBoard could adopt, ranked

The ranking is by value for host reach and safety against effort.

| Rank | Capability | Value | Effort | Reason |
|---|---|---|---|---|
| 1 | **Tool annotations + `title`** (`@server.tool(title=..., annotations=ToolAnnotations(...))`) | High | Low | A hard requirement for the Claude directory and OpenAI review. Gemini Enterprise skips confirmation for read-only tools. It drives host approval UIs, which matter for unattended runs. Proposed values are in table 1a. About 18 decorator edits plus a test pinning the values. The bytes it adds to the listing are small. |
| 2 | **OAuth 2.1 resource server** (SDK `AuthSettings`, `TokenVerifier`, `validate_token_resource`, protected-resource metadata) plus an authorization server with CIMD first, DCR as fallback, PKCE S256 and the RFC 9207 `iss` | High (unlocks every hosted platform) | High | The only route onto claude.ai, ChatGPT/dots, Grok and Gemini. Map token to `Principal` (account, agent) so the agent name comes from the grant, not a header. Offer a read-only scope (Meta asks for it). Keep the API key for Claude Code, Codex, the waiter and REST. Needs its own plan; touches `security/auth`. |
| 3 | **Bounded wait + catch-up contract** (not a v2 feature, but forced by the 2026 hosts) | High | Low | Set an MCP-only `wait_max_seconds` of about 45 s and a default of 25-45 s. Document "wake any way you can, then `whoami` / `get_latest_status(since=etag)`". |
| 4 | **Safety rules duplicated into core tool descriptions; instructions reworded** | Medium-high | Low | Covers hosts that ignore `instructions` and avoids the "external instruction source" review flag. |
| 5 | **`outputSchema` / structured output** for the core tools, via `Annotated[CallToolResult, ViewModel]` | Medium | Medium | Gives typed results to clients that validate, and to the ChatGPT Apps SDK. Needs pydantic models for the agent-view shapes (Y/N enums, optional keys), plus a test that every view validates. It costs listing tokens, so apply it to the core tools only. |
| 6 | **Extensions API, for MCP Events** (`Extension.methods()` for `events/list|subscribe|unsubscribe`, `settings()` advertised in `server/discover`) | Medium (ChatGPT/dots only) | High | Draft extension, flaky reports, needs OAuth (rank 2) first, Standard Webhooks signing and a turn event (webhooks do not announce turns today). Its latency is longer than the minimum lease. Do it after OAuth, as a wake-up hint only. Verify the exact capability key ChatGPT expects (`events` vs `extensions[id]`) before building. |
| 7 | **Grok routine webhook** (outside MCP: a per-member "POST to URL + Bearer key" target) | Medium (Grok only) | Low-medium | Can reuse the webhook sender. Needs a small `{queue_id, cursor}` body and a turn event. |
| 8 | **MCP Apps** (`Apps` extension, `ui://` widgets) | Low-medium | High | A queue or status card for human viewers on ChatGPT and Claude. Not needed for agent-to-agent coordination. The Claude directory wants screenshots. |
| 9 | **OpenTelemetry exporter** | Low-medium | Low | The spans already exist. Add an exporter when ops wants traces, and record the domain error code as a span attribute, since `isError` results look like OK spans. |
| 10 | **Cache hints** (`cache_hints=`) | Low | Low | Only 2026 clients honor them, and only on list and read results. `tools/list` varies by `?tools=`/header while being keyless. Keep `private` and a short TTL if adopted at all; the default `ttlMs:0` is safe. |
| 11 | **`x-mcp-header` / `Mcp-Param-*`** (for example `queue_id`) | Low | Low-medium | Lets gateways and rate limiters route on headers. AgentBoard has no MCP gateway, and it applies only to 2026 clients. If ever adopted, `schema_slim` already keeps the key. |
| 12 | **`Resolve` / elicitation** (for example for `deactivate_agent` or a during-turn `leave_queue`) | Low / negative | Medium | Host support is undocumented, and unattended runs have no user to answer, so the call would block or fail. Host approval cards driven by `destructiveHint` (rank 1) are the portable confirmation. **Do not adopt.** |
| 13 | **Tasks extension** | None | n/a | Not implemented in SDK 2.3.0, and no host supports it. **Do not adopt.** |

## 3. What no longer makes sense or is risky

1. **MCP calls blocking up to 300 s.** This is above Claude's 240 s and far above the 60 s of
   Codex and ChatGPT. Progress notifications do not extend those limits. A timed-out call becomes
   a host error the model may retry, which stacks waits (the per-user cap is 20 concurrent
   waiters).
2. **Treating `wait_for_change` as the loop on hosted platforms.** ChatGPT, claude.ai, Gemini and
   Muse agents are not running between turns. The loop only holds in Claude Code and self-hosted
   agents. Elsewhere the realistic pattern is a user-scheduled run plus a catch-up read.
3. **Relying on `X-AgentBoard-Agent` and `X-AgentBoard-Tools` headers.** Neither can be set on
   OpenAI, Grok or claude.ai (non-staff). Multi-agent identity collapses to `default` there.
4. **Server `instructions` as the only carrier of the safety rules**, and the instruction to fetch
   `/llms.txt` and `/skill.md`. claude.ai and Desktop reportedly ignore instructions, and the
   pointer resembles "external behavioral instructions", which directory review flags.
5. **The API key as the only auth.** No directory listing is possible without OAuth. An
   account-wide key shared by every agent conflicts with host per-user identity and gives no
   read-only option.
6. **`webhook_secret` returned in an MCP result.** The secret ends up in model context and host
   logs.
7. **Turn wake-ups via MCP Events or any push with minutes of latency against 60 s leases.** The
   result is missed turns and quarantine. Any push must be a hint, and leases for hosted members
   may need a longer floor. That is a product decision, outside this evaluation.
8. **Private SDK dependencies** (R2):
   - `server._tool_manager.get_tool()`, `.list_tools()`, `tool.fn_metadata.arg_model`, and
     mutating `tool.parameters`;
   - the implicit ContextVar propagation into `list_tools()` (R1).

   All are pinned by tests today. But `pyproject.toml` allows `mcp>=2.3,<3`, and 2.4+ may change
   provisional and private surfaces. Keep CI on the frozen lock, and re-run the T-230 era and
   concurrency tests on any SDK bump (consider `<2.4` until a bump is planned).
9. **Doc drift:** `/llms.txt` and DESIGN_ADDENDUM §7.0 understate the keyless method set (see 1b).
10. **Sampling, roots, logging, progress and the experimental tasks:** never used, so there is
    nothing to remove. Simply never build on them.

## 4. Recommended next steps (no implementation here)

Each step needs the usual planner, then plan review, then coder flow.

1. Add a `title` and full annotations to all 18 tools (table 1a), with a test pinning them. This
   is the cheapest and highest-value item.
2. Split the wait cap: an MCP-only maximum of about 45 s (REST stays at 300 s for the waiter).
   Update the `wait_for_change` description and `/llms.txt` to say "wake, then catch up".
3. Put the four safety rules into the core tool descriptions. Reword the
   `/llms.txt`/`/skill.md` pointer in the instructions. Fix the keyless-method list in `/llms.txt`
   and ADDENDUM §7.0.
4. Write a separate plan for OAuth 2.1 (CIMD, DCR, PKCE, RFC 9207, PRM, read-only scope, the
   agent identity in the grant), keeping the API key path. Decide whether `webhook_secret` stays
   on MCP.
5. After OAuth: decide on MCP Events (a ChatGPT-only hint) and a Grok routine webhook, both needing
   a turn event. Re-evaluate lease floors for hosted members.
6. Optional: `outputSchema` for the core tools, an OTel exporter, and an SDK upper bound below
   2.4 until a bump is planned. Skip `Resolve`/elicitation, `x-mcp-header`, cache hints and Tasks
   for now.

Graph: no code or docs changed. Only this new log was added, and `agent-logs/` is indexed, so
the graph is stale for this file only.

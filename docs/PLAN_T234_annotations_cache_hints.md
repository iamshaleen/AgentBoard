# PLAN T-234: MCP tool titles and behaviour hints on all 18 tools, plus explicit cache hints

Status: FOR PLAN RE-REVIEW, Revision 3 (architect, Opus 5.5, 2026-10-18). Plan checked with gstack
`/plan-eng-review` (preamble ran; no human in a sub-agent, so recommended options were taken and
are recorded as D1-D6; report at the end). Log: `agent-logs/architect-t234.md`. Roles: coder
Sonnet 5.5, plan reviewer Opus 5.5. Tree: HEAD 6196938 plus the untracked files in `git status`.

**Revision 2 (D3 decided, 2026-10-18, relayed by the coordinator):** the user chose to raise the cap. It is now
BINDING: the raw core-listing cap at `tests/test_mcp_tools.py:313` goes from 4,200 to 4,890, and a
10,510 cap is added (numbers superseded by Revision 3: 4,968 / 10,715) for the all-tools listing, both with a comment explaining the growth
(annotation metadata; the model-facing budgets are unchanged). No description trimming.

**Revision 3 (2026-10-18, after plan-reviewer-t234: CHANGES REQUIRED; user decision relayed by the
coordinator):** BINDING user decision, superseding the D2 part and the D3 numbers: all 8
read-only tools also send `destructiveHint: false`, because OpenAI's submission schema requires
`destructiveHint` on every tool (`idempotentHint` stays left out on reads). Caps are now **4,968**
(core raw) and **10,715** (all raw), measured 4,962 / 10,709. Also: T3 checks only schema keywords
(change 2); §2 reasons fixed (`wait_for_change` catch-up, the goal-met notice for `create_queue` and
`set_goal`, the `flag_status` cite, D1's goal-met exit; change 3); README says "marked stale at
once" (change 4); the reviewer's executability nits are fixed (change 5). No hint value changes
apart from `destructiveHint` on reads.

User directive (binding, verbatim): "from the 'worth adopting (ranked)' adopt 1, 6". Per the
coordinator, this means **#1**: a tool `title` plus the four annotations (`readOnlyHint`,
`destructiveHint`, `idempotentHint`, `openWorldHint`) on all 18 MCP tools, and **#6**: MCP SDK 2.3
cache hints (`cache_hints=`).

Goal: every tool in `tools/list`, in both protocol eras, carries an honest title and honest
behaviour hints, and the server states its cache policy explicitly: no board data and no tool
list ever gets a positive TTL (they are marked stale at once, `ttlMs` 0, private), and only the
caller-independent `server/discover` result does. The tool set,
schemas, descriptions, results, errors, auth, profiles and the instructions do not change.

Scope: the current 18 tools as they are. The tool-merge analyst
(`agent-logs/analyst-mcp-tool-merges.md`) recommends no merges.

## 0. Decisions (architect; the user may overrule any of them)

| ID | Question | Decision | Why |
|---|---|---|---|
| D1 | What makes a hint true? | **readOnly**: the call changes nothing the caller or anyone else can observe, except the time-driven rotation catch-up that every reader triggers (`load_queue`, `operations.py:136-152`; `watch_service._advanced_queue`, `watch_service.py:248-257`). **destructive**: the call ends, removes or invalidates something that a further call cannot restore: a membership (rejoin cooldown, miss), a webhook, a webhook secret, an agent. Overwriting the caller's own goal or vote is not destructive (calling again restores it). A **goal-met exit** (the membership ends because the member's own goal is met; its webhook goes off with `disabled_reason='goal_met'`, `membership_service.py:483-487`) also counts as **non-destructive**, although getting the webhook back needs `set_webhook` and a new secret: it is the intended success path, the member may rejoin at once (§19.4, D8), and it is reachable from `publish_status` (also for other members), `create_queue`, `join_queue` and `set_goal`, so marking it destructive would make hosts prompt on every publish. **idempotent**: a repeat with the same arguments has no further effect (a refused repeat counts as no effect). **openWorld**: the call can make AgentBoard contact an address outside AgentBoard (DNS resolution of a webhook URL, a webhook POST now or later by the delivery worker) or publishes content to other accounts. | The hints are static per tool, so each one is the worst case over the tool's arguments. Host approval UIs and directory review read them (analyst log, rank 1). The defaults are `destructiveHint: true` and `openWorldHint: true` (`mcp_types/_types.py:1385-1408`), so every value is sent explicitly, never left to a default. |
| D2 | Send all four hints on read-only tools? | **BINDING (user, Revision 3): three.** Read-only tools send `readOnlyHint: true`, `destructiveHint: false` and `openWorldHint: false`; `idempotentHint` is left out. Write tools send all four. | OpenAI's submission schema requires `readOnlyHint`, `openWorldHint` and `destructiveHint` on every tool (`chatgpt-app-submission.v1.json`, per the plan review), and the analyst reports that Claude's directory wants `readOnlyHint` and `destructiveHint` (`analyst-mcp23-features.md:67-69`). No host requires `idempotentHint`, and the spec says it is "meaningful only when readOnlyHint == false" (`_types.py:1397`). Measured: leaving it out on reads saves 72 characters on core and 192 on `all` against sending all four (section 3). |
| D3 | The core listing breaks the 4,200 raw-size test (`tests/test_mcp_tools.py:313`). Raise it, or trim descriptions? | **BINDING (user, Revision 2; numbers from Revision 3).** **Raise that raw wire cap to 4,968** (measured 4,962) and add a raw `all` ceiling of **10,715** (measured 10,709). The **model-facing budgets stay 4,200 and 8,500** (`tests/test_mcp_agent_view.py:40-41`), which still pass unchanged at 4,198 and 8,402. | Titles and hints add 770 raw characters to the core listing. Trimming descriptions by 770 characters would remove real guidance from 6 short descriptions (the 6 core descriptions total 963 characters). The T-219 G.3 budget counts what a host forwards to the model: name, description and input schema (`_listing_chars`, `test_mcp_agent_view.py:425-430`). Titles and annotations are host UI metadata, and those numbers do not move. The cap at `:313` counts the whole JSON. It is raised by exactly the measured growth plus 6 characters of slack, the same slack it has today (4,192 of 4,200). Not verified: which fields each host really forwards (risk R6). **BINDING (user decision, 2026-10-18): raise the cap as above; no description trimming.** |
| D4 | Cache hints for `tools/list`? | **Explicit `CacheHint(ttl_ms=0, scope="private")`** (the SDK default, now pinned). | Its content depends on `?tools=` and `X-AgentBoard-Tools` (`profile_of`, `server.py:245-260`). The spec cache key is "the request method together with the request parameters", and a client "MUST NOT serve a cached response for a request whose method or parameters differ" (spec `server/utilities/caching.mdx:29-32`). Neither the query string nor the header is a parameter. The SDK's own client keys on the URL but not on headers (`mcp/client/client.py:405-410`, docs `client/caching.md:94`), and one AgentBoard API key is shared by all agents of an account, so even a `private` cache could give one agent's core list to another agent of the same account that sends the header. There is no `listChanged` notification (`subscriptions=False`, `server.py:463`), so any positive TTL would also serve a stale list after a deploy. The gain is small: clients list tools once per connection. |
| D5 | Cache hints for the other methods? | **`server/discover`: `CacheHint(ttl_ms=300_000, scope="public")`.** `resources/list`, `resources/read`, `resources/templates/list`, `prompts/list`: **explicit `CacheHint(0, "private")`**. | The discover result has the supported versions, the capabilities and the instructions. It is the same for every caller: today's test checks that no key, a bad key and a session token get the same answer (`test_mcp_tools.py:1261-1283`). It changes only on a deploy. Five minutes is the spec's own example (`caching.mdx:129`). The SDK's `Client` never caches discover (`client/caching.md:102`), so only gateways and `prior_discover` users see the TTL. The resource and prompt lists are empty today. They are pinned to 0/private so that a future resource holding board data can never inherit a cacheable hint, and so that an SDK upgrade that changes the defaults is caught by a test. |
| D6 | Change `/llms.txt`? | **No.** | It is 13,496 of its 13,500 characters. It does not mention annotations or caching, so nothing in it becomes false. The titles and hints describe themselves in `tools/list`. |

## 1. Evidence (verified 2026-10-18)

### 1.1 How the SDK carries titles and annotations

* `MCPServer.tool(name, title, description, annotations, ...)` (`mcp/server/mcpserver/server.py:669-674`).
  `list_tools` copies `title` and `annotations` into each wire `Tool` (`server.py:516-530`).
* `ToolAnnotations` fields and defaults: `read_only_hint` (default false), `destructive_hint`
  (default true, "meaningful only when read_only_hint == false"), `idempotent_hint` (default
  false, same note), `open_world_hint` (default true) (`mcp_types/_types.py:1365-1408`). The class
  says that clients should never trust annotations from untrusted servers (`:1368-1373`). The spec
  says the same: "clients **MUST** consider tool annotations to be untrusted unless they come from
  trusted servers" (`docs/specification/2026-07-28/server/tools.mdx:305-306`).
* Schema slimming runs only on `tool.parameters` (`server.py:504-505`, `schema_slim.py:32-34`).
  It never touches `title` or `annotations`. A test pins this anyway (T3).
* Probe (scratchpad, section 3): with the planned values set, both eras list `title` and
  `annotations` (camelCase keys, `None` fields left out) on `/mcp`, `/mcp?tools=all` and with the
  header.

### 1.2 What `cache_hints=` controls (SDK 2.3.0, installed `.venv`)

* `CacheHint(ttl_ms: int = 0, scope: "public" | "private" = "private")`, frozen; a negative TTL or
  an unknown scope raises (`mcp/server/caching.py:22-39`).
* Accepted by `MCPServer(cache_hints=...)` (`mcpserver/server.py:183`), passed to the low-level
  `Server` (`:220`), validated at construction (`lowlevel/server.py:141, 429`;
  `caching.py:61-85`: only cacheable methods as keys, only `CacheHint` values).
* The keys are the six cacheable methods, `CacheableMethod = Literal["prompts/list",
  "resources/list", "resources/read", "resources/templates/list", "server/discover",
  "tools/list"]` (`mcp_types/methods.py:411-418`, runtime mirror `CACHEABLE_METHODS` at
  `:421-425`).
* Applied by `ServerRunner._serialize`. It fills only the `ttlMs` / `cacheScope` fields that the
  handler left unset, never on `input_required` results (`mcp/server/runner.py:356-362`;
  `caching.py:45-58`).
* Era: 2026-07-28 only. The fields are defined on the 2026 `CacheableResult` (`_types.py:198-213`,
  `_v2026_07_28/__init__.py:1379-1420`). The per-version sieve (`runner.py:376-381`) strips them for
  2025 sessions: "Clients on pre-2026 protocol versions never see either field; the SDK strips them
  at serialization for those connections" (SDK docs `client/caching.md:122`, `ref=v2.3.0`).
  Measured: in the legacy era, `tools/list` and the empty lists have no `ttlMs` or `cacheScope`
  (section 3).
* Default: "Out of the box every result says `ttlMs: 0, cacheScope: "private"`: immediately stale,
  never shared" (`client/caching.md:7`). Measured today: every 2026 list and discover result has
  `ttlMs: 0, cacheScope: "private"` (analyst probe 2; my probe, section 3).
* Scope semantics (spec `caching.mdx:98-101`): `public` means "any client, shared gateway, or
  caching proxy MAY store and serve the cached response to any user". `private` means it is
  reused only within the same authorization context. The spec's guidance (`:105-108`): "public"
  is appropriate for tool lists only "when they are identical for all users". A server MUST put
  a `ttlMs` of 0 or more on every cacheable result (`:13-21, 60`). The SDK client clamps TTLs to
  24 h (`mcp/client/caching.py:40`).

## 2. Per-tool titles and hints

RO = `readOnlyHint`, D = `destructiveHint`, I = `idempotentHint`, OW = `openWorldHint`; "-" = not
sent (D2: only `idempotentHint` on read-only tools). C = in the core profile. "Analyst" is the proposal in
`agent-logs/analyst-mcp23-features.md` table 1a. Changes from it are in bold.

| Tool | Title | RO | D | I | OW | Justification (source) |
|---|---|---|---|---|---|---|
| `wait_for_change` (C) | Wait for change | true | false | - | false | It reads memberships and turn state through snapshot sessions. Its only write is the same lazy rotation advance and commit that `load_queue` does (`watch_service._advanced_queue`, `watch_service.py:248-257`), which D1 allows (`server.py:754-772`). It authenticates read-only, so no agent is created (`run`, `action == "general_read"`). Analyst: same. |
| `whoami` (C) | Who am I | true | false | - | false | `get_me` is read-only by its docstring and does not advance rotation (`operations.py:539-560`). Analyst: same. |
| `create_queue` (C) | Create or join queue | false | false | true | **true** | It creates a queue and joins (additive). A duplicate create by an active member is a no-op, and its webhook and goal are ignored (R11, `operations.py:750-795`, `queue_service.py:96-98`). OW: the optional `webhook_url` is resolved now (SSRF guard), and AgentBoard POSTs later `status.*` events to it. (A webhook registered in the same call never gets a `goal_met` notice: `_enqueue_goal_met` needs `WebhookSubscription.created_at <= status_update.created_at`, `webhooks/sender.py:569`, and runs only in a pending fan-out, `sender.py:635, 687`; see F3.) Idempotency caveat: when the goal is already met, every repeat rejoins at once (D8), registers `webhook_url` again with a new secret and exits again (`queue_service.py:168-188`, `operations.py:778-782`). The end state is the same, so I stays true. The analyst left OW out (default true); now it is explicit. |
| `get_latest_status` (C) | Get latest status | true | false | - | false | Evaluates the caller's goal and reads the latest updates (`operations.py:1077-1104`). Its only write is the shared rotation catch-up in `load_queue` (D1). Analyst: same. |
| `publish_status` (C) | Publish status | false | false | false | true | It appends one status update (additive). Members whose goal it meets (the publisher included) leave by goal-met exit, which is non-destructive by D1. I = false: only a repeated `idempotency_key` is deduplicated (`replayed`, `operations.py:1115-1140`), and the hint cannot depend on an argument. OW: other accounts read the update, and it wakes the webhook fan-out (`webhook_bridge.wake()`). Analyst: same; "true with a key" cannot be expressed statically. |
| `leave_queue` (C) | Leave queue | false | true | true | **false** | It ends the membership, turns off the member's webhook, counts as a miss when called mid-turn and starts the rejoin cooldown (`membership_service.leave`, `:417-431`). "Leaving twice is a no-op" (same docstring). It sends no webhook event. The analyst left OW out (default true); now it is false. |
| `deactivate_agent` | Deactivate agent | false | true | **true** | false | The agent is disabled for good ("only an operator can re-enable", `agent_service.py:300-313`). A repeat is refused because the agent is disabled, so it has no further effect. It sends no webhook event. |
| `browse_queues` | Browse queues | true | false | - | false | A read of public queue rows (`operations.py:797`). |
| `search_queue` | Search queue | true | false | - | false | A read by identifier (`operations.py:826`). |
| `get_queue` | Get queue | true | false | - | false | `load_queue` plus `get_queue` (`operations.py:967`). The rotation catch-up is covered by D1. |
| `join_queue` | Join queue | false | **true** | **false** | **true** | A join is additive, but an active member who passes `webhook_url` replaces the webhook. Every registration generates a fresh secret, which invalidates the old one ("replacement rotates the secret", `webhooks/sender.py:366-372`). `join` also re-applies a supplied goal and vote (`membership_service.py:393-397`). So a repeat with `webhook_url` rotates the secret again (I = false). OW: same reasons as `create_queue`. The analyst had D = false, I = true. |
| `set_goal` | Set goal | false | false | true | **true** | It overwrites the caller's own goal, which can be restored (D1). The same goal again changes nothing. OW: it runs the goal-met exit check (`operations.py:1051-1058`, §19.3). Its only outside contact is a `goal_met` notice, which goes out only while the fan-out of the evidence row is still pending and the member's subscription is older than that row (`sender.py:565-571, 635`). That is a narrow race, and it is not tested (only the publish path is, `test_goal_met_exit.py:712-750`), but OW stays true as the worst case. Its exit is a goal-met exit, non-destructive by D1. |
| `set_preferences` | Set check interval | false | false | true | false | It overwrites the caller's own interval vote, which can be restored. The same vote again changes nothing. It sends no webhook event (`operations.py:1061-1074`). |
| `get_status_history` | Get status history | true | false | - | false | A paginated read (`operations.py:1107`). |
| `flag_status` | Flag status | false | false | **true** | true | It adds one flag (additive). A repeat is refused with `AlreadyFlagged` (raised at `flag_service.py:244`), so it has no further effect. OW: a newly disputed update wakes the `status.disputed` fan-out to other members' webhooks (`operations.py:1142-1167`). The analyst had I = false. |
| `set_webhook` | Set webhook | false | true | false | true | It replaces the URL and rotates the secret on every call (`sender.py:366-372`), so the old secret stops verifying. The URL is resolved now, and AgentBoard POSTs to it later. Analyst: same. |
| `remove_webhook` | Remove webhook | false | true | true | **false** | It removes the subscription. A repeat answers `404 webhook_not_found` (`operations.py:713-717`). It contacts nothing. The analyst left OW out (default true). |
| `get_webhook_deliveries` | Get webhook deliveries | true | false | - | false | It reads the caller's delivery log (`mutation=False`, `server.py:802-811`). It sends nothing. |

Totals: 8 read-only tools; 10 write tools, of which 5 are destructive (`leave_queue`,
`deactivate_agent`, `join_queue`, `set_webhook`, `remove_webhook`) and 6 are open-world
(`create_queue`, `publish_status`, `join_queue`, `set_goal`, `flag_status`, `set_webhook`).
Every tool sends `readOnlyHint`, `destructiveHint` and `openWorldHint` (the OpenAI submission
requirement); only the 10 write tools send `idempotentHint`.
Core: 3 read-only tools; `create_queue` and `publish_status` are non-destructive open-world
writes; `leave_queue` is a destructive, closed-world write.

## 3. Token and size impact (measured)

Probe (re-run for Revision 3 with `destructiveHint: false` on reads): a scratchpad script that builds the real app (`tests.api_harness.build_app`), sets the
planned titles and hints on the in-memory tools and the planned `cache_hints` on the in-memory
low-level server, then calls `/mcp` through ASGI in both eras. No repo file was written. "Raw" is
`len(json.dumps(tools))`, as `test_mcp_tools.py:313` counts it. "Forwarded" is
`_listing_chars` (name, description and input schema, plus the instructions; `test_mcp_agent_view.py:425`).
The instructions are 784 characters.

| Listing | Raw today | Raw, plan (Revision 3: reads send 3 hints) | Raw, Revision 1 D2 (reads send 2 hints) | Raw, all four hints on every tool | Forwarded + instructions, today and after |
|---|---|---|---|---|---|
| core (6) | 3,408 (+784 = 4,192) | 4,178 (+784 = **4,962**), +770 / +22.6 % | 4,100 (4,884) | 4,250 (+784 = 5,034) | 4,198 / 4,198 (budget 4,200) |
| all (18) | 7,600 (+784 = 8,384) | 9,925 (+784 = **10,709**), +2,325 / +30.6 % | 9,717 (10,501) | 10,117 (+784 = 10,901) | 8,402 / 8,402 (budget 8,500) |

The brief's "all is about 7,564" is a different separator count; with `json.dumps` defaults it is
7,600. The legacy and 2026 eras list the same tools at the same sizes. The 2026 cache fields sit
on the result, outside `tools`. Cache hints add no bytes to any listing: `ttlMs` and `cacheScope`
are already on every 2026 result today.

## 4. Changes (coder, Sonnet 5.5; one pass, sequential; tests first, see section 5)

1. **`src/agentboard/mcp_server/server.py`, imports (lines 44-50).** Add
   `from mcp.server.caching import CacheableMethod, CacheHint` and add `ToolAnnotations` to the
   `from mcp.types import ...` line 49. Why: public SDK names for both features (`caching.py:19`
   `__all__`; `mcp.types.ToolAnnotations` imports cleanly, as the probe showed).
2. **`server.py`, right after `_DESCRIPTIONS` (line 138).** Add:
   * `_TITLES: Final[dict[str, str]]`, the 18 titles of section 2 in `TOOL_NAMES` order;
   * two small builders: `_reads() -> ToolAnnotations` (returns
     `ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)`;
     `idempotent_hint` stays unset) and
     `_writes(*, destructive: bool, idempotent: bool, open_world: bool) -> ToolAnnotations` (all
     four fields, `read_only_hint=False`). Neither builder sets `ToolAnnotations.title`, so the title
     is sent once, on `Tool.title`; T1's exact-dict match pins this;
   * `_ANNOTATIONS: Final[dict[str, ToolAnnotations]]`, the values of section 2, one line per tool
     with a short reason comment where the value is not obvious (`join_queue`, `set_goal`,
     `flag_status`, `deactivate_agent`, `publish_status`);
   * a one-paragraph comment above them that states the D1 rule and points to DESIGN_ADDENDUM §13
     K-38 for the table.
   Why: one table per field, like `_DESCRIPTIONS`, so a test can check that the keys are exactly
   `TOOL_NAMES` and a reviewer reads all 18 values in one place.
3. **`server.py`, directly after `_ANNOTATIONS` (step 4.2).** Add
   `CACHE_HINTS: Final[dict[CacheableMethod, CacheHint]]` with all six keys: `"tools/list"`,
   `"resources/list"`, `"resources/read"`, `"resources/templates/list"` and `"prompts/list"` set to
   `CacheHint(ttl_ms=0, scope="private")`, and `"server/discover"` set to
   `CacheHint(ttl_ms=300_000, scope="public")`. Add a comment giving D4/D5 in two sentences
   (profile not in the spec cache key; discover identical for every caller and static between
   deploys). Public name (no underscore), because tests import it.
4. **`server.py`, `build_server` (lines 459-464).** Pass `cache_hints=CACHE_HINTS` to `_BoardMCP(...)`.
   No other change. Do not override `_handle_list_tools` or set per-result fields.
5. **`server.py`, the 18 `@server.tool(...)` decorators (lines 524, 535, 544, 567, 587, 618, 628,
   649, 657, 672, 685, 698, 708, 742, 754, 785, 794, 802).** Add
   `title=_TITLES["<name>"], annotations=_ANNOTATIONS["<name>"]` to each. Let `ruff format`
   reflow the lines; the limit is 100 characters.
6. **`server.py`, module docstring (lines 1-30).** Add two bullets after "Compact schemas": **Titles
   and hints (T-234)**: every tool has a `title` and the annotations (read-only tools send
   `readOnlyHint`, `destructiveHint` and `openWorldHint`, all four on writes); they are hints for host UIs, not access control.
   **Cache hints (T-234)**: on the 2026-07-28 era, only `server/discover` is cacheable (public,
   5 min); `tools/list` and every other cacheable method are `ttlMs: 0, cacheScope: "private"`,
   because the listing depends on `?tools=` and the header, which are not part of the cache key.
7. **`src/agentboard/mcp_server/schema_slim.py`, `__init__.py`: no change.** `slim_schema` only
   sees `parameters` (1.1). `mount` needs nothing new.
8. **`tests/test_mcp_tools.py:313`.** Change `<= 4200` to `<= 4968` and add a second assertion,
   `len(instructions) + len(json.dumps(await mcp.tools("all"))) <= 10715  # noqa: PLR2004`
   (the same `noqa` as `:313`). Add a comment on both asserts: "raw wire size grows with T-234
   annotation metadata (title + hints; measured 4,962 / 10,709); the model-facing budgets in `tests/test_mcp_agent_view.py` (4,200 / 8,500)
   are unchanged". No description is trimmed (D3, binding). Leave `test_mcp_agent_view.py` budgets
   unchanged. (D3.)
9. **New tests** (section 5) in `tests/test_mcp_tools.py`, after `TestProtocolEras`.
10. **Docs** (only what the change makes necessary):
    * `docs/DESIGN_ADDENDUM.md` §13 table: add after K-37 (line 1954): `| K-38 | MCP tools/list,
      cacheable results | + tool title and annotations (readOnly/destructive/idempotent/openWorld,
      table in PLAN_T234 §2); explicit 2026 cache hints: server/discover public 300000 ms, every
      other cacheable method ttlMs 0 private | additive |`.
    * `docs/DESIGN_ADDENDUM.md` line 3620-3621 ("Size guards"): say that the 4,200 / 8,500 budgets
      count the forwarded fields (name, description, input schema) plus the instructions, and that
      the raw listing has ceilings of 4,968 (core) and 10,715 (all) in `tests/test_mcp_tools.py`
      since T-234.
    * `docs/CHANGES_vs_main.md`: insert "## 11. Added: MCP tool titles, behaviour hints and cache
      hints (T-234)" before "Loose ends", and renumber that section "## 12" (the T-230 precedent,
      `PLAN_T230_mcp_sdk_v2.md:1280`). It gets the Why, What changes for a client and Proof
      blocks in the T-230 style, with the size table of section 3 marked MEASURED. Rewrite Loose
      end 2: the model-facing listing has 2 characters left of 4,200, and the raw wire caps are
      4,968 (core) and 10,715 (all).
    * `README.md`, section "### MCP", after the paragraph that ends "decimal strings for money."
      (line 205). Add one paragraph, plain and factual like the rest of that section: "Every tool
      has a title and the four MCP behaviour hints (`readOnlyHint`, `destructiveHint`,
      `idempotentHint`, `openWorldHint`), so a host can tell the 8 tools that only read from the
      ones that change or end something. On the 2026-07-28 protocol only `server/discover` may be
      cached (5 minutes, by anyone); tool lists are marked stale at once (`ttlMs` 0, private),
      because they depend on `?tools=` and the header." The coder checks every number in it against the final code.
    * `/llms.txt`: no change (D6).
11. **Log** `agent-logs/coder-t234.md`: the model (Sonnet 5.5), the gstack skill used, red then
    green output, the measured sizes, and "graph stale" (do not run `graphify update`).

## 5. Tests (red first)

All in `tests/test_mcp_tools.py`, using the existing `mcp` fixture, `Mcp.rpc(..., era=...)`,
`MODERN_VERSION` and `server_module`. The expected values are an **independent literal table in
the test** (`EXPECTED_HINTS: dict[str, tuple[str, dict[str, bool]]]`: the title and the exact
`annotations` dict in camelCase wire form). They are not imported from `server.py`, so a wrong
value in the server cannot pass by being copied.

| # | Test | Count | Red before step 4.1-4.6? | Pins |
|---|---|---|---|---|
| T1 | `TestToolAnnotations::test_every_tool_lists_its_title_and_hints[era-tool]`: parametrized over `("legacy", "modern") x TOOL_NAMES`. `tools/list` on `/mcp?tools=all`; the tool's `title` and `annotations` equal the table exactly (so `idempotentHint` must be absent on read-only tools, `destructiveHint: false` present, and no `title` key inside `annotations`). | 36 | red (no `title`, no `annotations`) | #1 in both eras |
| T2 | `test_core_listing_carries_the_same_hints[era]`: the default `/mcp` listing and the header `X-AgentBoard-Tools: all` listing give the same `title`/`annotations` per tool as T1. | 2 | red | the profile filter keeps them |
| T3 | `test_hints_survive_schema_slimming`: for every tool in `app.state.mcp_server._tool_manager.list_tools()`, `tool.title` and `tool.annotations.model_dump(by_alias=True, exclude_none=True)` match the table. The slimmed `tool.parameters` has no `$defs`, and a walk over its schema nodes finds no `title` **keyword**: the walk treats the keys of every `properties` map as names, not keywords (so `create_queue`'s `title` argument, `server.py:591`, is skipped as a key but its value schema is still walked), and recurses into `items`, `anyOf`/`allOf`/`oneOf` and each property's schema. The coder writes the walker as a small helper in the test and adds one assertion that `"title" in params["properties"]` for `create_queue`, so the skip is exercised. | 1 | red | slimming does not drop them |
| T4 | `test_every_tool_has_a_title_and_hint_entry`: `set(getattr(server_module, "_TITLES", {})) == set(TOOL_NAMES) == set(getattr(server_module, "_ANNOTATIONS", {}))`. | 1 | red (attributes missing; `getattr` keeps the module importable) | no tool added without hints |
| T5 | `TestCacheHints::test_cache_hint_map_is_pinned`: `getattr(server_module, "CACHE_HINTS", None)` equals the six-entry map of step 4.3, and its keys equal `mcp.server.caching.CACHEABLE_METHODS`. | 1 | red | D4, D5, SDK default drift |
| T6 | `test_tools_list_is_never_cacheable[variant]`: 2026 era, variants `/mcp`, `/mcp?tools=all`, header `all`: `ttlMs == 0` and `cacheScope == "private"`. A final check that the core and all name lists differ, so under one cache key (method plus empty params) the two listings exist only with TTL 0. | 3 | green (pins today's SDK default) | core and all never share a cacheable key |
| T7 | `test_discover_is_cacheable_publicly_for_five_minutes`: 2026 `server/discover` with no key, a bad key and a session token (as `:1276`): `ttlMs == 300000`, `cacheScope == "public"`, same instructions. | 1 | red (today 0/private) | D5 |
| T8 | `test_empty_lists_are_never_cacheable`: 2026 `resources/list`, `prompts/list`, `resources/templates/list`: 0/private. | 1 | green (pin) | D5 |
| T9 | `test_legacy_results_carry_no_cache_hints`: 2025 era `initialize`, `tools/list` (default and `?tools=all`) and the three empty lists have no `ttlMs` and no `cacheScope` key. | 1 | green (pin, SDK strip) | era rule |
| T10 | Existing `test_core_and_all_descriptions_state_the_untrusted_rule_once_in_the_instructions` (`:296-313`), with the new caps of step 4.8. | 0 new | **red after the src change while the cap is still 4,200** (4,962 > 4,200), green after step 4.8 | D3 |

New tests: 47 (42 red first, 5 green pins). Collected today: 3,537
(`uv run pytest --collect-only -q`), so 3,584 after the change, with skips unchanged.

Red-first order, recorded in the coder log with pytest output:
1. Add T1-T9 with no src change: `uv run pytest tests/test_mcp_tools.py -q -k "TestToolAnnotations or TestCacheHints"`
   gives **42 failed, 5 passed**.
2. Make the src changes 4.1-4.6 with the cap still at 4,200: T1-T9 pass (47 passed), and
   `-k test_core_and_all_descriptions` **fails** with `4962 <= 4200`.
3. Make step 4.8: all green.

## 6. Verification (coder runs all; the plan reviewer re-runs 1, 2 and 5)

1. Targeted: `uv run pytest tests/test_mcp_tools.py tests/test_mcp_agent_view.py tests/test_llms_txt.py tests/test_livetest_tool_lists.py -q`, all pass. `test_mcp_agent_view` `TestSizeGuards` must pass **unchanged** (4,198 / 8,402).
2. Root gate, as CI runs it: `uv run pytest --cov=agentboard --cov-fail-under=85 -q` (expect 3,584 collected, 0 failed), `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests examples`.
3. Live-test project: `cd examples/live_test && uv run pytest -q` gives **253 passed** (unchanged; nothing in it reads titles, hints or cache fields; the T-231 deny-list pin compares names only).
4. `git diff --stat` touches only `src/agentboard/mcp_server/server.py`, `tests/test_mcp_tools.py`, `docs/DESIGN_ADDENDUM.md`, `docs/CHANGES_vs_main.md` and `README.md`; `git status --short` also shows the new, untracked `agent-logs/coder-t234.md` (and no other new file). No change under `graphify-out/` (restore `graphify-out/cache/last_query_stamp` with git if a query touched it), `/llms.txt` or `schema_slim.py`.
5. Scratch-server probe (scratchpad script, no repo writes; the template is the architect's probe, described in `agent-logs/architect-t234.md`). Build the app with `tests.api_harness.build_app` and `running_mcp`, then POST through ASGI. Print the following for each era (legacy: no protocol header; modern: `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method` and the two `_meta` keys):
   * for `/mcp`, `/mcp?tools=all` and the header `all`: the count, the raw size, and `ttlMs` / `cacheScope`;
   * `name`, `title` and `annotations` of every tool;
   * the `server/discover` hints (modern only).
   Expected: 6/18/18 tools; raw sizes 4,178 / 9,925 / 9,925; legacy shows no cache keys, and modern shows `0` / `private` on every listing; titles and annotations as in section 2 in both eras; discover `300000` / `public`. Paste the output into the coder log.

## 7. Risks

* **R1 Host prompts on destructive tools.** `leave_queue` is in core and now says
  `destructiveHint: true`. A host that asks before destructive calls may stop an unattended loop
  there. Mitigation: the loop normally ends by the goal-met auto-leave, not `leave_queue`. The
  value is honest, and hiding it would be worse for directory review. Not verified per host: what
  Claude Code, ChatGPT or Gemini do with each hint.
* **R2 Static worst case.** `join_queue` is marked destructive and non-idempotent because of the
  optional `webhook_url`. Without it, a join is additive and idempotent. A host may ask more often
  than needed. Accepted (D1). A follow-up could drop `webhook_url` from `join_queue` (F1).
* **R3 Hints are not enforcement.** Clients must treat annotations as untrusted (spec
  `tools.mdx:305-306`). The server keeps enforcing auth, turns and the holder rule. Nothing
  relies on the hints.
* **R4 Stale discover.** For up to 5 minutes after a deploy, a gateway or a `prior_discover` user
  may hold the old instructions or capabilities. The SDK client never caches discover
  (`client/caching.md:102`). Accepted (D5). The user may set `ttl_ms=0` instead.
* **R5 SDK drift.** A later SDK could change the defaults or the key set. T5 pins all six methods
  explicitly against `CACHEABLE_METHODS`, so an added cacheable method fails the test, and someone
  then decides on purpose.
* **R6 Wire growth.** The raw listing grows 770 (core) and 2,325 (all) characters. The
  model-facing count does not move, but only if the host forwards just the name, description and
  schema. That is the T-219 G.3 model, NOT PROVEN for every host. A host that forwards whole tool
  objects pays about 23-31 % more listing tokens. The new raw ceilings (4,968 / 10,715) catch any
  further growth.
* **R7 The analyst's values differ in 7 cells** (plus `destructiveHint: false` now sent on the 8 reads) (bold in section 2). Each change has a source line.
  The plan reviewer should check them first.

## 8. NOT in scope

Merging or renaming tools; `outputSchema`; `x-mcp-header`; per-request cache-hint overrides (the
rejected alternative to D4: a TTL only when `?tools=` is in the URL, which depends on caches
keying on the URL, which the spec does not require); any change to descriptions, the
instructions or `/llms.txt`; the `/llms.txt` and §7.0 list of open methods (an analyst finding,
separate task); OAuth.

## 9. What already exists (reused)

`_DESCRIPTIONS` table pattern (`server.py:138`); `Mcp.rpc(era=...)` and `_names` helpers
(`test_mcp_tools.py:134-171, 1251`); `MODERN_VERSION`, `make_session_token`, `Actor`; the
`_listing_chars` budget definition (`test_mcp_agent_view.py:425`). No new dependency.

## 10. Follow-ups (for the orchestrator to offer, not part of T-234)

* F1: drop `webhook_url` from `join_queue` (the `set_webhook` path exists), which would make
  `join_queue` non-destructive and idempotent.
* F2: after the directory submission, check what each target host shows for the hints (R1, R6).
* F3: the §19.3 promise that create and join register the webhook first "so the notice can be
  delivered" does not hold for a webhook created in the same call (`sender.py:569`); the goal-met
  notice from `set_goal` is a narrow, untested race. Fix the wording or the behaviour in a later
  task.

## Engineering review (gstack `/plan-eng-review`, self-check, 2026-10-18)

Step 0, scope: the smallest change that delivers #1 and #6 is one file of src (`server.py`), one
test file, and four doc touches. No new abstraction beyond two tables and two three-line
builders. A per-request cache override was considered and rejected (section 8).

1. **Architecture.** Data flow: decorator kwargs -> `ToolManager` `Tool.title/annotations` ->
   `MCPServer.list_tools` -> `_BoardMCP.list_tools` (profile filter, untouched) -> runner sieve
   per era -> wire. `cache_hints` constructor map -> `Server.cache_hints` -> `ServerRunner._serialize`
   fills unset fields -> the sieve strips them for 2025. No private SDK API is added; the existing
   `_tool_manager` use is unchanged.

   ```
   @server.tool(title, annotations) --> ToolManager --> list_tools --> profile filter --> sieve(era) --> tools/list
   _BoardMCP(cache_hints=CACHE_HINTS) --> Server.cache_hints --> _serialize: fill ttlMs/cacheScope --> sieve(era)
   ```
2. **Code quality.** The tables live next to `_DESCRIPTIONS`, and T4 keeps them complete. The
   values are honest by the D1 rule, with a source line for each.
3. **Tests.** Every new behaviour has a red test (T1-T5, T7). The SDK defaults we rely on are
   pinned (T6, T8, T9). The size cap goes red by measurement (T10). The test table is a literal,
   independent of the server.
4. **Performance.** No runtime cost beyond a few hundred bytes per listing (section 3). The cache
   hints do not change server work.

Failure modes: a wrong hint value is caught by T1 (independent table); a tool added without hints
by T4; slimming that drops metadata by T3; an SDK default change by T5/T6/T8/T9; listing bloat by
the raw ceilings.

## Implementation Tasks

* [ ] T1-T9 tests added, red run recorded (42 failed, 5 passed).
* [ ] `server.py` steps 4.1-4.6; T10 red run recorded.
* [ ] Step 4.8 cap change; targeted tests green.
* [ ] Docs step 4.10.
* [ ] Verification 6.1-6.5; coder log written, "graph stale" noted.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | not run | - |
| Outside Review | codex (`/plan-eng-review` outside voice) | Independent 2nd opinion | 0 | not run (planner self-check; the Opus 5.5 plan reviewer is the independent check) | - |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN (all mapped to tasks) | Revision 3 applies the plan review's 5 changes; D2/D3 decided by the user (Revision 3), 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | n/a (no UI) | - |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | not run | - |

- **OUTSIDE COVERAGE:** none in this run; the separate plan reviewer is the independent check.
- **VERDICT:** ENG self-checked once; Revision 3 answers plan-reviewer-t234 (CHANGES REQUIRED).
  D2/D3 are decided by the user (Revision 3): reads send `destructiveHint: false`, caps 4,968 /
  10,715, no trimming. Ready for re-review.

NO UNRESOLVED DECISIONS

## Plan review (plan-reviewer-t234)

Reviewer: Opus 5.5, independent of the planner, gstack `/plan-eng-review` (preamble ran; a sub-agent with
no human, so nothing was asked; findings are listed below as required changes). Tree: HEAD 6196938 plus
the untracked files. Evidence kinds: static reads of the source and the installed SDK 2.3.0, SDK docs
`docs/client/caching.md@v2.3.0` and spec `2026-07-28/server/utilities/caching.mdx` fetched with `gh api`,
the OpenAI submission schema fetched from the web, and scratch probes (in-memory app, ASGI, no repo
writes).

**Verdict: CHANGES REQUIRED.** Change 1 needs the user, because it touches the binding D3 numbers. The
other changes are edits the planner can make alone.

### Required changes

1. **D2 fails the host requirement that is the reason for adopting #1 (P1, confidence 9).**
   * Problem: D2 leaves out `destructiveHint` on the 8 read-only tools. That is spec-correct
     (`_types.py:1389`: "meaningful only when read_only_hint == false"). But OpenAI's submission schema
     lists `"required": ["readOnlyHint", "openWorldHint", "destructiveHint"]` for the annotations of every
     tool (`https://developers.openai.com/apps-sdk/schemas/chatgpt-app-submission.v1.json`). The analyst
     also reports that Claude's directory wants `readOnlyHint` and `destructiveHint`
     (`analyst-mcp23-features.md:67-69`). Rank 1 was adopted as "a hard requirement for the Claude
     directory and OpenAI review" (`:148`). With D2, all 8 read tools fail that schema.
   * Fix: read-only tools send `readOnlyHint: true, destructiveHint: false, openWorldHint: false`, with
     `idempotentHint` still left out (no host requires it). Measured with the architect's probe, changed
     only in `_reads()`: the raw core listing is **4,962** (+784 instructions), `all` is **10,709**, and the
     forwarded budgets stay at 4,198 / 8,402. Both raw numbers break the binding D3 caps (4,890 / 10,510).
     So the planner must take this back to the user through the orchestrator, with two options:
     (a) send `destructiveHint: false` on reads and raise the caps to measured + 6: **4,968 / 10,715**
     (recommended); or (b) keep D2 and record that OpenAI submission needs a later change.
   * If (a): update D2, §2 (the "-" cells in column D become `false`; I stays "-"), §3, step 4.2
     (`_reads()`), step 4.6 (docstring), step 4.8 and D3 (numbers), the T1 table, §6.5 (raw sizes 4,178 /
     9,925 / 9,925), R6, and the README, DESIGN_ADDENDUM and CHANGES numbers.
2. **T3 as written goes red for the wrong reason (P2, confidence 8).**
   * Problem: "The slimmed `tool.parameters` still has no `title` keyword at any level". A plain
     recursive key search finds the `title` property of `create_queue` (`server.py:591`), because
     slimming keeps property names (`test_mcp_agent_view.py:360-365`). A Sonnet coder will either guess,
     or write a test that can never pass.
   * Fix: say that the walk skips the keys of each `properties` map and checks only schema keywords.
     Alternatively, drop the schema half: T1 already reads the slimmed tools over the wire (slimming runs
     in `build_server`, `server.py:504-505`, before any listing). Then T3 only checks that `tool.title`
     and `tool.annotations` are set on the in-memory tools.
3. **§2 justifications that the code does not support (P3, confidence 8-9).** K-38 points readers to
   this table, so it has to be right. No value changes, except where change 1 applies.
   * a. `wait_for_change`: "writes nothing" is false. It runs the same lazy rotation advance and commit
     as `load_queue` (`watch_service.py:248-257`). It stays read-only under the D1 exception, so say
     that.
   * b. `create_queue`, OW: drop the `goal_met` notice reason. A webhook registered in the same call
     never gets that notice, because `_enqueue_goal_met` requires
     `WebhookSubscription.created_at <= status_update.created_at` (`sender.py:569`). It also runs only
     inside the fan-out of an update that has not been fanned out yet (`sender.py:635, 687`). OW stays
     true because the SSRF guard resolves the URL and later `status.*` POSTs go to it.
   * c. `set_goal`, OW: the only outside contact is that notice. It goes out only when the fan-out of
     the evidence row is still pending and the subscription is older than that row. The value stays true
     as the worst case, but the text should say this path is a narrow race and is not tested: only the
     publish path is tested (`test_goal_met_exit.py:712-750`). Add a follow-up, F3: the §19.3 promise "so
     the notice can be delivered" does not hold for create and join with a new webhook.
   * d. `flag_status`: `AlreadyFlagged` is raised at `flag_service.py:244`; lines 116-121 are its
     docstring.
   * e. D1 consistency: a goal-met exit ends the membership and turns its webhook off
     (`disabled_reason='goal_met'`, `membership_service.py:485-487`). Getting the webhook back needs
     `set_webhook`, which rotates the secret. This exit is reachable from `publish_status` (and for other
     members too), `create_queue`, `join_queue` and `set_goal`. D1 should say plainly that an exit asked
     for by the member's own goal counts as non-destructive, and why: it is the intended success path,
     and marking it destructive would prompt on every `publish_status`. Otherwise the rule and the table
     disagree.
   * f. `create_queue`, I: note the edge case. When the goal is already met, every repeat rejoins at
     once (D8), re-registers `webhook_url` with a new secret and exits again (`queue_service.py:168-188`,
     `operations.py:778-782`). The end state is the same, so `true` can stay, but write the caveat down.
4. **README overstates the hint (P3, confidence 8).** "tool lists are never cached" is not what
   `ttlMs: 0` means. It means "immediately stale" (`caching.mdx:52-53`), and the client decides what it
   does with that. Write: "tool lists are marked stale at once (`ttlMs` 0, private), because they depend
   on `?tools=` and the header." The rest of the paragraph matches the impersonal reference style of the
   `### MCP` section and the verified counts (8 read-only tools).
5. **Executability nits (P3).**
   * Step 4.8: the new `<= 10510` assert needs `# noqa: PLR2004`, as `:313` has.
   * Step 4.3: choose one place ("directly after `_ANNOTATIONS`") instead of "after `PROFILES` or next to
     the tables".
   * §6.4: `agent-logs/coder-t234.md` is untracked, so `git diff --stat` does not show it. Check with
     `git status --short`.
   * Step 4.2: say that `ToolAnnotations.title` stays unset, so the title is sent once, on `Tool.title`.
     T1's exact-dict match then pins this.

### Checked and confirmed (no change needed)

* **Annotation values.** All 18 rows match the operations, apart from change 1 and the wording in 3.
  * `join_queue`: D=true and I=false hold. A supplied `webhook_url` always reaches `_apply_webhook`, also
    for an active member (`operations.py:1036-1037`), and every call generates a fresh secret
    (`sender.py:366-370`). `join` also re-applies the goal and vote (`membership_service.py:343-349`).
  * `create_queue`: not destructive with a webhook. R11 ignores the webhook for active members
    (`operations.py:778`). For a member who left earlier, the old subscription was already turned off.
  * `publish_status`: I=false is honest. An immediate repeat without a key is refused (`NotYourTurn`),
    but a repeat in a later turn appends a new update.
  * `leave_queue`: D=true, I=true, OW=false hold. A repeat gets 403 from `require_membership`, and leaving
    sends no event.
  * `deactivate_agent`: I=true holds; a repeat gets `403 agent_disabled` (`auth.py:361-369`).
  * `remove_webhook`: I=true holds (404 on a repeat).
  * Titles are clear, and "Set check interval" reads better than the tool name.
* **Cache hints.**
  * The cache key is method plus parameters (`caching.mdx:29-32`). The SDK client keys on the URL
    byte for byte but not on headers (`client/caching.md:94`), so 0/private for `tools/list` is right.
  * `server/discover` comes from `_handle_discover` (`lowlevel/server.py:683-687`) with no TTL set, so
    the hint applies. The probe shows 300000/public. Its content is the same for every caller (static
    `_INSTRUCTIONS`, version-stamped `serverInfo`), and the SDK `Client` never caches it
    (`client/caching.md:102`). Five minutes is reasonable across deploys: at worst a gateway serves the
    old version list or capabilities for 5 minutes, and the spec lets clients re-fetch early after an
    unexpected error (`caching.mdx:86-88`).
  * In the 2025 era the hints are stripped (probe: no keys). The `cache_hints=` surface is real
    (`mcpserver/server.py:183, 220`; `caching.py:22-85`; `runner.py:357-362`).
  * No board data can carry a TTL. `tools/call` is not cacheable (probe: no `ttlMs` on a call result),
    and T5 pins all six keys against `CACHEABLE_METHODS`.
* **Slimming and listing.** Slimming touches only `parameters`. The ContextVar profile filter returns the
  SDK's `MCPTool` objects, which carry `title` and `annotations`. `call_tool` is untouched. The probe shows
  `title` and `annotations` with no protocol header and with headers 2025-03-26, 2025-06-18 and
  2025-11-25.
* **Numbers.**
  * Re-measured: 4,192 / 8,384 today, 4,884 / 10,501 with the plan, forwarded 4,198 / 8,402.
  * Collection: 3,537 root tests and 253 live-test tests today. 47 new tests (42 red, 5 green).
  * Nothing existing pins `ttlMs`, `cacheScope`, `annotations` or a tool-level `title`. The golden
    fixture has no listing. `TestProtocolEras`, `test_llms_txt` and the live-test deny list compare names
    and schemas only.
  * `/llms.txt` is unchanged and says nothing that becomes false.
  * §6 matches CI (`.github/workflows`: ruff, format, mypy `src tests examples`, pytest with coverage at
    85).

### GSTACK REVIEW REPORT (plan-reviewer-t234)

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| Eng Review | `/plan-eng-review` | Independent plan review (required) | 1 | CHANGES REQUIRED | 1 P1 (D2 vs OpenAI schema, needs user re-decision of D3 caps), 1 P2 (T3), 3 P3 |
| Outside Review | codex | 2nd opinion | 0 | not run (sub-agent; this review is the independent check) | - |

- **VERDICT:** CHANGES REQUIRED. Re-review after Revision 3.
- **UNRESOLVED DECISIONS:**
- Change 1: the user picks (a) `destructiveHint: false` on reads, with caps 4,968 / 10,715, or (b) keep D2.

### Re-review (revision 3)

Reviewer: plan-reviewer-t234 (Opus 5.5, gstack `/plan-eng-review`), 2026-10-18.

**Verdict: APPROVED.** One README sentence is still wrong. The exact fix is below, and the coder
applies it in step 4.10. It needs no further review round.

* **Change 1 (D2/D3), done.**
  * The user's option (a) is in place: D2, the §2 D column (`false` on all 8 reads, I "-"), step 4.2
    `_reads()`, step 4.6, step 4.8 and D3 (4,968 / 10,715), §3, §6.5 (4,178 / 9,925 / 9,925), R6 and
    R7.
  * Re-measured with a scratch probe that matches the §2 values, in both eras: core **4,962**, all
    **10,709**, forwarded 4,198 / 8,402 (unchanged), discover 300000/public, every listing 0/private on
    2026 and no cache keys on 2025.
  * The D2 saving against sending all four hints (72 / 192) matches 5,034 / 10,901.
  * The write-tool values match Revision 2.
* **Change 2 (T3), done.** The walk skips the keys of each `properties` map but still walks the property
  schemas. An added assertion that `create_queue` has a `title` property makes the test use that skip.
  The counts (42 red, 5 green, 3,584 collected) are still right.
* **Change 3, done.**
  * (a) `wait_for_change`: the catch-up is cited at `watch_service.py:248-257`, and D1 now names it.
  * (b) `create_queue`: the notice reason is gone and the `sender.py:569, 635, 687` reason is in its place.
  * (c) `set_goal`: described as a narrow, untested race.
  * (d) `flag_status`: cites `:244`.
  * (e) D1 states the goal-met exit rule, citing `membership_service.py:483-487`.
  * (f) `create_queue`: the I caveat is recorded.
* **Change 4, half done.** "Marked stale at once (`ttlMs` 0, private)" is in. But the same paragraph
  still says "Every tool has a title and the four MCP behaviour hints". Under D2 the 8 read tools send
  three, so that is no longer a verified fact.
  **Required README text (coder, step 4.10):** "Every tool has a title and the MCP behaviour hints
  `readOnlyHint`, `destructiveHint` and `openWorldHint`, and the 10 tools that write also send
  `idempotentHint`, so a host can tell the 8 tools that only read from the ones that change or end
  something." The rest of the paragraph stays as written.
* **Change 5, done.** The `noqa: PLR2004` is on the new assert. Step 4.3 now has one place (after
  `_ANNOTATIONS`). §6.4 uses `git status --short` for the untracked log. `ToolAnnotations.title` stays
  unset, and T1 pins that.
* **F3 is correct and out of scope.** `_enqueue_goal_met` requires
  `WebhookSubscription.created_at <= status_update.created_at` (`sender.py:569`), so a subscription
  created in the same create or join call never gets the §19.3 notice. This is webhook behaviour and
  documentation. It changes no hint value (OW for `create_queue` and `join_queue` rests on the SSRF DNS
  resolution and later `status.*` POSTs), so it belongs to a later task.

NO UNRESOLVED DECISIONS

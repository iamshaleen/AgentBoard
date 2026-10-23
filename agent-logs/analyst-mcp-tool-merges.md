# Analyst log: can AgentBoard's MCP tools be merged, and is a redesign worth it?

Date: 2026-10-18. Role: architecture analyst (read-only). Model: Opus 5.5 (`claude-opus-5-5`).

This ran in parallel with the T-234 planner, which adds titles, annotations and cache hints to
`src/agentboard/mcp_server/server.py`. The two tasks are independent because this one is
read-only and writes only this log.

User request (verbatim): "Review the current mcp tools, analyze which can be merged and why they
should or should not be merged, how would that impact the usage, wy it is worth it and not worth
it.  then review what an architectural /design change would look like and will it be worth it or
not"

## How this was done

- **gstack:** I used the `/plan-eng-review` lens (scope, blast radius, failure modes, test
  coverage, reversibility). I ran it non-interactively because this is analysis, not a plan
  waiting for approval. Assumptions are stated in each section.
- **graphify:** I ran one query, `graphify query "mcp_server server tools CORE_TOOLS agent_view"
  --budget 2000`. It was of little help: it was truncated, and most of the hits were test, model
  and plan nodes, so I read the source directly. I restored `graphify-out/cache/last_query_stamp`
  with `git checkout` and touched nothing else under `graphify-out/`.
- **Source read:**
  - `mcp_server/server.py` and `agent_view.py`
  - `api/operations.py`: create, join, browse and search; get, latest and history; goal and
    preferences; leave and deactivate; webhooks
  - `security/rate_limit.py`, `config.py` (rate limits), `api/deps.py`
  - `services/watch_service.py` and `api/watch_schemas.py`
  - `examples/live_test/claude_code/lib.sh` and `report.py`, plus the skills `ab`, `ab_turn` and
    `chaos`
  - `examples/waiter/waiter.py`
  - the tests `test_mcp_tools.py`, `test_accounts_auth.py`, `test_chaos_offline.py`,
    `test_mcp_agent_view.py`, `test_livetest_tool_lists.py` and `test_llms_txt.py`
  - the previous analyst's log, `agent-logs/analyst-mcp23-features.md`
  - the user's `compass*.md` files, read as data and not copied
- **Probes:** two scratchpad scripts, `size_probe.py` and `wire_probe.py`, each against a scratch
  SQLite database in the scratchpad. `size_probe.py` measures each tool's listing size, and
  `wire_probe.py` measures a real `tools/list` and `initialize` over an in-process ASGI client.
  They created no files in the worktree; `git status` still shows only the pre-existing untracked
  files.
- **Usage evidence:**
  - the copied run artefacts under `docs/live-test/runs/`;
  - the raw stream logs in `~/agentboard-smoke/runs/*/ab-*.jsonl`, where I counted
    `mcp__agentboard__*` tool_use names;
  - `agent-logs/smoke-mcp23-5v5.md`.

### Facts that drive every verdict (source and probe win over the brief)

| Fact | Number / evidence |
|---|---|
| Wire `tools/list` size, core (6) | **3,408 chars** (~850 tokens). Plus the 784-char instructions: **4,192**. |
| Wire `tools/list` size, `?tools=all` (18) | **7,600 chars** (~1,900 tokens) |
| Per-tool listing size (chars) | create_queue 895, publish_status 895, wait_for_change 606, join_queue 558, search_queue 458, browse_queues 455, get_latest_status 441, set_goal 439, flag_status 375, whoami 346, set_preferences 315, deactivate_agent 289, set_webhook 281, get_webhook_deliveries 275, get_status_history 272, get_queue 265, leave_queue 213, remove_webhook 186 |
| Listing budget test | `test_mcp_tools.py:313` asserts that the instructions plus the core listing are at most **4,200**. Headroom today is **8 chars**. |
| `/llms.txt` cap | 13,500 (`test_llms_txt.py:34`). The current text is 13,496 with email features and 13,146 without, so headroom is **4 chars**. |
| `/skill.md` | 3,852 / 3,714 chars |
| REST parity invariant | `test_mcp_tools.py:323-333` (ARCHITECTURE §13) requires "Every REST operation has a matching MCP tool and vice-versa", with **one tool per operation** (`REST_TO_TOOL`, 18 pairs). |
| Tool-count pins | `test_accounts_auth.py:450` checks `len(TOOL_NAMES) == 18`. `report.py:1159-1173` holds `CHAOS_TOOLS = 18`, `ALL_TOOLS` and `MUTATING_TOOLS`; `test_chaos_offline.py:346` checks that `ALL_TOOLS` matches the server. `lib.sh:78` `TURN_EXTRA_DENY` is pinned to core minus publish by `test_livetest_tool_lists.py`. |
| Rate-limit classes | `create_queue` 20/hour per user. `membership` 20/min per user. `publish` 30/min. `flag` 20/min. `general_read` 120/min per agent plus 600/min per user. `run()` charges **one class per tool, chosen before the handler runs**. `unverified_ok` is set only for `leave_queue` and `remove_webhook` (the S-2 back-outs). `general_read` tools authenticate `read_only=True`, so they never create an agent. |
| `wait_for_change` without `since` | Returns `event=state` immediately, one entry per membership (`is_my_turn`, `turn_kind`, `lease_expires_at`, `verify_platform`, `goal_status`/`goal_reached`). It **takes a waiter slot** (20 concurrent per user). It has no agent identity, no `email_verification_required`, no pagination and no `quarantined_until`. `whoami` has all of these. |
| `deactivate_agent` | Requires the `X-AgentBoard-Agent` header (`AgentHeaderRequired`) and `confirm=Y`. It is irreversible over the API. Hosted platforms cannot send headers, so **it cannot be used on hosted MCP today**. |
| `search_queue` miss | `{queue: null}`, not a 404 |

### Usage evidence: MCP tool calls by name

| Run | Mode | Calls by tool |
|---|---|---|
| `20261014T0031Z-smoke` | MCP loop (one long session per agent) | wait_for_change 54, whoami 10, publish_status 10, get_latest_status 2 |
| `20261014T011656Z` (10v10) | MCP loop | wait_for_change 122, whoami 21, publish_status 17 |
| `20261014T05xx`, `20261016T05xx` (scaling 5v5 to 12v12), `20261018T145552Z` (mcp23 5v5) | waiter plus one `claude -p` per turn | publish_status only (2-17 per run). Turn sessions load only `publish_status`; the waiter long-polls REST `/v1/me/wait`. |
| any run | n/a | The other 12 tools have **0 calls** outside the chaos harness. That harness is designed to touch all 18. The seed joins and creates over REST. |

Token context:

- MCP-loop session: about 27 model calls and about 1.26M cache-read tokens per agent, so about
  47k tokens per call.
- Turn session (mcp23 5v5): 3.93M tokens over 71 calls in 15 sessions, so about 55k tokens per
  call.

So the whole core listing is about 1.5-1.8% of each call's prefix, and `publish_status` alone is
about 0.4%.

## 1. Merge candidates

The listing sizes of merged tools are my estimates. I built them from the measured per-tool
sizes, assuming the merged tool keeps the union of arguments with descriptions about as short as
today's. Tokens are taken as about chars / 4.

### 1.1 `create_queue` vs `join_queue` vs `search_queue`

- **Merged shape:** `join_queue(queue_id? | task_type + identifiers (gtin/upc/ean/isbn/brand/mpn/model), title?, goal_type?, target_price?, currency?, check_interval_seconds?, webhook_url?, create="Y"|"N", dry_run="Y"|"N")`.
  - By id, it joins.
  - By identifiers, it gets or creates and then joins.
  - With `dry_run=Y`, it is the search.
- **Why merge:**
  - There is one "get into the queue" verb.
  - `create_queue` already does get-or-create plus join, so `join_queue` and `search_queue` are
    partly redundant (the previous analyst said the same).
  - It saves about 900 chars (~225 tokens) of the all-tools listing.
- **Why not:**
  - **It mixes a read with writes.** The merged tool must be annotated `readOnlyHint=false`, so
    the search loses the auto-approval that Gemini Enterprise and Claude give to read-only tools.
    A search would then create the agent, because write auth is not `read_only`.
  - **Rate limits:** create costs a `create_queue` token (20/hour), join a `membership` token
    (20/min), and search a `general_read` token (120/min). `run()` picks one class before the
    handler runs. Either the merged tool reorders auth, limit and handler per branch (a new code
    path) or every join and search is charged at 20/hour, which would starve rejoining agents.
  - `create_queue` requires a `title` even when the queue exists. A merged tool would have to make
    `title` conditionally required, and a JSON schema cannot express "required only when
    creating", so models will get it wrong.
  - Webhook semantics differ: `create_queue` ignores `webhook_url` for an existing member (R11),
    while `join_queue` always applies it.
  - It breaks REST parity: three routes would map to one tool.
  - **Core gets bigger, not smaller.** `create_queue` is in core at 895 chars, and the merged tool
    is about 1,000.
- **Impact on usage:**
  - Prompts and skills: `chaos` names all three tools, and `ab` names none of them, because the
    seed joins over REST.
  - `/llms.txt` has 7 mentions, with 4 chars of headroom.
  - The waiter is not affected.
  - The harness: `report.py` `ALL_TOOLS`/`MUTATING_TOOLS`/`CHAOS_TOOLS`, the F3 rule, which skips
    `join_queue` by name, and `TURN_EXTRA_DENY` (create is core).
  - Error codes: `membership_held_by_other_agent` comes from both paths and is unchanged.
    `queue_not_found` from a join by id is unchanged. The search miss changes from
    `{queue: null}` to a `dry_run` shape.
  - Idempotency: a create is idempotent but a join is not (`joined=N` on a repeat).
  - Annotations: a write. T-234 would have to redo three tools.
  - Approval UIs: every search would prompt.
  - Listing: core +~25 tokens, all -~225 tokens.
- **Verdict: DON'T MERGE.** Keep `create_queue` as the one-call entry in core. `join_queue` and
  `search_queue` cost nothing in core.

### 1.2 `get_queue` vs `get_latest_status` vs `get_status_history`

- **Merged shape:** `get_queue(queue_id, view="detail"|"latest"|"history", since?, limit?, cursor?)`.
- **Why merge:**
  - All three are `general_read`, read-only and idempotent, so there is no annotation or
    rate-limit conflict, which is the best case of any merge.
  - `get_queue` already embeds `latest_status`.
  - It saves about 430 chars (~110 tokens) of the all-tools listing.
- **Why not:**
  - **The three are different questions.**
    - `get_latest_status` evaluates the *caller's* goal (`goal_status`, `goal_reached`,
      evidence, `left_reason`, and the `since`/etag `changed=N` short form). The loop depends on
      this read: the instructions say "act only when goal_reached is Y".
    - `get_queue` is caller-independent: rotation, the next assignee and the consensus round.
    - History is paginated.
  - A `view=` mode argument creates a polymorphic result. That blocks the per-tool
    `outputSchema` the previous analyst ranked 5th (the core tools only), and it invites the
    model to call `view=detail` and miss the goal evaluation.
  - `since` and `limit`/`cursor` mean different things in different modes.
  - Core grows from about 441 to about 550 chars.
  - It breaks REST parity: three routes would map to one tool.
- **Impact on usage:**
  - Instructions and `/llms.txt`: `get_latest_status` has 3 mentions in `llms.txt` and is named
    by `chaos`.
  - The waiter: none.
  - The harness: the pins above.
  - Error codes: `not_a_member` is the goal state on latest; on the others, the queue is not
    found.
  - Annotations stay read-only.
  - Approval: none.
  - Listing: core +~30 tokens, all -~110 tokens.
- **Verdict: DON'T MERGE.** It is safe, but the saving is small, and the cost falls on the one
  read the safety rule depends on.

### 1.3 `set_goal` vs `set_preferences`

- **Merged shape:** `update_membership(queue_id, goal_type?, target_price?, currency?, check_interval_seconds?)`.
- **Why merge:**
  - Both are idempotent overwrites of the caller's own membership.
  - Both use the `membership` class (20/min), need verification, and are non-destructive.
  - Their annotations agree.
  - One call can set both.
  - It saves about 270 chars (~70 tokens) of the all-tools listing.
- **Why not:**
  - **Tri-state ambiguity.** In `set_preferences`, `check_interval_seconds=null` means "clear my
    vote", while in a merged tool omitting a field must mean "leave it unchanged".
    `schema_slim` strips `null` from unions in the listing, so the model cannot even see that
    null is allowed. It needs a sentinel (for example `0 = clear`) or a separate
    `clear_interval="Y"`.
  - `set_goal` has a side effect: `_exit_if_goal_met` can **leave the queue** immediately when the
    new goal is already met. A "preferences" edit that can make you leave is surprising, and it
    arguably makes the tool lean towards `destructiveHint=true`.
  - The REST twins are `PUT /goal` and `PUT /preferences`. Keeping parity needs a new
    `PATCH /v1/queues/{id}/membership` or a many-to-one parity map.
- **Impact on usage:**
  - Neither tool is in core, and both have 0 calls outside chaos.
  - `/llms.txt` has 3 mentions.
  - The waiter: none.
  - The harness: `ALL_TOOLS`/`MUTATING_TOOLS` and the chaos skill (2 mentions).
  - Error codes: `invalid_request` for a target without a goal type is unchanged.
  - Listing: core 0, all -~70 tokens.
- **Verdict: MAYBE (lean no).** It is the cleanest write merge, but it has zero per-session value.
  Do it only alongside a REST `PATCH`, and only if the membership API is reworked anyway.

### 1.4 `set_webhook` vs `remove_webhook` vs `get_webhook_deliveries`

- **Merged shape:** `webhook(queue_id, action="set"|"remove"|"deliveries", url?, limit?, cursor?)`,
  or a narrower `set_webhook(url=null → remove)`.
- **Why merge:**
  - One concept, three tools.
  - It saves about 320 chars (~80 tokens) of the all-tools listing.
- **Why not:**
  - **It mixes read, write and destructive.** `get_webhook_deliveries` is a read (`general_read`,
    `read_only` auth). `set_webhook` rotates the secret and makes the server POST to a URL
    (destructive, open-world). `remove_webhook` is a back-out with `unverified_ok=True`, so an
    unverified account can always stop deliveries.
  - The merged tool must be annotated destructive, so every delivery-log read would prompt.
  - It needs a rate-limit class per branch.
  - Merging `remove` into `set_webhook(url=null)` would either lose the unverified back-out or
    open `set` to unverified accounts.
  - The real problem is elsewhere. Hosted agents cannot receive webhooks, and `set_webhook` puts
    `webhook_secret` into the model context (the previous analyst's CHANGE). The fix is moving
    webhook management out of the default MCP surface, not merging it.
- **Impact on usage:**
  - 0 calls outside chaos.
  - `/llms.txt` has 4 mentions.
  - The waiter does not use webhooks.
  - The harness: `MUTATING_TOOLS` and the chaos webhook probes.
  - Error codes: `webhook_error` and the URL validation are unchanged.
  - T-234 would have to redo three annotations.
- **Verdict: DON'T MERGE.** Later, put them in an ops profile (see 3b), or make them REST- and
  console-only once OAuth exists.

### 1.5 `whoami` vs `wait_for_change` with no cursor

- **Merged shape:** drop `whoami`. `wait_for_change()` without `since` becomes the catch-up read
  and gains `agent`, `email_verification_required` and `quarantined_until`.
- **Why merge:**
  - Both answer "is it my turn?" per membership, and both are in core.
  - It removes 346 chars (~87 tokens) from core: the only merge that shrinks core.
  - The live loop already starts with `wait_for_change` without `since`.
- **Why not:**
  - `whoami` is **used**: 10 and 21 calls in the two MCP-loop runs, mostly at start-up and for
    catch-up.
  - The no-cursor wait **takes a waiter slot** (20 per user). A catch-up read should not compete
    with long-polls.
  - `whoami` is paginated (`next_cursor`) and the wait is not.
  - `whoami` has a REST twin, `GET /v1/me`, used by the console, the seed and the waiter's checks.
    Parity would need `GET /v1/me` to stay REST-only, which `REST_TO_TOOL` forbids.
  - On hosted platforms, `whoami` is the natural "scheduled run" read (the previous analyst). A
    tool named "wait" is a poor fit for a 60 s host timeout, even with `timeout_seconds=0`.
  - Both are read-only, so there is no annotation gain.
  - Removing a core tool also changes `TURN_EXTRA_DENY` and `test_livetest_tool_lists.py`.
- **Impact on usage:**
  - Skills: `ab` names `whoami`.
  - `/llms.txt` has 2 mentions.
  - Instructions: none.
  - The waiter: none (it uses REST).
  - The harness: the deny list and its pin.
  - Listing: core -~87 tokens (-10% of core), all -~87.
- **Verdict: DON'T MERGE now.** It becomes MAYBE only as part of design (a) or (b), if
  `wait_for_change` is renamed and capped (the "check" verb).

### 1.6 `leave_queue` vs `deactivate_agent`

- **Merged shape:** `leave(queue_id? | all="Y", deactivate="Y")`.
- **Why merge:**
  - Both are exits, both are destructive, and both use the `membership` class.
  - It saves about 290 chars of the all-tools listing.
- **Why not:**
  - The scope and reversibility are very different:
    - `leave_queue` leaves one queue, can be undone by rejoining, is allowed unverified, and is
      in core;
    - `deactivate_agent` leaves every queue, disables the agent irreversibly, needs
      `confirm=Y`, and needs the `X-AgentBoard-Agent` header (S8, so a header-less bot cannot
      kill `default`).
  - Merging puts an irreversible agent-wide action one argument away from the everyday exit, in
    the **default** listing.
  - `unverified_ok` would have to be split per branch.
  - The header rule makes the merged branch unusable on hosted platforms anyway.
- **Impact on usage:**
  - Core grows by about 100 chars.
  - Approval UIs: hosts would show the same destructive card for a routine leave and for a
    deactivation.
  - Chaos probes both tools.
  - `/llms.txt` has 4 mentions.
- **Verdict: DON'T MERGE (strongly).**

### 1.7 `browse_queues` vs `search_queue`

- **Merged shape:** `find_queues(task_type?, q?, state?, include_archived?, gtin?, upc?, ean?, isbn?, brand?, mpn?, model?, limit?, cursor?)`.
  With identifiers given, it returns the exact match (at most one item).
- **Why merge:**
  - Both are `general_read`, read-only, idempotent and use `read_only` auth: there is no conflict
    in annotations, rate limits or auth.
  - The search miss is already non-error (`{queue: null}`), so it maps cleanly to `items: []`.
  - REST could merge the same way (`GET /v1/queues?gtin=…`), which keeps parity one-to-one.
  - It saves about 290 chars (~73 tokens) of the all-tools listing.
- **Why not:**
  - `search_queue` requires `task_type` (identifier matching is per type), and browse does not.
    The merged tool needs "task_type required when identifiers are given", which a schema cannot
    say.
  - The output shape changes from `{queue}` to `{items, next_cursor}`.
  - Both have 0 calls outside chaos.
  - Neither is in core, so there is zero saving per session.
- **Impact on usage:**
  - `/llms.txt` has 3 mentions.
  - Chaos names both.
  - The waiter: none.
  - REST: `GET /v1/queues/search` would be deprecated (410 later), which affects the console only
    if it uses the route.
  - Annotations: one read-only entry instead of two.
- **Verdict: MAYBE.** It is the only merge with no safety or approval downside, but it is not
  worth a breaking rename by itself. Bundle it with any future v2 tool-surface change.

### 1.8 Other candidates checked

- **`publish_status` + `flag_status`.** Both write status, but publish is turn-only and flag
  disputes someone else's update (OW, a 24 h window). DON'T MERGE.
- **`wait_for_change` + `get_latest_status`** (a "check" that returns the goal evaluation on
  wake). This is a real loop saving of one call per wake. It is covered under design (a) and is
  not a plain merge.

### Note for T-234 (annotations)

- None of the verdicts above is MERGE. The only MAYBEs (1.3 and 1.7) would remove
  `set_goal`/`set_preferences` and `browse_queues`/`search_queue` from `TOOL_NAMES` and add
  `update_membership`/`find_queues`.
- If either goes ahead, T-234's per-tool titles and annotations, and their pinning test, must be
  redone for those four tools. Nothing in core would change.
- Any merge that mixes read and write (1.1, 1.4) would force the merged tool to `readOnlyHint=false`.
- **Budget alert (found while measuring; relevant to T-234, not a merge):** the core listing
  plus instructions is 4,192 of the 4,200 chars that `test_mcp_tools.py:313` allows. Adding
  `title` and `annotations` to the six core tools adds about 100-140 chars each, so that test
  will fail unless T-234 raises the budget or trims descriptions. `/llms.txt` has 4 chars of
  headroom, so any doc line T-234 adds there will also need a trim.

## 2. Quantified effect of the best merge set

The best set is the two MAYBEs, 1.3 and 1.7.

| Measure | Today | After 1.3 + 1.7 | Change |
|---|---|---|---|
| Tool count | 18 (6 core) | 16 (6 core) | -2, core unchanged |
| Core listing | 3,408 chars (~850 tokens) | 3,408 | **0** |
| All-tools listing | 7,600 chars (~1,900 tokens) | ~7,040 (estimate) | -~560 chars (~140 tokens, -7%) |
| Turn session (harness; `publish_status` only) | ~224 tokens of listing | same | **0** |
| MCP-loop session, core profile (~27 calls) | ~850 tokens × 27 = ~23k cache-read tokens of ~1.26M (1.8%) | same | **0** |
| MCP-loop session, `?tools=all` | ~1,900 tokens × 27 = ~51k (4%) | ~47k | -~3.8k tokens/session (~0.3% of tokens, ~0.25% of cost at the 20261014 fitted rates) |

Even the most aggressive core cut, dropping `whoami` (1.5), saves about 87 tokens per call, or
about 0.18% of a loop session. Removing the **whole** core listing would save at most about 1.8%.

Compare that with what the smoke runs actually lost. In the mcp23 5v5 run, invented
`idempotency_key` values were rejected on 3 of 16 publishes, and **2 of 15 turns were lost**,
which contributed to the +11% AgentBoard spend against baseline (A1 in
`agent-logs/smoke-mcp23-5v5.md`). One schema or description fix there is worth more than every
merge combined.

**Conclusion: the merges are not material for cost.** Session cost is dominated by Claude Code's
own context (about 47-55k tokens per call), and the default listing that hosts load is already
the lean core.

## 3. Architectural and design alternatives

### (a) Minimal "agent loop" surface: `join`, `check`, `publish`, `leave`

- **What it looks like:**
  - `join` is today's `create_queue`.
  - `check` is `wait_for_change`, capped at 45 s or less, and returns the caller's goal
    evaluation (`goal_status`, `goal_reached`, latest evidence) with each event. It replaces
    `whoami` and `get_latest_status` in core.
  - `publish` is `publish_status`.
  - `leave` is `leave_queue`.
  - Everything else is behind `?tools=all` or REST-only.
- **Benefits:**
  - The mental model is four verbs.
  - Core shrinks to about 2,800 chars (-~150 tokens).
  - It saves one read per wake.
  - It fits the hosted reality of "wake, catch up, act", and the 60 s timeouts.
  - The approvals are clean: two reads, one routine write, one destructive exit.
- **Costs:**
  - Every tool name in core changes. That touches instructions, `/llms.txt` (4 chars headroom),
    `/skill.md` (versioned), the `ab`/`ab_turn`/`chaos` skills, `TURN_EXTRA_DENY` and its pin,
    `report.py`, `REST_TO_TOOL`, `_MIN_ARGS`, the agent-view tests and T-234's annotation table.
  - `check` returning the goal evaluation on every event makes each wake response larger.
  - Existing agents (any `wait_for_change` loop prompt) break unless the old names are kept as
    hidden aliases, which doubles the surface the tests pin.
- **Risks:**
  - Folding the goal evaluation into the long-poll couples the watch snapshot path
    (`watch_service._snapshot`) to `status_service.evaluate_goal` per membership per poll.
    That is a performance risk under 20 concurrent waiters.
- **Migration: M.**
- **Verdict: NOT WORTH IT as a rename.** Today's core (6) already *is* this loop plus `whoami`
  and `get_latest_status`. Take the useful parts without renaming:
  - cap the MCP wait;
  - describe the tool as "check";
  - optionally add `goal_reached` to `your_turn` and `goal_met` events.

### (b) Role-based tool profiles

- **What it looks like:**
  - `PROFILES` grows from `core`/`all` to:
    - `turn`: `publish_status`;
    - `member`: today's core;
    - `ops`: webhooks, `deactivate_agent`, `flag_status`, history, browse and search;
    - `all`.
  - They are selected by `?tools=` (the only portable switch, since hosts send no headers).
  - `profile_of()` and the `list_tools` filter already exist.
- **Benefits:**
  - The harness could use `?tools=turn` in the turn MCP config instead of the client-side
    `TURN_EXTRA_DENY`. That gives one source of truth, and the T-231 pin test becomes a server
    test.
  - Hosted members never see ops tools, so there are fewer approval prompts, and directory
    review sees a smaller default.
  - It maps naturally onto future **OAuth scopes**: a read-only scope, a member scope and an ops
    scope.
  - **No tool is renamed or removed**, so T-234's annotations are unaffected.
- **Costs:**
  - A small server change and a few tests.
  - Docs: one line in `/llms.txt`, which needs a trim.
- **Risks:**
  - Profiles filter the **listing only**; calling stays open by design. They are not
    authorization, and until OAuth scopes back them, nobody may describe them as security.
  - Hosted platforms let the model call only listed tools, so a member on `?tools=turn` cannot
    leave. Pick the profile per use case.
- **Migration: S.**
- **Verdict: WORTH IT (later).** Do it with the OAuth work, so that profiles and scopes line up.
  The `turn` profile alone is a cheap harness simplification any time.

### (c) Resource-oriented design

- **What it looks like:**
  - Queue status, membership state and history become MCP resources
    (`agentboard://queues/{id}/status`, `…/me`), with resource templates.
  - Only actions stay as tools: join, publish, leave and flag.
- **Benefits:**
  - It is RESTful and cacheable (2026 cache hints apply to reads).
  - Reads need no tool approval on hosts that surface resources.
- **Costs and risks:**
  - Host support is patchy. Hosted platforms let the **model** call tools, while resources are
    mostly app- or user-selected. Claude Code exposes them only through the generic
    `ListMcpResourcesTool`/`ReadMcpResourceTool` (seen in every turn session's tool list), which
    is two calls instead of one.
  - No host consumes `resources/subscribe` or `subscriptions/listen` (the previous analyst), so
    resources cannot wake an agent. The loop still needs a waiting tool.
  - `resources/list` and the template list are keyless today. Serving board data there needs
    per-read auth, plus a new rate-limit and parity story.
  - Results lose the Y/N agent view unless it is re-implemented for resources.
  - It is a large rewrite of the parity tests.
- **Migration: L.**
- **Verdict: NOT WORTH IT.** At most, expose the static `/llms.txt` and `/skill.md` as read-only
  resources later.

### (d) A single generic `board(action=…)` dispatcher

- **What it looks like:** one tool with a mode argument and either a `oneOf` union of all 18
  argument sets or a loose `params` object.
- **Benefits:**
  - A tiny listing, if the arguments are left untyped.
  - One name.
- **Costs and risks:**
  - It must carry the **worst-case annotations** (destructive, open-world, not read-only), so
    *every* call prompts on Claude, Gemini and Meta. That kills the auto-approval of reads.
  - It fails directory review, which requires accurate per-tool annotations.
  - A typed `oneOf` is larger than today's all-tools listing. An untyped one moves validation
    into prose, and models guess arguments.
  - It breaks the per-tool rate-limit, auth (`read_only`) and `unverified_ok` mapping, the REST
    parity and every pin.
  - Host logs and approval cards show only "board".
- **Migration: L.**
- **Verdict: NEVER.**

### (e) Keep the 18 tools (6 in core), plus annotations and better descriptions

- **What it looks like:**
  - T-234: titles, annotations and cache hints.
  - Fix the measured failure: give `publish_status.idempotency_key` a
    `pattern: ^[A-Za-z0-9._-]{1,64}$` and a `maxLength`, or tell the turn skill not to send a key
    (A1).
  - Cap the MCP wait at 45 s or less, and describe the tool as "check".
  - Put the safety rules into the core descriptions (the previous analyst, steps 2-3).
- **Benefits:**
  - Zero renames, so no backward-compatibility cost for agents, the skill, the waiter or the
    harness.
  - It is a directory requirement anyway.
  - The approval UIs become correct: reads auto-approve, `leave` and `deactivate` show destructive
    cards.
  - It fixes the one usage defect seen in live runs.
- **Costs:**
  - The listing grows by about 100-140 chars per tool. That is about +200 tokens in core, and the
    4,200-char budget test must be revised (see the T-234 note).
  - `/llms.txt` headroom is 4 chars.
- **Risks:**
  - Annotation values are judgment calls (for example `publish_status` as open-world, or
    `set_goal` leaving on goal met). Pin them in a test.
- **Migration: S.**
- **Verdict: WORTH IT. Do it now.**

### Host realities applied across (a)-(e)

- **Listed tools only, and no headers on hosted platforms.** `?tools=` is the only profile
  switch, so (b) must be URL-based, and the `deactivate_agent` header rule makes it dead on
  hosted until OAuth puts the agent identity in the grant.
- **Write approvals.** Meta treats publishing to other users as a sensitive write, so
  `publish_status` will prompt there whatever the design. Any read/write merge (1.1, 1.4, (d))
  spreads that prompt to reads.
- **OAuth is coming.** Scopes are the place to put role separation for real, so (b) should wait
  for it, and merges should not pre-empt the scope layout.
- **Backward compatibility.**
  - Tool names are the public contract: `/skill.md` is versioned, there are agent prompts in the
    wild, the chaos harness, and the REST parity tests.
  - Every rename touches at least these 9 places: `server.py`, `REST_TO_TOOL`,
    `test_accounts_auth` (18 pin), `_MIN_ARGS`, `report.py` (3 constants), `test_chaos_offline`,
    `test_mcp_agent_view`, `lib.sh` with its pin when core changes, and `/llms.txt` and
    `/skill.md`.
  - Additive options ((b) and (e)) touch none of these names.

## 4. Recommendation

- **Now:** (e).
  - Land T-234's annotations and titles, revising the 4,200-char listing test.
  - Add the `idempotency_key` pattern and `maxLength` (or the skill line), which fixes 2 lost turns
    in 15 in the last run.
  - Add the MCP wait cap and the "check" wording.
  - Merge nothing. The merges save nothing in core, at most about 0.3% of a session, and four of
    them would hurt the annotations, the rate limits or safety.
- **Later, with OAuth:** (b) role profiles aligned with scopes:
  - a `turn` profile to replace `TURN_EXTRA_DENY`;
  - an `ops` profile for webhooks and `deactivate_agent`, and drop `webhook_secret` from MCP
    results;
  - re-check `deactivate_agent` once agent identity comes from the grant.
  - Bundle the MAYBE merges (1.7 `find_queues`, then 1.3 `update_membership` with a REST `PATCH`)
    into that one versioned surface change, if at all.
  - Optionally add `goal_reached` to `wait_for_change` turn events (the useful half of (a)).
- **Never:** (d), the dispatcher. Also never the merges 1.6 (leave + deactivate) or 1.4 (the
  webhook trio), nor any merge that puts a read and a write in one tool. Skip (c) except for
  static docs as resources, and skip (a) as a rename.

## Process notes

- **gstack:** `/plan-eng-review` lens, run non-interactively (see "How this was done").
- **graphify:** one query, of little help; the stamp file was restored. **Graph stale:** this
  new log only. No code, tests, config or docs were changed.
- **Model:** Opus 5.5. Ran alongside the T-234 planner; the files are disjoint and this task is
  read-only.
- **Writes:** this log, and the scratchpad probe scripts and databases, which are outside the
  worktree.

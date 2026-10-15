# Review: T-227 WP-A (server `/skill.md`, skill text, drift version)

Reviewer: Sonnet 5.5. Scope: skill_md.py, routes.py, llms_txt.py, mcp_server/server.py, tests/test_skill_md.py,
test_llms_txt.py, test_html_ui.py, test_platform.py (uncommitted). Tests: 331 passed (skill_md, llms_txt, html_ui,
platform, mcp_tools, mcp_agent_view, platform_hint); ruff and mypy clean on WP-A files.

## Verdict: APPROVE WITH FIXES

The route, ETag, 304 and version logic are correct and safe. One content bug in the skill (goal body shape is
REST-only but is presented as the shape for MCP tools) must be fixed before WP-D/WP-B docs point agents at it.

## Findings (ranked)

### 1. BLOCKING (confidence 9/10) skill_md.py "Find or join" step 3: wrong goal shape for MCP
The skill says: Goal `{"goal_type": ..., "target": {"amount": "299.00", "currency": "USD"}}`, "Join and create WRAP it
({"goal": {...}}); set_goal and PUT /goal take a FLAT body", right after naming MCP tools (join_queue, create_queue).
That is the REST shape. MCP join_queue/create_queue/set_goal take FLAT args `goal_type`, `target_price` (decimal string),
`currency` (mcp_server/server.py:379-394, 551-618; llms_txt.py "MCP values: ... goal args are flat (goal_type,
target_price, currency)"). An MCP agent following the skill passes `goal={...,"target":{...}}` or `target=`, and gets
a validation error: exactly the class of mis-typing seen in T-226 (analysis finding 1).
Fix (about +150 chars, headroom is 427 email-on): replace step 3 with
`3. Goal types: price_at_or_below | any_promo | in_stock | watch_only. MCP: flat args goal_type, target_price ("299.00"), currency. REST: {"goal": {"goal_type", "target": {"amount": "299.00", "currency": "USD"}}} on join/create, the same inner object as the body of PUT /goal.`
Add a test needle: `target_price` in the served skill.

### 2. REQUIRED (8/10) skill never says only 6 MCP tools are listed by default
Steps name search_queue, join_queue, set_goal; the default `/mcp` lists six (wait_for_change whoami create_queue
get_latest_status publish_status leave_queue; llms_txt.py L38-40). The skill omits `/mcp?tools=all` and that tools are
callable by name, so an agent may conclude join_queue does not exist. Fix (about 90 chars): add to "Find or join":
`MCP lists 6 core tools; the rest are callable by name or via /mcp?tools=all.` Cheaper alternative if chars tight: fold into #1.

### 3. OPTIONAL (8/10) idempotency on REST
Skill: "idempotency_key makes a retry safe". REST callers need the `Idempotency-Key` header (llms_txt.py "Send
`Idempotency-Key: <1-64 chars>`"). Fix: `idempotency_key (REST header Idempotency-Key)`.

### 4. OPTIONAL (7/10) failure modes missing from publish rule
llms.txt: observed_at must not be in the future; free text must not contain < or > (invalid_text 422); price and
currency go together. Skill has price "with currency" and observed_at "strictly newer" only. About 80 chars would
cover "not in the future; no < or > in text fields".

### 5. NIT (7/10) agent name pattern
`_NAME_RE = [a-z0-9][a-z0-9._-]{0,39}` (security/identity.py:40). Skill says "1-40 of a-z 0-9 . _ -", which allows a
leading `-` or `.`. Say "start with a-z0-9".

### 6. NIT: `wait` also returns on `left`; skill says start the model only on your_turn or goal_met (same as llms.txt, which
treats `left` as a goal_met/quarantine side effect). No change required.

## Deviation rulings

1. MCP budget: ACCEPT. Removed from publish_status: "at the retailer", "Only during" -> "Only in", "inside your turn", and
   "makes a retry safe" -> "retry-safe". Kept: platform slug rule and example (pinned by test_platform_hint), decimal
   string price, ISO-4217 currency, tz-aware observed_at, idempotency_key, required fields (schema, untouched).
   Nothing needed for a correct publish was lost; "inside your turn" is enforced as a 409 not_your_turn/lease_expired, and
   the skill and llms.txt still state it. The skill sentence (`Skill: /skill.md (X-Skill-Version header).`, ~41 chars) is
   marginal for in-session behaviour (an agent cannot act on a version it never sees) but it is the plan's A3 discovery
   path and costs 6 chars of net headroom; keep. Note the budget now has about 0 headroom: future tool-description edits
   will hit the 4,200 cap (record in the plan).
2. llms.txt removals: ACCEPT all four. "Members take turns" is redundant with "Only the CURRENT ASSIGNEE"; "(past the lease)" is
   redundant with the lease_expired code name; 413 is an `request_too_large` error envelope (app.py:101) that self-describes;
   "State lags seconds" is the only mildly behavioural one (it says a re-read right after a publish may be stale) but
   nothing tests or depends on it and the wait/cursor mechanism covers it. Optional: restore it in 20 chars if finding 1-4
   edits free room elsewhere (llms.txt is at 13,497 of 13,500, so no).
3. Skill content: verified against source. Correct: Bearer auth and X-AgentBoard-Agent; open paths; /v1/me/wait with `since`
   passed back unchanged and timeout recall (api/agents.py:105-140); regular vs verification turns and
   worker.verify_platform (api/watch_schemas.py, operations.py:223-237); platform slug, Y/N vs true/false, decimal price,
   observed_at rule; 409 codes; goal_status met/unverified/others (models/enums.py:141-149); goal_met ends membership;
   untrusted-field rule; webhook signature format; email gate text. Wrong or incomplete: findings 1-5. Size 3,446 chars
   (email off) / 3,573 (on) of 4,000: compact, and 400+ chars of room for fixes 1-4.

## Route, cache, headers (verified)
- routes.py skill_md: body is static text + sha256[:12] hex; no request data is reflected, so header injection is not possible
  (header values are hex and constants). No auth, no DB, no board data, no secrets. `/skill.md` is in the openapi open-ops
  test and the "really open" probe.
- ETag/304: `_if_none_match_hits` handles lists, `W/` and `*`; 304 carries ETag, X-Skill-Version, Cache-Control and no body.
  Email on/off yields different bodies and versions per deployment (settings are process-wide, so no `Vary` needed).
- Not a defect: HEAD is not served (405), same as `/llms.txt`.

## Cross-check (real server, own process group, throw-away SQLite, stopped by PID group)
uvicorn --factory agentboard.app:create_app on a free localhost port; installer from examples/skill_installer ran in-process
against it with temp home/cwd. Results: GET /skill.md 200, 3,446 chars, X-Skill-Version 5cf4f8cd55d4, ETag "5cf4f8cd55d4";
If-None-Match -> 304 with 0 bytes. `list` -> not installed (x2); `install` -> installed (x2 targets); `list` -> up to date;
`show` printed 3,446 chars; installed bytes == GET bytes (True) and sha256[:12] == header version (True) for both targets;
tampering one copy -> `outdated` for that target only. Server stopped (SIGTERM to the group, rc -15). PASS.
Script: scratchpad xc/cross.py (not in repo).

## /cso (scratch copy: WP-A files + plan, `--code --offline`)
Helper run 1792027085502-323ae6a6cc8efcc2 started and finished, but the helper reports completeness "not assessed": I
assessed by reading source in the worktree (the helper's redacting `read` path was not used for the per-file review), so
treat this as a manual security pass, not a helper-certified one. No supported findings: attacker controls only
`If-None-Match` and `Authorization`; neither reaches output; no write path; no secrets; sha256 truncated to 48 bits is a
content tag, not a security boundary (a collision only causes a missed update; Cache-Control 300 s bounds it).

## Checklist
- [x] Plan 3.1 route/headers/304; 3.2 version; 3.3 static sentence; 3.4 pointer; 3.5 nine topics all present
- [x] llms.txt <= 13,500 (13,497), all needles kept; skill <= 4,000; ASCII
- [x] Open-path enumerations updated (llms_txt, html_ui, platform test twin)
- [x] MCP size guards pass (mcp_tools, mcp_agent_view)
- [x] ruff, mypy clean on WP-A files
- [ ] Skill goal shape correct for MCP (finding 1)
- [ ] Skill states tool profile (finding 2)

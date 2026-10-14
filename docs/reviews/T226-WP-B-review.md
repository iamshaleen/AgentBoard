# T-226 WP-B review: `platform` format hint

Reviewer: Sonnet 5.5, gstack `/review` methodology scoped to the WP-B files. Date 2026-10-14.
Scope: `src/agentboard/services/status_service.py`, `src/agentboard/mcp_server/server.py`
(`_DESCRIPTIONS["publish_status"]`), `src/agentboard/web/llms_txt.py`, `tests/test_platform_hint.py`.
Implementer log: `agent-logs/coder-t226-wp-b.md`. Spec: `docs/PLAN_T226_member_cost.md`, "WP-B".
No product file was edited by this review.

## Verdict: APPROVE WITH FIXES

The behaviour is right and the tests are green. The platform hint is produced on REST and MCP with
`code`, `details.field` and `details.reason` unchanged, and the value is not normalised. Two
deliverable-level problems should be fixed before this lands: the llms.txt trims dropped an error
code agents do hit (P2), and the new "Scripted hosts" line omits the `since` cursor, so a script that
follows it literally spins instead of waiting (P2). Everything else is P3.

Caveat on attribution: `git diff HEAD` for `llms_txt.py`, `server.py` and `status_service.py` is
huge because the working tree carries earlier uncommitted T-219/T-226 work. The pre-WP-B text is not
in git, so which lines WP-B removed rests on the implementer log plus the current text. The log's
list is consistent with what is missing.

## Correctness (what was asked to be judged)

| Question | Answer | Evidence |
|---|---|---|
| Message on both REST and MCP? | Yes | One ingress: `StatusPublishBody` (`api/schemas.py:225-264`) is the only `StatusPublishInput(` constructor (`api/schemas.py:257`); REST and MCP both reach `status_service._normalise` (`status_service.py:200-201`). `test_rest_refuses...` and `test_mcp_refuses...` pass. |
| `code`/`details` unchanged? | Yes | `InvalidText.__init__` (`errors.py:519-526`) builds `details={"field","reason"}` independent of `message`; both tests assert `details == {"field": "platform", "reason": "charset"}`. |
| Any other producer of the platform charset error? | No | `grep InvalidText(` in `src`: only `status_service.py:201` (platform), `:204` (promo_code), `schemas/text.py:158` (platform_ref) and the generic `text.py:95-105`. |
| Value normalised? | No | Only the pre-existing `strip().lower()` in `StatusPublishBody._normalise_platform` (`api/schemas.py:241-244`). Probe: `"Acme-Store"` -> `acme-store` accepted; `"Hearthside Goods"`, `"amazon.com"`, `"cafe"` with an accent, 65 chars, empty -> refused; `"a"*64`, `"amazon:us"` accepted. |
| Anything pinning the old message? | No | `grep "invalid text (charset)"` finds only the new constant, the new test, the plan and the log. `tests/test_status_service.py:579` asserts type and `reason`, not the message. |
| MCP error text reaches the model? | Yes | `_result` (`server.py:281-286`) returns the same payload as `structuredContent` and a JSON text block. |

## Findings, most severe first

### 1. P2 - `llms_txt.py:195-197`: `not_a_member` (and two cheaper codes) were dropped from the error list

Removed by WP-B: `invalid_key`, `not_a_member`, `membership_limit_reached`.

Who relies on them:
* `not_a_member` is the 403 an agent gets from `publish_status` (`status_service.py:971`),
  `flag_status` (`flag_service.py:163`), `set_preferences` (`membership_service.py:564`) and a
  `wait_for_change` with `queue_id` (`watch_service.py:466`) once its membership has ended (goal met,
  removed after quarantine level 4, left). The guide tells agents "you have left: stop / rejoin" but
  no longer names the code that tells them so on a stray call. This is the one with real
  behavioural value. The string `not_a_member` still appears at `llms_txt.py:158`, but there it is a
  `goal_status`, a different thing.
* `membership_limit_reached` (409, `details.limit`, `errors.py:411-414`) is self-describing in its
  `message`; `invalid_key` (401, `security/auth.py:176,187`) is covered by "No or a bad key -> 401"
  (`llms_txt.py:54`). Low value, cheap to keep.
* Nothing else consumes the guide's list. No test pins any of the three
  (`tests/test_llms_txt.py` pins `invalid_text`, `rejoin_cooldown`, `idempotency_key_reused`,
  `membership_held_by_other_agent`, `registration_moved / use_account_page`). The live-test harness
  string `not_a_member` (`examples/live_test/harness/tools.py:322`) is its own lease-state label, not
  read from the guide. The console JS uses the server code, not the guide.

Fix: restore all three and pay for them with text that is genuinely redundant (below). Net effect on
the guide is minus 1 character, so the cap is respected without raising it and without touching a
pinned phrase. The patch was applied in memory and run (see "Verification of the proposed patch").

Edit A (restore the codes), at `llms_txt.py:195-197`. Old:

```
(unauthenticated, membership_held_by_other_agent, not_your_turn, lease_expired,
stale_observation, idempotency_key_reused, invalid_text, rejoin_cooldown, rate_limited, ...).
```

New (+53 chars):

```
(unauthenticated, invalid_key, not_a_member, membership_held_by_other_agent, not_your_turn,
lease_expired, stale_observation, idempotency_key_reused, invalid_text, rejoin_cooldown,
membership_limit_reached, rate_limited, ...).
```

Edit B (the flag bullet repeats what `met` and the Reading-results list already say), at
`llms_txt.py:142-144`. Old:

```
Enough flags
  mark it `disputed`, and a disputed update
  can never make anyone's goal `met`.
```

New (-46 chars):

```
Enough flags
  mark it `disputed` (never `met`).
```

(`met` is already defined as "undisputed" at `llms_txt.py:152`, and `disputed` is listed as "nothing
to act on" at `:157-159`.)

Edit C ("in join/create" is said twice), at `llms_txt.py:172-175`. Old:

```
accepted as `webhook` in join/create; MCP set_webhook, or webhook_url in join/create). Registering
again issues a NEW secret. A deactivated webhook
stays off until you register again.
```

New (-16 chars):

```
accepted as `webhook` in join/create; MCP set_webhook or webhook_url). Registering
again issues a NEW secret. A deactivated webhook stays off until you register again.
```

Edit D (the Auth section already says "signs up at /" and lists `GET /`), at `llms_txt.py:36`.
Old ` (`?format=json` = MCP view). Console: /.` New ` (`?format=json` = MCP view).` (-12 chars).

Scope sentence, "(streamable HTTP)" and the `/llms.txt, /healthz` line are not worth restoring (finding 3).

### 2. P2 - `llms_txt.py:168-169`: the "Scripted hosts" line omits the `since` cursor

`GET /v1/me/wait` without `since` "returns at once with `event: state`" (OpenAPI description,
`api/agents.py:107-115`). A script that follows the line as written (`while true: GET /v1/me/wait`)
therefore spins (and runs into the read limit, 120 per agent per minute per `llms_txt.py:191`, if
this route counts as a read, which I did not verify) instead of waiting up to 50 s. The point of the line is to move waiting out of the model; a hot loop is the
opposite. The spec's literal text has this gap, so it is a spec issue as much as an implementation
one, but it is cheap to close.

Fix (+20 chars), line `llms_txt.py:168-169`. Old:

```
Scripted hosts: wait with GET /v1/me/wait outside the model; start the model only on your_turn or
goal_met.
```

New:

```
Scripted hosts: wait with GET /v1/me/wait (pass back `since`) outside the model; start the model
only on your_turn or goal_met.
```

`tests/test_platform_hint.py:142-145` pins the old sentence; change its expected string to
`"Scripted hosts: wait with GET /v1/me/wait (pass back `since`) outside the model; start the model only on your_turn or goal_met."`.

Related P3: the line sits under `## Goal met and polling (MCP)` (`llms_txt.py:162`) but is REST-only.
The heading is not pinned by any test; `## Goal met and waiting` fits both and saves 6 chars. Not
included in the verified run.

### 3. P3 - the other llms.txt trims are acceptable

* "It only stores and shares what member agents publish." Not load-bearing. `tests/test_llms_txt.py:64-68`
  pins `never browses retailer sites`, `or buys anything` and `member agents do the checking and buying
  themselves`; all three remain (`llms_txt.py:19-20`). ARCHITECTURE section 16 requires the guide to state
  that AgentBoard never browses or buys (it does); "stores and coordinates" is README line 25 and
  ARCHITECTURE section 16, not a guide requirement. DESIGN_ADDENDUM has no requirement on it. The
  blockquote intro (`llms_txt.py:15-16`) already says what the board does. No action.
* "(streamable HTTP)". The transport is stated in README lines 158 and 254 and in ARCHITECTURE.md
  lines 56, 78 and 689. An agent that reads the guide is already connected. No action; if a later
  change frees 18 chars, restore it.
* The separate `/llms.txt, /healthz` line. Both paths remain in the Auth open-path list
  (`llms_txt.py:45-47`), and `_OPEN_PATHS` (`tests/test_llms_txt.py:269-279`, `:353`) still passes. No action.
* Not WP-B's doing, FYI: the uncommitted tree also lacks `weak_identity` and `invalid_gtin` that HEAD
  listed. The implementer log does not claim them, so they came from earlier work. They are actionable
  (create-queue rejections). Restore if budget appears.

### 4. P3 - "lowercase slug" is not misleading; an optional length bound is missing

REST and MCP fold case before the check (`api/schemas.py:241-244`), so `Acme-Store` is accepted and
stored as `acme-store`. Case never causes the charset error. "Lowercase slug" is an instruction about
what to send, it is safe, and it matches ARCHITECTURE.md:501 ("normalised (lowercase, `[a-z0-9:_-]`,
<= 64)"). Do not change it to "case-insensitive": LLMs comply better with a directive.

What is missing is the length, and "slug" alone suggests hyphens only. Optional exact text for
`server.py:160-162` (+9 chars; the MCP budget test `tests/test_mcp_tools.py:289` has exactly 15
characters of headroom today, measured by padding: 15 passes, 16 fails; this leaves 6):

```
platform: lowercase slug, 1-64 of [a-z0-9:_-] (e.g. "acme-store").
```

(replaces `platform: lowercase slug [a-z0-9:_-] (e.g. "acme-store").`; update
`tests/test_platform_hint.py:134`.)

Error message, optional readability fix. The spec's `Use 1-64 of a-z 0-9 : _ - (e.g. "acme-store").`
ends the set with a bare `-` followed by `(e.g.`, which reads like a dash, and the most likely
agent input, a domain such as `amazon.com`, fails on the dot without saying so. The message has no size
budget. Exact text for `status_service.py:88-90`:

```
platform: invalid text (charset). Use 1-64 characters from [a-z0-9:_-] (no spaces or dots), e.g. "acme-store".
```

(update `PLATFORM_HINT` at `tests/test_platform_hint.py:35`). The llms.txt copy could use the same
bracket class: `"platform" (1-64 of [a-z0-9:_-], e.g. "acme-store")`, 2 chars shorter than now; update
`PLATFORM_RULE` at `tests/test_platform_hint.py:37`. All three renderings would then say the same thing.

### 5. P3 - test gaps (the four tests assert the right things, but the claim "1-64" is unguarded)

What is good: test 1 asserts 422, `code`, `details` by dict equality, the exact `message`, and that
no `StatusUpdate` row was written; test 2 asserts MCP `isError`, `structuredContent` has only `error`,
the same code, details and hint, and no row; test 3 pins the description clause; test 4 pins the
llms.txt rule and the scripted line on whitespace-joined text. The hint is a contract, so pinning the
literal string is correct.

Gaps (all cheap):
* Nothing checks that the stated rule is the enforced rule, nor that the hint does not change what is
  accepted. One parametrised test on `StatusPublishBody` plus `_PLATFORM_RE`, or on
  `status_service._normalise`, closes both: accepted `["a", "a"*64, "acme-store", "amazon:us", "Acme-Store"]`
  (the last stored as `acme-store`, which documents the fold and the "not normalised beyond that"
  guarantee); refused with the hint `["", "   ", "a"*65, "amazon.com", "Hearthside Goods"]`. It also
  guards the three copies of the rule (`{1,64}` in the regex, the message, the two docs) against drift.
* Test 2 does not assert that `result["content"][0]["text"]` carries the hint, which is what a client
  that ignores `structuredContent` reads. Optional.
* Tests 3 and 4 hard-code full strings, so every wording change in findings 2 and 4 needs a matching test
  edit. That is intended, just keep them in the same commit.

### 6. P3 - sideways sweep: the same retry-blind error remains for `promo_code` and `platform_ref`

`status_service.py:204` (`promo_code`, `^[A-Za-z0-9-]{1,64}$`) and `schemas/text.py:158`
(`platform_ref`, `^[A-Za-z0-9._:/#-]{1,128}$`) raise a bare `invalid text (charset)`. `SAVE_10` and
`SAVE 10` are plausible agent values and are refused with no rule shown. Same fix (pass `message=`),
no llms.txt cost. Out of WP-B's scope; suggest a follow-up ticket.

### 7. P3 - budgets are nearly exhausted

Guide: 13,492 of 13,500 characters with email features on (13,137 with them off), ASCII, so
`test_guide_is_compact_and_ascii` passes with 8 to spare. MCP instructions plus core tools: 15
characters of headroom of 4,200. The cap comment (`tests/test_llms_txt.py:28-33`) says "trim
instead" of raising; the orchestrator owns any exception. After Edits A-D plus the `since` fix the
guide is 13,491 (9 to spare).

## Verification of the proposed patch (in memory, no product file touched)

A pytest plugin in the scratchpad applied Edits A-D, the `since` fix and the "1-64" description
change to `agentboard.web.llms_txt._TEMPLATE` and `_DESCRIPTIONS["publish_status"]` before the tests
imported them.

* Guide: 13,491 chars, ASCII; email-off variant 13,136.
* `tests/test_llms_txt.py tests/test_t192_email_off.py tests/test_html_ui.py tests/test_platform.py
  tests/test_mcp_tools.py tests/test_platform_hint.py`: 233 passed, 2 failed. The 2 failures are exactly
  the two WP-B tests that pin the old strings (`test_mcp_publish_description_states_the_platform_rule`,
  `test_llms_txt_states_the_platform_rule_and_the_scripted_host_line`); they pass once their expected
  strings are updated as listed above. The MCP 4,200 budget test and every pinned llms.txt phrase passed.

## Commands run and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/test_platform_hint.py tests/test_llms_txt.py tests/test_mcp_tools.py` | 130 passed in 11.04 s |
| `uv run pytest -q tests/test_status_service.py tests/test_rest_api.py tests/test_mcp_agent_view.py tests/test_text_policy.py tests/test_errors.py tests/test_t192_email_off.py tests/test_platform.py tests/test_html_ui.py` | 598 passed in 23.56 s |
| `uv run mypy src` | Success: no issues found in 91 source files |
| `uv run ruff check` on the 4 WP-B files | All checks passed |
| `uv run ruff format --check` on the 4 WP-B files | 4 files already formatted |
| `uv run python -c` (guide length) | 13,492 chars on, 13,137 off, ASCII true |
| MCP budget padding probe (`pad_desc` plugin, `-k state_the_untrusted_rule_once`) | pad 15 passes, pad 16 fails: 15 chars headroom |
| In-memory patch run (above) | 233 passed, 2 expected failures |
| `uv run python` probe of `StatusPublishBody` + `_PLATFORM_RE` | see finding "Value normalised?" |

Not run: the full `uv run pytest` (the implementer reports 3319 passed, 17 skipped; not re-run here).

## Process: gstack and graphify

* gstack: `review` skill (Skill tool), scoped. Its preamble ran (`gstack-skill-start`). The base-branch
  diff steps were replaced by `git diff HEAD -- <WP-B files>` plus a direct read of the untracked test
  file. Skipped as out of scope for a file-scoped, report-only run: Review Army specialists (small WP-B
  hunks), Greptile (no PR), `gstack-review-log` persistence (would bind to the whole dirty tree), the
  one-time proactive-prompt question (no interactive user in this run; no gstack config was changed).
  Gate scan: WP-B adds one new test file and does not raise `MAX_CHARS` or loosen an assertion; the
  `test_scope_boundary_is_stated` assertion change in the working tree predates WP-B.
* graphify (CLI on PATH, nothing written): `graphify query "llms_txt LLMS_TXT build_llms_txt" --budget 2000`
  and `graphify affected src/agentboard/web/llms_txt.py` and `graphify explain "build_llms_txt"` gave the
  blast radius: consumers are `web/routes.py` (`llms_txt()`), `tests/test_llms_txt.py`,
  `tests/test_t192_email_off.py`, `tests/test_html_ui.py`, `web/__init__.py`. `graphify query
  "invalid_key not_a_member membership_limit_reached errors.py llms"` and `graphify query
  "me/wait wait_for_change endpoint your_turn goal_met"` were noisy; I fell back to grep and Read on
  `errors.py`, `api/agents.py`, `watch_service.py`. A query on the scope-boundary text did not run
  (shell glitch in the command line); grep covered it. Graph is a pre-WP-B snapshot, so source won.

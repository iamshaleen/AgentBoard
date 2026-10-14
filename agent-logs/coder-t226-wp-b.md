# coder-t226-wp-b log

- **Task:** T-226 WP-B, `platform` format hint (spec: `docs/PLAN_T226_member_cost.md`, section WP-B).
- **Model:** Haiku 5.5 (`claude-haiku-5-5`).
- **gstack:** no gstack skill covers writing code, so none was invoked. No test failed, so the `investigate` skill was not needed.
- **Git:** no commit, push, branch, stash, reset or checkout. Edits are in the shared working tree.
- **Graph:** graph stale: status_service/mcp server/llms_txt edited (graphify-runner should refresh). I did not run `graphify update` or write under `graphify-out/`, although a hook suggested it.

## Changes

1. `src/agentboard/services/status_service.py`
   - Added `_PLATFORM_CHARSET_MESSAGE`, next to `_PLATFORM_RE`.
   - `_normalise`: `raise InvalidText("platform", "charset")` becomes `raise InvalidText("platform", "charset", message=_PLATFORM_CHARSET_MESSAGE)`.
   - Before message: `platform: invalid text (charset).`
   - After message: `platform: invalid text (charset). Use 1-64 of a-z 0-9 : _ - (e.g. "acme-store").`
   - `code` (`invalid_text`), `details.field` (`platform`) and `details.reason` (`charset`) are unchanged.
   - `InvalidText` already takes `message`, so `src/agentboard/errors.py` is untouched.
   - Checked: this is the only producer of the platform charset error. `api/schemas.py` `StatusPublishBody` only strips and lowercases `platform`, and the MCP tool builds that same body. `schemas/text.py` raises charset only for `platform_ref`.
   - The value is not normalised or slugified, so consensus and the idempotency hash are unchanged.
2. `src/agentboard/mcp_server/server.py`, `_DESCRIPTIONS["publish_status"]`
   - Inserted `platform: lowercase slug [a-z0-9:_-] (e.g. "acme-store").` after the turn sentence. Nothing else in the description changed.
   - Budget: `test_core_and_all_descriptions_...` (instructions + core tools <= 4200) still passes. My measured total is about 4185, so headroom is about 15 characters.
3. `src/agentboard/web/llms_txt.py` (guide is at 13492 of the 13500 cap, so 8 characters of headroom)
   - Publish bullet: `{"platform","in_stock",...}` becomes `{"platform" (1-64 of a-z 0-9 : _ -, e.g. "acme-store"),"in_stock",...}`.
   - Added the line `Scripted hosts: wait with GET /v1/me/wait outside the model; start the model only on your_turn or goal_met.` at the end of "Goal met and polling (MCP)". `/v1/me/wait` exists in `api/agents.py`.
   - Trims to pay for it (none of these phrases are pinned by any test):
     - Scope boundary: dropped "It only stores and shares what member agents publish."
     - Endpoints: dropped "(streamable HTTP)" and the separate `/llms.txt, /healthz (no auth)` line, which the Auth section already lists.
     - Limits error list: dropped `invalid_key`, `not_a_member` and `membership_limit_reached`.
   - The `test_guide_is_compact_and_ascii` checks and the 13500 cap are unchanged. The cap was not raised.
4. `tests/test_platform_hint.py` (new, 4 tests)
   - REST `POST /v1/queues/{id}/status` with `platform="Hearthside Goods"`: 422, `invalid_text`, `details == {field: platform, reason: charset}`, message is the new hint, and no StatusUpdate row is written.
   - MCP `publish_status` with the same value: the same code, details and hint, with no row written.
   - MCP `tools/list` `publish_status` description contains the new clause.
   - `/llms.txt` contains the platform rule and the scripted-hosts line (checked on whitespace-joined text).
   - No existing test pinned the old message, so no existing test was edited.

## Results

- Baseline before edits, `tests/test_llms_txt.py tests/test_mcp_tools.py tests/test_status_service.py tests/test_rest_api.py tests/test_mcp_agent_view.py tests/test_text_policy.py tests/test_errors.py`: 619 passed.
- After edits:
  - `tests/test_platform_hint.py`: 4 passed.
  - `tests/test_llms_txt.py`: 26 passed.
  - `tests/test_mcp_tools.py -k "untrusted_rule_once or descriptions or decimal or tool_inventory or tools_list"`: 5 passed.
  - Full suite `uv run pytest -q`: 3319 passed, 17 skipped, 0 failed (216 s).
- `uv run mypy src`: success, no issues in 91 source files.
- `uv run ruff check` on my four files (`status_service.py`, `mcp_server/server.py`, `web/llms_txt.py`, `tests/test_platform_hint.py`): all checks passed.
- `uv run ruff format --check` on the same four files: already formatted.
- `uv run ruff check src tests`: 15 errors, all in `tests/test_waiter.py`. That file belongs to the waiter agent, so I did not touch it.

## Graphify queries (the hook reminder was followed before each grep)

1. `graphify query "platform charset InvalidText _normalise publish_status" --budget 2000`: found `InvalidText`, `_normalise`, `publish()` and the charset tests. Output was truncated, so I used it for orientation and verified against source.
2. `graphify query "StatusPublishBody platform field validator _normalise_platform REST" --budget 1500`: found `StatusPublishBody` and the REST test file. Helpful.
3. `graphify query "MCP publish_status tool description _DESCRIPTIONS budget token efficiency" --budget 1200` and a related query: mostly noise. I used grep for the description budget tests (`tests/test_mcp_tools.py`) and the llms tests.

Source wins over the graph throughout.

## Open issues

- The llms guide has 8 characters of headroom. The next addition must trim first.
- The MCP instructions plus core-tools budget has about 15 characters of headroom.
- The hint says "lowercase slug", but the validator folds case before the check (REST and MCP both lowercase in `StatusPublishBody`). A value such as `Acme-Store` is accepted. Only characters outside `[a-z0-9:_-]`, such as spaces, are refused. The wording follows the spec.
- The `tests/test_waiter.py` ruff errors belong to the other agent.

## Fix round 1

Applied the accepted fixes from `docs/reviews/T226-WP-B-review.md` (Sonnet reviewer) and the orchestrator's decisions. Finding 6 (`promo_code` / `platform_ref`) is out of scope and was not touched.

### Changes

1. **llms.txt error-code list restored (review finding 1).** `invalid_key`, `not_a_member` and `membership_limit_reached` are back in the `Limits and errors` list (review Edit A, as written). They are paid for by review Edits B, C and D:
   - B: flag bullet now reads `mark it \`disputed\` (never \`met\`).` (the duplicate "a disputed update can never make anyone's goal met" is gone; `met` is already "undisputed" in the Reading-results section).
   - C: webhook paragraph no longer repeats "in join/create"; reflowed so no line exceeds 100 characters.
   - D: "Console: /." removed from the HTML-board bullet (the Auth section still lists `GET /`).
2. **Scripted-hosts line (finding 2).** Now: `Scripted hosts: wait with GET /v1/me/wait (pass back \`since\`) outside the model; start the model only on your_turn or goal_met.` Without `since` the endpoint answers at once, so a literal loop would spin. Heading `## Goal met and polling (MCP)` renamed to `## Goal met and waiting`. Before renaming, grep showed the old heading only in `llms_txt.py` and in review docs; no test pins it.
3. **One wording everywhere (finding 4).**
   - Error message (`status_service.py`): before `platform: invalid text (charset). Use 1-64 of a-z 0-9 : _ - (e.g. "acme-store").` After `platform: invalid text (charset). Use 1-64 characters from [a-z0-9:_-] (no spaces or dots), e.g. "acme-store".` The constant is split across two string literals to satisfy the 100-column limit; the concatenated value is exact.
   - MCP `publish_status` clause (`server.py`): before `platform: lowercase slug [a-z0-9:_-] (e.g. "acme-store").` After `platform: lowercase slug, 1-64 of [a-z0-9:_-] (e.g. "acme-store").` The line break moved from before `with` to after `("46.99"),`; the text is unchanged.
   - llms.txt Publish bullet: before `{"platform" (1-64 of a-z 0-9 : _ -, e.g. "acme-store"),` After `{"platform" (1-64 of [a-z0-9:_-], e.g. "acme-store"),`
4. **Tests (finding 5), `tests/test_platform_hint.py`.**
   - Expected strings updated to the three new renderings.
   - New parametrised REST test that the stated rule is the enforced rule. Accepted (6): `a`, `a`*64, `acme-store`, `amazon:us`, `store_us-2`, and `Acme-Store` (asserted stored as `acme-store`). Refused with the hint (5): `""`, `"   "`, `a`*65, `amazon.com`, `Hearthside Goods`.
   - MCP refusal test also asserts the hint in `result["content"][0]["text"]`. That text block is JSON, so quotes in the hint are escaped; the test parses the block (`json.loads(...)["error"]["message"]`) rather than doing a raw substring match, which would not match.

### Superseded statements in the round-1 sections above

- The error message, MCP description clause, llms.txt Publish bullet and scripted-hosts line quoted in "Changes" are superseded by items 2 and 3 here.
- "Dropped invalid_key, not_a_member, membership_limit_reached" is reversed (item 1).
- "Open issues: 8 characters of headroom" is now 17 (guide 13483 of 13500). The MCP instructions-plus-core budget is now 6 characters of headroom (was 15).

### Results

- `uv run pytest -q tests/test_platform_hint.py tests/test_llms_txt.py tests/test_t192_email_off.py tests/test_html_ui.py tests/test_platform.py tests/test_mcp_tools.py`: **246 passed**, 0 failed (14.8 s). Includes the 4200-char MCP budget test (`test_core_and_all_descriptions_...`).
- `uv run pytest -q tests/test_platform_hint.py`: 15 passed (2 detailed refusal tests, 6 accepted, 5 refused, description, llms.txt).
- `uv run mypy src`: Success, no issues in 91 source files.
- `uv run ruff check` on the four WP-B files: All checks passed (one E501 in `server.py` found and fixed during this round).
- `uv run ruff format --check` on the four WP-B files: 4 files already formatted.
- Guide length: **13483** with email features on, **13128** with them off (`build_llms_txt(email_features=False)`); both ASCII; cap 13500 unchanged.
- MCP budget probe (instructions + core-tool JSON): about 4194 of 4200 (6 characters of headroom).

### Process

- No product file other than the four WP-B files was edited. No git state changed. `graphify update` was not run; the graph is still stale for these files (graphify-runner should refresh).
- No test failed, so the gstack `investigate` skill was not needed.

# Coder log: T-227 WP-A (server skill route, text, drift version, server tests)

Role: coder (Haiku 5.5). Plan: docs/PLAN_T227_T228_skill_and_chaos.md section 2 WP-A, 3, 6, 8, 10.

## Graph state
GRAPH STALE: source changed in this WP; the graph was NOT refreshed (only a graphify-runner may
run `graphify . --update`).

## graphify
- `graphify query "llms.txt route build_llms_txt MAX_CHARS open paths" --budget 3000`: helped. It
  surfaced `build_llms_txt`, `llms_txt()` in web/routes.py, `_public_routes`, and the llms/test_platform
  nodes, which pointed to the right files. Output was truncated, so I confirmed everything by reading source.
- Other lookups were direct reads of the named files (known paths from the plan).

## gstack
No gstack skill fits pure implementation (plan WP-A says so). Reviewer runs `/review` and `/cso` later.
I did not run /ship; no commit, branch or push.

## Files changed
- `src/agentboard/web/skill_md.py` (NEW): `MAX_SKILL_CHARS = 4000`, `build_skill_md(*, email_features)`
  (YAML front-matter `name: agentboard` + body; one email-gate sentence toggled on/off),
  `skill_version(text)` = sha256 first 12 hex chars. ASCII. Email on 3573 chars, off 3435 chars.
- `src/agentboard/web/routes.py`: `GET /skill.md` (open, no auth). PlainTextResponse
  `text/plain; charset=utf-8`; headers `Cache-Control: public, max-age=300`, `X-Content-Type-Options: nosniff`,
  `ETag: "<v>"`, `X-Skill-Version: <v>`; `If-None-Match` matching the ETag (or `*`, `W/` tolerated)
  returns 304 with empty body and the same headers. Helper `_if_none_match_hits`.
- `src/agentboard/web/llms_txt.py`: one pointer line in Endpoints (`- Member skill: GET /skill.md (install it).
  This file is the full reference.`), `/skill.md` added to the Auth open list. To stay under MAX_CHARS
  13500 (was 13495 email on, now 13497) I removed three untested phrases: "Members take turns. ",
  "(past the lease) " (now "Late gets 409 lease_expired."), " Request bodies are capped (413).",
  " State lags seconds." All needles in tests/test_llms_txt.py remain.
- `src/agentboard/mcp_server/server.py`: `_INSTRUCTIONS` ends with `Skill: /skill.md (X-Skill-Version header).`
  instead of only "Guide: /llms.txt." (static constant, no live hash). Also `publish_status` description
  trimmed (see deviation below).
- `tests/test_skill_md.py` (NEW): route 200/type/nosniff/front-matter/ASCII/size; topic headings and key
  needles; ETag = X-Skill-Version = sha256[:12]; Cache-Control; If-None-Match -> 304 with empty body and
  stale-ETag -> 200; no key needed; email on/off differ and both are ASCII and <= 4000; route follows
  the email setting; llms.txt pointer; MCP initialize instructions name `/skill.md` and `X-Skill-Version`.
- `tests/test_llms_txt.py`: `/skill.md` added to `_OPEN_PATHS`, to the openapi open-ops set, and to the
  "really open" probe.
- `tests/test_html_ui.py`: `/skill.md` added to the `allowed` link prefixes tuple.
- `tests/test_platform.py`: cache-header twin test for `/skill.md` beside the `/llms.txt` one.

## Deviations from the plan (and why)
1. Plan 3.2 said the MCP budget has ~119 chars of headroom. It does not: the default listing was
   3,453 + 741 = 4,194 of 4,200 (6 chars). The skill sentence needed to fit, so I (a) shortened the
   sentence to `Skill: /skill.md (X-Skill-Version header).` and (b) trimmed the `publish_status` description
   ("Publish what you saw.", "Only in YOUR turn.", "observed_at: ISO-8601 with timezone.",
   "idempotency_key: retry-safe.") to end at <= 4,200. `tests/test_platform_hint.py` pins the
   `(e.g. "acme-store")` text, so I kept it. `tests/test_mcp_agent_view.py` has a second budget guard (default
   profile incl. instructions), which also passes now (83 passed).
2. The llms.txt Auth list moved the `GET /skill.md` entry onto its own line to satisfy ruff E501 (text
   unchanged in meaning).
3. Plan 3.5 says the skill body is "distilled from /llms.txt" and covers nine topics; all nine are present
   as headings. The skill says "Late gets 409 lease_expired" to keep it compact.

## Tests and lint (real output)
- Targeted: `uv run pytest tests/test_skill_md.py tests/test_llms_txt.py tests/test_html_ui.py tests/test_platform.py tests/test_mcp_tools.py -q` -> `233 passed`.
- `uv run pytest tests/test_mcp_agent_view.py -q` -> `83 passed`.
- `uv run ruff check src tests/test_skill_md.py tests/test_llms_txt.py tests/test_html_ui.py tests/test_platform.py` -> `All checks passed!`
- `uv run ruff format --check src tests/...` -> `96 files already formatted`.
- `uv run mypy src` -> `Success: no issues found in 92 source files`.
- `uv run mypy tests/test_skill_md.py` -> `Success: no issues found in 1 source file`.
- Full suite: `uv run pytest -q` -> `3527 passed, 21 skipped, 4 warnings in 224.84s`.
  (An earlier `-x` run stopped on the MCP size guard in tests/test_mcp_agent_view.py, fixed as in deviation 1.)

## Fixes after review (fixer, Haiku 5.5, T-227 WP-A)
Source: docs/reviews/T227-WP-A-review.md (Sonnet review, APPROVE WITH FIXES). Graph stale: source and
docs changed in this pass; graphify-out/ was NOT written (only a graphify-runner may refresh it).
graphify: not needed; the edit targets were known files and lines. gstack: no skill fits implementing
fixes; none run. No commit, branch or push.

Verified against source before editing:
- mcp_server/server.py: join_queue, create_queue and set_goal take flat `goal_type`, `target_price`
  (PriceIn, decimal string) and `currency` (`_optional_goal` / `_goal_body`). Review finding 1 is correct.
- security/identity.py:40: `_NAME_RE = [a-z0-9][a-z0-9._-]{0,39}`. Review finding 5 is correct.
- llms_txt.py: `/mcp` default six tools; `Idempotency-Key` header; observed_at not in the future;
  free text no `<` or `>` (invalid_text); price and currency together. Findings 2-4 are correct.

Applied:
1. (BLOCKING) Step 3 now gives both forms: MCP flat args goal_type, target_price ("299.00"), currency;
   REST `{"goal": {"goal_type", "target": {...}}}` on join/create, inner object = PUT /goal body.
   Needle `target_price` added. The old "set_goal and PUT /goal take a FLAT body" wording is removed
   (it was wrong for set_goal's REST body).
2. (BLOCKING) Step 2 adds "MCP lists 6 core tools; the rest are callable by name or via /mcp?tools=all."
   Needles `6 core tools`, `/mcp?tools=all`.
3. (optional, fitted) `idempotency_key (REST header Idempotency-Key)`. Needle `Idempotency-Key`.
4. (optional, fitted) observed_at "not in the future"; "Price and currency go together."; "No < or >
   in text (422 invalid_text)." Needles `not in the future`, `invalid_text`.
5. (optional, fitted) Agent name sentence now "1-40 chars: start a-z 0-9, then a-z 0-9 . _ -".
   Needle `start a-z 0-9`.
6. docs/DESIGN_ADDENDUM.md §7.1 item 2: the Cache-Control exception now names `/llms.txt` and `/skill.md`.
   Only that sentence changed.

Skill size after fixes (chars, ASCII): email on 3852 (was 3573), email off 3714 (was 3435). Both under
MAX_SKILL_CHARS = 4000. Email-on headroom is now 148 chars.

Not done: none of the optional fixes were dropped. All facts the tests and review rely on are kept.

MCP budget note: the MCP tool-description budget (tests/test_mcp_tools.py, cap 4200 for instructions plus
tool JSON) has about 0 headroom. Any future edit to a tool description or `_INSTRUCTIONS` will hit the cap.

Tests and lint: see the final section below.

### Fixes-after-review results (real output)
- `uv run ruff check src/agentboard/web/skill_md.py tests/test_skill_md.py` -> All checks passed!
- `uv run ruff format --check` on the same two files -> 2 files already formatted
- `uv run mypy src` -> Success: no issues found in 92 source files
- `uv run pytest tests/test_skill_md.py tests/test_llms_txt.py tests/test_platform.py tests/test_mcp_tools.py tests/test_mcp_agent_view.py -q` -> 293 passed
- Skill size: email on 3852, email off 3714 (cap 4000)
- Full suite `uv run pytest -q -rf --ignore=tests/test_chaos_offline.py` -> 3527 passed, 21 skipped, 4 warnings in 229.57s.
  The ignore is needed: tests/test_chaos_offline.py::test_the_scripted_pass_records_every_call_and_the_real_server_refuses_each_attack
  hung at 98% CPU in this worktree (it is WP-B/chaos code, not WP-A; not investigated or changed here).
  A full run with the chaos file included was not completed, so the full-suite figure does not cover it.

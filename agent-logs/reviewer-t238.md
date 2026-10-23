# reviewer-t238 log: post-build review of the Figma Make wireframe import (Opus 5.5, 2026-10-20)

Verdict: **APPROVE** (0 blockers, 0 majors, 2 minors, 3 nits). The import is verbatim, the sha256
table is right, every spot-checked MAPPING claim holds against source, and nothing outside `docs/`
and `agent-logs/` changed. The minors and nits below are optional follow-ups.

## Model, skills and tools
* Model: Opus 5.5 (`claude-opus-5-5`). Ran alone; no parallel agents.
* gstack `/review`, applied as a report-only pre-landing lens on the uncommitted docs-only tree.
  Skipped: the preamble/telemetry and review-log persistence (they write local state), Review Army,
  exploratory QA and the adversarial pass (no code in the diff), and every commit/push/PR step.
  The review record is **not persisted**.
* graphify: none; graph stale. No graphify command was run, so `graphify-out/` stays clean
  (`git status --short graphify-out` empty).

## Checks done
1. **Plan match.** Every item of `docs/PLAN_T238_figma_wireframes.md` §1-§4 is present: 12 verbatim
   files, README (source, status, file table, missing, inert config note, screens, viewing
   cautions, link), MAPPING (§3.1-§3.4 as written, plus a header), INDEX row after T-233 and row 6
   appended, UI_SPEC §12 pointer, three agent logs. Nothing extra. ADDENDUM, `docs/UI.md`,
   `CHANGES_vs_main.md`, `tasks.md` untouched.
2. **Verbatim copy.** `diff -r <scratchpad>/figma-make docs/wireframes/figma-make` printed nothing.
   `shasum -a 256` and `wc -c` of the copies match all 12 README rows; total 48,550 B.
   `vite.config.ts` lines 6, 34-35, 63-71 and 156-177 and the `figmaSiteConfiguration` line match
   the README notes. `App.tsx` routes match the Screens list.
3. **MAPPING facts (spot-checked 15).** `config.py:146` `task_types_allowed` = `["price_watch"]`;
   `models/enums.py:36` `IdentitySource` gtin/brand_mpn/brand_model; `api/deps.py:54` `ReadAgent`;
   `api/schemas.py` `QueueOut` (:354, `members_count`, `publishers_24h`, `worker`), no
   `latest_status` on `QueueOut` (only `QueueDetailOut` :426), `consensus_round` detail-only,
   `WorkerOut` `turn_kind`/`current_assignee_name`/`lease_expires_at`/`next_check_due_at`/
   `next_assignee`, `LatestStatusOut.latest_by_platform`/`goal_status`, `in_stock` is a bool;
   `lib/strings.js:184` `trackingCount: '{n} tracking'`; `ui/routes.py:28` CSP `default-src 'none'`
   with no `font-src`; `tests/test_ui_static_lint.py:241` `BUNDLE_BUDGET = 360 * 1024` (368,640) and
   static total 361,380 B; UI_SPEC §2.1 (64-74), §2.4, §2.5, §3.2, §3.3 line 697, §3.4, §3.6, §4,
   §4.7, §10.2, §10.4 (1648), §11.2 tokens, §11.3 line 2341; ADDENDUM Amendment U and §19.10;
   `tasks.md` §4 "Deferred (security phase"; `docs/UI.md` "What it will never do" and "Copy and
   layout rules"; `views/board.js`, `views/queue.js`, `components/sparkline.js` exist. Token hex
   values match `index.css` and §11.2. Contrast figures recomputed (WCAG formula): 5.13, 3.11, 3.29,
   4.10, 4.33; all match the stated approximations.
4. **Links.** Every relative link in README, MAPPING, INDEX and UI_SPEC §12 resolves. One quoted
   link in the plan does not (nit 3).
5. **INDEX / UI_SPEC.** Two INDEX hunks (row 6 append, one new plan row) and a 5-line §12 appended
   after §11.9. Minimal and correct.
6. **Agent logs.** House format (title with model and date, Skills and tools, graph-stale line).
   Content matches the work, except minor 2.
7. **Scope.** `git status --short` lists only `docs/` and `agent-logs/` paths;
   `git diff --stat HEAD -- src tests pyproject.toml uv.lock .github graphify-out` is empty.
   `uv run pytest -q tests/test_ui_static_lint.py`: 86 passed.

## Findings

### Minor
1. **docs/wireframes/MAPPING.md:18 (row 06).** "other members' data is never loaded
   (`web/routes.py:25`)" over-reaches its citation: that docstring belongs to the agent HTML board
   at `/api`, not the console, and says "other members' goals/webhooks are never loaded here". The
   no-roster point itself stands (only `members_count` exists). Suggest citing the schema (no roster
   field on `QueueOut`/`QueueDetailOut`) or quoting "goals/webhooks".
2. **agent-logs/coder-t238.md:19.** "Other results are in the final report": the log records only
   step 0 and the baseline, not the results of plan §6 steps 2-6 (diff -r, scope check, CI gate,
   lint, links). The log should hold its own evidence. This review re-ran steps 2, 3, 5 and 6.

### Nit
3. **docs/PLAN_T238_figma_wireframes.md:50.** The quoted MAPPING row links
   `../../agent-logs/tasks.md`, which is correct from `docs/wireframes/` but broken from `docs/`.
   Harmless in a quoted spec; leave or note it.
4. **docs/wireframes/MAPPING.md:59.** Stray leading space before "Board (03)".
5. **docs/wireframes/MAPPING.md:13.** "`QueueListOut` has no total (only `items` and
   `next_cursor`)": it also carries `content_notice`. The point (no total) is right.

## Edits made by this reviewer
The only allowed edit: the file count. The source has 12 files (4 root, 1 in `public/`, 7 in
`src/`), not 11. Fixed "11" to "12" in `docs/PLAN_T238_figma_wireframes.md:15`,
`agent-logs/architect-t238.md:16` and `agent-logs/coder-t238.md:8`. The README never stated a
count. Nothing else changed besides this log. No commit.

Graph stale: docs changed; graphify-out not refreshed (graphify-runner only).

## Fixes after review
Applied by the fixer (Sonnet 5.5). gstack: none fits (5 small doc wording fixes). Graph stale (graphify not run).
1. `docs/wireframes/MAPPING.md` row 06 (and quoted copy in the PLAN): replaced the false "other members' data is never loaded (`web/routes.py:25`)" with "no member roster endpoint; reads return only `members_count`" (checked `QueueOut` / `QueueDetailOut` in `api/schemas.py`).
2. `docs/wireframes/MAPPING.md` row 01 (and PLAN copy): `QueueListOut` "no total field (only `items`, `next_cursor` and `content_notice`)".
3. `docs/wireframes/MAPPING.md` section 3.4: removed the stray leading space before "Board (03)".
4. `docs/PLAN_T238_figma_wireframes.md` quoted row 01: link now `../agent-logs/tasks.md`, which resolves from docs/.
5. `agent-logs/coder-t238.md` Verification: replaced "Other results are in the final report" with the actual section 6 results.

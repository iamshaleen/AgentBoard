## Plan T-238 (revision v2): import the Figma Make wireframes as a design reference only

All four review items and the extra notes are fixed in this version.

**Graphify:** I ran two queries during v1 (`"UI_SPEC console screens" --budget 3000` and `"test_ui_static_lint BUNDLE_BUDGET" --budget 2000`). They were partly useful; the rest came from reading files and grep. I did not run graphify for v2. Those v1 queries changed `graphify-out/cache/last_query_stamp`, so step 0 in §6 restores it.

**Plan shape:** /plan-eng-review (scope challenge, what already exists, plan, failure modes, verification). I did not run the skill's preamble because it writes local state.

### 0. Scope and task number
- **T-number: T-238.** HEAD `812c0f3` (the same as `main`) stops at T-233. Branch `claude/agentboard-capability-assessment-a3119d` already uses T-234..T-237 (commits 2596644, 7e23667, 67130df, f3c3168) and is not merged here, so those numbers are taken.
- **What changes:** only `docs/` and `agent-logs/`. Nothing in `src/`, `tests/`, `pyproject.toml`, `uv.lock`, CI or `graphify-out/`. The console bundle, routes and test behaviour stay the same.
- **What already exists:** the console rules (`docs/UI.md`, UI_SPEC §3, §4, §5, §11, ADDENDUM Amendment U) and the real `/v1` endpoints. The repo has no wireframe reference yet.

### 1. Verbatim source in `docs/wireframes/figma-make/`
- Copy all 12 fetched files from the scratchpad `figma-make/` without edits, keeping the layout:
  - `index.html`, `package.json`, `tsconfig.json`, `vite.config.ts`
  - `public/favicon.svg`
  - `src/{App.tsx, main.tsx, data.ts, index.css, pages.tsx, ui.tsx, vite-env.d.ts}`
- Total size is 48,550 B. There is no `node_modules`, no lockfile and no `.figma/`.
- **Keep `vite.config.ts` verbatim.** Trimming it would mean the copy is no longer verbatim. It is not buildable on purpose: line 6 imports `./.figma/make/site.json`, which was not fetched, and there is no lockfile. Nothing in the repo runs vite, tsc or npm against `docs/`.
- Do not add headers to the verbatim files. Provenance goes in the README (item 2).
- **Images not imported:** the two PNG resources (`1c81fa8a….png`, `c675509a….png`). Nothing in `src/` refers to them (`ImgBox` is a hatched placeholder). Record them as "not imported"; fetching them later with the Figma connector is optional.

### 2. `docs/wireframes/README.md` (new): provenance and rules
Sections:
- **Source.** https://www.figma.com/make/znRBhsJJGAucQKdMOdIbcX/Build-wireframes, file key `znRBhsJJGAucQKdMOdIbcX`. Fetched 2026-10-20 through the Figma MCP connector, as file resources (not screenshots). Unmodified.
- **Status.** Design reference only: not built, not served, not buildable. The stack is React 19, Tailwind 4, Vite 8 and TypeScript, which the console forbids (UI_SPEC §4, ADDENDUM U-1).
- **File table.** Path, bytes and sha256 for each file. Compute the hashes from the copied files, e.g. `cd docs/wireframes/figma-make && find . -type f | sort | xargs shasum -a 256`.
- **Missing.** The two PNGs and `.figma/make/site.json`.
- **Inert config note.** `vite.config.ts` can inject a Google Analytics tag and custom head/body scripts from `site.json`: the `googleAnalyticsId` and `customScripts` types at lines 63-71, and the injection of `googletagmanager.com/gtag/js` at lines 156-177. Here this is inert, because `site.json` is absent and nothing builds the folder.
- **Screens.** Hash routes from `App.tsx`:
  - 01 `/`, 02 `/trends`, 03 `/trends/shopping`, 04 `/trends/finance`
  - 05 `/asset`, 06 `/product`, 07 `/price-history`, 08 `/task`
  - stubs `/about` and `/mcp`
  - plus a "Travel · coming soon" tab
- **Viewing it (optional, outside the repo only), with these cautions:**
  - Copy the folder to a throwaway directory or sandbox, never inside the repo.
  - Remove the `site.json` import (line 6) and the `figmaSiteConfiguration(siteConfiguration)` plugin line.
  - Supply-chain risk: `npm i` without a lockfile resolves the latest versions allowed by the caret ranges in `package.json`.
  - By default the dev server listens on `0.0.0.0:8443` (`vite.config.ts:34-35`). Run `npm run dev -- --host 127.0.0.1` instead.
- **Link** to MAPPING.md.

### 3. `docs/wireframes/MAPPING.md` (new): the spec
Copy this content as written. Endpoints and fields were checked against `src/agentboard/api/{queues,status,agents,account}.py` and `api/schemas.py`. Every `/v1` read needs auth (`ReadAgent`, `api/deps.py:54`).

**3.1 Screen mapping**

| # / route | Purpose and components | Mock fields (`src/data.ts`, `pages.tsx`) | AgentBoard source | Gaps |
|---|---|---|---|---|
| 01 Landing `/` | Public hero: two live counters and a CTA. | "Total searches · active" 18342, a fake random increment every 1.8 s; "Agents connected" 1,206. | No public endpoint. The nearest values are `QueueOut.members_count` and `publishers_24h` per queue from `GET /v1/queues` (paged). | Summing `members_count` over queues over-counts: one account in N queues is counted N times. `publishers_24h` counts publishers on one queue in 24 h, not connected agents. AgentBoard has no distinct agent or account count. There is no search counter (`GET /v1/queues/search` is not counted), and `QueueListOut` has no total field (only `items`, `next_cursor` and `content_notice`). Nothing is unauthenticated: the console is a sign-in gate (UI_SPEC §2.1). A public aggregate endpoint is a product and security decision for the deferred security phase ([`../agent-logs/tasks.md`](../agent-logs/tasks.md) §4 "Deferred (security phase…)"). |
| 02 Trends `/trends` | Category tabs (Overview / Shopping / Finance / Travel). Overview cards show active agents, the most tracked item and the queue count. | 142 / 87 agents; "Nintendo Switch 2"; "Bitcoin · BTC"; 9 / 8 queues. | Category maps to `task_type` (`GET /v1/queues?task_type=`). Only `price_watch` is allowed (`config.py:146` `task_types_allowed`). "Most tracked" is the queue with the largest `members_count`, sorted on the client. The queue count needs paging through `GET /v1/queues`. | No Finance or Travel task types. Identity is product-only (`IdentitySource` gtin / brand_mpn / brand_model, `models/enums.py:36`). No server-side counts or top lists, so paging costs request budget (UI_SPEC §4.7). The agent count has the same over-count problem as row 01. |
| 03 Shopping `/trends/shopping` | Scrolling grid of queue cards: image, name, price, agents, "View details". | `products[]`: name, price, queue "Q-1041", agents. | `GET /v1/queues?task_type=price_watch` → `QueueOut.id`, `title`, `members_count`, `worker.state`. The console Board already shows this (UI_SPEC §2.4, `views/board.js`). | Lists have no price: `QueueOut` has no `latest_status`, only `QueueDetailOut` does, so each card needs a detail call. No image field. Ids are UUIDs, not "Q-1041". Copy must say "{n} tracking", not "agents" (`lib/strings.js:184`). |
| 04 Finance `/trends/finance` | Crypto / Stocks / Funds columns: price, delta, "agents tracking". | `finance{}`: ticker, price, delta, agents. | None. | Everything: no finance assets, tickers, market prices or matching `task_type`. |
| 05 Asset `/asset` | Asset price, sparkline, trend text, agent table with a turn indicator, news rail. | $112,480, +2.4%, `series[]`, 14 agents, `agents[]`, `news[]`. | Only the agent table and turn indicator can be reused (see row 06). | Asset data, trend and news feed. News would be third-party text (U-6). |
| 06 Product `/product` | Image, price / stock / status, tracked sources, 30-day trend, agent table with turn indicator. | $398, stock 214, "In stock", `sources[].url`, −6.2% over 30 days, `agents[]` (name, location, model). | `GET /v1/queues/{id}` → `title`, `latest_status` (`price` / `price_minor` / `currency` / `in_stock` / `observed_at`). `GET …/status/latest` → `latest_by_platform[]` (`platform`, `source_url`) and `goal_status`. `GET …/status?limit=100` gives history; the 30-day % is computed on the client (`components/sparkline.js`). Turn indicator: `worker.state`, `current_assignee_name`, `turn_kind`, `lease_expires_at`, `next_assignee` (detail only), and `consensus_round.current_evaluator` / `next_evaluator`. Agent names: `consensus_round.votes[].agent_name`, `publisher.display_name`. This is the console Queue view (UI_SPEC §2.5, `views/queue.js`). | No stock count (`in_stock` is a bool). No image. No member roster: AgentBoard has no member roster endpoint, and reads return only `members_count`. No location. AI model: T-236 adds `memberships.ai_model` on the unmerged branch, but each account sees only its own. Sources must be plain text and never links (U-6, `docs/UI.md` "What it will never do"). The wireframe has no untrusted marker or `content_notice`. |
| 07 Price history `/price-history` | Price per source on an observed-range bar; most-bought price and its platform. | `sources[]`: name, price, max. | Current price per platform from `latest_by_platform[]`. Min and max per platform from the `…/status` history (cursor pages). The lowest price and its platform can be computed on the client. | "Most bought price": AgentBoard has no purchase data. The range only covers loaded history (100 per page). The wireframe's inline `style={{…}}` is forbidden by U-5; real code needs classes. |
| 08 Task `/task` | Topic, sub-task list (claimed / pending), "Agents in queue (5)", due date, active agents with their tasks. | `tasks[]` with status claimed/pending; due 24 Oct 2026; `active[]`. | Topic → queue `title`. Agents → `members_count`. Who is working → `worker.current_assignee_name` plus `turn_kind` (regular / verification) and the consensus evaluators. Closest to claimed/pending: `worker.state` ASSIGNED / IDLE. Closest to a due date: `next_check_due_at`. | No sub-tasks: one queue is one task (FR-4) with one worker at a time (FR-7). No due date. Agents do not claim tasks. The back link to Finance has no meaning in AgentBoard. |
| Stub `/about` | Placeholder. | none | README. | Page content. |
| Stub `/mcp` | Placeholder. | none | `/llms.txt`, `/skill.md`, `/mcp` (ADDENDUM §19.10), console `#/help`. | Page content. |
| TopNav | Sign up / Login. | none | `POST /v1/auth/signup`, `/v1/auth/login`; console sign-in gate (UI_SPEC §10.2). | none |

**3.2 Tokens: `src/index.css` `@theme` vs console UI_SPEC §11.2**

| Wireframe | Console | Note |
|---|---|---|
| `paper` #eceee9 | `--bg` #fafafa | |
| `sheet` #f8f9f6 | `--surface` #ffffff | |
| `ink` #11151b | `--text` / `--primary` #18181b | |
| `ink-soft` #5b6470 | `--text-muted` #52525b | About 5.2:1 on paper; passes. |
| `accent` #ff4f1f (orange) | `--accent` #4f46e5 (indigo) | About 3.1:1 on sheet; white on accent about 3.3:1. Fails AA for normal text (§3.6). The wireframe also uses accent for negative deltas, which clashes with `--bad-fg` (§3.4). |
| `ok` #1f8a5b | `--ok-fg` #0f6b47 | About 4.1:1 on sheet; white on ok about 4.3:1. Fails 4.5:1. |

The contrast figures are my approximations.

Other differences:
- **Fonts.** Bricolage Grotesque and JetBrains Mono come through a Google Fonts `@import`. This breaks UI_SPEC §3.2 (system fonts only) and §11.3 (line 2341: local-only fonts, no `@font-face`, no download). The CSP also blocks it (`ui/routes.py:28`: `default-src 'none'`, no `font-src`). `--font-mono` already lists "JetBrains Mono" as local-only.
- **Corners and shadows.** Square corners and `rounded-full` pills vs `--radius-1..3` (6 / 8 / 12 px). Hard 4–6 px offset shadows vs `--shadow-1`.
- **Backgrounds.** `hatch` and `grid-paper` are plain gradients, which the CSP allows.
- **Motion.** The infinite `pulse-dot` animation needs a reduced-motion opt-out (§3.3, line 697).
- **Scrollbars.** `scrollbar-width: none` on html/body is an accessibility concern.
- **Dark mode.** The wireframe has no dark theme; the console has one (§11.2).

**3.3 Conflicts with console rules**
1. **Stack.** React, Tailwind, Vite and TS, while the console allows no build and no dependencies (UI_SPEC §4, U-1).
2. **Fonts from a CDN.** Google Fonts breaks the "no third-party / CDN" rule (`docs/UI.md` "What it will never do", U-1, U-5).
3. **Bundle budget.** The static total is 361,380 B against `BUNDLE_BUDGET` 368,640 B (`tests/test_ui_static_lint.py:241`). Only about 7.2 KB is left, so React cannot fit.
4. **Plain text and no inline styles.** Agent text must be plain text with a marker, and `source_url` is never a link (U-6). No inline `style=` (U-5).
5. **Fake data.** Live counters and timers are faked. Real ones must go through the request budget and pausing poller (§4.7, U-7).
6. **Public pages.** Landing and Trends are public, but the console is a sign-in gate (§2.1).
7. **Routes.** The wireframe has `#/` = Landing and routes without ids. The console route map is UI_SPEC §2.1 (lines 64-74: `#/` Board, `#/find`, `#/queue/<id>`, `#/me`, `#/help`) plus `#/account` from §10.4 (line 1648).
8. **Copy.** "{n} tracking", plural forms, no server numbers stated as fact (`docs/UI.md` "Copy and layout rules").
9. **Read-only (U-2).** Complies: the only writes are sign-up and login, which are allowed.
10. **Screen switcher.** The bottom switcher is wireframe-only navigation; drop it.

**3.4 What can be reused.** Board (03), Queue (06 / 07 / 08), Help (stub `/mcp`) and Sign-in (TopNav) already exist. A later build is mostly a re-skin, plus the backend gaps in 3.1: task types, a public aggregate, a distinct agent count and a member roster. That later task needs its own plan.

### 4. Doc wiring
- **`docs/INDEX.md`:**
  - Under "Current status of the build", after the T-233 row (line 31), add a row for `PLAN_T238_figma_wireframes.md`: "Plan for T-238: Figma Make wireframes imported as a design reference (not built)".
  - Append to row 6 of "Read first" (line 18): "Design reference, not built: [`wireframes/README.md`](./wireframes/README.md), [`wireframes/MAPPING.md`](./wireframes/MAPPING.md) (Figma Make import, T-238, 2026-10-20)."
- **`docs/UI_SPEC.md`:** after §11.9 (end of file), add "## 12. Pointer — Figma Make wireframes (T-238, 2026-10-20; reference only, NOT BUILT)". Three to five lines: link `wireframes/MAPPING.md`, say it does not amend §1–§11, and point to MAPPING §3.3 for the conflicts.
- **`docs/DESIGN_ADDENDUM.md`:** no change. It is the binding design and the wireframes decide nothing.
- **Not touched:** `docs/UI.md` (describes the console as wired), `docs/CHANGES_vs_main.md`, and `agent-logs/tasks.md` (T-226..T-233 are not recorded there either).
- **Plan file:** `docs/PLAN_T238_figma_wireframes.md`, built from this text, including the "## Plan review" section below.
- **Agent logs** (naming as in `architect-t233.md`, `plan-reviewer-t233.md`, `coder-t233.md`, `reviewer-t232.md`):
  - `agent-logs/architect-t238.md` (planner, Opus 5.5)
  - `agent-logs/plan-reviewer-t238.md` (Opus 5.5, /plan-eng-review)
  - `agent-logs/coder-t238.md` (Sonnet 5.5; gstack: none fits, or /document-release)
  - `agent-logs/reviewer-t238.md` (Opus 5.5, /review)
  - Each log records: model, gstack skill, graphify queries (or "none, to keep graphify-out clean"), that the source came via the Figma connector, the restore of `last_query_stamp`, and "graph stale".

### 5. Nothing picks up the imported files (no config change)
- **Packaging.** The wheel ships only `src/agentboard` (`pyproject.toml` `[tool.hatch.build.targets.wheel]`). The hatchling sdist includes tracked files, so it will now carry about 48 KB of `.ts`/`.tsx`/`.json`/`.css`/`.html`. That is harmless and no exclude is needed.
- **Python tooling.**
  - pytest: `testpaths = ["tests"]`.
  - ruff: `check .` and `format` only look at `.py`, `.pyi` and `.ipynb`.
  - mypy: runs on `src tests examples` (`.github/workflows/ci.yml`).
- **Console static lint.** It only scans `src/agentboard/ui/static` (`tests/test_ui_static_lint.py:12`, rglob at :232 and :245).
- **JS runner.** Only `tests/test_ui_js/*.test.mjs` (`test_ui_js_runner.py:19`).
- **live_test.** Its isolation `rglob` only covers its own `*.py`.
- **Doc checks.** No test reads `docs/`, and there is no link or banned-word checker.
- **Graphify (note only).** The next refresh will index the `.tsx` files. A graphify-runner may add an ignore rule. Do not touch `graphify-out/`.
- **Stray npm/TS files.** The nested `package.json` and `tsconfig.json` sit outside any npm workspace.

### 6. Verification (coder, then reviewer)
0. **Before anything else:** `git checkout -- graphify-out/cache/last_query_stamp`, then check that `git status --short graphify-out` is empty. Coder and reviewer do **not** run graphify queries for this task. If one is run anyway, restore the file again before the final status check.
1. **Baseline:** `uv run pytest -q`. Note the pass / skip / fail counts.
2. **Verbatim copy:** `diff -r <scratchpad>/figma-make docs/wireframes/figma-make` prints nothing, and the README sha256 table matches `shasum -a 256` of the copied files.
3. **Nothing else changed:**
   - `git diff --stat HEAD -- src tests pyproject.toml uv.lock .github graphify-out` is empty.
   - `git status --short` lists only `docs/` and `agent-logs/` paths.
4. **CI gate:** `uv run ruff check . && uv run ruff format --check . && uv run mypy src tests examples && uv run pytest --cov=agentboard --cov-fail-under=85 -q`. Counts must equal the baseline; no test changes.
5. **Console lint:** `uv run pytest -q tests/test_ui_static_lint.py` passes, and the static total is still 361,380 B.
6. **Links:** check by hand every new relative link:
   - INDEX → `wireframes/*`
   - UI_SPEC §12 → `wireframes/MAPPING.md`
   - README ↔ MAPPING
   - MAPPING → `../../agent-logs/tasks.md`

### Risks
- **T-number collision** with the unmerged branch: avoided by using T-238.
- **Reference read as a commitment:** NOT BUILT banners, and the ADDENDUM is not changed.
- **Ownership of the source:** the Figma Make output is the user's own file; the README names the source.
- **Running the source locally:** `npm i` with no lockfile is a supply-chain risk, and the dev server binds 0.0.0.0. Both are covered by the README cautions; viewing is never done in the repo.
- **Inert analytics hooks** in `vite.config.ts`: documented in the README.
- **Graphify noise** after the next refresh: noted for the graphify-runner.
- **Dirty stamp file:** step 0 restores it.

### Plan review
- **Review 1** (plan-reviewer-t238, Opus 5.5, gstack /plan-eng-review): **CHANGES REQUIRED**, 4 items:
  1. `tasks.md` path is `agent-logs/tasks.md`.
  2. Cite the route map at UI_SPEC §2.1 and §10.4.
  3. Add step 0 to restore the stamp, and no graphify for coder/reviewer.
  4. Row 01: explain the over-count and that `publishers_24h` is not a connected-agents count.

  Extra notes: README viewing cautions, the analytics-injection note, sha256 from the copied files, the §11.3 font citation, and the sdist note. **All 4 items and all notes are addressed in v2** (row 01, §3.3 item 7, §4, §5, §6 step 0, §2).
- **Review 2:** APPROVE (Opus 5.5, /plan-eng-review); one line-number fix (63-71) applied during implementation.

### Critical files for implementation
- `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/figma-wireframes-agentboard-636ff3/docs/INDEX.md`
- `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/figma-wireframes-agentboard-636ff3/docs/UI_SPEC.md` (§2.1 at lines 64-74, §10.4 at 1648, §11.2, §11.3 at 2341, end of file for §12)
- `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/figma-wireframes-agentboard-636ff3/src/agentboard/api/schemas.py` (QueueOut :354, WorkerOut :280, QueueDetailOut :425, LatestStatusOut :508, StatusOut :328)
- `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/figma-wireframes-agentboard-636ff3/tests/test_ui_static_lint.py` (:12, :241)
- `/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard--claude-worktrees-figma-wireframes-agentboard-636ff3/be4d0ecd-c32e-4586-9d0f-3e12201afcf2/scratchpad/figma-make/` (source to copy; `vite.config.ts` lines 6, 34-35, 63-71, 156-177)

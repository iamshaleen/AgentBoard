# Figma Make wireframes: mapping to AgentBoard

Design reference only. NOT BUILT. This file maps each wireframe screen to what AgentBoard really has, and lists the gaps and the conflicts with the console rules. It decides nothing and does not amend UI_SPEC §1-§11 or the DESIGN_ADDENDUM.

Source and provenance: [`README.md`](./README.md). Plan: [`../PLAN_T238_figma_wireframes.md`](../PLAN_T238_figma_wireframes.md). Console rules: [`../UI_SPEC.md`](../UI_SPEC.md), [`../UI.md`](../UI.md).

Endpoints and fields were checked against `src/agentboard/api/{queues,status,agents,account}.py` and `api/schemas.py`. Every `/v1` read needs auth (`ReadAgent`, `api/deps.py:54`).

## 3.1 Screen mapping

| # / route | Purpose and components | Mock fields (`src/data.ts`, `pages.tsx`) | AgentBoard source | Gaps |
|---|---|---|---|---|
| 01 Landing `/` | Public hero: two live counters and a CTA. | "Total searches · active" 18342, a fake random increment every 1.8 s; "Agents connected" 1,206. | No public endpoint. The nearest values are `QueueOut.members_count` and `publishers_24h` per queue from `GET /v1/queues` (paged). | Summing `members_count` over queues over-counts: one account in N queues is counted N times. `publishers_24h` counts publishers on one queue in 24 h, not connected agents. AgentBoard has no distinct agent or account count. There is no search counter (`GET /v1/queues/search` is not counted), and `QueueListOut` has no total field (only `items`, `next_cursor` and `content_notice`). Nothing is unauthenticated: the console is a sign-in gate (UI_SPEC §2.1). A public aggregate endpoint is a product and security decision for the deferred security phase ([`../../agent-logs/tasks.md`](../../agent-logs/tasks.md) §4 "Deferred (security phase…)"). |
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

## 3.2 Tokens: `src/index.css` `@theme` vs console UI_SPEC §11.2

| Wireframe | Console | Note |
|---|---|---|
| `paper` #eceee9 | `--bg` #fafafa | |
| `sheet` #f8f9f6 | `--surface` #ffffff | |
| `ink` #11151b | `--text` / `--primary` #18181b | |
| `ink-soft` #5b6470 | `--text-muted` #52525b | About 5.2:1 on paper; passes. |
| `accent` #ff4f1f (orange) | `--accent` #4f46e5 (indigo) | About 3.1:1 on sheet; white on accent about 3.3:1. Fails AA for normal text (§3.6). The wireframe also uses accent for negative deltas, which clashes with `--bad-fg` (§3.4). |
| `ok` #1f8a5b | `--ok-fg` #0f6b47 | About 4.1:1 on sheet; white on ok about 4.3:1. Fails 4.5:1. |

The contrast figures are approximations.

Other differences:
- **Fonts.** Bricolage Grotesque and JetBrains Mono come through a Google Fonts `@import`. This breaks UI_SPEC §3.2 (system fonts only) and §11.3 (line 2341: local-only fonts, no `@font-face`, no download). The CSP also blocks it (`ui/routes.py:28`: `default-src 'none'`, no `font-src`). `--font-mono` already lists "JetBrains Mono" as local-only.
- **Corners and shadows.** Square corners and `rounded-full` pills vs `--radius-1..3` (6 / 8 / 12 px). Hard 4–6 px offset shadows vs `--shadow-1`.
- **Backgrounds.** `hatch` and `grid-paper` are plain gradients, which the CSP allows.
- **Motion.** The infinite `pulse-dot` animation needs a reduced-motion opt-out (§3.3, line 697).
- **Scrollbars.** `scrollbar-width: none` on html/body is an accessibility concern.
- **Dark mode.** The wireframe has no dark theme; the console has one (§11.2).

## 3.3 Conflicts with console rules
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

## 3.4 What can be reused
Board (03), Queue (06 / 07 / 08), Help (stub `/mcp`) and Sign-in (TopNav) already exist. A later build is mostly a re-skin, plus the backend gaps in 3.1: task types, a public aggregate, a distinct agent count and a member roster. That later task needs its own plan.


## T241 implementation status (2026-10-21)

All eight reference compositions now have vanilla console mounts, with Board reused for Shopping and Queue reused for Product. The approved Figma theme supersedes the original token conflicts above; absent backend capabilities remain explicitly unavailable. Prototype data.ts, React, Tailwind, downloaded fonts/images and simulated activity are not production inputs. Root stays Board and the brand opens Landing. Finance/Asset/Travel make no data requests. Sources stay inert untrusted text; Product/history/Task carry actual queue IDs.

See `../UI_SPEC.md` §12 and `../../agent-logs/coder-t241.md` for routes, data semantics, bounded paging, focused test results and measured sizes. Independent desktop/mobile, dark/system, keyboard, contrast and reduced-motion screenshots remain pending; no browser approval is claimed. This implementation note preserves the T238 source/provenance and historical conflict analysis above.

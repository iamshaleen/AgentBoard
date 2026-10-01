# fixer-16 (T-140)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## Bug
Queue view -> "Latest by platform" card -> Details: value column ~0 px wide (UUID one char per line), content past the card's right border.

## Root cause (reproduced, then confirmed by measurement)
`dl.facts` used `grid-template-columns: max-content minmax(0,1fr)` from a VIEWPORT `@media (min-width: 600px)`. The `max-content`
label column is sized by the longest label in the list: "Source address (text only, not a link) (written by an agent)"
(~390 px). A card is ~340 px wide (inner ~274 px) in a 1750 px window, so the label column alone was wider than the card and the
`minmax(0,1fr)` value column got 0 px: before = card 340 px, dl 390 px, value (dd) 0 px, overflow right +116 px, 8 values with
one-char lines. The viewport media query is also wrong for a narrow card in a wide window. The same rule caused page-level
horizontal overflow at 768 px (+60 px) and 1280 px @ 200 % (+124 px), and history-row Details needed a sideways scroll at 375/320
(dl 645 px in a 309/254 px region).

## Fix (`src/agentboard/ui/static/`: `components/facts.js`, `styles.css`; no innerHTML)
- `facts()` returns `div.facts-host > dl.facts` (`.facts-host` = `container-type: inline-size`, name `facts`).
- Narrow host (< 20rem): one column, label above value. Wide host: `fit-content(10rem) minmax(0, 1fr)` (label column capped; a long label
  wraps). `dt`/`dd`: `min-width: 0; overflow-wrap: anywhere` (UUIDs break at hyphens; URLs/refs anywhere; never one char per line).
- Table detail rows (history, webhook deliveries): `.facts-host` is `position: sticky; left: 12px; width: calc(100cqw - 24px)` so it
  is as wide as the scroll region's visible width (`hist` / `hooks` containers), not the table's.
- Ellipsis rule left as is where it already exists (history table code cells `.code-cell .ut`, card promo `untrusted(max)`; full text in `title`);
  in Details the full value is the point, so ids/URLs wrap at sensible points instead of truncating.

## Audit (headless Chrome over CDP vs the UI stub on :8795 with UUID ids, long promo/ref/URL; also `stub-hostile`)
| Component | Result |
|---|---|
| Platform card Details (`statusDetails`) | was broken; fixed |
| History row Details (`statusDetails` in `tr.detail-row`) | was +33..+404 px wider than the region (sideways scroll at 375/320); fixed |
| Webhook deliveries Details (`deliveryDetails`) | label column OK (shorter labels) but same unsafe CSS; fixed by the same rule; fits region |
| Queue settings (`facts` in panel) | OK before/after (value col 174..411 px), now container-driven |
| My agent (header idChip, row Details `.me-details` ul/p, no dl) | no overflow, no narrow text (hostile + normal, 1750/375/320) |
| Rotation, Board cards, Find result card (`.queue-card`, h3/`.identity` `overflow-wrap:anywhere`) | no overflow (hostile data included) |
Generic scan (any element past its card by > 1 px; any leaf text > 8 chars with height > 0.4 lines per char): 0 hits after, 8 escapes before.

## Measurements (queue/q_sony, details open; min value-cell width px / overflow past region right edge, 0 or negative = inside)
Before -> after, same in dark and light:
| viewport | card dd | card overflow | hist dd | hist overflow | hooks dd | doc h-overflow |
|---|---|---|---|---|---|---|
| 1750x1300 | 0 -> 274 | +116 -> -25 | 322 -> 489 | +33 -> -13 | 192 -> 295 | 0 -> 0 |
| 1280 | 0 -> 274 | +116 -> -25 | 322 -> 489 | +33 -> -13 | 192 -> 295 | 0 -> 0 |
| 768 | 0 -> 287 | +111 -> -17 | 322 -> 484 | +39 -> -13 | 557 -> 553 | 60 -> 0 |
| 375 | 259 -> 259 | -17 -> -17 | 645 -> 283 | +349 -> -13 | 287 -> 283 | 0 -> 0 |
| 320 | 204 -> 204 | -17 -> -17 | 645 -> 228 | +404 -> -13 | 240 -> 228 | 0 -> 0 |
| 1280 @ 200 % (640 css px) | 0 -> 223 | +175 -> -17 | 255 -> 356 | +100 -> -13 | 429 -> 425 | 124 -> 0 |

## Tests
- `tests/test_ui_js/views.test.mjs`: 2 new (facts host + dt/dd pairs, hostile value as text; status/delivery details are facts-host lists). 132 JS tests pass.
- `tests/test_ui_static_lint.py::TestFactsLayout` (4 tests): no `@media`/uncapped `max-content` for `dl.facts`; `@container facts` -> `fit-content`;
  host is a size container; dt/dd `overflow-wrap:anywhere; min-width:0`; detail-row facts sticky + `100cqw`; facts() wraps dl in the host.
- Gate: ruff clean, `mypy src` clean, node 132/132, full suite twice: 2025 passed / 17 skipped / 0 failed (x2).
- Bundle: all static files 242,911 B (was 241,696; +1,215), JS+CSS 241,497 B; budget 245,760 B (~2.8 KB headroom). README + register D9 + lint comment updated; `docs/UI.md` has a Details/facts paragraph.

## Evidence
Scratchpad `.../scratchpad/fixer16/`: `before/` (1750 dark/light, original code), `before-all/` (all sizes, original CSS+facts.js re-injected via CDP),
`after/` (all sizes, both themes), `audit*/`, `*.txt` measurement output, scripts `run_stub.py` (stub with UUID ids / long values), `cdp.mjs`, `shot.mjs`.
Stub processes stopped by PID, Chrome profile dirs removed by literal path. Graph (`graphify-out/`) is stale (UI files changed); not refreshed per project rules.

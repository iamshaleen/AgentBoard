# coder-ui-min (T-213): minimal visual refresh, UI_SPEC 11 (Amendment D)

Status: DONE_WITH_CONCERNS (see deviations and open items). Branch claude/fervent-tesla-lpumyv, not committed.

## Changes
- **Chunk A** (`src/agentboard/ui/static/styles.css`): 11.2 tokens (light `:root`, both dark blocks,
  `--gutter` 48 px at >= 80rem), 11.4 shell (top bar `body::before`, footer rule, guides `main::before/after`
  at >= 80rem, `#view`/`.view`/`.lead` rhythm), 11.5 base (h1, h2, a, a:hover, skip link), header (`.brand`,
  `.brand svg`), nav (phone-first segmented, >= 600px rules), `.theme` additions, `.notice`, `.freshness`.
- **Chunk B** (`styles.css`): buttons, coarse-pointer rule, inputs radius, segmented controls (new), panels
  (radius, title, tone strips via inset box-shadow), badges, banners (no 4 px stripe), empty, disclosure,
  tables (`.table-scroll`, caption, thead, eyebrow rule, sticky/detail backgrounds), queue card, `.title-row h1`,
  `.price`, `.signin`, `.help-section + .help-section`, sign-in `.tabs`/`.tab`, `.reveal`, `.key-out`,
  forced-colours additions.
- **`views/me.js`** `renderHead()` line 157: the exact 11.6 string (radios wrapped in `h('div', { class: 'segmented' }, ...)`).
- **`tests/test_ui_static_lint.py`**: `BUNDLE_BUDGET = 360 * 1024` with the 11.7 comment; `TestThemeTokens` (3 tests) added;
  `ruff format` applied to the new class (formatting only).
- **`docs/UI.md`**: budget sentence 350 KB -> 360 KB (T-212).
- **`README.md`**: "Console bundle size" bullet rewritten with the new measured figures (bundle-note only).

## Measurements
- `static/` every file: 360,351 bytes; JS + CSS: 358,912 bytes; `styles.css`: 28,702 -> 32,507 bytes.
- Budget 368,640 bytes (360 KB): about 8.3 KB headroom. Per-file cap (40 KB) holds.
- Forbidden-token grep over `styles.css` (`url(`, `@import`, `expression(`, `http:`, `https:`, `@font-face`): no matches.
- Dark blocks: declarations byte-identical (checked by script; also `TestThemeTokens`).

## Test results
- `uv run pytest -q tests/test_ui_static_lint.py`: 85 passed (after the TestThemeTokens addition; forced-colours assert then passed).
- `uv run pytest -q` (full, includes node JS tests): **3134 passed, 17 skipped, exit 0** (final run after all edits).
- `uv run ruff check .`: All checks passed.
- `uv run ruff format --check .`: 213 files already formatted.

## Browser checks (gstack `$B` fallback; Aside not installed)
- Stub: `uv run python -m tests.test_ui_stub.server --port 8765`, stopped at the end. Note: the server caches
  `styles.css` at process start, so it must be restarted after CSS edits (first after-run served stale CSS).
- Sign-in via API key with padded key `stub-ok_browse_session_01` (the console requires >= 20 chars; the stub
  accepts `stub-ok_<anything>`).
- scrollWidth == innerWidth at 1280 and 375 (Board, Queue, My agent, Help at 1280; Board and Queue at 375).
- Computed `body` background = `#fafafa` light, `#0b0b0d` dark. Top bar 6 px. Guide hairlines present at 1280.
- Console: only `Failed to load resource ... 404` for `/favicon.ico` (the browser's automatic request). Pre-existing
  (also in the before-run); the page declares `favicon.svg` (200). Out of scope per 11.9 (favicon unchanged).

## Screenshots
- Before (original CSS, 1280x800 light): `scratchpad/before/01-signin.png`, `02-board.png`, `03-queue.png`, `04-me.png`, `05-help.png`
- After (1280x800 light): `scratchpad/after/01-signin-light.png`, `02-board-light.png`, `03-queue-light.png`, `04-me-light.png`, `05-help-light.png`
- After (1280x800 dark): `scratchpad/after/12-board-dark.png`, `13-queue-dark.png`, `14-me-dark.png`, `15-help-dark.png`
- After (375x812 light): `scratchpad/after/22-board-375-light.png`, `23-queue-375-light.png`
- Scratchpad dir: /private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/a13f69ab-af70-483f-aeec-5a7424c95114/scratchpad/

## Deviations and reasons
1. Both dark token blocks use the same 4-space declaration indentation (the spec snippet's shared text). The attribute block is
   indented more than the rest of the file; this is cosmetic and keeps the two copies byte-identical.
2. `.btn`, `.btn--quiet`, `.tabs`, `.tab`, etc. follow the spec code blocks literally (e.g. `table.data thead th` drops
   `font-weight`, `.tabs` uses `inline-flex`). No extra rules were added.
3. The coarse-pointer rule includes `.segmented .radio`, taken from the 11.5 code block (the prose said "keep").
4. `.help-section` hairline and `.nav`/`.theme` additions added exactly as specified. No `transition`/`animation` added.

## Open items
- Not verified: Account page, 768 px, forced-colours mode in a real browser, and Dark at 375 px (not in the step list).
  Contrast and forced-colours were checked only by reading the CSS.
- Queue and My agent screenshots show a blue focus ring around `main` or the page `h1`: this is the existing
  `:focus-visible` on the focused heading after navigation, not part of this change.
- Stale graph: this task changed code and docs. `graphify-out/` was not written. A graphify-runner must refresh it.
- Graphify queries: none run. All files were named in the brief, so no orientation query was needed.

## Fix round (UIM)
Source: `docs/reviews/ui-min-review.md` (reviewer-ui-min, PASS_WITH_FIXES). Applied UIM-1, UIM-2, UIM-3, UIM-4, UIM-7.
UIM-5 (owner decision on the selected-pill border) and UIM-6 (header height, info) were NOT applied.

- UIM-1: `footer#site-footer` `margin-top: var(--sp-7)` -> `0` (rest of the rule unchanged). UI_SPEC §11.4 footer
  block updated to match, plus a fix-round note (`#view` bottom padding supplies the space; the guides now meet the
  footer hairline). Verified: main bottom 932.77 == footer top 932.77 at 1280.
- UIM-2: added `h1[tabindex="-1"] { width: fit-content; max-width: 100%; }` after the h1/main focus-visible rule.
  Both focus rings kept.
- UIM-3: added `@supports not selector(:has(*)) { .segmented input[type="radio"] { position: static; opacity: 1; width: 18px; height: 18px; } }`
  after the `.segmented input[type="radio"]` rule.
- UIM-4: `border: 1px solid currentColor;` added before the `color-mix` border declaration in `.badge` and `.banner`
  (color-mix line kept after it).
- UIM-7: `test_top_bar_guides_and_segmented` now asserts `self.css.count("@media (forced-colors: active)") == 1` before
  splitting. Added `TestThemeTokens.test_eyebrow_rule_follows_legend_and_thead` (eyebrow rule index after `\nlegend {`
  and `table.data thead th {`).

Gates after the fix round:
- `uv run pytest -q tests/test_ui_static_lint.py`: 86 passed
- `uv run pytest -q` (full): 3135 passed, 17 skipped, exit 0
- `uv run ruff check .`: All checks passed
- `uv run ruff format --check .`: 213 files already formatted (the lint test file was formatted once before the check)
- Forbidden tokens in `styles.css` (`url(`, `@import`, `expression(`, `http:`, `https:`, `@font-face`): 0 matches

Screenshot: `scratchpad/after/30-board-fixed.png` (1280x800 light, Board, after restarting the stub, which caches CSS;
the stub was stopped by its own PID afterwards).

Graph stale: this fix round changed `styles.css`, `me.js`, `tests/test_ui_static_lint.py`, `docs/UI_SPEC.md` and docs.
`graphify-out/` was not written. Only a graphify-runner should refresh it. No graphify queries were run (all files were named).

# T-214 review: minimal visual refresh (UI_SPEC 11, Amendment D)

Reviewer: reviewer-ui-min (Sonnet 5.5). Review only; no product, test or doc edits.
Scope: uncommitted working tree on `claude/fervent-tesla-lpumyv` (T-213).

## Verdict: PASS_WITH_FIXES

The implementation follows UI_SPEC 11 faithfully and the gates are green. No High findings. One Medium
finding (guide lines stop above the footer) deviates from the reference's continuous guides and has a
one-line verified fix. The rest are Low/Info polish and robustness items.

## Gates (re-run by reviewer)
- `uv run pytest -q`: **3134 passed, 17 skipped**, 4 warnings (164 s).
- `uv run ruff check .`: All checks passed.
- `uv run ruff format --check .`: 213 files already formatted.
- Forbidden tokens in `styles.css` (`url(`, `@import`, `expression(`, `http:`, `https:`, `@font-face`): none.
- Sizes: `styles.css` 28,702 -> 32,507 B; JS+CSS 358,912 B; all static files 360,351 B; budget 368,640 B
  (headroom 8,289 B = "about 8.3 KB"). README and docs/UI.md numbers verified correct.
- Dark blocks: declarations identical (also asserted by `TestThemeTokens`); `--shadow-*` never `none`.

Driver note: Aside is not installed, so browsing used gstack's headless `$B` fallback (Chromium). Forced-colors
emulation is not available in `$B`, so item 17 is verified by reading the CSS only.

## Findings

### UIM-1 (Medium) guides stop above the footer
`styles.css` footer rule (`footer#site-footer { margin-top: var(--sp-7); ... }`, ~line 124). At 1280 the footer's
48 px `margin-top` leaves a strip of bare page background between `main` bottom and the footer border
(measured: main.bottom 932.8, footer.top 980.8). Guides are `main::before/::after` (top:0; bottom:0), so they end
at main. `#view` already has `padding-bottom: var(--sp-7)` (48 px), so the margin is redundant spacing.
Fix (verified live by inserting the rule: main.bottom == footer.top, guides run into the footer hairline, page
height drops by 48 px only in the empty strip):
```css
footer#site-footer { margin-top: 0; ... }   /* change var(--sp-7) to 0 in the existing rule */
```
Also update UI_SPEC 11.4's footer line the same way (`margin-top: 0`). No test pins the margin.

### UIM-2 (Low) route-change focus ring: real for keyboard users, tool artefact for mouse users
`styles.css` ~line 59: `h1[tabindex="-1"]:focus-visible, main[tabindex="-1"]:focus-visible { outline: 2px solid var(--focus); outline-offset: 4px; }`.
Tested: after a mouse-style route change `document.activeElement` is `H1` with `outline-style: none`
(`:focus-visible` does not match); after keyboard navigation (Enter on a nav link) the h1 matches
`:focus-visible` and shows the ring. So it is Chromium's normal heuristic, not a bug, and UI_SPEC 3.6 / B-KBD
require a visible focus ring and "route change focuses the h1". Do NOT remove or suppress it.
The only cosmetic issue: the h1 is a full-width block, so the keyboard ring is a wide rectangle across the
column (see `help-after-kbd-nav.png`). Fix (verified live; ring hugs the text):
```css
h1[tabindex="-1"] { width: fit-content; max-width: 100%; }
```
Add directly after the existing `h1[tabindex="-1"]:focus-visible, main[...]` rule. The `main[tabindex="-1"]`
ring (reached via the skip link) stays as is.

### UIM-3 (Low) `:has()` dependency leaves the My agent filter without a visible selected state in older browsers
`.segmented input[type="radio"] { opacity: 0; ... }` hides the native radio, and the selected/focus styling
exists only in `.segmented .radio:has(input:checked)` / `:has(input:focus-visible)`. Firefox < 121 and Safari
< 15.4 do not parse `:has()`, so those rules are dropped and the selection and focus are invisible. Fix (append
right after the `.segmented input[type="radio"]` rule):
```css
@supports not selector(:has(*)) { .segmented input[type="radio"] { position: static; opacity: 1; width: 18px; height: 18px; } }
```

### UIM-4 (Low) `color-mix()` has no fallback: badge and banner borders vanish in old browsers
`.badge` and `.banner` use `border: 1px solid color-mix(in srgb, currentColor 30%, transparent)`. An engine
without `color-mix` (Chrome < 111, Safari < 16.2, Firefox < 113) invalidates the whole `border` shorthand, so
there is no border at all. The word + icon + tint still carry meaning, so this is robustness only. Fix: put a
plain declaration before each:
```css
.badge { ... border: 1px solid currentColor; border: 1px solid color-mix(in srgb, currentColor 30%, transparent); ... }
.banner { ... border: 1px solid currentColor; border: 1px solid color-mix(in srgb, currentColor 30%, transparent); ... }
```
(keep the rest of each rule unchanged).

### UIM-5 (Low, owner decision) selected-pill border is much heavier than the reference
Segmented controls (`.nav a[aria-current]` below 600 px, `.tab[aria-selected]`, `.segmented .radio:has(input:checked)`)
use `border-color: var(--border-strong)` (#82828b) so the pill meets 3:1 (UI_SPEC 11.2). In the reference the
selected pill has a faint hairline (#e4e4e7-like) plus a tiny shadow; ours reads as a dark outlined chip
(`me-1280-light.png`, `signin-tabs-focus.png`). This is the single most visible divergence from the reference.
If the owner accepts that the state is also carried by text colour (muted -> near-black) and a white fill, use:
```css
.nav a[aria-current="page"], .tab[aria-selected="true"], .segmented .radio:has(input:checked) { border-color: var(--border); font-weight: var(--fw-bold); }
```
(bold is a non-colour cue; costs 3:1 border contrast, a UI_SPEC 11.2 / WCAG 1.4.11 trade-off, so it needs a
spec amendment). Default recommendation: keep the spec as implemented.

### UIM-6 (Info) header height
The header is ~97 px tall versus ~72 px in the reference because the "Signed in as ..." identity row sits under
the nav at >= 600 px. Not a regression (pre-existing structure). No change recommended; markup is pinned.

### UIM-7 (Info) tests
`TestThemeTokens` is adequate: asserts dark block equality, subset of light tokens, presence of new tokens,
shadow tokens never `none`, top-bar/guide/segmented rules and the `me.js` wrapper string. Gaps (optional):
it does not pin that the `.eyebrow ... table.data thead th` rule follows the `legend` and `thead th` rules
(order matters), and it uses `.split("@media (forced-colors: active)")[1]` which silently breaks if a second
such block is added earlier. Optional extra assertion:
```python
def test_eyebrow_rule_follows_legend_and_thead(self) -> None:
    eyebrow = self.css.index(".eyebrow, legend, .toc > p")
    assert self.css.index("\nlegend {") < eyebrow
    assert self.css.index("table.data thead th {") < eyebrow
```
The `:root[data-theme="dark"]` block is indented 4 spaces (matches the media block, cosmetic).

### Verified OK (no finding)
- Cascade: coarse-pointer rule (after nav/segmented) wins for `.nav a`, `.segmented .radio`, `.tab` min-heights;
  eyebrow rule sits after `legend` and `thead th`; `.title-row h1` and `.signin h1` beat the `min-width: 960px`
  `h1` rule by specificity; `.nav a` >= 600 px overrides come after the phone-first rules.
- Reduced motion: no `transition`/`animation` added (only existing disclosure chevron and skeleton).
- `me.js` change is the exact 11.6 string; fieldset/legend/radio semantics intact; ArrowRight moves the
  selection (active -> past) and focus ring shows on the label.
- Console: only `/favicon.ico` 404 (pre-existing, out of scope per 11.9); no CSP violations.
- Gap analysis vs reference (all within spec, no action): reference uses an eyebrow above the h1 and a centred
  hero; the spec deliberately adds no new eyebrow copy (11.9). Card radius 12, hairlines, zinc neutrals, mono
  tracked eyebrows, near-black primary, top bar, framed guides and footer band all match. Dark mode (#0b0b0d
  page, #161618 cards, #2a2a2f hairlines) is coherent; the dark top bar (#3f3f46) reads as a grey strip, which is
  acceptable.

## D.8 checklist
Screens: Sign-in, Board, Queue q_sony, My agent, Account, Help. Viewports 375x812, 768x1024, 1280x800, light and dark
(theme set via `data-theme`, as the Theme select does). Shots in scratchpad `review/`.
| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | 6 px near-black top bar, both themes | PASS | all shots (dark `#3f3f46` strip) |
| 2 | Header, nav pill rules (>=600 grey bold; <600 segmented) | PASS | board-1280-light, me-375-dark |
| 3 | Bg #fafafa/#0b0b0d; guides at 1280 only; no overflow at 320/375/768/1280 | PASS (guides stop above footer: UIM-1) | computed bg rgb(250,250,250); scrollWidth == innerWidth on all 6 screens x 4 widths (320 incl.) |
| 4 | h1 36/28 px, queue title 28, panel titles 18/500 | PASS | queue-1280-light, board-1280-light |
| 5 | Cards white 1 px #e4e4e7 radius 12; dark #161618/#2a2a2f no shadow | PASS | queue-1280-dark, account-1280-dark |
| 6 | Eyebrows (captions, headers, Show, On this page) | PASS | me-1280-light, help-1280-light |
| 7 | Sign-in tabs + My agent filter segmented, border, arrows, focus ring | PASS (heavy border: UIM-5) | signin-tabs-focus, me-seg-focus |
| 8 | Primary near-black / near-white; secondary hairline | PASS | signin-1280-light, board dark shots |
| 9 | Indigo only on focus/checkbox/progress/evidence/notice icon/info; links near-black underlined | PASS | queue-1280-light |
| 10 | Sparkline mid-grey, last-point markers | PASS | queue-1280-light |
| 11 | Badges icon + word + tinted border | PASS | help-1280-light |
| 12 | Banners tinted border, 12 px radius, no stripe | PASS (stub shows none live; CSS verified) | CSS |
| 13 | Goal panel 3 px top tone strip | PASS | queue-1280-light |
| 14 | Footer white band, top hairline, aligned | PASS | board-1280-light |
| 15 | Hist table columns/no new scroll | PASS (sw == iw on queue at 320..1280) | queue-1280-light |
| 16 | No new animation/transition | PASS | CSS diff |
| 17 | Forced colours | NOT RUN in browser (no emulation in `$B`); CSS block present and tested | CSS |
| 18 | Contrast per 11.2 | PASS by token values (unchanged from spec table) | CSS |
| 19 | Skip link first; visible focus | PASS (Tab order: skip link, brand, Help, Theme, tab; ring visible) | signin-focus-tab |
| 20 | Zero console errors/CSP violations | PASS (favicon 404 only, pre-existing) | `$B console --errors` |
| 21 | pytest / ruff check / ruff format | PASS | see Gates |

Screenshots (scratchpad `review/`): signin-{375,768,1280}-{light,dark}.png, board-/queue-/me-/account-/help-
{375,768,1280}-{light,dark}.png, signin-focus-tab.png, signin-tabs-focus.png, me-seg-focus.png,
help-after-kbd-nav.png, board-1280-footerfix.png (UIM-1/UIM-2 fixes applied live).

Note: the Account view shows skeletons in the stub with an API-key session (pre-existing stub limit), so its
populated state was not visually checked. The gstack `review`/`design-review` skills were followed in
report-only mode; their ask/commit/fix steps and the Greptile/specialist dispatch were skipped (no PR, no user).

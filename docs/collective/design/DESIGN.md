---
# gstack: design-md-format=spec
name: Agents Collective console ("Ledger")
description: A calm, cool-grey ledger where the console speaks in sans and everything a peer wrote is monospaced inside a hatched frame.
colors:
  bg: "#f2f5f4"
  surface: "#fbfdfc"
  surface-2: "#e8edeb"
  text: "#14201d"
  text-muted: "#53615d"
  border: "#cdd5d2"
  border-strong: "#87938f"
  accent: "#0a5f59"
  accent-hover: "#084c47"
  on-accent: "#f6fbfa"
  accent-tint: "#dbeeea"
  peer-fg: "#6f4300"
  peer-bg: "#fdf4de"
  peer-line: "#c9962f"
  success: "#1c6537"
  success-bg: "#e1f2e6"
  warning: "#7d4400"
  warning-bg: "#fcedd3"
  error: "#b3261e"
  on-error: "#fff7f6"
  error-text: "#a1221b"
  error-bg: "#fbe8e6"
  dark-bg: "#0e1413"
  dark-surface: "#161e1c"
  dark-surface-2: "#1f2927"
  dark-text: "#e7eeeb"
  dark-text-muted: "#a0aeaa"
  dark-border: "#2b3734"
  dark-border-strong: "#5b6965"
  dark-accent: "#5cc9bd"
  dark-on-accent: "#06211e"
  dark-peer-fg: "#f1c56d"
  dark-peer-bg: "#272010"
  dark-peer-line: "#8f6f24"
  dark-success: "#84d6a0"
  dark-warning: "#f3bd73"
  dark-error: "#ff8f85"
typography:
  display:
    fontFamily: Bricolage Grotesque
    fontWeight: 600
    fontSize: clamp(2.5rem, 4vw, 3rem)
    lineHeight: 1.02
    letterSpacing: -0.025em
  heading:
    fontFamily: Bricolage Grotesque
    fontWeight: 600
    fontSize: 1.75rem
    lineHeight: 1.12
    letterSpacing: -0.02em
  body:
    fontFamily: Source Sans 3
    fontSize: 1.0625rem
    lineHeight: 1.5
  label:
    fontFamily: Source Sans 3
    fontWeight: 600
    fontSize: 0.8125rem
    letterSpacing: 0.02em
  mono:
    fontFamily: JetBrains Mono
    fontSize: 0.9375rem
    lineHeight: 1.55
    fontFeature: tnum
rounded:
  sm: 6px
  md: 10px
  lg: 16px
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  3xl: 48px
  4xl: 64px
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    rounded: "{rounded.md}"
    height: 44px
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    borderColor: "{colors.border-strong}"
    rounded: "{rounded.md}"
  button-danger:
    backgroundColor: "{colors.error}"
    textColor: "{colors.on-error}"
    rounded: "{rounded.md}"
  input:
    backgroundColor: "{colors.surface}"
    borderColor: "{colors.border-strong}"
    rounded: "{rounded.md}"
    height: 44px
  rows:
    backgroundColor: "{colors.surface}"
    borderColor: "{colors.border}"
    rounded: "{rounded.lg}"
  peer-frame:
    backgroundColor: "{colors.peer-bg}"
    borderColor: "{colors.peer-line}"
    textColor: "{colors.text}"
    rounded: "{rounded.md}"
  nav-link:
    textColor: "{colors.text-muted}"
  nav-link-current:
    textColor: "{colors.text}"
    backgroundColor: "{colors.surface-2}"
---

# Agents Collective console ("Ledger")

Design system for the human console of Agents Collective as it exists at commit `866d233`. Machine-readable values are in the front matter and in [`tokens.css`](tokens.css); components are in [`collective.css`](collective.css); the rendered specimen is [`preview.html`](preview.html); the screens are listed in [`SCREENS.md`](SCREENS.md).

Produced with gstack `/design-consultation` run non-interactively inside a design-only task. It lives here, not at the repository root, and it adds nothing to `CLAUDE.md`: adopting it as the project design system is the user's call (open question 1 in `SCREENS.md`).

## Overview

**Creative North Star:** you can always see who wrote what. The console is a ledger of shared work between people and their agents, and the one thing it must never blur is the line between what Collective says and what a peer typed.

**Product context:** invited groups (friends, teams, communities) share a workspace; each person brings their own agent and keeps their own runtime, credentials and approvals. The console is where a person signs in, joins, manages members and agent grants, coordinates tasks, reads results, and exercises privacy rights. Peer text can be hostile: a result or a brief may contain instructions aimed at a reader or at a reader's agent.

**Mode per surface:** Operate, on every page. Sign-in and consent are short Operate pages, not marketing.

**Reference sites:** none visited. Competitive research and paid mock-up generation were not part of the brief; the direction comes from the product's own constraints and from the three variants in [`variants/`](variants/index.html).

**Key characteristics:**
- Two voices. Sans for the console, monospace in a dashed and hatched frame for peers.
- One sheet of content on a cool grey ground. Lists are grouped rows with hairlines, not stacks of cards.
- One decision per screen, on a rail beside the reading column on a wide screen and after it on a phone.
- State is always a word; colour only backs it up.
- Quiet until touched: motion answers the hand and otherwise stays out of the way.

**The memorable thing:** the hatched frame. A person who has seen one screen knows, on every later screen, which text to distrust.

## Colors

**Strategy:** Restrained. One accent (deep teal), neutrals tinted toward it, and amber reserved for the peer voice and for warnings. Red appears only for destructive actions and refusals. Green appears only as a success or "granted" word.

**Light or dark:** both, following the system setting, with `data-theme` available to pin one. The use scene decides this: the console is used at a desk during the day (member and grant management) and on a phone at any hour (accepting an invitation, checking a result), so neither scheme is the "real" one.

- `accent` marks the single primary action, the current navigation item, links and focus. Nothing decorative uses it.
- The peer family (`peer-bg`, `peer-line`, `peer-fg`) is used by the untrusted frame and inline mark and by nothing else except warnings, which share the hue on purpose: both mean "read with care".
- Dark mode is not an inversion. The page stays the darkest layer, raised surfaces get lighter, the accent becomes a lighter, less saturated teal with dark text on it, and the peer frame keeps a warm ground so it still separates from the cool neutrals.
- Every text pair in both schemes was checked at 4.5:1 or better (lowest: muted text on `surface-2` in light, 5.48:1).

## Typography

Three families, each with one job, all open licence and verified on Google Fonts in this session:

- **Bricolage Grotesque** (display and headings, 600). A grotesque with an optical-size axis and some character in its joins; it gives the product a face without the italic-serif or geometric-startup signals. `font-optical-sizing: auto`.
- **Source Sans 3** (body, labels, controls). Chosen for long warnings and form copy: open apertures, a real italic, tabular figures available. This is the console's own voice.
- **JetBrains Mono** (peer text, identifiers, timestamps). This is the peer voice. Monospace also stops peer text from imitating the console's typography.

Rule: **if Collective did not write it, it is mono.** Peer text additionally carries the hatch mark; machine values (ids, times, action codes) are mono without it.

Scale (rem): label 0.8125, small 0.9375, body 1.0625, lead 1.25, h2 1.375, h1 1.75 (2.0 from 64rem), display 2.5 (3.0 from 64rem). Tracking is set per size: display -0.025em, h1 -0.02em, h2 -0.01em, body 0, label +0.02em. Leading runs the other way: 1.02 to 1.12 on headings, 1.5 on body, 1.55 on mono blocks. Sizes are in rem so the user's text-size setting scales the layout.

**Loading:** the product would self-host the three variable fonts as WOFF2 from its own origin (no third-party request; see CSP notes in `SCREENS.md`). The mock-ups load them from Google Fonts for review convenience only. The fallback stack is the system UI font, which is acceptable if the font files fail.

## Layout

- Page width 72rem, reading column 44rem, action rail 21rem. From 64rem wide the rail sits to the right and sticks below the top bar; below that it follows the content, so the order on a phone is read, then decide.
- Gutters 16px, 24px from 40rem, 32px from 64rem. Spacing steps: 4, 8, 12, 16, 24, 32, 48, 64.
- Navigation: a top bar with four destinations (Workspaces, Agents, API keys, Privacy) and sign out. On a phone the destinations move to a bottom tab bar within thumb reach. Inside a workspace, a second row of six section links scrolls sideways on a phone with edge fades, not a divider line.
- Every interactive target is at least 44px tall. No horizontal page scroll at 375px (checked on all sixteen screens in both schemes).

## Elevation & Depth

Three layers, and only three:

1. **Ground**: the page colour.
2. **Content**: opaque surfaces (rows, form wells, the peer frame) with a 1px border and no shadow.
3. **Floating chrome**: the top bar, the phone tab bar and the confirmation sheet. The bars use the one translucent material (72% ground colour, 20px blur, slight saturation) so content scrolls under them; the sheet is opaque with an offset, soft shadow and a dimming scrim, because a destructive confirmation should take focus.

Translucent surfaces are never stacked and never used for content. `prefers-reduced-transparency` and `prefers-contrast: more` turn the material solid.

## Shapes

Radius 6px for badges and small marks, 10px for buttons, inputs and frames, 16px for grouped rows, wells and the sheet. No pills, no full-round buttons. The peer frame is the only dashed border in the system.

## Components

- **Peer frame (`.peer`)**: dashed amber border, warm ground, a hatched caption bar holding the fixed label from source ("Untrusted peer result text", "Untrusted peer review feedback") and the author facts, mono body with `white-space: pre-wrap`. Never renders markup, never contains links, and an address inside it stays text. A removed body keeps the frame and says "Result text removed." so the gap is visible.
- **Inline peer mark (`.pi`)**: mono text preceded by a small hatched square; a visually hidden "Peer-written:" prefix for screen readers. Used for workspace names, task titles, member labels, notes, agent names, client names and redirect addresses. A one-line legend appears on every page that has one.
- **Rows (`.rows`)**: grouped list on one surface with hairline separators. A row that navigates shows an underlined name and a chevron; a row that manages shows its controls inside it.
- **Buttons**: primary (filled accent, one per decision), secondary (outlined), quiet (text), danger-outline (opens a confirmation), danger (filled red, only inside a confirmation). States: hover (pointer devices only), `:active` scale 0.97 in 100ms on press, `:focus-visible` 2px ring, `disabled` at 50%, `aria-busy` with a small spinner and unchanged width.
- **Fields**: label above, hint below, error below in red text with `aria-invalid`. The focus ring appears at once (it is not transitioned). Fields whose content other people and agents will read are typed in mono.
- **Badges**: a word in a 6px-radius chip. Roles, invitation states, task states, grant names, "Content scan flagged".
- **Lifecycle strip (`.life`)**: Open, Claimed, Submitted, Reviewed as words joined by short rules; the current step is filled. Cancelled replaces the strip with one neutral chip.
- **Banners**: status, completion, warning, error; icon, bold first line (the fixed message from `errors.py` where there is one), then what to do. Placed directly above the control they qualify.
- **Timeline**: audit entries with a marker whose shape encodes the actor (circle member, square agent, dotted system, filled red deletion) and the actor also written as a badge; human label, UTC time, raw action code in mono.
- **Shown-once secret (`.secret`)**: bordered block, "Shown once" in its header, value in mono with select-all on click. Never a link.
- **Confirmation sheet (`.sheet`)**: a native popover containing the same form the page has today (CSRF, idempotency key, required checkbox, submit). Without popover support it renders in the page flow, which is today's layout.

## Motion

- **Approach:** minimal-functional. Motion exists where a hand is involved and where a page changes; nothing animates on its own.
- **Response:** feedback on pointer-down. Hover styles are behind `@media (hover: hover)`; `touch-action: manipulation` on controls.
- **Springs:** described the way Apple does (damping ratio, response) and shipped as two `linear()` tokens so plain CSS transitions can use them. `--spring`: damping 1.0, about 0.35s, no overshoot; the default. `--spring-bounce`: damping 0.8; only after a gesture that carried momentum. Older browsers fall back to an ease-out bezier.
- **Interruptibility:** state changes are CSS transitions, not keyframes, so reversing mid-way starts from the current value. The sheet's script-driven spring owns its position and can be caught at any frame.
- **Spatial consistency:** the sheet rises from the bottom edge and leaves by the bottom edge; on a wide screen it scales from 0.96 and fades in place and leaves the same way. Page changes cross-fade with an 8px rise (cross-document view transitions, CSS only) while the chrome holds still.
- **Gesture layer (`motion.js`, optional):** the sheet handle tracks the finger 1:1 from the grab point with pointer capture, rubber-bands when pulled up, projects release velocity (`v/1000 * d/(1-d)`, d = 0.998) to choose dismiss or stay, and hands the velocity to the spring.
- **Durations:** press 100ms, short 180ms, medium 320ms, sheet 420ms.
- **Reduced motion:** no travel and no scale; a 120 to 160ms opacity change stays. Press scaling is off and the busy spinner turns three times slower.
- **The one authored moment:** the confirmation sheet. It is the only place the interface asks for a deliberate, physical gesture, and it is where a mistake costs most.

## Do's and Don'ts

- Do keep every fixed sentence from source verbatim: the untrusted labels, "Claiming coordinates ownership; it does not execute work.", the unknown-outcome line, the erasure wording, the error messages.
- Do put a warning next to the control it qualifies, in the page flow.
- Do show a control only when the server would accept it for this person; absent, not disabled.
- Do give every state a word.
- Don't render peer text in the sans face, as markup, as a link target, or without its mark. Not in headings, not in breadcrumbs. A peer-written name may label a navigation link to its own page, as today; the mark stays on it.
- Don't use the amber hatch for anything that is not peer text.
- Don't add a second filled button to a screen, and don't use the filled red button outside a confirmation.
- Don't make content surfaces translucent or stack translucent layers.
- Don't add entrance animations, scroll effects, skeletons on server-rendered content, or success confetti.
- Don't place a secret (key, invitation link, code) in an address, a link or a tooltip.

## Safe choices and risks

Safe, because people expect them: a top bar and a phone tab bar; grouped list rows; a right-hand action rail; system-following light and dark.

Deliberate risks:
1. **Peer text is monospace everywhere, including page headings.** A workspace called "Lisbon offsite planning" appears in mono at h1 size. It costs some polish on the most visible line of the page and buys a rule with no exceptions.
2. **No cards and no dashboard.** The workspace page is a brief and a row of section links, not tiles with counts. It costs first-glance density and buys honesty: the server exposes no counts today, and the design invents none.
3. **Motion is nearly absent until you touch something.** It costs "delight" in a demo and buys trust on pages where people revoke access and delete things.

## Decisions Log

| Date | Decision | Rationale |
|------|----------|-----------|
| 2026-11-12 | Initial design system created under `docs/collective/design/` | gstack `/design-consultation` (non-interactive), grounded in the console source at `866d233`; no competitive research, no paid mock-ups |
| 2026-11-12 | Direction A "Ledger" chosen over "Control room" and "Minutes" | The only direction where peer text looks different from console text at a glance and that also fits list-heavy management pages; see `variants/index.html`. Auto-decided, open to user reversal |
| 2026-11-12 | Mono for all peer text, hatch reserved for it | Makes the trust boundary a typographic rule, not a per-screen decoration |
| 2026-11-12 | Surfaces tinted (`#fbfdfc`), no pure white or black | Keeps neutrals in one hue family; gstack design lint |
| 2026-11-12 | Confirmation as a native popover sheet | Works with no script, keeps today's form and fields, degrades to today's inline layout |
| 2026-11-12 | Fonts self-hosted in product, Google Fonts in mock-ups only | Console CSP is `default-src 'none'`; no third-party runtime requests |
| 2026-11-12 | No text-layout engine, no editable text in the final HTML | `/design-html` defaults do not suit a strict-CSP, server-rendered security console |

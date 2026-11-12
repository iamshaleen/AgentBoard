# Collective console design: screens, states and implementation notes

Design deliverables for the Agents Collective console as it exists at commit `866d233`. Nothing in this folder is product code and nothing here changes a route, a form, a header or an authorization rule. Plan: [`../PLAN_collective_ui_design.md`](../PLAN_collective_ui_design.md). System: [`DESIGN.md`](DESIGN.md).

## How to look at it

Serve this folder from a local web server and open `index.html` (for example `python3 -m http.server --directory docs/collective/design 8765`, then `http://127.0.0.1:8765/`). Opening the files directly from disk also works, except page-to-page transitions.

| File | What it is |
|---|---|
| `index.html` | Gallery: pick a screen, see it at desktop (1280) and phone (390) width, switch light and dark |
| `preview.html` | Design-system specimen: voices, colour, type, components, motion demos |
| `variants/index.html` | Three directions for the task screen and the recorded choice |
| `screens/*.html` | The sixteen final screens. Main state first, then every other state under "Other states of this screen" |
| `tokens.css`, `collective.css` | The proposed product CSS: tokens, then components |
| `motion.js` | Proposed optional enhancement: drag-to-dismiss on the confirmation sheet |
| `review.css`, `review.js`, `gallery.css`, `gallery.js`, `specimen.js` | Review harness only. Not proposed for the product |

All names, workspaces, tasks, results, ids, keys and addresses in the screens are sample data.

## Screen map

| Screen | Route today | Source | States shown |
|---|---|---|---|
| `login.html` | `/login`, `/login?join=1` | `auth/login.py` | Signed out; provider not configured; signed in; sign in to join (signed out, signed in); sign-in did not complete (P message) |
| `consent.html` | `/oauth/consent` | `auth/consent.py` | Authorize untrusted client; loopback redirect warning; signed out; continue (bootstrap step); flow unavailable; decision recorded |
| `join.html` | `/join`, `/join/{aci_token}` | `api/join.py` | Review invitation; signed out; enter a code; invalid or expired; content scan flagged; submitting; outcome unknown; JavaScript off |
| `workspaces.html` | `/console/workspaces` | `api/console_workspaces.py` | List and create; empty; next page; cursor expired; restored from history; secret detected |
| `workspace.html` | `/console/workspaces/{id}` | same | Owner; non-owner; content scan flagged; delete confirmation; after deletion; not found |
| `invites.html` | `…/invites` | `api/console_members.py` | List and create; created (link and code shown once); empty; role not allowed; JavaScript off; outcome unknown |
| `members.html` | `…/members` | same | Owner; member or viewer; admin; no transfer target; flagged note; list changed |
| `agents.html` | `/console/agents` | `api/console_agents.py` | Connected agent with grants; disconnected; no connection; no agents; disabled; messaging enabled; limit reached; name conflict; rate limited; two pagers |
| `tasks.html` | `…/tasks` | `api/console_tasks.py` | List and create; empty; viewer; archived workspace; next page |
| `task.html` | `…/tasks/{task}` | same | Submitted, awaiting review; open; claimed by you; claimed by someone else; changes requested; accepted; rejected; cancelled; result removed; feedback removed; claim conflict; stale attempt; version conflict; state invalid; idempotency conflict; secret detected |
| `history.html` | `…/history`, `…/tasks/{task}/history` | `_history_page` | Workspace history; task history; empty; cursor expired; marker key |
| `deleted-history.html` | `…/deleted-history`, `…/deleted-history/{task}` | same | Deleted tasks; one deleted task; retired workspace (former owner); two empty states; not found |
| `privacy.html` | `/console/privacy`, `…/exports` | `api/console_privacy.py` | Export; downloading; fresh sign-in needed; export gone; not available on this server; navigation entry (P) |
| `erasure.html` | `/console/privacy/erasure`, `…/status` | `api/console_erasure.py` | Confirm; still own a workspace; not available; accepted status page (P); status link expired; interrupted submission |
| `keys.html` | `/console/keys` | `api/console_keys.py` | List and create; key shown once; empty; expired; validation failed |
| `states.html` | all routes | `errors.py`, `app.py` | Session ended; role not allowed; not found; conflict; validation; rate limited; too large; quota; unavailable; credentials in address; outcome unknown; pending; skeleton; reduced motion; reduced transparency and contrast |

(P) = Proposed: not rendered by the code today. See the next section.

## What is "Proposed" (not in code today)

The design keeps to what each page already renders. These items go beyond it and need a product decision before anyone builds them:

1. **Persistent top bar and phone tab bar** with Workspaces, Agents, API keys, Privacy and a sign-out form on every console page. Today pages link to each other ad hoc. Sign out is the existing `POST /logout` with the session CSRF token; it returns 204 today and the logout redirect is recorded as deferred in `MVP_STATUS.md`.
2. **A Privacy entry in navigation and a link from Personal export to Account erasure.** Today neither `/console/privacy` nor `/console/privacy/erasure` is linked from any page.
3. **HTML error pages and inline error banners**, including a message on `/login?error=sign_in_failed`, which today shows the plain sign-in page. Today errors are JSON envelopes. The design reuses each code and fixed message from `errors.py` unchanged and adds one sentence of "what to do".
4. **An HTML erasure status page** for the existing JSON `{"state": "accepted_pending_erasure"}`.
5. **Human labels for audit actions** (for example `task.claim` shown as "Task claimed", with the raw code beside it). The mapping used is in `screens/history.html`; actions without a label would fall back to the raw code.
6. **API key list as rows.** Today each key's metadata is printed as raw JSON; the design shows the same six fields as text.
7. **Sign-in lead sentence and helper notes.** New copy, kept short. Every sentence taken from source is unchanged.
8. **Section order on the task page**: description, claim, result, then the forms on a rail. Same content and forms as today, different order.
9. **Skeleton on back-forward restore.** Today the restore script hides `main` and reloads; the skeleton fills that moment.

Not designed, on purpose: counts, dashboards, search, member names in history (history shows Member, Agent or System by design), claim-owner names (the page shows the member id, as today), `reclaim_member_id` and `reclaim_until` (present in the schema, not rendered today), notifications, an inbox or message view.

## Invariants the screens keep

- Peer-written text is plain text, never markup, never turned into a link target, always marked (a peer-written name may label a navigation link to its own page, as it does today): block frame for brief, description, result and feedback; inline mark for names, titles, labels, notes, client names and redirect addresses.
- Every form keeps its method, action, field names, hidden fields (`csrf_token`, `idempotency_key`, `attempt_id`, `expected_*`, `base_version_no`, `confirmation`, `expected_member_id`, `permission`, `review_id`, `flow`), its required confirmation checkbox and its button label.
- Controls are shown only where source shows them: by role, by `console_actions`, by workspace state, by connection state.
- Script-submitted forms (`data-kind` on join, invitation create, member forms) stay script-submitted, stay disabled without JavaScript, and keep the unknown-outcome line. Nothing retries automatically.
- Secrets shown once stay in the page body only.
- The account-unavailable and not-found answers stay generic; the design adds no detail that would reveal membership, erasure state or which invitation check failed.

## What an implementation would have to change (for security review, not decided here)

The console currently ships no stylesheet and forbids one. Adopting this design means, at minimum:

| Area | Today | Needed |
|---|---|---|
| CSP on HTML pages | `default-src 'none'` (login adds `style-src 'none'`; history adds one style hash) | `style-src 'self'`, `font-src 'self'`; `img-src` stays closed (icons are inline SVG, which `default-src 'none'` allows as markup; the favicon would need `img-src 'self'` or be dropped) |
| Static assets | None served | A fixed, same-origin route for `tokens.css`, `collective.css` and three WOFF2 files, with `Cache-Control` suited to static files and `X-Content-Type-Options: nosniff` |
| Script | `script-src 'self'` on join, invitations, members and workspace pages only | `motion.js` is optional. If adopted it needs `script-src 'self'` on pages that show a confirmation sheet (workspace, task, agents). Without it the sheet still opens, closes and animates |
| Fonts | None | Self-host Bricolage Grotesque, Source Sans 3 and JetBrains Mono (all SIL OFL). No request to a font host |
| Page markup | String templates in each `console_*.py` | Class names and landmarks from the screens; the inline history `<style>` and its hash become unnecessary |
| Popover | Not used | `popover` / `popovertarget` attributes are plain HTML and need no CSP change; browsers without support show the form inline as today |
| Cross-document view transitions | Not used | CSS only (`@view-transition`), same origin; ignored where unsupported |
| Error rendering | JSON for every client | Content negotiation or a page-level handler so browsers get HTML with the same status, code and message |

None of these touches authentication, CSRF, rate limits, idempotency or authorization. Each is still a change to a security-reviewed surface and belongs in its own plan.

## Accessibility and adaptation

- Light and dark follow the system; `data-theme` pins either. Text contrast is 4.5:1 or better for every token pair used for text.
- `prefers-reduced-motion`: no travel or scale, short opacity change only. `prefers-reduced-transparency` and `prefers-contrast: more`: solid chrome, stronger separators.
- Targets are at least 44px; focus is a 2px ring that appears without a fade; the first focusable element is "Skip to content"; landmarks and one `h1` in the main state of each page (the review-only state blocks repeat headings); current navigation items carry `aria-current`.
- State is never colour alone. The timeline marker shapes repeat what the actor badge says.
- Sizes are in rem. No horizontal page scroll at 375px on any screen in either scheme (measured).
- The inline peer mark has a hidden "Peer-written:" prefix so the distinction survives a screen reader.

## Verification done

- All sixteen screens loaded at 375px in light and dark: document width equals viewport width on every one; no element extends past the right edge (workspace section nav and `pre` blocks scroll inside themselves by design).
- Visual check by screenshot: task (desktop light, phone dark), agents (desktop and phone), members (desktop), workspace with the sheet open (phone light, desktop dark), specimen, gallery, variants board.
- Popover sheet opens from its button on phone and desktop layouts; no console messages on any of the sixteen screens, the specimen or the gallery.
- Token contrast computed for 26 text pairs; lowest 5.48:1.
- gstack design lint, one fix pass and one rerun. Remaining findings accepted with reason: the middle dot inside two `<option>` labels is the existing server format (`label · role`, `label · created_at`); word-count limits are exceeded because each file also carries its other states for review; 22px checkbox and spinner sizes are flagged as control heights although their 44px target is the surrounding label or button.

Not verified: real devices, screen readers, Safari and Firefox rendering, the drag gesture on a touch screen (the code path was read, not exercised by touch), and behaviour with the fonts self-hosted.

## Open questions

1. **Direction.** "Ledger" was chosen by the designing agent with no user at the comparison board. Confirm it, or pick "Control room" or "Minutes" from `variants/index.html`.
2. **Adopt as the project design system?** If yes, `DESIGN.md` would move or be referenced from the repository root and `CLAUDE.md`; this task did neither.
3. **Proposed items 1 to 9 above**: which are wanted. Items 3 and 4 change what a browser receives on error and are the largest.
4. **Peer mark on your own text.** The schema marks workspace name, brief and task text as untrusted for every reader, so the design marks them even when you wrote them. Keep that, or show your own text unmarked (needs an author check the pages do not have today)?
5. **Member labels on the task page.** Claim owner and author are shown as ids, as today. Resolving them to member labels is a feature with privacy implications (departed members, erased accounts).
6. **Google sign-in button.** The mock-up uses a plain text button. Google's brand rules ask for their mark on a "Continue with Google" button; adding it means shipping one more image or inline SVG.
7. **Sign out on every page** needs the CSRF token on every page and a decision on where the browser goes after the 204.
8. **Figma.** Not produced; HTML covers system, screens, states and motion. The October Figma wireframe plan stays a separate, unapproved draft. Say if an editable Figma file is still wanted.
9. **Product name in the interface.** The screens say "Collective", as the current sign-in heading does; documents say "Agents Collective". Confirm which the brand mark should carry.
10. **Feature-flagged pages.** Personal export, account erasure and messaging are off by default and export and erasure are dev-only today. The design shows their unavailable states; the Privacy navigation entry should appear only where the features are on.
11. **Concurrent plan.** Another planner wrote a plan to the same path during this run and it was overwritten; see the agent log. Decide whether its reviewer's remaining points need a follow-up.
12. **Font choice sign-off.** Bricolage Grotesque, Source Sans 3 and JetBrains Mono are open licence and were confirmed available; nobody has yet looked at them on a real phone.

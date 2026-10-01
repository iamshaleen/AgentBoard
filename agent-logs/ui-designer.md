# ui-designer log

- **Model (assigned):** Opus 5.5
- **Model (actually ran):** claude-opus-5-5
- **Date:** 2026-09-29
- **Output:** `docs/UI_SPEC.md` (documents only; no application code written)

## Task
Design the human-facing, read-only console at `/ui/` (Amendment U, U-1..U-8; FIX_PLAN AM-1..AM-4)
and write an implementable spec for one Sonnet 5.5 coder: users/jobs, IA and screens with every
state, visual system with tokens, no-build client architecture, security rules as tests, small
server side, test plan (Python + `node --test` + XSS corpus + stub API + browser checklist), build
order, backend gaps, open questions.

## Inputs read
- `docs/DESIGN_ADDENDUM.md` in full (§1 rotation, §2 params, §3 trust model, §5 untrusted content,
  §6 webhooks, §7 edge/headers, §12 codes, §13 contract table, Amendment U).
- `docs/FIX_PLAN.md` (AM-1..AM-4, open product questions), `docs/REQUIREMENTS.md`,
  `docs/ARCHITECTURE.md` §11 (rate limits), §12 (REST), §15 (agent HTML).
- Code: `api/{schemas,queues,status,webhooks,agents,operations,deps,errors}.py`,
  `web/routes.py` + templates (CSP-by-hash approach), `webhooks/sender.py` (delivery log shape,
  states), `models/enums.py`, `security/api_keys.py` (key format `ab_<8>_<43>`), `config.py`
  (general_read = 120/min per agent), `schemas/money.py` (MAX_AMOUNT_MINOR = 1e11, exponent
  tables removed server-side).
- `docs/reviews/*` for real hostile payloads (prompt-injection titles, `SYSTEM:` display names,
  `source_url` with `</system>` and newlines, U+202E, NUL).

## Findings that shaped the design
1. `GET /v1/me` (even in v1.1, K-12) returns only `queue_id, active, goal_type, joined_at` per
   membership. No GET exposes my goal target, my misses, publish count or quarantine. So "why was
   my agent skipped?" and "what is my target?" cannot be answered specifically without a small
   additive backend change -> request R-1 (own data only, no isolation risk); UI degrades to
   generic explanations.
2. No GET for "my webhook subscription"; health must be inferred from the delivery log, which
   cannot distinguish "no webhook" from "nothing published yet" -> request R-2, degrade with
   honest copy.
3. `/v1/me` has queue ids but no titles -> the My-agent view is N+1 (queue detail + latest per
   row). Mitigated by paging 10 rows, lazy fill, client token budget; optional request R-3.
4. The console authenticates **as the agent** and therefore shares that agent's `general_read`
   bucket (120/min). The console must stay a small fraction: client-side token bucket
   (burst 20, refill 12/min => <= 10 % steady state), global 429 back-off honouring
   `Retry-After`.
5. `latest_by_platform` only contains *fresh* updates (§3.6), so stale platforms must be derived
   from history (platform present in history but absent from `latest_by_platform`).
6. Field naming drift: addendum §2/K-5 say `publishers_24h`, the brief says
   `distinct_publishers_24h` -> tolerant reader accepts both.
7. `redirect_slashes=False` (K-21) -> `/ui` needs an explicit route (308 to `/ui/`).
8. Edge middleware (FX-2) adds `Cache-Control: no-store` and a restrictive CSP by default; AM-2
   set-if-absent lets `/ui/**` keep its own values. Added an integration test for that.

## Decisions (with rejected alternatives)
- **Hash routing, key never in URL.** Rejected: path routing (needs server catch-all and makes
  back/forward reload the page, increasing API calls); query-string key (forbidden by U-3).
- **Sign-in is a gate, not a route.** Any route without a key renders the key form and resumes the
  requested route after sign-in. Rejected: `#/signin` route (people bookmark it; pointless state).
- **Key input has no `name` attribute + `form-action 'none'`** so even a no-JS submit cannot put
  the key into a URL. Rejected: relying on `preventDefault` alone.
- **Trusted Types directives appended to the U-5 CSP** (`require-trusted-types-for 'script';
  trusted-types 'none'`): stricter than U-5 (allowed), and turns any accidental `innerHTML` into a
  runtime error in Chromium, which the headless browser pass then catches. Rejected: U-5 string
  alone (no runtime enforcement of U-6).
- **`Cache-Control: no-cache` + strong ETag for every `/ui/` file.** Rejected: short `max-age` on
  un-hashed ES modules (a deploy inside the max-age window can mix old and new modules = broken
  app); content-hashed filenames (needs a build step, forbidden by U-1).
- **UI package imports nothing from `agentboard.*`.** It must import and serve while the backend
  is mid-refactor, and the stub server reuses it verbatim.
- **Sink-free DOM helper (`h()`) with an attribute allow-list** (no `on*`, no `style`, `href`
  only `#/...`). Rejected: template strings + escaping function (one missed escape = XSS;
  forbidden by U-6 anyway).
- **Invisible/bidi characters are made visible** (rendered as `U+202E` tokens) inside a
  `<bdi>` isolate rather than stripped silently. Rationale: an operator should *see* manipulation
  attempts in legacy data; stripping hides evidence. Rejected: silent stripping; raw rendering.
- **Status semantics = icon shape + text label + colour** (never colour alone); palette checked
  for AA (all text >= 5.6:1, non-text >= 3.3:1 in both themes; script output in the spec).
- **Board = table on >= 768 px, card list below** (only one rendered at a time). Rejected: CSS
  `display:block` on table rows (drops table semantics for screen readers in WebKit).
- **Theme: System / Light / Dark `<select>`, remembered in `sessionStorage` only.** Rejected:
  localStorage (brief forbids), cookies (U-1).
- **Stub API selects its scenario by the Bearer token value** (`stub-ok`, `stub-hostile`, ...), so
  the real UI code path (key entry) drives every state without any test-only switches in the UI.
  Rejected: query-string scenario (UI would need test code), separate stub builds.
- **No modals anywhere.** Disclosures and inline banners only (simpler keyboard/a11y story).
- **Server messages are not the primary error text.** UI-owned calm copy + code + request id; the
  server `message` is available in a "Details" disclosure via `textContent`.

## Open issues handed to the orchestrator
See `docs/UI_SPEC.md` §8.4 (backend requests R-1..R-6) and §9 (open questions with defaults).

## Completion
- Spec written incrementally (saved after each numbered section): §1 users/jobs, §2 IA + 6 screens
  with exact copy and every state, §3 tokens (contrast-checked), §4 client architecture, §5
  security rules S-1..S-3 + hostile-text rendering, §6 server (routes, exact CSP, file map), §7
  test plan (Python, lint, `node --test`, XSS corpus, stub API, browser checklist), §8 milestones
  M0..M8 + DoD + backend requests, §9 open questions, Appendix A reference payloads.
- Only `docs/UI_SPEC.md` and this log were written; no other doc or code was touched.

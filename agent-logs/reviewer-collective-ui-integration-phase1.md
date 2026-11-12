# Review log: Collective UI integration, Phase 1 (asset pipeline)

- Date: 2026-11-12. Role: finished-work reviewer and verifier. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone, no sub-agents.
- Plan: `docs/collective/PLAN_collective_ui_integration.md` rev 3 (sha256 `4881b0a3…7f941`, re-checked). Implementer log: `agent-logs/implementation-collective-ui-integration-phase1.md`.
- User decisions: recommended defaults (D2 system fonts; D3 fingerprinted same-origin stylesheet at `/console/_assets/{asset_name}`; no `motion.js`).
- gstack: `/review` (diff against the plan and hard rules) and `/test-audit` (vacuity and mutation checks), used as a workflow by hand. Not invoked through the Skill tool, because this is a report-only review with a fixed brief.
- graphify: no query. Every file was named in the brief, so I read them directly.
- Nothing edited except this log. Scratch work is under the session scratchpad `…/scratchpad/p1/`. No commit.

## Change set
- `git status` under `src/`:
  - M `app.py` (+2: import and `include_router`);
  - M `services/audit_service.py` (+1 `HTTP_EXEMPT` entry);
  - ?? `api/console_ui.py`;
  - ?? `console_static/console.css`.
- Nothing else in `src/` changed.
- Tests: M `test_app_edge.py` (+1 inventory row), ?? `test_console_ui.py`.
- The Phase 0 follow-ups are visible as present: an `_html` helper exists in `test_console_form_contract.py`.

## 1. `console.css` fidelity
I ran `diff <(cat tokens.css collective.css) console.css`. The only differences are:
- the header comment;
- the three font tokens, with the named families (Bricolage Grotesque, Source Sans 3, JetBrains Mono) removed and the fallback stacks kept verbatim;
- one blank line between the two sources;
- the appended "closed list" section.

Nothing from the design was removed, so no class later phases need is lost. The header hashes are correct: combined `6fd3bb52…0909` (I recomputed it), tokens `a79e565d…`, collective `64770b9d…`. The file has no `url(`, `@import`, `@font-face`, `expression(`, `http:` or `https:`. `[hidden] { display: none !important; }` is present at line 280. `[data-result] p` mirrors `.secret > output`/`pre` plus the `.secret` border and background. `git check-ignore` confirms the file is not ignored.

**Defect A: `.page form + form` (specificity 0,1,2) overrides design rules.**
- It beats `.btnrow form { margin: 0 }` (0,1,1) and `.grants form` (0,1,1), and it is later in source.
- The design's task screen (`screens/task.html`) puts Renew and Release as sibling forms inside `<div class='btnrow'>`, which is a flex row with `align-items: center`.
- With this rule, Release gets a 1.25rem top margin and the row misaligns. That is a visual regression against the design once Phase 4 adopts `.btnrow`.
- The plan allows this selector only "if needed". `.page > * + *` already spaces forms that are direct children of the page.

**Defect B: the "no visual change" alias does change the look.**
- `.nav-item, .row-item, .audit-timeline { margin: 0; }` has specificity 0,1,0 and is last in source. It therefore beats equal-specificity flow rules such as `.page > * + *`, `.section > * + *` and `.col > * + *`.
- Phase 2 keeps `<ol class='audit-timeline'>` on the history pages until Phase 7. The design's history screen places the list as a direct child of `main.page` after the header (`</header><ol class='timeline'>`). The alias would remove that 1.25rem gap.
- This contradicts plan 1.1(b) ("alias with no visual change").

## 2. `console_ui.py` security
- The module imports only the stdlib (`hashlib`, `importlib.resources`) and fastapi. It does not import `agents_collective.app`.
- It reads the stylesheet through `importlib.resources.files(...).read_bytes()`.
- I built a wheel into the scratchpad. It contains `agents_collective/console_static/console.css` (34,991 bytes, byte-identical to source) and `api/console_ui.py`.
- No filesystem path is ever used or emitted.
- Lookup is an exact dict lookup. Probe results (throwaway test against `_migrated_app`):

| Request | Result |
|---|---|
| `nope.css`, `%2e%2e`, `..%2fconsole.css`, `..%5c<name>`, `<name>%00`, `//<name>`, upper-case name, trailing `.`, trailing `/`, `%2e%2e%2f%2e%2e%2fapp.py`, `/console/_assets/`, `/console/_assets` | 404, `not_found`, "Not Found", `cache-control: no-store`, JSON body identical in shape to `/console/_nope`, no echo |
| `<stem>%2ecss` (decodes to the real name) and `?v=1` | 200, the same bytes; harmless |
| `HEAD`, `OPTIONS`, `POST`, `PUT`, `DELETE` | 405, `allow: GET`, `no-store` |

- A 200 response carries:
  - `text/css; charset=utf-8`;
  - `nosniff`;
  - `cross-origin-resource-policy: same-origin`;
  - `public, max-age=31536000, immutable`, only on the exact fingerprinted name;
  - the API CSP `default-src 'none'; frame-ancestors 'none'`, set if absent by `apply_security_headers`;
  - no `Set-Cookie`.
- `HTTP_EXEMPT` is correct and minimal:
  - `mount_http_audit` only wraps routes found in `CONSOLE_ENDPOINTS` or `HTTP_ACTIONS`, so the entry has no runtime effect;
  - it only satisfies `test_audit_registry` coverage;
  - there is no global rate-limit or auth middleware (the middlewares are body limit, restore gate, host check, request id and security headers).
- CSP for this path: the CSS response's own CSP does not govern how pages apply the stylesheet. Pages need `style-src 'self'` on their **HTML** responses, which is Phase 2.5. Phase 1 serves no page that links the stylesheet, so it does not need that change. The `SecurityHeadersMiddleware` overrides for `/join` and invites don't match this path.
- Note: HEAD returns 405, because a FastAPI GET route has no implicit HEAD. Browsers fetch stylesheets with GET, so this is acceptable.

## 3. `test_console_ui.py` quality
Mutation experiment (`…/scratchpad/p1/assetmut.py`, a throwaway plugin that swaps the route endpoint before `create_app`):

| Mutant | Result |
|---|---|
| none | 7 pass |
| 404 echoes the name in `detail` | 3 fail |
| 404 carries `immutable` | 3 fail |
| 200 sends `no-cache` | 1 fail |
| `text/plain` content type | 1 fail |
| serve CSS for any name | 3 fail |
| case-insensitive lookup | **survives** (no case variant tested) |

There are no always-true assertions. The `assert "immutable" not in …` line after `== "no-store"` is redundant but harmless. The body check compares against bytes read the same way the module reads them. That is a circular check, but it is what the plan asks for.

## 4. Gates re-run
| Check | Result |
|---|---|
| `ruff check` and `ruff format --check` on the 5 touched files | pass |
| `mypy` on the 5 touched files | no issues |
| `pytest test_console_ui.py test_app_edge.py test_audit_registry.py` | 53 passed, 4 skipped |
| Wheel (E) | `console.css` present and identical to source |

I did not re-run the full suite or the full mypy run. The implementer reports 2212 passed, 91.43% coverage, and the same 16-error mypy baseline.

## Verdict: REQUIRED CHANGES (2, CSS only, `src/agents_collective/console_static/console.css`, closed-list section)
1. Replace `.page form + form { margin-top: var(--sp-5); }` with `:where(.page) form + form { margin-top: var(--sp-5); }`, or delete the line (the plan says "if needed").
   - With specificity 0,0,2, the design's `.btnrow form`, `.grants form`, `.row .actions form` and `.chrome .acct form` zero margins win again.
2. Replace `.nav-item, .row-item, .audit-timeline { margin: 0; }` with `:where(.nav-item, .row-item, .audit-timeline) { margin: 0; }`.
   - Zero specificity makes the aliases truly "no visual change". The `.token` substrings stay present for the Phase 2.9 class-coverage test.

The fingerprint changes automatically. The header source hashes stay valid. No test edits are needed.

## Suggestions (optional)
- S1: Add the upper-case name, `<name>.`, and `..%2f<name>` to the parametrized 404 cases, so the case-insensitive mutant dies.
- S2: Add a unit test asserting `console.css` contains `--font-mono: ui-monospace` and none of the three named families (guards D2).
- S3: Drop the redundant `"immutable" not in` line.

## Phase 2 readiness
Phase 2 may start once required changes 1-2 land. They are a two-line CSS edit, and a reviewer can check them by eye. Phase 2 is the first phase that renders `.audit-timeline` inside the new shell and runs the class-coverage sweep.

## Graph
No code changed by this reviewer. Per the implementer log, the graph is stale for the Phase 1 files. Only a graphify-runner refreshes it.

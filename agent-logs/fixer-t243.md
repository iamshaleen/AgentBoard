# T243 R1–R3 fixer

2026-10-22. Status: **DONE — R1–R3 fixed and native regressions pass; parent final browser/re-review pending.**
Worktree: `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/figma-wireframes-agentboard-636ff3`, HEAD `812c0f3`, existing branch unchanged.

## Authority and process

- Delegated fixer. Read full `AGENTS.md` and `agent-logs/reviewer-t243.md`. Repairs stay within the existing approved T243 ownership/lifecycle/contrast plan and round-2 approval already read in this chat. No new planning, delegation, backend edits, dependencies or git publication.
- Model: Codex, GPT-6 family per system; exact Sol/Luna runtime selection is not independently exposed. No cross-model execution claim.
- Used installed gstack `/investigate` and `/qa`: source/caller tracing, deterministic forced logout interleaving, red regressions before source repair, narrow root-cause fixes, focused green checks and required full-suite verification. Read the race recipe and native functional scope/testing guidance. Existing dirty work and no-commit direction override generic clean-tree/commit steps.
- Bounded degraded startup: canonical `.Codex` helpers missing; installed `.agents` startup timed out after 3 seconds for each skill, without protocol status. User was told to run `/gstack-upgrade`. Freeze helper was unavailable. No global telemetry/learning/persistence pipeline or full helper receipt is claimed. Evidence is retained in native output files and this log.
- Graphify orientation skipped under the known-file/line exception: review identifies exact app/ticker/consumer/CSS/test seams. Source and caller inspection were sufficient. No graph queries, cache edits or refresh. **Graph stale** after source/tests/log changes; only the graphify-runner may refresh it.
- Every worktree write used `require_escalated`; no approval rejection/blocker. Pre-repair snapshot: `/var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/t243-fixer-before-h502811w`. Preexisting dirty files/changes were retained.

## R1 — caller child cancellation and route ownership

**Root cause:** `makeCtx` accepted only a callback, dropping existing Board/Shopping render and Queue rotation signals. The shared ticker's single interval concealed accumulating callbacks and references to detached controls.

**Fix:** only `app.js:makeCtx` changes. Its ticker registration accepts the optional child signal, rejects already-aborted child/route owners, unregisters when either owner aborts, and removes both abort listeners on cleanup. Explicit cleanup is idempotent. The callback checks both owners as well, preventing an obsolete callback already copied into a tick snapshot from executing after cancellation. Consumer implementations and `lib/ticker.js` are unchanged.

**Regression boundary:** existing real-app lifecycle fixture executes production app, API, ticker, scheduler, Board/Shopping and Queue. The ticker and context factory are exposed only by appending an export to an in-memory module copy with absolute imports; production source has no test export/flag. Callback executions and the real ticker callback-set size are observed, rather than counting interval handles alone. Detached element text/attribute setters are observed to catch countdown/progress writes.

Each Board/Shopping scenario performs four sorts, four 61-second scheduled-refresh advances and four explicit successful refreshes. Queue exercises scheduled and explicit rotation refreshes. Assertions keep the callback count at its entry baseline, tick the actual callbacks, and require zero detached-node writes. Separate assertions cover already-aborted children, immediate child cancellation, manual double-cleanup, a live child surviving route leave, route-only registrations and rejection of new registrations through an obsolete route context.

**Fail before:** original source produced Board `[2,3]`, Shopping `[2,3]`, and Queue `[3,7]` at the first respective bound assertion. All three fresh-process regression scenarios failed (exit 1).

**Pass after:** all three scenarios pass, including repeated rerenders, bounded callback sets, actual execution counts, zero detached-node writes and zero callbacks after route leave. Existing Account countdown/Pause tests also pass in the full suite.

Value: protects=child and route ticker ownership; fails_when=signals are discarded or detached nodes tick; why_new=old tests observed interval handles only; seam=none in shipped source; no_claim=browser rendering (synthetic DOM/fetch).

## R2 — global logout follows the revoked credential across navigation

**Root cause:** the post-await check used `authGeneration`, which also increments on ordinary navigation, causing a successful server revocation to leave the same local session/header/storage installed.

**Fix:** `app.js:signOutEverywhere` captures the actual bearer and compares it after success/failure. Navigation does not change credential identity; a distinct replacement credential remains protected. Auth-attempt generation and cancellation elsewhere are unchanged.

**Fail before:** with Remember enabled, hold the real app's logout-all response, navigate from Account to About or Help, then release a 200 response. Both regressions failed because the signed-in header remained (exit 1); the fixture also asserts remembered storage must clear and the static destination must remain.

**Pass after:** both static-navigation cases clear the local session/header/remembered credential, retain the destination hash, and produce no later private requests during a five-minute timer advance. The existing replacement-by-key case and a new replacement-by-distinct-remembered-email-session case pass; the latter also verifies the replacement bearer on subsequent Account requests.

Value: protects=same revoked session clears after navigation; fails_when=view generation gates logout completion; why_new=previous test covered replacement only; seam=none; no_claim=server revocation semantics (synthetic response).

## R3 — real normal/selected-control contrast

**Root cause:** the dark palette used `#fafafa` text on `#808080` thumb; the contrast matrix covered page surfaces but omitted the actual normal-button/selected-filter/selected-tab background.

**Fix:** change `--thumb` to `#666666` in both dark blocks only. The entire base Light `:root` block is byte-identical to the pre-fix snapshot; dark-block equality and neutral-channel checks still pass.

**Regression:** add `text/thumb >= 4.5` and `thumb/track >= 3` to the existing matrix. Add parameterized normal `.btn`, selected `.segmented .radio:has(input:checked)` and selected `.tab[aria-selected="true"]` checks that extract their actual foreground/background token references from CSS before calculating contrast.

**Fail before:** the extended matrix and all three consumed-control cases failed at **3.7838390916:1** (4 failures, exit 1).

**Pass after:** all four focused cases pass. Text/thumb is **5.5011:1**; thumb/track is **3.2887:1**. These numbers cover the named pairs, not every possible adjacent surface or final computed browser state. Parent's pre-fix browser observation is separately attributed in `qa-t243.md`; final-fix browser confirmation has not been supplied.

Value: protects=normal-text control contrast; fails_when=consumed foreground/background fall below WCAG threshold; why_new=thumb was omitted from token matrix; seam=none; no_claim=computed browser cascade/forced-colors/zoom.

## Commands and evidence

| Stage | Command | Observed result / output |
| --- | --- | --- |
| Red lifecycle | `node --test --test-name-pattern='t243-r1\|t243-signout-everywhere-navigation' tests/test_ui_js/app-lifecycle.test.mjs` | 5 failed, 0 passed; `/tmp/t243-fixer-red-js.txt` |
| Red contrast | `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/test_ui_static_lint.py --noconftest -p no:cacheprovider -q -k 't243_dark_text_controls or t243_actual_dark_control'` | 4 failed, 90 deselected; `/tmp/t243-fixer-red-css.txt` |
| First focused green | `node --test --test-name-pattern='t243-r1\|t243-signout-everywhere' tests/test_ui_js/app-lifecycle.test.mjs` | 6 passed, including existing key replacement; `/tmp/t243-fixer-green-js.txt`. Later extra route-ownership assertions and distinct email replacement are verified by the final full suites below. |
| Green contrast | Same focused pytest command above | 4 passed; `/tmp/t243-fixer-green-css.txt` |
| Final full JS | `node --test tests/test_ui_js/*.test.mjs` | **316 passed**, 0 failed/cancelled/skipped; `/tmp/t243-fixer-full-js.txt` |
| Final frontend pytest | `uv run pytest tests/test_ui*.py --noconftest -q` | **175 passed**, including Node runner and static/security/budget gates; `/tmp/t243-fixer-full-pytest.txt` |
| Changed Python lint | `uv run ruff check tests/test_ui_static_lint.py` | All checks passed; `/tmp/t243-fixer-ruff.txt` |
| Python formatting | `uv run ruff format tests/test_ui_static_lint.py` | New test formatting applied; `/tmp/t243-fixer-format.txt` |
| Whitespace | `git diff --check` | Passed |

Tests run in fresh Node processes with synthetic DOM/storage/fetch and deterministic timers; no real accounts or network mutations. Gstack helper evidence pipeline was degraded, so no machine-generated gstack gate receipt or browser health score is claimed.

Static tree: **411,703 / 430,080 bytes**; largest file unchanged at **39,275 / 40,960 bytes** (`views/queue.js`). No limits or tests weakened.

## Changed paths and remaining work

Source: `src/agentboard/ui/static/app.js`, `src/agentboard/ui/static/styles.css`.
Tests: `tests/test_ui_js/app-harness.mjs`, `tests/test_ui_js/app-lifecycle.test.mjs`, `tests/test_ui_static_lint.py`.
Requested logs: `agent-logs/fixer-t243.md`, `agent-logs/qa-t243.md`.

No unrelated source/backend/docs changes or git publication. No implementation/test blocker remains. Parent owns independent re-review and final computed normal/selected-control contrast recheck on the repaired source. `qa-t243.md` explicitly separates supplied pre-fix browser evidence from native final-fix tests and unsupported/unverified browser capabilities. Graph refresh remains with the designated runner.

Durable lesson retained here: interval-handle counts cannot reveal ticker callback leaks; a lifecycle wrapper must preserve narrower consumer ownership and release both listeners. Session identity for revocation must not share a generation whose job is view cancellation. Contrast tests must include the tokens consumed by real normal/selected controls. Global learning helpers were not run in degraded setup.

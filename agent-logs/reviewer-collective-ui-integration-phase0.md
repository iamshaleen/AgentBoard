# Review log: Collective UI integration, Phase 0 (steps 0.3 and 0.4)

- Date: 2026-11-12. Role: finished-work reviewer and verifier. Model: **Opus 5.5 (`claude-opus-5-5`)**. Ran alone, no sub-agents.
- Plan: `docs/collective/PLAN_collective_ui_integration.md` rev 3 (sha256 `4881b0a3…7f941`, matches the implementer's record). Implementer log: `agent-logs/implementation-collective-ui-integration-phase0.md`.
- gstack: `/review` and `/test-audit` used as the workflow by hand (diff review against the plan, then test-quality and vacuity checks with a mutation experiment). Not invoked through the Skill tool, because this is a report-only review with a fixed brief.
- graphify: `graphify query "console_invites invites page rel next revoke form" --budget 1500`. It pointed to `invites_page()` in `console_members.py`; I confirmed against source. Read/Grep used for the rest. The query updated `graphify-out/cache/last_query_stamp` (an automatic side effect; nothing else in `graphify-out/` changed).
- Nothing edited except this log. No commit or push. `AGENTS.md` not read.

## Change set
- `git diff --stat`: only `tests_collective/test_join_pages.py` (+7/-3 lines) and `graphify-out/cache/last_query_stamp` (query stamp). New untracked file `tests_collective/test_console_form_contract.py`. Nothing tracked or untracked under `src/`. No file in `docs/collective/design/` is newer than the plan. No migrations touched.
- The 7 files that carry the 16 mypy errors are unchanged against HEAD `866d233`.

## Gates re-run independently
| Check | Result |
|---|---|
| `ruff check` on the 2 touched files | pass |
| `ruff format --check` on the 2 touched files | pass |
| `mypy` on the 2 touched files | no issues |
| `pytest tests_collective/test_console_form_contract.py tests_collective/test_join_pages.py -q` | 89 passed, 81 skipped (Postgres variants), 29 s |
| `mypy src tests examples tests_collective` | 16 errors in 7 files (423 files checked), all in untouched test files; identical to the baseline |
| U2 boundary | Not re-run: the auto-mode classifier blocked the command because it names `AGENTS.md`. `git status` shows no changes under the U2 paths that this phase made. |

mypy note: `uv.lock` pins mypy 1.20.2, has no asyncpg stubs, and CI runs `uv sync --frozen --all-extras`. So all 16 errors should reproduce in CI. The implementer's explanation ("local mypy/stub-version differences") is probably wrong, and CI's Type check step is likely already red at `866d233`. I could not confirm this against CI.

## 1. Fidelity to plan 0.4
- Raw `get_starttag_text()` is recorded for form, input, select, textarea and option tags: yes.
- Masks: csrf becomes `{CSRF}`, `confirmation` becomes `{CONF}`, uuid `idempotency_key` becomes `{UUID}`, and every other uuid becomes `{ID}`. Masks are regexes on raw text only, as the plan requires. The non-uuid keys `delete:{ID}`, `console-submit:{ID}` and `console-review:{ID}` keep their literal prefixes, which is good.
- Buttons are recorded as parsed text plus `disabled`, and class is ignored: yes.
- Textarea contents and option text are removed before the DOTALL no-newline check. The check also asserts that the regex form count equals the parsed form count.
- Mandatory markup is asserted verbatim: the `<label>New owner <select name='member_id' required>` prefix, `Confirm transfer`, `Confirm leaving`, the transfer option text, the bare role options and the "No other active members…" sentence.
- Page and state coverage matches the plan's list in full:
  - workspaces: list, owner, non-owner;
  - tasks: owner, member and viewer lists; open/owner-can-delete, claimed-by-you, submitted (author and admin reviewer), reviewed-with-feedback (reviewer and author), viewer;
  - members: owner with and without candidates, plus a plain member;
  - invites;
  - agents: fresh, after grants, and with messaging on before and after a messaging grant;
  - keys: empty and with a key;
  - signed-in login;
  - privacy and erasure;
  - join: code entry and preview.
- Fixture substitution is acceptable. `workspace_app`, `key_app` and `agent_world` are all used by existing tests on both backends.
- `test_join_pages.py:147`: the regex matches the plan exactly, and source emits `rel` before `href`.
- `test_join_pages.py:152-153`: see section 3.

## 2. Test quality: mutation experiment
Method: a throwaway pytest plugin in the scratchpad (`…/scratchpad/mut/mutplug.py`) wraps `httpx.AsyncClient.get` and rewrites HTML bodies. I ran the module once per mutation. No repo file was edited.

| Mutation | Result | Expected |
|---|---|---|
| none | 7 pass | yes |
| double-quoted attribute on the csrf input | 7 fail | yes |
| csrf input attribute order swapped | 7 fail | yes |
| `class` added to textarea, select and input | 6 fail (privacy has no such tag) | yes |
| extra hidden input in every form | 6 fail, 1 error (agents fixture setup broke under the mutation) | yes |
| `class` added to every `<button>` | **1 fail** (`test_members_and_invites_pages`, line 367) | **no, the plan says this must pass** |
| newline before `</form>` | 7 fail | yes |
| option value double-quoted | 1 fail (task review) | yes |
| `class` added to `<form>` | 7 fail | yes |
| button text changed ("Revoke invite") | 3 fail | yes |
| `disabled` removed from script-submitted buttons | 2 fail (join, invites) | yes |
| `class` added to `<label>` | 1 fail (mandatory `<label>New owner`) | yes, hard rule 1 |

Helper edge checks (`…/scratchpad/mut/edge.py`):
- A newline inside a textarea is exempt.
- A newline in emitted markup is caught.
- `check(<JSON 404 body>, [])` **passes**, which makes the empty-form cases vacuous.

Masks: `{ID}` masks every uuid, so a wrong-but-well-formed id would not be caught. That is acceptable, because the plan asks for format, not semantics, and other tests cover semantics. The csrf and confirmation masks use `[^']*`, so an empty value would be masked too (see suggestion S1).

## 3. The `:152-153` change
`invites_page()` (`console_members.py:86-103`) emits exactly one revoke `_form` per `<li>` row, whatever the row's state. So the revoke-form count equals the row count. The plan text is "count `/invites/{uuid}/revoke` form actions instead of `<li>`". The second line was a byte-identical duplicate, so collapsing the two lines into one loses nothing. Verdict: faithful hardening, not a weakening.

## 4. Postgres risk (read-only assessment): low
- Fixtures and helpers (`_joined`, `_invite`, `_interactive_session`, `submission`/`decision`, `grant_tasks`) are reused from modules that already run on Postgres.
- Direct `update(Member)…values(role=…)` follows the existing pattern in `test_agents.py:578,636`.
- Order-sensitive lists are deterministic:
  - task revoke forms come from `ORDER BY agent_id, workspace_id, permission`, so `task:read` < `task:write` under any collation;
  - the members page has a single candidate;
  - the two invite revoke forms are identical after masking.
- uuids are lowercase hyphenated `str(uuid4)` on both backends.
- Residual risk: a backend-specific value in a non-masked attribute. None seen; the literal values are `'1'`, `'0'` and `'7'`.

## Verdict: REQUIRED CHANGES (2, test-only, small)
1. **Empty-form checks are vacuous.** `test_console_form_contract.py:337-340` (the viewer task list, plus the `"Create task" not in` check, and the viewer task page) check for zero forms without checking the response. A 403/404 JSON body would pass. Fix: add a helper, for example `async def _html(client, url) -> str`, that asserts `status_code == 200` and that `"text/html"` is in `content-type`, then returns `.text`. Use it for every page GET in the module, or at minimum for lines 337 and 340.
2. **Line 367 breaks the plan's "a class on a `<button>` keeps 0.4 passing" property.** The mutation experiment proves it. Steps 4.4, 5.1, 6.1 and 9.2 must reuse this module unchanged. Replace `assert "<button disabled>Transfer ownership</button>" in alone` with `assert re.search(r"<button\b[^>]*\bdisabled\b[^>]*>Transfer ownership</button>", alone)`. `test_join_pages.py:907` stays as it is; the plan handles that line in Phase 5.

## Suggestions (optional)
- S1: Tighten the csrf and confirmation masks from `[^']*` to `[^']+`, so an empty value is not masked away.
- S2: Exercise the newline exemption on a real page: save a member note containing `"a\nb"` before one members snapshot.
- S3: Optional states not in the plan's list: claimed-by-other, and a non-active workspace. Also an OAuth consent snapshot before Phase 10.
- S4: Correct the implementer log's "local stub differences" explanation for mypy (see the gate note above).

## Gate 0 wording
Restate command A as: "ruff check and format green; mypy reports no errors beyond the recorded `866d233` baseline (16 errors in 7 files, listed in the implementer log)." Keep B-D as "green". Separately, tell the user that CI's Type check step is probably already red at HEAD. Offer a small, sequential, test-only mypy-fix task outside this UI plan, and do not fold it into Phase 0.

## Phase 1 readiness
Phase 0 is complete apart from the two required test fixes, which are cheap. Phase 1 is an asset pipeline with no page changes. It may start once the user answers D1-D3, ideally after required changes 1-2 land. Both must land before Phase 2, the first phase that relies on the snapshots.

## Graph
No code changed by this reviewer. The graph is stale for the new test module, per the implementer log. Only a graphify-runner refreshes it.

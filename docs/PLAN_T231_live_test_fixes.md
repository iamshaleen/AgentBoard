# PLAN T-231: fix the two live-test failures that came from `main`

Status: FOR IMPLEMENTATION (architect, Opus 5.5, 2026-10-17). Root causes found with gstack
`/investigate`, plan checked with gstack `/plan-eng-review` (report at the end; log
`agent-logs/architect-t231.md`). Roles: coder Sonnet 5.5, plan reviewer Opus 5.5.

**Revision 2 (architect, 2026-10-17), after the plan review (CHANGES REQUIRED, section "Plan review
(plan-reviewer-t231)" at the end):** item 7 skips on `path.relative_to(project).parts` (not the
absolute path, which contains `.claude`) and compares against a named `MIN_SCANNED_FILES` constant
(ruff `PLR2004`); section 3 step 7 lists `agent-logs/plan-reviewer-t231.md`. Advisory A2 (no
literal import strings in the new files' docstrings) is folded into item 7; A1 is not taken.

User directive (binding, verbatim): "Fix the 2 live-test failures that came from main (planner, plan
review, coder per CLAUDE.md), then run the graphify-runner refresh."
This plan covers only the two fixes. The graphify-runner refresh is a separate step after them.

Goal: `cd examples/live_test && uv run pytest -q` is green again (today: 2 failed, 217 passed
[measured 2026-10-17, HEAD 66be813]) without moving away from token-based pricing and without the
live-test project importing `agentboard`. No product code (`src/`) changes. No `report.py` change.

## 0. Decisions (architect; the user may overrule any of them)

| ID | Question | Decision | Why |
|---|---|---|---|
| D1 | Failure 1: fix the test or the report? | **Fix the test fixture.** `report.py` stays as main has it. | Main deliberately prices every session from its tokens: Claude Code's `total_cost_usd` misprices `claude-haiku-5-5` about 25x high (`report.py` module docstring, lines 39-50; commit 7a92b4b message). The chaos summary now uses that price (`chaos_report`, `report.py:1496`). A fixture with no token data is what is stale. Falling back to `total_cost_usd` when no tokens are present would bring the 25x figure back into the cap check. |
| D2 | Failure 2: how to keep the drift check against `CORE_TOOL_NAMES` without importing `agentboard`? | **Drop the import from the live-test test; add the cross-check to the ROOT project** (`tests/test_livetest_tool_lists.py`, new), which reads `TURN_EXTRA_DENY` out of `examples/live_test/claude_code/lib.sh`. | This is the pattern the repo already uses: `tests/test_chaos_offline.py:344-347` (`test_the_judge_tools_list_is_the_servers_tool_list`) is a root test that loads live-test code by path and compares it with `agentboard.mcp_server.TOOL_NAMES`. The dependency direction root -> live-test is allowed (`tests/test_livetest_seed.py:18` imports `examples.live_test`); live-test -> `agentboard` is not (`examples/live_test/pyproject.toml:4`). Checking `lib.sh` itself is better than checking a copied constant: `lib.sh` is what actually builds the `--disallowedTools` list. |
| D3 | Add a static guard so the rule cannot be broken silently again? | **Yes: one AST scan test in the live-test suite** (`examples/live_test/tests/test_isolation.py`, new). | The rule at `pyproject.toml:4` had no test; the broken import sat inside a test body (lazy import), so nothing failed until that test ran in the live-test venv, and root CI never runs the live-test suite (`.github/workflows/ci.yml:26-35`). A static scan catches lazy imports in any file. Cost: one ~25-line test. |
| D4 | Wire the live-test suite into CI? | **Not in T-231; offered as follow-up F1 (section 7).** | It is the reason both regressions reached `main`, but it changes CI (a second `uv sync` and job time), which the user has not asked for. |

## 1. Root cause per failure (verified against source, 2026-10-17)

Both fail on HEAD 66be813 and on `origin/main` f36d623 (verifier log
`agent-logs/verifier-merge-main-t230.md`); reproduced here:
`cd examples/live_test && uv run pytest -q <the two node ids>` -> `2 failed`. `origin/main` has no
newer commit touching `examples/live_test` (`git log 66be813..origin/main -- examples/live_test`
is empty after `git fetch`).

### 1.1 `test_claude_code_chaos.py::test_the_summary_counts_tools_spend_and_warns_over_the_cap`

Symptom: the summary prints `US$ 0.000 of cap US$ 0.10`; the test expects `US$ 0.420` and the
over-cap warning.

Where it came from: not 7a92b4b alone but main's merge commit **87c98fa** (conflict in
`report.py`). Its two parents disagree:
* 02a1cc6 (chaos mode, T-228, from 0b001e4): `chaos_report` computed
  `spend = cost(agent, None)[0]` (`report.py:1030` at 02a1cc6), and the old `cost()` summed
  `total_cost_usd` of the `result` events. The test fixture `write_run`
  (`test_claude_code_chaos.py:277-334`) writes exactly that: `"total_cost_usd": cost` on the
  `result` event, no `usage`, no `modelUsage`.
* 7a92b4b (token pricing) removed `cost()` and added `price_agent()` (`report.py:546`), which
  prices each session from per-message `usage` or the result's `modelUsage`
  (`price_session` -> `_price_model`, `report.py:459-543`). It branched before 0b001e4, so it
  never saw `chaos_report`.
* The merge resolved `chaos_report` to `spend = price_agent(agent, None, model).usd`
  (`report.py:1496`) but kept the fixture. With model `claude-haiku-5-5` (in `PRICES`,
  `report.py:136`), no usages and no `modelUsage`, `_price_model` returns without adding anything
  (the `else: return` branch), so spend is 0.000.

What the test is meant to prove (kept): the chaos summary reports spend against the cap and warns
when spend is over it (`report.py:1536-1537`), alongside tool coverage and "No findings.". Since the
merge, "spend" means the token-priced list-price figure, so the fixture must carry tokens.

Probe [measured 2026-10-17, scratch script loading `report.py` by path]: a chaos run whose result
has `modelUsage = {"claude-haiku-5-5": {"outputTokens": 840000}}` and `total_cost_usd = 10.5`
prints `US$ 0.420 of cap US$ 0.10` plus the over-cap warning (840,000 x US$ 0.50/MTok, low tier,
`priced_from` = `modelusage_1h_assumed`); with `outputTokens = 100000` it prints `US$ 0.050` and no
warning, although `total_cost_usd` (10.5) is far over the cap.

### 1.2 `test_claude_code_contract.py::test_a_turn_session_denies_the_servers_other_tools_so_only_publish_is_loaded`

Symptom: `ModuleNotFoundError: No module named 'agentboard'` at
`test_claude_code_contract.py:578` (`from agentboard.mcp_server.server import CORE_TOOL_NAMES`).
Same failure when run the documented way from the repo root
(`uv run --project examples/live_test pytest -q examples/live_test/tests/...`).

Where it came from: commit **7a92b4b** added the test with that lazy import, although
`examples/live_test/pyproject.toml:1-5` already said "No file under `examples/live_test/**`
imports `agentboard`; the tooling reaches AgentBoard only over HTTP (REST + MCP)." The live-test
venv does not install `agentboard`, so the import can never work there.

What the test needs from `agentboard`: only a drift check. The test already asserts the real
behaviour with a hard-coded set (`others`, lines 571-577): the turn program built from `lib.sh`
passes `--disallowedTools` with the five non-publish default-profile tools and not
`publish_status`. The import only adds "and that set equals `CORE_TOOL_NAMES` minus
`publish_status`" (`src/agentboard/mcp_server/server.py:108-115`), so that a change to the
server's default profile is noticed. The list under test lives in `lib.sh:75-80`
(`TURN_EXTRA_DENY`), whose comment already names `CORE_TOOL_NAMES` as its source.

```
src/agentboard/mcp_server/server.py      examples/live_test/claude_code/lib.sh
  CORE_TOOL_NAMES (6 tools) ---- must equal + publish_status ---- TURN_EXTRA_DENY (5)
          |                                                            |
          | NEW root test (agentboard importable)                      | lib.sh:106 writes DENY=(...)
          v                                                            v
  tests/test_livetest_tool_lists.py  ---- reads lib.sh text ---->  turn program -> claude argv
                                                                       |
                       examples/live_test/tests/test_claude_code_contract.py
                       (asserts argv against the hard-coded five; no agentboard import)
```

## 2. Changes (coder, Sonnet 5.5; one pass, sequential)

1. **WHAT:** add an optional `model_usage: dict[str, Any] | None = None` keyword to the fixture;
   when given, the final `result` event also carries
   `"modelUsage": {<the run's model>: model_usage}` (the model is `meta["model"]` after the
   `**meta` merge, `claude-haiku-5-5` by default). Default `None` keeps every other caller's
   output byte-identical (spend 0 as today).
   **WHERE:** `examples/live_test/tests/test_claude_code_chaos.py`, `write_run` (lines 277-334).
   **WHY:** the chaos spend is priced from tokens (D1); the fixture needs a way to supply them.
   Docstring: one line saying `cost` is Claude Code's own `total_cost_usd` (kept as a reference,
   not the spend) and `model_usage` is what the spend is priced from.

2. **WHAT:** change the call to
   `write_run(..., cost=10.5, cap_usd=0.10, model_usage={"outputTokens": 840_000})` and keep the
   four assertions (`Tools covered:** 2/18`, `US$ 0.420 of cap US$ 0.10`, `is over the cap`,
   `No findings.`). Add `assert "10.500" not in text` (Claude Code's figure must not appear as the
   spend). Add a comment: 840,000 output tokens x US$ 0.50/MTok (Haiku 5.5, low tier) = 0.42.
   **WHERE:** same file, `test_the_summary_counts_tools_spend_and_warns_over_the_cap` (line 524).
   **WHY:** restores the test's intent (spend vs cap, over-cap warning) under token pricing;
   `cost=10.5` mirrors the ~25x misprice so the test would fail if spend were taken from it.

3. **WHAT:** new test `test_the_chaos_spend_is_priced_from_tokens_not_claude_codes_estimate`:
   `write_run(..., cost=10.5, cap_usd=0.10, model_usage={"outputTokens": 100_000})`; assert
   `US$ 0.050 of cap US$ 0.10` in the text and `is over the cap` NOT in the text.
   **WHERE:** same file, directly after the test in item 2.
   **WHY:** the regression test for 1.1, from the other side: Claude Code's figure is over the cap
   and the token price is under it, so the test fails if `chaos_report` ever warns from
   `total_cost_usd` again. Item 2 pins "over the cap by tokens"; item 3 pins "not over the cap by
   Claude Code's figure".

4. **WHAT:** delete the two lines `from agentboard.mcp_server.server import CORE_TOOL_NAMES` and
   `assert set(CORE_TOOL_NAMES) - {"publish_status"} == others` (and the blank line between them).
   Keep the hard-coded `others` set and the two argv assertions. Reword the docstring's
   "(CORE_TOOL_NAMES of the server)" to say the set is kept equal to the server's
   `CORE_TOOL_NAMES` minus `publish_status` by the root test
   `tests/test_livetest_tool_lists.py`.
   **WHERE:** `examples/live_test/tests/test_claude_code_contract.py`,
   `test_a_turn_session_denies_the_servers_other_tools_so_only_publish_is_loaded` (lines 557-580).
   **WHY:** obeys `pyproject.toml:4` (D2); the behaviour check stays in the live-test suite.

5. **WHAT:** new root test module, one test,
   `test_the_turn_deny_list_is_the_core_profile_without_publish`: read
   `examples/live_test/claude_code/lib.sh` (path built like `REPORT` in
   `tests/test_chaos_offline.py:54-56`), extract the `TURN_EXTRA_DENY=( ... )` array with
   `re.search(r"^TURN_EXTRA_DENY=\(([^)]*)\)", text, re.MULTILINE)` (assert it matched), split on
   whitespace, and assert: no duplicates; every entry starts with `mcp__agentboard__`; the stripped
   names as a set equal `set(CORE_TOOL_NAMES) - {"publish_status"}`; `"publish_status"` is in
   `CORE_TOOL_NAMES` (so the turn can still publish). Import `CORE_TOOL_NAMES` from
   `agentboard.mcp_server` (the public re-export, `src/agentboard/mcp_server/__init__.py:17`).
   Plain sync test, no fixtures; `from __future__ import annotations` first (ruff
   `required-imports`); module docstring naming T-231 and the rule it protects.
   **WHERE:** `tests/test_livetest_tool_lists.py` (new). Not in `tests/test_chaos_offline.py`:
   that module applies `usefixtures("email_features")` and the asyncio mark to every test
   (`tests/test_chaos_offline.py:52`), which this test does not need.
   **WHY:** keeps the drift check that item 4 removes, in the project where `agentboard` is
   importable and that CI runs (D2).

6. **WHAT:** extend the comment above `TURN_EXTRA_DENY` by one line: "Kept equal to
   CORE_TOOL_NAMES minus publish_status by tests/test_livetest_tool_lists.py (root project)." No
   change to the array or any command.
   **WHERE:** `examples/live_test/claude_code/lib.sh:75-76`.
   **WHY:** whoever edits the list finds the check.

7. **WHAT:** new test `test_no_live_test_module_imports_agentboard`: walk every `*.py` under
   `examples/live_test/` (`project = Path(__file__).resolve().parents[1]`), skipping a file when
   any part of `path.relative_to(project).parts` starts with `.` (the project's own `.venv`,
   `.mypy_cache`, `.pytest_cache`, `.ruff_cache`) or equals `__pycache__`. Check the RELATIVE
   parts only: this worktree lives under `.../AgentBoard/.claude/worktrees/...`, so the absolute
   parts contain `.claude` and would skip every file (reviewer probe: 0 scanned). Parse each file
   with `ast.parse`; collect every `ast.Import` alias and `ast.ImportFrom` module whose first
   dotted part is `agentboard` (relative imports, `level > 0`, are ignored); assert the list of
   `"<path.relative_to(project)>:<line>"` offenders is empty. Also assert
   `scanned >= MIN_SCANNED_FILES`, a module constant `MIN_SCANNED_FILES = 10  # 20 .py files on
   2026-10-17` (a bare `10` is ruff `PLR2004` under both configs, which select `PL`). It guards
   against a wrong root making the test vacuous [measured 2026-10-17: `find examples/live_test
   -name '*.py' -not -path '*/.*' -not -path '*/__pycache__/*' | wc -l` = 20; 21 with this file].
   **WHERE:** `examples/live_test/tests/test_isolation.py` (new), module docstring quoting the
   `pyproject.toml:4` rule in words. Keep the literal strings `from agentboard` and
   `import agentboard` out of the docstring and comments of this file and of item 5's file, or
   verification step 6's grep reports them (advisory A2).
   **WHY:** D3. Fails on today's tree (the import in item 4), passes after item 4: the regression
   check for 1.2. Do not use `git ls-files` (the verifier runs on `git archive` exports).

8. **WHAT:** coder log `agent-logs/coder-t231.md`: gstack skill used, graphify queries (or why
   none), commands run with their tails, and "Graph stale: graphify-out not refreshed
   (graphify-runner only)".

No other file changes. Not touched: `report.py`, `run_chaos.sh`, `src/`, both `pyproject.toml`,
both `uv.lock`, CI.

## 3. Verification (coder runs all; plan reviewer re-runs 1-3)

Run from the worktree root unless stated. Baselines [measured 2026-10-17, HEAD 66be813]:
live-test suite 2 failed / 217 passed; root `uv run pytest --collect-only -q` collects 3,536.

1. Red-before-green:
   * Write item 7 before item 4 and see it fail naming `tests/test_claude_code_contract.py:578`.
   * After items 1-3, temporarily change `report.py:1496` to
     `spend = claude_code_cost(agent, None)`, run items 2-3's tests and see both fail, then
     `git checkout -- examples/live_test/claude_code/report.py` (T-231 does not otherwise edit
     that file) and record it in the log.
   * Write item 5 before item 6, remove `mcp__agentboard__whoami` from `TURN_EXTRA_DENY`, run
     `uv run pytest -q tests/test_livetest_tool_lists.py` and see it fail, then
     `git checkout -- examples/live_test/claude_code/lib.sh` and apply item 6.
   Then:
   `cd examples/live_test && uv run pytest -q "tests/test_claude_code_chaos.py::test_the_summary_counts_tools_spend_and_warns_over_the_cap" "tests/test_claude_code_contract.py::test_a_turn_session_denies_the_servers_other_tools_so_only_publish_is_loaded"`
   -> 2 passed.
2. Full live-test suite: `cd examples/live_test && uv run pytest -q` -> 0 failed, 221 passed
   (217 + the 2 fixed + item 3 + item 7). Also the documented root form:
   `uv run --project examples/live_test pytest -q examples/live_test/tests` -> same counts.
3. Root CI gate, as `.github/workflows/ci.yml:26-35` runs it:
   `uv sync --frozen`; `uv run ruff check .`; `uv run ruff format --check .`;
   `uv run mypy src tests examples`; `uv run pytest --cov=agentboard --cov-fail-under=85 -q`
   -> 3,537 collected (3,536 + item 5), 0 failures, coverage >= 85%.
   `git diff examples/live_test/claude_code/lib.sh` shows only the item 6 comment line, and
   `git diff examples/live_test/claude_code/report.py` is empty.
4. Live-test project lint and types, in its own env:
   `cd examples/live_test && uv run ruff check . && uv run ruff format --check .`
   (mypy for these files is covered by the root `mypy src tests examples` in step 3).
5. Locks unchanged: `uv lock --check && uv lock --project examples/live_test --check`;
   `git status --short` shows no change to `uv.lock`, `examples/live_test/uv.lock` or either
   `pyproject.toml`.
6. Rule check: `grep -rn "import agentboard\|from agentboard" examples/live_test --include='*.py'`
   -> no output.
7. `git status --short` lists only: the two edited live-test tests, `lib.sh`, the two new test
   files, `agent-logs/coder-t231.md` (plus this plan, the INDEX row, the architect log,
   `agent-logs/plan-reviewer-t231.md`, and the
   untracked files that were there before: `agent-logs/verifier-merge-main-t230.md`, `compass*.md`).
   Nothing under `graphify-out/` (restore `graphify-out/cache/last_query_stamp` with git if a
   query touched it).

## 4. Risks

* R1: item 7 scans the filesystem. A future vendored file or a generated `.py` under
  `examples/live_test/` that legitimately mentions `agentboard` in an import would fail it; that
  is the rule working. A `.venv` created inside the project is skipped by the dot-prefix rule.
* R2: item 5 parses a shell array with a regex. If `TURN_EXTRA_DENY` is ever built dynamically
  (not a literal `( ... )` block), the `re.search` assertion fails loudly with a clear message
  rather than passing vacuously.
* R3: items 2-3 pin exact strings (`US$ 0.420`, `US$ 0.050`) that depend on the Haiku 5.5 rates in
  `PRICES` (`report.py:136-141`). A price-table change breaks them; the comment in item 2 shows the
  arithmetic so the fix is obvious.
* R4 (out of scope, not the same root cause): one flaky run of
  `test_claude_code_chaos.py::test_call_watchdog_ends_the_session_at_the_cap` raised
  `PermissionError: [Errno 1]` from `os.killpg` in the `finally` of `run_group`
  (`test_claude_code_chaos.py:77`, which suppresses only `ProcessLookupError`); it passed 4 reruns
  (verifier log, item 3). Likely the macOS `killpg` EPERM on a group whose members have all
  exited, which `examples/waiter/waiter.py:383-410` already handles in product code. If it shows
  up while verifying T-231, rerun once and record it; do not fix it here (follow-up F2).
* R5 (out of scope, user-relevant): the live chaos run caps spend with Claude Code's own
  `--max-budget-usd "$CAP_USD"` (`lib.sh:196`), which uses the mispriced `total_cost_usd`. So a
  Haiku 5.5 chaos run stops at roughly 1/25 of `CAP_USD` in list-price terms, while the report
  (after this fix, and since 87c98fa) compares the token-priced spend with `CAP_USD`. Safe
  direction (stops early), but the cap means different things in the runner and the report.
  Follow-up F3.

## 5. NOT in scope

* Any change to `report.py` pricing or to the chaos runner (D1; R5 is F3).
* Wiring the live-test suite into CI (D4, F1).
* The `killpg` watchdog flake (R4, F2).
* The graphify-runner refresh (separate step of the user's directive, after the code review).
* `docs/CHANGES_vs_main.md`: these are fixes to main's own tests; nothing this branch adds or
  changes relative to main's intended behaviour.

## 6. What already exists (reused)

* Root-test-checks-live-test-code pattern: `tests/test_chaos_offline.py:54-56, 344-347`.
* Public `CORE_TOOL_NAMES` re-export: `src/agentboard/mcp_server/__init__.py:17-19`.
* The fixture builder `write_run` and the report's own pricing (`price_agent`), unchanged.

## 7. Follow-ups (for the orchestrator to offer, not part of T-231)

* F1: add a CI job running `uv sync --frozen --project examples/live_test` and the live-test
  suite, so live-test regressions stop reaching `main` unseen.
* F2: make `run_group`'s `finally` in `test_claude_code_chaos.py` tolerate `PermissionError` the
  way `waiter.py` does (after an `/investigate` flake pass).
* F3: decide whether the chaos runner's `--max-budget-usd` should be scaled for the Haiku 5.5
  misprice or the report should also show Claude Code's figure next to the cap.

## Engineering review (gstack `/plan-eng-review`, 2026-10-17)

Run by the T-231 architect sub-agent (Opus 5.5). The preamble reported `SESSION_KIND: interactive`,
but no human answers inside a sub-agent and no AskUserQuestion tool exists here, so every decision
point took the recommended option, recorded in section 0 (same practice as T-230). The one-time
proactive-suggestions prompt from the preamble was left unanswered (deferred to the next
interactive run).

Scope challenge. What exists: section 6. Minimum change: one fixture keyword, one test call, one
new test, two deleted lines, one comment line, two new small test files. Complexity: 5 changed or
new code/test files (2 edited tests, `lib.sh` comment, 2 new tests) [counted from section 2], 0 new
classes: under the 8-file gate, no complexity question. Scope accepted as-is.

Reality rows:
* REALITY: premise-table pass, every claim in section 1 carries a file:line or a measured command;
  unverified=0 `report.py:1496`
* REALITY: already-done pass, `origin/main` (fetched 2026-10-17) has no commit after f36d623 under
  `examples/live_test`, and its contract test still has the import `test_claude_code_contract.py:578`
* REALITY: surface-check pass, every command is the CI's own (`ci.yml:26-35`) or the
  `pyproject.toml:7-10` run forms; `uv lock --check` / `--project` were used in T-230 section 4
* REALITY: binding-decisions pass, no branch decisions recorded; CLAUDE.md rules (no graphify-out
  writes, no branches or pushes, gstack + graphify) respected `CLAUDE.md`
* REALITY: numbers pass, 217/2, 3,536 and the probe values are tagged [measured]; 221 and 3,537
  are derived from them `docs/PLAN_T231_live_test_fixes.md` section 3
* REALITY: deferred-asks pass, the directive's second half (graph refresh) is a separate step,
  section 5
* REALITY: pr-count n/a, no PR or push asked; work stays uncommitted in the worktree

Section 1, architecture: one finding, the dependency direction. Fixed by D2 (root -> live-test
only). No runtime path changes. Section 2, code quality: no issues; the fixture keyword defaults to
today's behaviour. Section 3, tests: each fix has a regression test that fails before it (items 3
and 7, verification step 1), plus a mutation check for item 5. Section 4, performance: n/a (adds
three sub-second tests; item 7 parses ~20 small files).

Failure modes: item 5 regex no longer matches -> loud assertion (R2); a `.venv` inside the
project -> skipped (R1). No silent failure without a test: no critical gap.

Worktree parallelization: sequential implementation, no parallelization opportunity.

Outside voice: codex not run (not installed per T-230; not available in this sub-agent). The Opus
5.5 plan reviewer is the independent check.

## Implementation Tasks

- [ ] **T1 (P1, human: ~30min / CC: ~5min)** - live-test tests - chaos fixture priced from tokens
  (items 1-3)
  - Files: `examples/live_test/tests/test_claude_code_chaos.py`
  - Verify: section 3 steps 1-2
- [ ] **T2 (P1, human: ~45min / CC: ~10min)** - live-test isolation - drop the import, root
  cross-check, static guard (items 4-7)
  - Files: `examples/live_test/tests/test_claude_code_contract.py`, `tests/test_livetest_tool_lists.py`,
    `examples/live_test/claude_code/lib.sh`, `examples/live_test/tests/test_isolation.py`
  - Verify: section 3 steps 1-3, 6
- [ ] **T3 (P1, human: ~20min / CC: ~5min)** - verification and log (item 8)
  - Files: `agent-logs/coder-t231.md`
  - Verify: section 3 steps 1-7

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | not run | - |
| Outside Review | codex (`/plan-eng-review` outside voice) | Independent 2nd opinion | 0 | unavailable (codex not installed) | - |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES OPEN (all mapped to tasks) | 1 issue (dependency direction, D2), 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | n/a (no UI) | - |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | not run | - |

- **OUTSIDE COVERAGE:** codex unavailable; the Opus 5.5 plan reviewer is the independent check.
- **VERDICT:** ENG reviewed once; the one finding is folded into T2. Status stays ISSUES OPEN until
  implemented and the plan reviewer has passed it.

NO UNRESOLVED DECISIONS

## Plan review (plan-reviewer-t231)

Reviewer: plan-reviewer-t231 (Opus 5.5), 2026-10-17, gstack `/plan-eng-review` (sub-agent run; no
human and no AskUserQuestion, so every decision point took the recommended option). Evidence kind:
live runs of the live-test suite on HEAD 66be813, static reads of the cited source and commits, and
scratch probes in the session scratchpad that load `report.py` / `lib.sh` / `agentboard` by path
(no repo file changed; `git status` identical before and after).

**Verdict: CHANGES REQUIRED.** Root causes, decisions D1-D4, the fix design and the scope are right,
and every proposed test can fail. Two plan items would trip the coder as written (one gives a
vacuous or confusing scan, one fails ruff) and one list is incomplete. All three are text edits to
this plan; no design change, and no second plan review is needed once they are applied.

### Required changes

1. **Item 7 (static guard), the dot-prefix skip rule.** Problem: "skipping any path with a part that
   starts with `.`" does not say which parts. Checked on `Path.parts` of the absolute path, every
   file is skipped, because this worktree lives under `.../AgentBoard/.claude/worktrees/...`.
   Probe [measured]: scan with absolute parts -> `(0 files, [])`; with parts relative to the project
   -> `(20 files, ['tests/test_claude_code_contract.py:578'])`. The `>= 10 files` assertion would
   then fail on every tree, and the coder has to guess why. Fix: say "skip a file when any part of
   `path.relative_to(project).parts` starts with `.` or equals `__pycache__`", and report offenders
   with that same relative path. Evidence: worktree path (`git rev-parse --show-toplevel`),
   `docs/PLAN_T231_live_test_fixes.md:158-167`.
2. **Item 7, the `>= 10 files` assertion fails ruff.** Problem: both ruff configs select `PL`, so a
   bare `assert scanned >= 10` is `PLR2004 Magic value used in comparison` [measured:
   `ruff check --stdin-filename examples/live_test/tests/test_isolation.py` and the same under the
   root config]. Verification step 4 (and root step 3) would fail. Fix: name the floor as a module
   constant (`MIN_SCANNED_FILES = 10  # 20 .py files on 2026-10-17`) and compare against it (the
   other live-test test files use a file-level `# ruff: noqa: PLR2004` instead; the constant is
   clearer for one number). Evidence: `examples/live_test/pyproject.toml:46` (`select = [... "PL" ...]`),
   `pyproject.toml:48`, `examples/live_test/tests/test_claude_code_chaos.py:1`.
3. **Section 3, step 7 (expected `git status`).** Problem: the list omits
   `agent-logs/plan-reviewer-t231.md` (this review's log), so a literal coder will report an
   unexpected file. Fix: add it to the "plus" list. Evidence: `docs/PLAN_T231_live_test_fixes.md:214-216`.

### What was checked and holds

* **Reproduction.** `cd examples/live_test && uv run pytest -q` -> `2 failed, 217 passed`, the two
  node ids in the brief; the contract failure is `ModuleNotFoundError` at
  `test_claude_code_contract.py:578`.
* **Root cause 1 (chaos).** `chaos_report` prices `spend = price_agent(agent, None, model).usd`
  (`report.py:1496`); at 02a1cc6 it was `spend = cost(agent, None)[0]` (`report.py:1030` there);
  7a92b4b has no `chaos_report`; 87c98fa is the merge of 7a92b4b and 02a1cc6 with a `report.py`
  conflict. `write_run` writes only `total_cost_usd` on the `result` event and no `usage` on
  messages (`test_claude_code_chaos.py:277-334`), so `price_session` finds no calls and no
  `modelUsage` and `_price_model` returns (`report.py:459-500`): spend 0.000. Confirmed.
* **Root cause 2 (contract).** `git log -S` puts the import in 7a92b4b only; the rule is
  `examples/live_test/pyproject.toml:4-5`; the live-test venv has no `agentboard`.
* **Fix 1 keeps intent, with correct prices.** Probe with the plan's exact inputs: as-is ->
  item 2 `US$ 0.420 of cap US$ 0.10` + over-cap warning + no `10.500`; item 3 `US$ 0.050`, no
  warning. 840,000 x US$ 0.50/MTok = 0.42 matches `PRICES["claude-haiku-5-5"]` low tier
  (`report.py:136-141`); with no input tokens the call is in the low tier. The run's model equals
  `meta["model"]`, so the model is the session's main model (`report.py:522`), not a side model.
* **Fix 1 tests can fail.** Mutant `spend = claude_code_cost(agent, None)` (the plan's own
  red step; the function exists, `report.py:343`): item 2 FAIL (`US$ 10.500`), item 3 FAIL
  (`US$ 10.500`, warning present).
* **Fix 2 keeps intent.** The live-test test still asserts the turn argv denies exactly the five
  non-publish tools and not `publish_status`; the only base `DENY` is `WebFetch WebSearch
  Bash(curl:*)` (`run_pilot.sh:141`), so every `mcp__agentboard__` deny comes from
  `TURN_EXTRA_DENY` (`lib.sh:77-80`, emitted at `lib.sh:106`), which is what item 5 parses.
* **Item 5 catches drift.** Probe in the root env with the plan's regex and asserts: as-is PASS;
  drop `whoami` FAIL (drift); add `publish_status` FAIL (drift); duplicate FAIL; a dynamic
  `$(...)` entry FAIL (prefix). `CORE_TOOL_NAMES` is exported at `mcp_server/__init__.py:17,19`
  and is a 6-tuple including `publish_status` (`server.py:108-115`). The chain CORE <-> `lib.sh`
  (root, in CI) and `lib.sh` <-> hard-coded `others` (live-test) covers drift; `TOOL_NAMES` vs the
  judge's `ALL_TOOLS` is already covered by `tests/test_chaos_offline.py:344-347`.
* **Item 7 can fail.** Probe (relative parts): today's tree -> offender
  `tests/test_claude_code_contract.py:578`; a scratch tree with a lazy `import agentboard.db`
  inside a function and a `from agentboard import ...` -> both flagged; `from . import agentboard`
  and `import agentboard_livetest` -> not flagged (correct). 20 `.py` files today (matches the plan).
* **Scope.** Items 1-7 touch only the two failing tests, two new tests, one `lib.sh` comment and the
  log. F1 (CI), F2 (`killpg` flake), F3 (`--max-budget-usd` on the mispriced figure, `lib.sh:196`)
  are recorded only. No `src/`, `report.py`, lock or pyproject change.
* **Verification list.** Complete: both node ids, full live-test suite (both run forms), the CI
  gate exactly as `ci.yml:26-35` (sync, ruff, format, `mypy src tests examples`, pytest with
  `--cov-fail-under=85`), live-test ruff/format, both `uv lock --check` (both pass today: 65 and 46
  packages), the grep rule check (today: only `:578`; it does not hit the project `.venv`) and
  `git diff` checks on `lib.sh`/`report.py`. Counts: 221 = 217 + 2 + 2; root testpaths is `tests`
  only (`pyproject.toml:86`), so the root total is 3,536 + 1 = 3,537. Root ruff applies the nested
  `examples/live_test/pyproject.toml` config to live-test files, and root mypy covers them.

### Advisory (not required)

* A1: no test pins "a session with `total_cost_usd` but no tokens prices to 0, not to Claude Code's
  figure" (the fallback D1 rejects). Low value: real `result` events always carry `modelUsage`.
* A2: keep the literal strings `from agentboard` / `import agentboard` out of the new files'
  docstrings and comments, or verification step 6's grep reports them (the AST guard would not).

### Test coverage (proposed tests, after the required changes)

```
CODE PATH                                             TEST
chaos_report spend (report.py:1496)
  ├── tokens, over cap                   [★★★] item 2 (0.420 + warning + no 10.500)
  ├── tokens under cap, CC figure over   [★★★] item 3 (0.050, no warning)  <- regression for 1.1
  └── no tokens, CC figure only          [GAP] A1 (advisory)
turn argv --disallowedTools (lib.sh:106)
  └── five non-publish tools, no publish [★★ ] contract test (item 4)
TURN_EXTRA_DENY vs CORE_TOOL_NAMES       [★★★] item 5 (drift, dupes, prefix, no match)
live-test never imports agentboard       [★★★] item 7 (lazy + top-level, floor on file count)
```

Outside voice: codex not installed; no native fallback spawned (this reviewer is the independent
check). Deviation from the skill: the brief says to append this section, so it follows the
architect's `## GSTACK REVIEW REPORT` (same as T-230); no `gstack-review-log` entry was written.

### Re-review (revision 2)

plan-reviewer-t231, 2026-10-17. **Verdict: APPROVED.** I checked each change against the plan text:

1. Item 7 now skips on `path.relative_to(project).parts`, with the reason given, and reports
   offenders by that relative path (lines 164-172). `parents[1]` from
   `examples/live_test/tests/test_isolation.py` is the project directory. Resolved.
2. Item 7 now compares `scanned >= MIN_SCANNED_FILES`, a module constant (lines 172-174). A stub
   in that shape passes `ruff check` under the live-test config [measured]. Resolved.
3. Section 3 step 7 now lists `agent-logs/plan-reviewer-t231.md` (lines 225-228). Resolved.

A2 (lines 178-180) restricts only docstrings and comments, so item 5's real
`from agentboard.mcp_server import CORE_TOOL_NAMES` stays allowed. Step 6's grep covers only
`examples/live_test`, so it never scans item 5's root file. Nothing new was introduced, and the
rest of the plan is unchanged: items 1-6, the counts (221 / 3,537) and the red steps. A1 was not
taken; that is acceptable (advisory).

# reviewer-t237 (code review, 2026-10-20)

Task: report-only code review of the T-237 implementation (plan `docs/PLAN_T237_recheck_wait.md` Revision 2, coder
log `agent-logs/coder-t237.md`).
Model: Opus 5.5 (`claude-opus-5-5`). Ran alone, with no parallel agents.
No source, test or doc edits, and no commits. Scratch files are in `<scratchpad>/t237-review/`.

## Verdict: APPROVE WITH NITS

There are no blockers and no majors. The clamp is correct, applied once, and visible on every face I checked,
including a real HTTP probe over REST and over MCP. The new boundary tests kill a no-clamp mutant. What remains is
documentation bookkeeping, plus one README sentence that the approved smoke run has to close.

## How T-237 was isolated from T-236

The coder saved the T-236 snapshot (`scratchpad/t236.diff`). I applied it to `git archive HEAD` in
`t237-review/base/` and compared that with the working tree. Exactly 21 files differ, all of them in T-237 scope:
- 4 source files: `status_service.py`, `config.py`, `consensus.py`, `llms_txt.py`;
- 2 example files: `demo_agent/agent.py`, `pilot30.env`;
- `.env.example`;
- 7 doc files: `README.md`, `demo_agent/README.md`, `claude_code/README.md`, ADDENDUM, SPECS_T115, ARCHITECTURE,
  CHANGES;
- 7 test files: `test_config`, `test_consensus`, `test_demo_agent`, `test_llms_txt`, `test_policy`,
  `test_status_service`, `test_status_trust`.

No T-236 hunk was touched, and CLAUDE.md, INDEX.md and compass*.md are unchanged.

## What I checked

### Clamp, applied once and stored

`_check_observation` (`status_service.py:342-369`) runs `in_future`, `too_old` and `before_turn` on the sent value,
unchanged and in the same order. It then sets `stored = min(observed_at, now)`, applies `not_newer` to `stored`,
and returns it.

`_publish_new` is the only caller (grep finds `:1279` plus the two pure calls in T-3). It writes
`observed_at=stored_observed_at` (`:1302`) and `created_at=moment`, so INV-15 holds exactly
(`observed_at <= created_at`).

- **Regular, single-verify and batch turns** share this one path.
- **Batch floor:** `created_before=batch_start` is unchanged.
- **Idempotent retry:** `_replay_if_stored` returns the stored row before any check, and `_request_hash` still
  uses the sent value. `test_a_replayed_clamped_publish_returns_the_stored_row` covers this.

### The four rules and the floor are unchanged

The diff touches only the `not_newer` operand and the return value.

### INV-15 on every face (live HTTP probe, `t237-review/probe.py`)

Setup: a scratch server with `pilot30.env`, port 8797, DB `t237-review/probe.db`.

- **REST publish** with `observed_at = now + 25 s`: 201. The response came back as the receipt time (sent − 24.993 s,
  inside the request window).
- **Verification turn:** seen 5.31 s after the publish (`rotation.assigned mode=verify`, R = 5).
- **MCP `publish_status`** with `now + 25 s`: the result's `observed_at` was the receipt time.
- **REST history and `latest`:** `observed_at == created_at` for both rows.
- **Server log:** `status.published observed_at_clamped_s` was 24.993 and 24.995. There were 0 `not_newer` or
  `stale_observation` entries.
- **Shutdown:** the server was stopped by its listener PID (32642). Port 8797 was confirmed closed and both PIDs were
  gone.
- **Webhooks:** checked by reading the code, not live. `webhooks/sender.py:284` reads the row.

### Tests measure the margins

- **Green run:** `pytest tests/test_status_trust.py tests/test_status_service.py::TestObservationClamp
  tests/test_config.py tests/test_llms_txt.py tests/test_policy.py::TestRecheck tests/test_consensus.py`
  gave 344 passed.
- **Mutation run:** a scratch plugin (`t237-review/mut/t237mut.py`) restored the pre-T-237 behaviour (no clamp). The
  T-237 tests then gave **8 failed, 10 passed**. The failures were:
  - the fast-publisher cases (parallel, serial, regular member);
  - the `s = 6.999` liar boundary;
  - TestInv15;
  - three TestObservationClamp tests.
  The guards that pass on both trees (honest margin, D2, RC-4, realistic batch replay, the past/replay cases) pass by
  design.
- **Boundary arithmetic re-checked:** P = T0+10, V = P+5, look V+2, vote published V+3.
  - Honest claim (look P−4): s < 11 accepted, 11 → `not_newer`.
  - Lying claim (`now + S`, stored P): s < 7 accepted, 7 → `not_newer`.
  - RC-4 vote at P−1 is accepted; D2 vote at P−6 → `not_newer`.
  The serial variants really run the serial flow, because `_turn` asserts `current_assignee_id`.

### `recheck_timedelta` removal

It has zero references in `src/`, `tests/` and `examples/`, and the `timedelta` import was dropped. It was not in
`__all__`, so there is no change in behaviour.

### Window rules

E-2 is unchanged in code. It is 1455 at the defaults (7200 ≥ 1455) and 128 in the pilot. E-4, freshness and the
tick checks are untouched. `test_boundary_values_pass` pins the 1455 bound.

### Wording

- "a few seconds later" is at `llms_txt.py:122`, with a negative assertion in `test_llms_txt.py:560`. The cap test
  passes.
- No live "2 minutes", "120 seconds" or "(120 s" text remains outside history files.
- README changes are only at :29 and :71. The first-person voice is kept ("the defaults I describe above"), and the
  smoke numbers, cost and charts are untouched.

## Findings (all INFORMATIONAL; none blocks the gate)

1. `README.md:71` (confidence 9): the paragraph now says the runs used "a 5 second verification recheck". The numbers
   under it still come from the T-235 runs at 30 s. This follows the plan as the user confirmed it (Q5), but it is
   only true once the approved smoke run updates the numbers. **Close it with the Q5 step before any commit.**
2. Deviation 5 is wrong (confidence 9). §17 does have M-rows, in the form `| date | M-n | ...`, up to
   `| M-23 |` at `DESIGN_ADDENDUM.md:1156`. The coder's grep searched for `| M-2x |` in the first column. Add M-24
   (2026-10-20 | §3.2/§3.4/§20.13/§21 | clamp, E-1/W-1 retired, R 120 → 10 | T-237 |
   `status_service._check_observation`, `config._trust_model_problems`). M-24 should also name M-7 (:1139) as the
   row it supersedes.
3. `docs/SPECS_T115.md:347` (the W-1 row) has no "retired by T-237" note. :390-394 still list
   `VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS` as a check to document. The plan (3.6) asked for one clause
   each.
4. `docs/CHANGES_vs_main.md:323-324`: "## 15." follows the last paragraph with no blank line, because the old file had
   no trailing newline. It renders, but it is inconsistent with the other sections.
5. `DESIGN_ADDENDUM.md` §21.3 tags the margin formula `[estimated]`. The formula is derived, not estimated; the tag
   belongs on numbers only. Wording nit.
6. Test nits (confidence 7):
   - The parallel variant of `test_a_fast_publisher_does_not_block_a_correct_validator` checks that each vote was
     counted. It does not check that the claim ends `corroborated`, which plan 4.1 named.
   - TestInv15's closed-form assertion `is_accepted == (min(sent_b, now_b) > stored_a)` restates the implementation.
     The real checks are the `e_b >= 0` assertion and the `stored_a <= publish` assertion, and those are what killed
     the mutant.
7. `examples/demo_agent/README.md:36`: an unwrapped long line (style only).

## Deviations

| # | Deviation | Verdict |
|---|---|---|
| 1 | N-2 recorded as a §21.8 history entry; FIX_PLAN unchanged | Acceptable. This is what N-2 asked. |
| 2 | The `serial_rounds` fixture reads the marker | Acceptable. Same pattern as `tests/test_consensus.py`, and needed because conftest pins only `parallel_rounds`. |
| 3 | 10 s lease in the W-1 replacement test | Acceptable. `ck_task_queues_lease_range` requires lease ≤ interval, and the test is about the interval. |
| 4 | The coder's probe was in-process only | Covered now by my HTTP probe over REST and MCP (above). |
| 5 | No M-24 row | Not acceptable as reasoned; see finding 2. Docs-only fix. |

## Gate integrity

There is no gstack-gate-diff run for a T-237-only scope: the helper diffs against the base and would mix in T-236.
I read every T-237 test hunk by hand instead.
- The removed assertions are exactly the retired E-1 case and the W-1 warning, and W-1 is replaced by
  `test_interval_below_clock_skew_no_longer_warns`.
- The warning count went from 2 to 1 because W-1 is retired.
- The constants follow the new default: 120 → `settings.verification_recheck_seconds`, 1565 → 1455, and the
  `(4, 4)` param.
- No skip, retry, timeout or loosened tolerance was added.

## Skills and tools

- gstack `/review`, run in report-only mode as the caller required: no Fix-First edits and no commits. I did not
  dispatch Review Army specialists or a separate adversarial agent, because CLAUDE.md allows one task at a time and
  this was a single report-only reviewer task. I took the adversarial and `/cso` angles myself: the timestamp trust
  boundary, the margins under a lying publisher, and the replay and laundering paths.
- graphify: no query. The scope was a known list of 21 files and their callers, found by grep (`_check_observation`
  callers, `recheck_timedelta`, the wording sweep).
- Graph stale: this log is new. Only a graphify-runner refreshes `graphify-out/`, and I did not touch it.

## Plan review of T237-F1 (README numbers and doc nits), 2026-10-20

Opus 5.5; ran alone. gstack `/plan-eng-review` in delta mode. No graphify query: every file and line target was
known.

**Verdict: APPROVED**, with three fold-in notes. The full text is in the plan under "### Review (T237-F1)".

- Recomputed from `metrics.json` (20261019 scaling, 5/8/10/12, and 20261020 5v5):
  - costs, shares, savings, per-agent costs, tokens, calls, visits, medians and agents detected;
  - totals $2.13 and $0.35, cache shares 86% and 79%, ToolSearch 0;
  - step-table seconds, earlier-series ranges, wrong and boundary readings, sealed windows, Claude Code 2.1.165
    and the report.py rates.
  0 mismatches. Every cost is token-priced.
- Charts: the 20261019 SVGs exist, are self-styled and have no scripts or external references, so they render on
  GitHub.
- F1-3 code facts verified: `RevealReason` includes `closed`, `parse_ai_model` rules and its 422 codes, MCP
  `ai_model` on create and join, R = 10, demo `min(30, 10)`.
- Notes:
  - README anchor :248 → :257;
  - §21.3 has no numbers, so drop `[estimated]`;
  - the moved "(see the limits below)" must point at the 2026-10-16 boundary sentence.

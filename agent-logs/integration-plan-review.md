# Local UI/main integration plan review

Verdict: APPROVE — revised plan reviewed 2026-10-23.

Reviewed `docs/PLAN_ui_main_integration.md` and `agent-logs/integration-plan.md` against `AGENTS.md` and bounded known-path evidence. Used gstack `/plan-eng-review`; narrowed to local merge correctness per the user's instruction. No code edits, real merge, staging, commit, fetch, push or tests were performed.

Model attribution corrected: the user confirms the parent spawn explicitly selected `model: "gpt-6-astra"` and the tool accepted it. This reviewer satisfies the required Astra role; no model selection inside the child session is needed. The five-second-bounded preamble returned no protocol/status output; continued degraded. Run `/gstack-upgrade`. No onboarding or broad architecture work was undertaken.

## Resolved finding (review history)

1. **[P1] (confidence: 10/10) Pin the authorized merge inputs.** `docs/PLAN_ui_main_integration.md:5` says “otherwise `git fetch origin main`, recording the resulting SHA”; line 7 then says “`git merge --no-ff --no-commit origin/main`” and “Reassess if either SHA changes.” This permits the execution to incorporate a newer main tip instead of the exact commit authorized by the user. Require HEAD to equal `de6ad43210cb5a899f434243fae60121b9d76422`, and use `578b97b9a1dac00821201bf328a0838007c479e2` directly for merge-base, merge-tree, merge and parent verification. Stop and return for scope review if the UI HEAD differs; a newer remote tip must not silently replace the target. Compare both resulting parents against these fixed values, not a newly fetched value. RESOLVED: the planner revised steps 1, 2 and 7 to pin both full SHAs, prohibit substitution of a moving remote ref, abort/reassess on UI HEAD drift, and verify the exact resulting parents. This reviewer did not edit the plan.

## Checks that passed

- **Exact current inputs:** HEAD and origin/main resolve to the two expected full SHAs above. Merge base is `812c0f364251ef16038ec7eb16c3a79282a4bc15`.
- **Conflict and INDEX retention:** a fresh read-only three-tree preview has exactly one conflict region, in `docs/INDEX.md`. Step 3 correctly retains T234/T235/T237 (including T236), UI T238/T241/T243 and other rows. README semantic inspection is included. No whole-parent checkout is proposed.
- **Dirty state:** status shows modified `graphify-out/cache/last_query_stamp`, untracked `.codex/hooks.json`, and the two planning files. Main has no delta from the merge base for the dirty cache path or `.codex/`. Exact-byte/mode/symlink backup, collision checks, explicit staging and post-commit comparison are appropriate. Backup execution remains future work. Incoming tracked graph changes and local graph dirt are correctly distinguished.
- **Required backend model registration:** main's `api/schemas.py:211,219` requires `ai_model` for create/join; `mcp_server/server.py:720,772` likewise requires it and forwards it. `membership_service.py:301` parses it, and line 350 handles a new membership life. Step 4 covers those interfaces, policy, storage, schema compatibility and owner-only serialization. It does not reduce the change to a UI label.
- **Unified Account:** current `account.js:85` embeds Me; its unmount calls `membershipView.unmount()`. Main adds the model detail line to Me and nullable normalization to `readMembership`. The plan explicitly preserves both behaviors, text-safe rendering and cleanup. Existing `account-composition.test.mjs` covers embedding, independent errors, filtering, late responses and cleanup; the plan appropriately requires model present/absent/untrusted cases through the composed Account boundary.
- **Parallel evaluator display:** main's model delta adds plural evaluators, legacy fallback, null-assignee batch recognition and own-agent detection; queue rendering lists validators. Main's `model.test.mjs:227,235` and `queue-view.test.mjs:208` exercise these behaviors. Step 4 retains them together with the UI layout and sealed presentation, and step 6 requires combined-parent assertions.
- **Certifi:** the UI lock has `2026.10.19`, while main has `2026.7.22`; the difference includes source artifacts and SHA-256 hashes. Step 5 correctly preserves the UI repair while keeping main's pyproject changes. Frozen sync and strict audit are future gates, not claimed passes.
- **Meaningful verification:** step 6 matches the current root CI commands and adds the JS suite and local fixture browser checks. It requires combined behavior, owner/public isolation and lifecycle assertions rather than counts alone. No production database reset or paid live run is required.
- **Local merge commit:** step 7 requires candidate review, affected rechecks, no unmerged entries, explicit staging, two-parent verification and ancestry checks. It correctly stops before push/PR changes. The revised step now verifies both fixed parent SHAs and ancestry against the authorized incoming commit.

## Review scope and verification map

Scope accepted: reuse the two existing implementations; resolve the known documentation conflict and only demonstrated integration regressions. No new classes/services, extraction, benchmark or deployment is needed. Code quality: no additional blocking finding; `readConsensusRound` in step 4 is actually `readRound` in main, already handled by the plan's explicit function-name verification instruction. Performance: no new performance design is proposed; preserve existing batch and polling behavior, with no performance claim made here.

```text
REST/MCP create or join -> required ai_model -> validation -> membership life
  -> owner /v1/me -> readMembership -> embedded Me -> unified Account
     verify present / absent / hostile text / late response / cleanup

parallel lease batch -> round + worker(null assignee) -> readRound/rotationView
  -> queue + consensus + public consumers
     verify plural / legacy / own validator / sealed until completion

fixed parents -> merge preview -> INDEX union -> candidate verification/review
  -> explicit staging -> two-parent local commit -> dirty-state comparison
```

These are execution acceptance requirements, not test results. Tests were inspected but not run; no merged candidate exists. No additional tests or TODO work is proposed beyond the plan's required regression checks. Work remains sequential: preservation, merge, resolution, semantic verification, tests, review, commit.

Graphify orientation was skipped under the user's known-path exception. No graph queries or writes ran. **Graph stale** after this review-document addition; refresh belongs to the graphify-runner.

This is the separate Astra plan review confirmed by the parent spawn. No additional outside provider was run. Gstack helper review-log/read-back protocol is not claimed completed; this file is a persisted review artifact, not a successful gstack approval record. No global skill state or configuration was changed.

## Revision acceptance

Re-read the complete revised plan and planner log. The bounded SHA correction is satisfied: HEAD is checked before execution and immediately before merge; merge-base and preview use pinned commits; merge uses the incoming full SHA; later origin/main movement cannot expand scope; final parent checks use both authorized full SHAs. Preservation, semantic integration, certifi, verification and local-only scope remain intact. No open findings. Approval covers the plan; implementation and candidate verification remain future execution gates.

Reviewed plan SHA-256: `8c24f1eefb79045b559a9d384f0aadaf7df0cd3360bb9990d55f3a8c29bbb06a`.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|---|---|---|---|---|---|
| Eng Review | `/plan-eng-review` | Bounded local integration plan correctness | Initial + bounded revision | APPROVE; helper record not persisted | 1 finding resolved; 0 open |
| Reviewer role | Parent spawn | Explicit model requirement | 1 | SATISFIED | gpt-6-astra, confirmed by user |

**OUTSIDE COVERAGE:** required separate Astra reviewer role satisfied; additional external-provider coverage not run in this bounded review.

**VERDICT:** APPROVE — the revised local merge plan satisfies this bounded engineering review. Required Astra role confirmed by the parent spawn; no code or merge performed by this reviewer.

NO UNRESOLVED DECISIONS

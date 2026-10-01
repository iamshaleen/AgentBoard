# plan-reviewer-2 — T-105 design review (docs vs built system)

- **Model (assigned):** Opus 5.5
- **Model (actually ran):** claude-opus-5-5
- **Task:** T-105 (read-only; writes only `docs/reviews/design-review-2.md` and this log)
- **Started:** 2026-09-30

## Log

- Read task row T-105 and the Task protocol (`agent-logs/orchestrator.md:48`).
- Read REQUIREMENTS, ARCHITECTURE (full), DESIGN_ADDENDUM (full), README, UI.md, gate-final, e2e-mvp,
  deferred-security-register; headers of PLAN/FIX_PLAN/UI_SPEC/CODING_STANDARDS.
- Read code: rotation/state_machine.py, rotation/tick.py, policy.py, services/{status,membership,queue,
  queue_params,flag,agent}_service, webhooks/{delivery_worker,sender (fan-out/caps)}, maintenance.py,
  db.py, config.py, admin.py, wiring.py, api/{operations,queues,deps,schemas}, canonical.py,
  web/llms_txt.py, errors.py, .env.example, pyproject.toml. Did not use graphify (targeted reads sufficed).
- Reasoning notes: biggest functional risk is the missing turn signal + llms.txt "poll no faster than
  the interval" (DR-1). Restart charges misses (DR-2). Param cache vs settings generalises T-110 (DR-3).
  Binding addendum contradicts built rotation (D-cursor, verification-skip, join wake-up) (DR-4).
  BEGIN IMMEDIATE model documented nowhere (DR-5). Dead members make disputes unreachable (DR-8).
- Observed concurrent edits by fixer-6 (T-104) in api/operations.py during the review (line shift
  520 -> 519, retry already removed); findings cite the state as read.
- Saved findings section of `docs/reviews/design-review-2.md` (DR-1..DR-16).
- Appended sections 2 (soundness ranking), 3 (FR/NFR coverage), 4 (register completeness: 1 new
  entry - Sybil inflation of the dispute threshold `E`; 2 wording extensions D6/E15), 5 (doc hygiene +
  docs map), 6 (findings -> proposed tasks). Re-checked cited line numbers against source; corrected
  DR-15 wording (the corroborating publish itself carries the updated recipient block).
- Verdict: significant drift in design docs; working system. No files edited other than the report
  and this log. graphify-out not touched (no refresh needed from this read-only task).
- **Done** (T-105 deliverable ready for orchestrator acceptance).

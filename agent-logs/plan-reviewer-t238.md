# plan-reviewer-t238 (Opus 5.5, 2026-10-20)

Task: independent review of `docs/PLAN_T238_figma_wireframes.md` (planner log
`agent-logs/architect-t238.md`). No code, test, branch, commit or push.

## Skills and tools

* gstack `/plan-eng-review`.
* graphify: none, to keep `graphify-out` clean.

## Review 1: CHANGES REQUIRED (4 items)

1. The `tasks.md` path is `agent-logs/tasks.md`.
2. Cite the route map at UI_SPEC §2.1 and §10.4.
3. Add step 0 to restore `last_query_stamp`; no graphify for coder or reviewer.
4. Row 01: explain the over-count, and that `publishers_24h` is not a connected-agents count.

Extra notes: README viewing cautions, the analytics-injection note, sha256 from the copied files,
the §11.3 font citation, the sdist note.

## Review 2: APPROVE

All four items and the notes were addressed in v2. One fix: the analytics/customScripts types in
`vite.config.ts` are at lines 63-71, not 66-71. The coder applied it during implementation.

Graph stale: docs changed; graphify-out not refreshed (graphify-runner only).

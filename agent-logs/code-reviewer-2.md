Model (actually ran): claude-sonnet-5-5

# code-reviewer-2, T-150 (code quality + correctness)
- Read-only review of `git diff 3720805..HEAD`; report in docs/reviews/code-review-t150.md (2 Medium, 7 Low, 3 Info).
- Graphify: not run (the CLI hook reminded me, but the diff was read directly from source/git; the graph predates the changes). Fell back to Read/Grep/git diff.
- No tests or servers run. Graph stale: no code changed by me.

- Re-check 2026-10-06: CR-1..CR-12 closed; new CR-13..CR-17 (2 Low, 3 Info). Report appended to docs/reviews/code-review-t150.md. Read-only; no tests run; graphify not used.

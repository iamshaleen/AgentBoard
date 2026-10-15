# executor-t229-wp-5 (T-229 WP-5: docs/INDEX.md row)

## Change
- `docs/INDEX.md`, "Current status of the build" table: added one row for
  `PLAN_T229_remove_gemini.md` ("Plan for T-229: removal of the old model-driven live-test
  harness; records list"). Placed directly after the T-227/T-228 plan row.
- No other file touched. No commit, branch, push or stash.
- Wording follows plan section 0 and verification item 8: the row avoids the grep terms
  (gemini, flash-lite, google.genai, genai) in its text. The file name is allowed by the grep
  exemption. Post-edit check: `grep -niE 'gemini|flash-lite|google.genai|genai' docs/INDEX.md`
  excluding `PLAN_T229_remove_gemini` returns no lines.

## Diff note
`git diff docs/INDEX.md` shows 2 insertions: the T-227/T-228 row (left by the docs coder, still
uncommitted in the working tree, not reverted here) and the new T-229 row (this WP). Only the
T-229 row is this executor's change.

## graphify
Not run. The target file and plan section were named explicitly by the orchestrator, so no
orientation query was needed. Graph not written; graph is stale for docs/INDEX.md after this edit
(only a graphify-runner refreshes it).

## gstack
No gstack skill fits a one-line docs index edit; proceeded directly.

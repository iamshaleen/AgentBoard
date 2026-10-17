# coder-t230-f1 (Sonnet 5.5, 2026-10-17): Follow-up F1 (code-review minors)

gstack: none fits (known file/line edits). graphify not used. Graph stale (tests/docs/logs changed).

- F1.5: `test_endpoint_clears_the_listing_request_even_on_error` added (stub manager raising, then returning; reads `_LISTING_REQUEST` via `server_module`). Concurrency test comment changed. Mutation (plugin `mut_noreset.py` in the scratchpad `t230-f1-mut/`, outside the repo, never under tests/): WITH `-p mut_noreset` the new test FAILS (`assert <Request> is None`); without it PASSES. 
- F1.3: asserts added to `test_server_identity_and_transport_options` (no `experimental`; `tools.listChanged is False` in 2025 era); `test_subscriptions_listen_is_not_served` also checks legacy HTTP 200 + -32601; new `test_unknown_method_answers_method_not_found` (legacy 200, modern 404, both -32601). All matched expectations first time. Inversion of each of the 4 new assertions on a scratch copy: each failed one test; test file restored (diff clean). CHANGES wording updated (listen bullet; heading "except the OpenTelemetry note").
- F1.1: Proof paragraph replaced with the verifier's numbers plus the F1 re-run numbers.
- F1.2: T-230 moved to "## 10", "Loose ends" is "## 11" (last); 1..11 in order.
- F1.4: dated note appended to `agent-logs/verifier-t230.md` (additions only; file is untracked so no git diff). Wrote "mypy src" as per the reviewer's nit.

## Results
- `tests/test_mcp_tools.py tests/test_llms_txt.py`: 140 passed.
- Full `uv run pytest --cov=agentboard --cov-fail-under=85 -q`: 3517 passed, 17 skipped, 0 failed, coverage 96.67 % (gate met), 379.5 s.
- ruff check, ruff format --check clean; `mypy src tests examples` clean (214 files); `mypy src` clean; `uv lock --check` ok; step-8 grep prints nothing.

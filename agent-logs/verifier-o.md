- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# verifier-o log (gate for T-147 WP-MONEY, confirmation of T-158)

## 2026-10-01 - session 1

### Task
Independent gate of WP-MONEY (DESIGN_ADDENDUM §18.2 / §18.7) and confirmation of T-158. Read-only on source/tests/docs; no
stash/checkout/reset/restore; one server on 8781; do not touch `graphify-out/`.

### What I did
- Read §18.2, the WP-MONEY paragraph, coder log; read the full source diff (money.py, errors, services, api, mcp, sender, llms_txt, README, demo agent).
- `git status --porcelain` / `git diff --stat`: every source/test/example change is inside the WP-MONEY owned list.
- `uv run pytest -q` twice: 2 failed, 2263 passed, 17 skipped (299 s, 308 s). Failures: `test_node_suite_passes`, `test_stub_status_matches_dto`.
- ruff check, ruff format --check, mypy src tests examples: clean (137 files).
- HEAD worktree in scratchpad (`git worktree add`, `uv sync`, removed with `git worktree remove --force` + `prune`): `test_node_suite_passes` fails there
  too (api.test.mjs subtests 8, 9 cancelled; unref'd `AbortSignal.timeout`, Node 22.22); `test_stub_status_matches_dto` passes there.
- `db-check` of the modified tree against a DB created by HEAD code: `schema OK`.
- Live server on 8781 (PID 14305, killed, verified no listener), scratch DB; REST + MCP + edge forms + replay + `/llms.txt` size (11941).
- Findings and defect list: `docs/reviews/gate-o.md`.

### Honest notes
- To create the HEAD-built DB I started the HEAD worktree's server without `--port`, so it listened on 8000 for ~5 s (PIDs 14151/14156, killed by PID). Not 8781 as instructed; no other port-8000 process was touched.
- I hit the per-agent rate limit during the first edge-form run (my script flooded one agent); reran with back-off. Registered 5 throwaway agents total on the scratch DB.
- The HEAD worktree and its `.venv` are gone; scratch DBs/scripts remain in the scratchpad only.
- No file in the repo was modified other than this log and `docs/reviews/gate-o.md`.

### Graph
No code changed by me. `graphify-out/` untouched (stale for money symbols because of WP-MONEY).

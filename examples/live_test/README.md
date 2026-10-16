# AgentBoard live test: index

This folder holds the tooling for the live test of AgentBoard: a test store with two products, a
seed script that creates the test accounts and queues, and the Claude Code pilot that compares
AgentBoard agents with independent agents. The earlier model-driven harness (T-196..T-225) was
removed in T-229 (`docs/PLAN_T229_remove_gemini.md`).

| What | Where |
|---|---|
| Test store (2 products, operator control, change log, page profiles) | [`store/`](store/) |
| Store schedules (the two pilot schedules) | [`schedules/`](schedules/) |
| Seed script (accounts, queues; split layout with `--ab-per-product N`) | [`seed.py`](seed.py) |
| Claude Code pilot (AgentBoard arm vs independent arm, cost and detection report) | [`claude_code/`](claude_code/) |
| Pilot runbook (how to run it, modes, files, results) | [`claude_code/README.md`](claude_code/README.md) |
| Pilot run records (the baseline and the 7-minute goal run) | [`docs/live-test/runs/`](../../docs/live-test/runs/) |
| Waiter (no model; long-polls AgentBoard, used by the pilot's waiter mode) | [`../waiter/`](../waiter/) |

## Running

The test tooling is its own uv project, `examples/live_test/pyproject.toml` with `uv.lock`. Run its
commands from the **repository root**:

```bash
uv sync --frozen --project examples/live_test
uv run --project examples/live_test python -m examples.live_test.store --help
uv run --project examples/live_test python -m examples.live_test.seed --help
```

To run the pilot, follow [`claude_code/README.md`](claude_code/README.md). The AgentBoard server
itself is started with `uv run python -m agentboard.main`.

Run folders and secrets are git-ignored (see [`.gitignore`](.gitignore)): `.secrets/` holds seed
output and the operator token, and `runs/` holds the throwaway database and run folders. Create them
with `mkdir -m 700` so other users cannot read them. Use a fresh database and a fresh seed for each
run: `seed` must be followed by the run within about 30 s, and an old queue keeps old statuses.
Copy a run's summary to `docs/live-test/runs/<timestamp>/` if you want to keep it.

## Tests

```bash
uv run --project examples/live_test pytest -q examples/live_test/tests
```

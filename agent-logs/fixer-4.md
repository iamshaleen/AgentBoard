- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# fixer-4 log - test-only/docs hygiene from docs/reviews/gate-w3.md

Scope: functional hygiene only (security tests reserved for later per user directive). Nothing under `src/` touched.

## Changes
- `tests/test_db_transactions.py`: removed the two unused `# type: ignore[attr-defined]` comments (lines ~144-145). mypy clean without them.
- `tests/test_ui_stub_contract.py`: `_dtos()` annotated `-> ModuleType` (added `from types import ModuleType`); dropped the `# type: ignore[no-untyped-def]`. Import placed to satisfy ruff isort.
- `tests/test_admin_cli.py`: removed the module-level `pytestmark = pytest.mark.asyncio` (it hit the sync `test_a_reason_is_required_to_disable`). `asyncio_mode = "auto"` in pyproject.toml already collects every `async def` test; no assertions changed, no test removed.
- `docs/UI.md`: "the moment FX-5 lands" reworded to state that `agentboard.ui.router` is registered in `wiring.py`; "Integration (for the wiring owner)" retitled "Integration (as wired)" and rewritten in present tense (router is the last entry of `ROUTERS` in wiring.py; set-if-absent header middleware lives in `app.py`, verified; packaging bullet reworded "to verify, run ..."). Date-header bullet unchanged.
- `agent-logs/code-reviewer.md`, `security-reviewer-owasp.md`, `security-reviewer-logic.md`: prepended the two Model lines (rest preserved). `orchestrator.md` untouched.

## Gate outputs
- `uv run mypy tests examples`: Success: no issues found in 54 source files
- `uv run mypy src`: Success: no issues found in 64 source files
- `uv run ruff check .`: All checks passed!
- `uv run ruff format --check .`: 118 files already formatted
- `uv run pytest tests/test_db_transactions.py tests/test_ui_stub_contract.py tests/test_admin_cli.py -q -W error::pytest.PytestWarning`, 3 consecutive runs: `15 passed in 1.64s`, `15 passed in 1.51s`, `15 passed in 1.58s`
- `uv run pytest -q -p no:cacheprovider`: `1697 passed, 17 skipped, 4 warnings in 53.29s`

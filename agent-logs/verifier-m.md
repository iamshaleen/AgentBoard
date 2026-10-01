# verifier-m (T-137, T-139, T-135)

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

Read-only on the repo (caches redirected to scratch: `--no-cache`, `--cache-dir`, `-p no:cacheprovider`). Scratch: `.../scratchpad/m/`
(copy of the repo without `.venv`, `*.db*`, `graphify-out`; `.env` = `.env.example` + Fernet key + `PORT=8788`).

Verdicts: T-137 PASS, T-135 PASS, T-139 PASS. Full evidence in `docs/reviews/gate-m.md`.

Processes (all by PID, never `pkill`): 91124/91126 (README start), rl.sh servers 91201/91203, 91229/91231, 91255/91257, 91290/91292,
91390/91392 (SCHEMA_CHECK=warn, for the "--force refused while running" step), 91445/91447 (restart after reset). All stopped; :8788 free.
User's 83653/83656 (:8000) untouched; repo-root `agentboard.db*` mtimes/sizes identical before and after the whole session.

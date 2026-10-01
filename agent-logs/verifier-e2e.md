# verifier-e2e log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
- Task: E2E run of the MVP on a real server (port 8781), steps A-J, functional only, repo read-only.
- Outcome: **MVP WORKS end-to-end (with minor issues)**; full report in `docs/reviews/e2e-mvp.md`.
- Writes: this file, `docs/reviews/e2e-mvp.md`, scratch scripts/screenshots in the scratchpad (`e2e/`, `e2e-shots/`). No source/test/config/doc file was edited.
- Server: listener PID 84960 (first run), 87982 (after restart); both killed by PID only. Chrome processes started for CDP were killed by PID.
- Notable events: my first pollers shared one key (4 req/s) and tripped the 120/min per-agent limit (expected 429s); re-ran H with separate keys (240/240 ok). CLI run without the server's QUEUE_* env changed a queue's persisted interval to 900/300 (defect 2). Register limit 10/h/IP hit once; reset by the planned restart.
- Secrets: no API key or Fernet key printed in reports; keys live only in scratchpad `e2e/keys.json`, `e2e/fernet.key`.
- graphify-out not touched; not needed.

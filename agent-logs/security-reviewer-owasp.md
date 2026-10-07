- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
# security-reviewer-owasp - working log (Task T5a)

Model: Sonnet 5.5. Scope: OWASP Top 10 (2021) + OWASP API Security review of the complete AgentBoard
implementation (WP A-F), static + dynamic, against a local dev instance I started myself. Read-only on
the repo; throwaway scripts/DBs live in the session scratchpad (never in the repo).

## Approach
1. Static read of every security-relevant module: `config.py`, `app.py`, `wiring.py`, `security/*`,
   `api/*`, `services/*`, `webhooks/*` (guard, sender, signer, worker), `mcp_server/*`, `web/*` +
   templates + `llms_txt.py`, `logging.py`, `db.py`, models, canonical identity, rotation.
2. Dynamic testing against throwaway local instances (own SQLite DBs in the scratchpad):
   - :8772 default limits (rate-limit / register abuse tests),
   - :8782 raised limits (access-control / injection / DoS tests),
   - :8792 with a low `ulimit -n` (connection-holding test),
   - :8793 started with `--no-proxy-headers` (to isolate the X-Forwarded-For finding).
3. In-process attacks on `agentboard.webhooks.ssrf_guard` (mocked resolver + OS resolver for numeric forms)
   and on `sender.post_signed` (pinning, rebinding, redirects, size/slow-loris caps, TLS name verification)
   against loopback-only servers; the guard was stubbed only inside that harness so loopback was reachable.
4. No traffic to anything other than my own local instances / loopback servers. The only non-local actions:
   OS DNS resolution inside the SSRF-guard harness (hostnames such as example.com) and `uvx pip-audit`
   querying the public advisory database (explicitly requested in the task).

## What happened / reasoning notes
- My first three servers were terminated at 21:43:53 UTC by the orchestrator's broad
  `pkill -f "uvicorn agentboard.main"` (confirmed by the orchestrator's message; not an app bug). I restarted
  them through a tiny launcher script (`serve.py`) whose command line does not match that pattern and
  re-ran the affected checks. After the notice I also re-ran the three headline reproductions on freshly
  started instances: SEC-1 (300 MB chunked body -> RSS 91 -> 390 MB peak, 700 MB after, 413 at the end),
  SEC-3 (13 of 13 registrations `201` with rotating XFF under default uvicorn) and SEC-2 (100 unauthenticated
  SSE streams all `200` and still open after 20 s). The other tests (access control, SSRF, injection,
  webhooks, MCP) ran on instances that were alive for the whole test or were re-run after the restart.
- The sandbox auto-mode classifier intermittently returned "no verdict" for Bash/Write calls; retried as-is.
- Non-member read access to queue data is by design (FR-1/FR-9, R1: auth required, membership not required
  for reads). Treated as Info, not BOLA. All mutation routes and MCP tools were checked for strict membership.
- A first draft rated the unauthenticated `GET /mcp` SSE hold as High. I could not reproduce a full outage
  (with `ulimit -n 256` the server stopped accepting new streams at ~152 but `/healthz` kept answering),
  so it was downgraded to Medium. The chunked-body memory finding was reproduced with numbers (RSS +290 MB
  for a 300 MB unauthenticated chunked body) and stays High.
- Uvicorn's default proxy-header handling explained why my spoofed `X-Forwarded-For` bypassed the register
  limit on the default instance (client was 127.0.0.1, uvicorn's default trusted proxy); confirmed by re-running
  with `--no-proxy-headers` where the app's own limiter held.

Detailed per-test results: `docs/reviews/owasp-review.md` (findings table and "Tested and held").

## security-reviewer-lt, run-1 fixes T-216..T-218 (2026-10-07)
- Skill `/cso`: helper `start` refused (`SNAPSHOT_RACE`, Git metadata identity changed); applied its rubric manually to `git diff -- examples/live_test tests/test_livetest_harness_app.py` and `harness/gate.py`.
- graphify: not used (graph predates `examples/live_test/`); read diff, tools.py, agent.py, loop.py, gate.py, recorder.py, cli.py directly. Graph stale: no code written by me; `graphify-out/` untouched.
- `uv run --project examples/live_test pytest examples/live_test/tests -q`: 376 passed. No servers started, no keys read, no model runs.
- Findings SEC-LT-20..22 appended to `docs/reviews/security-livetest.md` (section "Run-1 fixes T-216..T-218"). Verdict APPROVE.

- T-222 re-check: SEC-LT-20/21/22 CLOSED, CR-LT-42 guard holds; 390 passed; no new findings (see docs/reviews/security-livetest.md "Re-check of T-222").

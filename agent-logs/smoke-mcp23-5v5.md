# smoke-mcp23-5v5 (verifier, Opus 5.5 orchestration of a Haiku 5.5 live run, 2026-10-18)

User directive: "run a smoke test with haiku 5.5. agents (5 vs 5) using the updated mcp sdk
implementation and tell me if everything works ok with the migrated code."

Model of this verifier: Opus 5.5 (`claude-opus-5-5`). Agents in the run: `claude-haiku-5-5`.
Ran alongside two read-only analysis agents (no shared files; my only writes are the run folder,
the copied run artefacts and this log).

gstack: `/qa-only` (v1.91.135.0, just upgraded), report only. Its evidence-capture tooling is built
for short single-command probes; this is one 12-minute live run with background servers, so the
evidence is the run folder plus the server/store logs, cited by path below (caller-fixed report path).

## Charters (written before the run)

| # | Contract | Expected | Entry point / evidence |
|---|---|---|---|
| C1 | Pre-flight: deps, live-test suite, CLI prerequisites | mcp 2.3.0; 253 passed; claude, jq, curl, uv, browse, token present | `uv sync --locked`, `uv run pytest -q` |
| C2 | Protocol version Claude Code negotiates with the mcp 2.3 server | a version the SDK supports, no mismatch | server log / logging proxy probe |
| C3 | Every AgentBoard turn session connects, sees `publish_status`, authenticates | init line `mcp_servers: connected`, no auth error | `ab-N.jsonl` stream init lines |
| C4 | Tool calls succeed | 0 `is_error` tool results, 0 unexpected 4xx/5xx, no server tracebacks | transcripts, server log |
| C5 | Waiter / `wait_for_change` delivers turns | wakes ~14, 0 waiter errors, 0 hook failures | Waiter table |
| C6 | `publish_status` succeeds on its turns | publishes (err) = 0 | Per agent table |
| C7 | Consensus/verification rounds and `goal_met` match the store | verification wakes >= 1; goal_met after t+420 only | status-history.json, waiter lines |
| C8 | No wrong readings | 0 wrong readings, 0 wrong published statuses | report |
| C9 | Independent agents stop only on a full GOAL_MET line (T-233) | each stop after t+420 with a regex-valid line | events.log, solo transcripts |
| C10 | Efficiency vs 20261016 run-5v5 | tokens, token-priced cost, visits, detection within normal run-to-run spread | compare.py |
| C11 | Cleanup | no process left, ports 8794/8100 free | lsof |

## Verdict

**PASS. The migrated MCP 2.3.0 code works end to end in a live 5v5 Haiku 5.5 run.** Every turn
session connected, every publish that the server rejected was rejected by the server's own
idempotency-key rule (`status_service.py:93`, unchanged by T-230, and seen before the port in the
20261016 8v8 run), consensus and `goal_met` were correct, and nothing in the server log points to
a migration problem. One non-migration anomaly (A1 below).

## Settings (like for like with `docs/live-test/runs/20261016-scaling/run-5v5/`)

- Revision `6196938` (branch `claude/agentboard-capability-assessment-a3119d`), mcp 2.3.0, Claude Code CLI 2.1.165.
- `AB_MODE=waiter-llm AB=5 SOLO=5 MINUTES=10 SCHEDULE=examples/live_test/schedules/schedule-pilot-7min-goal.json`,
  `AB_TOOL_PRELOAD=1` (default), `EVERY=30`, model `claude-haiku-5-5`, server profile `pilot30.env`,
  store `--page-profile realistic` with the same schedule (decoy $59.99 out of stock at 3:00, $89.99 at 4:00, $64.99 goal at 7:00).
  `meta.json` matches the baseline's apart from t0/end.
- Run folder: `~/agentboard-smoke/runs/20261018T145552Z/` (raw logs). Copied artefacts (uncommitted):
  `docs/live-test/runs/20261018-mcp23-5v5/run-5v5/` (summary.md, metrics.json, call-totals.json,
  status-history.json, events.log, changes.jsonl, meta.json, RUN_FOLDER, server.log,
  protocol-probe-tap.log) and compare.py output `docs/live-test/runs/20261018-mcp23-5v5/{metrics.md,metrics.csv,charts/}`.
  Secret scan (`ab_…` keys, `Bearer …`) over every copied file: 0 hits.

## Commands

```
uv sync --locked                                   # mcp 2.3.0
cd examples/live_test && uv run pytest -q          # 253 passed in 13.35s
set -a; . examples/live_test/claude_code/pilot30.env; set +a; nohup .venv/bin/python -m agentboard.main   # PID 14154
nohup examples/live_test/.venv/bin/python -m examples.live_test.store --operator-token-file examples/live_test/.secrets/operator.token \
  --change-log ~/agentboard-smoke/changes.jsonl --schedule examples/live_test/schedules/schedule-pilot-7min-goal.json --page-profile realistic   # PID 14195
AB_MODE=waiter-llm AB=5 SOLO=5 MINUTES=10 SCHEDULE=examples/live_test/schedules/schedule-pilot-7min-goal.json bash examples/live_test/claude_code/run_pilot.sh
.venv/bin/python -I examples/live_test/claude_code/compare.py docs/live-test/runs/20261018-mcp23-5v5
```

Fresh state: no `pilot.db*` or `.secrets/` existed in the worktree; the old `~/agentboard-smoke/changes.jsonl`
(2026-10-16) was moved to the scratchpad, not deleted. The interpreters were called directly (same venvs
as `uv run`) so that each server had an exact PID to stop.

Protocol probe (zero spend, after the run): a redacting TCP tap (scratchpad `tapproxy.py`, 127.0.0.1:8795 -> 8794)
and `claude mcp list` with a scratch `CLAUDE_CONFIG_DIR` (same CLI binary as the run). MCP `wait_for_change`
probe: curl to `/mcp` with a lamp-queue test member's key (`ab-8`, from the seed's `agents.json`, via a 0600
header file deleted after the call).

## Protocol version

**`2025-11-25`**: Claude Code 2.1.165 sent `initialize` with `protocolVersion: 2025-11-25`, the server answered
`2025-11-25` (`serverInfo` AgentBoard 0.1.0), and later requests carried `mcp-protocol-version: 2025-11-25`.
Sequence: initialize 200, notifications/initialized 202, GET /mcp 405 (SSE stream refused, correct for the
stateless JSON-response server), tools/list 200. Evidence: `run-5v5/protocol-probe-tap.log`. The in-run
server log shows the same per-session pattern (16 sessions: 16x 202, 16x GET 405; the server does not log
the version itself).

## Checks

| # | Check | Result | Numbers | Evidence |
|---|---|---|---|---|
| C1 | Pre-flight | PASS | mcp 2.3.0; 253 passed; claude 2.1.165, jq, curl, uv, browse binary, token present; ports 8794/8100 free | commands above |
| C2 | Protocol negotiation | PASS | 2025-11-25 both ways, no mismatch | `protocol-probe-tap.log` |
| C3 | Connect / tools / auth | PASS | 15/15 turn sessions: `agentboard` `connected`, `mcp__agentboard__publish_status` loaded without ToolSearch (0 ToolSearch); 13 accepted publishes = authenticated; MCP probe: tools/list = the 6 core tools (whoami, create_queue, leave_queue, get_latest_status, publish_status, wait_for_change), whoami OK | `ab-N.jsonl` init lines; probe |
| C4 | Tool errors / HTTP | PASS (see A1) | 16 publish_status calls, 3 `is_error` (all `invalid_request` "invalid idempotency key"); 0 other tool errors in 15 AB + 74 solo sessions; HTTP: POST /mcp 80x200 + 16x202, GET /mcp 16x405 (expected), REST 2xx only; 0 5xx, 0 406/413/421, 0 tracebacks | `server.log` |
| C5 | Waiter / wait_for_change | PASS | 15 wakes (2 verification), 0 hook failures, 0 lease skips, 0 waiter errors, 30 polls, all 5 waiters exited on `goal_met` ("no active membership left"). The waiter long-polls REST `/v1/me/wait`; MCP `wait_for_change` is disallowed in turn sessions, so it was probed directly: no `since` -> `state` at once; with `since`, `timeout_seconds: 5` -> `event: timeout` after 5 s, `isError: false` | Waiter table; probe |
| C6 | publish_status on turns | PASS with A1 | 13 statuses stored for 15 turns; 2 turns lost their publish to A1 (ab-4 t+50, ab-5 t+160: lease expired, logged `rotation.lease_expired` on the kettle queue x2); ab-5 at t+457 retried without the key and succeeded | `summary.md` Per agent; `server.log` `publish.rejected` x3 |
| C7 | Consensus / goal | PASS | $64.99 claim at t+457 corroborated by quorum (agree 2 / reject 0 / validators 3 / required 2), t+498 and t+537 by attestation; `goal_met` at 15:04:58 (t+543) for all 5 members, after the t+420 drop; no goal on the $59.99 out-of-stock decoy (t+183, t+222 published `in_stock: false`) | `status-history.json`; `server.log` `status.consensus_decided`, `membership.goal_met_left` |
| C8 | Wrong readings | PASS | 0 wrong readings (model), 0 wrong / 0 boundary published statuses in 13 | `summary.md`, `metrics.md` |
| C9 | Solo stop on full GOAL_MET (T-233) | PASS | all 5 stopped at t+421..446 on a regex-valid `GOAL_MET aurora-kettle 64.99 <ISO>` line; 0 early stops (baseline had 1). solo-2 printed prose "No GOAL_MET line." on the decoy at ~t+225 and kept going, which is the T-233 case | `events.log`; `solo-2.jsonl` |
| C10 | Efficiency vs baseline | PASS (within run-to-run spread) | table below; total spend 1.12x baseline | `metrics.md` |
| C11 | Cleanup | PASS | run_pilot stopped its waiters, solo loops and browsers and removed its 12 secret files; server 14154, store 14195 and tap 22089 stopped by PID; nothing listening on 8794/8100/8795 | lsof |

## Efficiency vs `20261016-scaling/run-5v5` (token-priced, Haiku 5.5 list price, report.py)

| Group | Tokens | Cost USD | Model calls | Store visits | Median detection |
|---|---|---|---|---|---|
| AgentBoard, baseline | 3.33M | 0.083 | 60 | 14 | 98 s (5/5) |
| AgentBoard, this run | 3.93M | 0.092 | 71 | 15 | 124 s (5/5) |
| Independent, baseline | 8.11M | 0.238 | 228 | 66 | 13 s (4/5) |
| Independent, this run | 9.26M | 0.267 | 261 | 74 | 15 s (5/5) |

AgentBoard / independent cost share: 34.5% (baseline 34.9%). Claude Code's own estimate (2.27 / 6.56) is mispriced
about 25x and is not used.

Why the differences, none of them migration-related:
- Independent +12%: the baseline lost solo-3 at 7 sessions to the pre-T-233 early stop. Cost per agent that ran
  to the goal is $0.053 in both runs.
- AgentBoard +11%: one more turn (15 vs 14) and the three rejected publishes plus their retries (4.7 model calls
  per turn vs 4.3).
- Detection +26 s: the first regular turn after the t+420 drop came at t+457 (37 s after) vs t+436 (16 s) in the
  baseline, a phase of the 39-40 s turn grid; plus ~4 s for ab-5's retry. The verification chain spacing (~40 s per
  step) is the same as the baseline.

## Anomalies

- **A1 (not a migration issue): the model invents idempotency keys.** 3 of 16 publish calls (ab-4 once, ab-5 twice)
  sent keys such as `<queue_id>-ab-5-hearthside-goods-2026-10-18T14:58:30Z`; the server allows `^[A-Za-z0-9._-]{1,64}$`,
  so the colons and the length fail. The MCP input schema advertises `idempotency_key` as a bare `{"type": "string"}`
  (no pattern, no maxLength) and the turn skill does not mention it. The same rejection happened before the port
  (20261016T052332Z, 8v8 run: ab-2 `3 (1)`), and `git diff origin/main -- src/agentboard/mcp_server` does not touch
  this schema. Cost: 2 lost turns in this run. Possible follow-ups (proposals only): put `pattern`/`maxLength` in the
  tool schema, or one line in `skills/ab_turn/SKILL.md` saying not to send a key.
- **Log noise:** 96 `INFO mcp.server.streamable_http "Terminating session: None"` lines, one per stateless POST. No
  warning or error. There is no baseline server log to say whether mcp 1.x printed the same; it is harmless but could be
  quietened by raising that logger to WARNING. No OpenTelemetry, deprecation or SDK warnings.
- Other server WARNINGs are expected: `rotation.quarantined` and 21 `rotation.lease_expired` on the nimbus-lamp queue,
  which the seed creates with no agents (README "The seed makes two queues").

## Process notes

- graphify: one `graphify query "run_pilot.sh lib.sh report.py mcp protocol version" --budget 2000`; it surfaced
  report.py and the MCP server nodes but not the harness flow, so I read `run_pilot.sh` and the README directly.
  `graphify-out/cache/last_query_stamp` restored with `git checkout`. Nothing else written to graphify-out.
  **Graph stale:** new docs under `docs/live-test/runs/20261018-mcp23-5v5/` and this log (no code changes).
- No source, test, config or lock file modified; no commits, pushes or branches. Writes: the run folder, the copied
  artefacts above, this log, and scratchpad files.
- Spend stayed far under the 2x stop rule (t+300 interim check: $0.24 total; final $0.36 token-priced).

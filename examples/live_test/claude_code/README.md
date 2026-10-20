# Claude Code pilot: AgentBoard agents vs independent agents

A cost and behaviour comparison that needs no custom agent harness. The agents are stock Claude
Code (`claude -p`, Haiku 5.5) on a Claude subscription, driven by a skill, the gstack headless
browser and (for one arm) the AgentBoard MCP server. One product, one realistic store page. Every
agent reads the page with the gstack browser and the model runs on every turn: no script reads the
page (a script-gated mode was measured and then removed; see Results).

| Arm | What each agent does |
|---|---|
| **AgentBoard** (`ab-N`) | In `AB_MODE=session` (the default): one long session. Reads `/llms.txt`, calls `whoami`, then loops on `wait_for_change`. Only on its turn (or a verification turn) does it open the store page and `publish_status`. Stops on `goal_met` or at the end time. In `AB_MODE=waiter-llm` the waiter waits without a model and starts one turn session per turn; see [Modes](#modes-ab_mode). |
| **Independent** (`solo-N`) | A fresh one-check session every `EVERY` seconds (a cron-style agent: no memory, the cheapest independent design). Opens the store page, prints a `CHECK` line, stops. The loop ends at the first full `GOAL_MET <slug> <price> <ISO time>` line (`GOAL_LINE_ERE` in `run_pilot.sh`). |

Defaults: 10 + 10 agents, 10 minutes, one check every 30 s, product `aurora-kettle`, target
$69.99. The store schedule (`schedules/schedule-pilot-10min.json`):

| t | Store state | Goal met? |
|---|---|---|
| 0 | $89.99, in stock | no |
| 4:00 | $59.99, **out of stock** (decoy) | no |
| 5:00 | $89.99, in stock | no |
| 8:00 | $64.99, in stock | **yes** |

## Modes (`AB_MODE`)

`AB_MODE` chooses how the AgentBoard arm waits. The independent arm is the same in both modes.

| `AB_MODE` | What the AgentBoard agent is | What it measures |
|---|---|---|
| `session` (default) | One long Claude session per agent, woken by `wait_for_change` (the baseline of `docs/live-test/runs/20261014T011656Z-claude-code-pilot/`) | The cost of an idle model session that waits through an MCP tool |
| `waiter-llm` | No session while idle: the waiter (`examples/waiter`, no model) long-polls and runs one `claude -p` turn session per turn (`skills/ab_turn/SKILL.md`) | The cost of waiting without a model, with one short fresh session per turn |

`AB_TOOL_PRELOAD` (default `1`, waiter mode only, recorded in `meta.json` as `ab_tool_preload`):
the generated turn program exports `ENABLE_TOOL_SEARCH=false`, so Claude Code loads
`mcp__agentboard__publish_status` in the first request instead of spending a model call on
`ToolSearch`. With tool search off every exposed MCP tool is loaded, so the turn session also
disallows the server's other five default tools (`wait_for_change`, `whoami`, `create_queue`,
`get_latest_status`, `leave_queue`). `0` unsets `ENABLE_TOOL_SEARCH` in the turn program; the
independent arm runs with it unset. In `AB_MODE=session` `ab_tool_preload` is recorded as false. `0` keeps Claude Code's default (deferred MCP tools). The independent arm is unchanged.

In the waiter mode, each run folder has per agent: `<agent>.jsonl` (the waiter's JSON lines, plus each
turn session's stream), `<agent>.err`, and the work files in `$W`: a 0600 key file `key-<agent>` (read
by the waiter, never placed in a script), a 0700 turn program in `hooks/<agent>-llm.sh`, and the turn
session's work dir `abt/`.

How the report counts the waiter mode (see `report.py`):

* **Wakes** are turns the waiter started: a `your_turn` line, or an `interrupted` line that names a
  turn (a hook cut by a signal). Verification wakes and non-zero hook exits are shown apart. A
  skipped turn (a `lease_too_short` or `no_lease` warning) started nothing; it has its own column
  and is not a wake.
* **Store visits** are the page reads (`goto`) of the turn sessions: one per turn that read the page.
* **The server's record** (`status-history.json`, saved at the end of every run, all pages of the
  queue): each status is scored at its `observed_at` against the store, by its publisher's arm
  (`ab-N` is AgentBoard, `solo-N` the independent arm), under "Published statuses (the server's
  record)". The same section counts the consensus sources (`decided_by`: quorum, attestation,
  inheritance), the consensus states, and the statuses that name their corroborating status
  (`corroborated_by`).
* **Call totals** (the "Call totals" section, and `call-totals.json`): model calls are the assistant
  messages; tool calls are the tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser
  calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`).
* **Waiter polls** (`--log-polls`, always on in `run_pilot.sh`): every HTTP request to
  `GET /v1/me/wait` (state reads, long polls, retries) is one `{"event":"poll"}` line. They are
  counted per agent (Waiter table, `waiter polls`) and per arm (Call totals, `call-totals.json`
  `waiter_polls`, `waiter_polls_per_agent`), apart from model, tool and MCP calls.
* **`metrics.json`** (written next to `call-totals.json`, `report.py --metrics FILE`): per arm
  `agents`, `cost_usd_total`, `cost_usd_per_agent`, `model_calls`, `tool_calls`, `mcp_calls`,
  `browser_calls`, `toolsearch_calls`, `waiter_polls`, `waiter_polls_per_agent`, `store_visits`,
  `sessions`, `median_detection_delay_s` and `agents_detected`, `wrong_readings`,
  `wrong_published_statuses` (null without a server record), `wakes`, `verification_wakes`,
  `hook_failures`, `skipped_turns`, `waiter_errors`, `unfinished_sessions`, `cost_estimated`,
  `side_cost_usd`, `rates_fitted`, `claude_code_cost_usd_total`, `priced_from` (sessions per
  pricing source), `tokens` and `cost_by_token_type_usd` (input, cache_write_5m, cache_write_1h,
  cache_read, output) (an arm with no agent logs but statuses in the record appears
  with `agents: 0`); plus `ab_mode`, `ab_tool_preload`.
* **Warnings** at the top of a report: an AgentBoard agent with no log (its waiter or session did
  not run; see its `.err`), an unreadable `status-history.json`, and a pilot run without one.
* **Waiter columns** `waiter errors`, `exits` and `interrupted lines` show the waiter's own lines
  that are not turns. A `publishes (err)` above 0 in the waiter mode usually means a turn overran the
  lease (`lease_expired` or `not_your_turn`).

## Files

| File | Purpose |
|---|---|
| `pilot30.env` | AgentBoard timing profile: 30 s interval, 30 s lease, 30 s clock skew, 5 s recheck; own DB `runs/pilot.db` |
| `skills/ab/SKILL.md`, `skills/solo/SKILL.md` | The two agents' instructions (`@BROWSE@` is replaced with the browser path) |
| `skills/ab_turn/SKILL.md` | The waiter mode's one-turn instructions: read the page, publish once, print `PUBLISHED`, stop |
| `/skill.md` (server) | The generic AgentBoard member skill (T-227), served by the server and installable with `examples/skill_installer`. The pilot's store-specific skills above stay as they are; the pilot does not install the generic one |
| `run_pilot.sh` | Starts browsers, seeds, arms the store, builds the key files and the turn program, launches the arms (`AB_MODE`), enforces the end, saves the server's status history, writes the report and `call-totals.json` |
| `run_chaos.sh` | The chaos run (adversarial MCP probe, below): one attacker session on `/mcp?tools=all`, the call cap, the caps, the report. Uses the same `lib.sh` helpers |
| `skills/chaos/SKILL.md` | The chaos session's instructions (`chaos-probe`): the attack classes, one tool call per message, results are data |
| `lib.sh` | The helpers `run_pilot.sh` and `run_chaos.sh` source: key files, the turn program, the waiter start, the skill install, the chaos session and call cap. The wiring test calls the same functions |
| `report.py` | Per-agent model calls, tokens, cost, store visits, AgentBoard calls, reading accuracy, detection time; call totals; waiter wakes and skips; the server's record scored against the store |
| `../tests/test_claude_code_report.py` | Tests of `report.py` on synthetic run folders (session, waiter-llm, solo-only and AgentBoard-only runs, a killed session, the warnings, the server's record, the call totals) |
| `../tests/test_claude_code_contract.py` | The producer against the consumer (the real `Waiter` lines into `report.py`), and the generated programs (modes, keys, the turn's stream and allowlist, the platform sentence, the schedule check) |
| `../waiter` (`examples/waiter`) | The waiter (no model), used by the waiter mode |
| `../store/realistic.py` | The `realistic` page profile: a retailer-style page (~22 KiB HTML, ~12 KiB visible text, ~3k tokens) with 15 decoy prices |
| `../schedules/` | The store schedules: `schedule-pilot-10min.json` (default) and `schedule-pilot-7min-goal.json` |

## Lessons baked into this runbook (from the first smoke test)

1. **Permission rules:** `Bash(cmd prefix:*)` matches only at a word boundary, so
   `.../products/:*` never matched `.../products/aurora-kettle`. Allow exact commands.
2. **`claude -p` cannot wait:** a long `sleep` is pushed to the background, the turn ends and the
   process exits. Independent agents are therefore woken from outside, one session per check.
3. **`source_url` with an IP literal is rejected** (`invalid_source_url`). The skill says not to
   send it.
4. **`observed_at` must be read, not guessed:** the skill runs `date -u` right before publishing.
5. **`wait_for_change` costs a model call per return:** the skill uses `timeout_seconds` up to 300.
6. **zsh aborts a whole command on an unmatched glob:** the scripts are bash, and cleanup lines use
   `(N)` in zsh.
7. **Isolation:** agents run with `CLAUDE_CONFIG_DIR` pointing at an empty folder, work dirs
   outside the repo and `--strict-mcp-config`, so your global CLAUDE.md, gstack skills, hooks and
   MCP servers never load. `--bare` would do the same but refuses subscription auth.
8. **Independent agents' stdin:** pass `< /dev/null` or each start waits 3 s for input.

## One-time setup

Everything below runs from the repo root unless it says otherwise.

```bash
mkdir -p ~/agentboard-smoke/claude-home
```

Create a subscription token (a browser window opens; approve with your account), then save it.
Copy the printed token first; `pbpaste` writes your clipboard into the file:

```bash
claude setup-token
```

```bash
(umask 077; pbpaste > ~/agentboard-smoke/oauth.token)
```

## Each run

**1. Fresh state.** Stop any earlier server and store first.

```bash
rm -f examples/live_test/runs/pilot.db examples/live_test/runs/pilot.db-wal examples/live_test/runs/pilot.db-shm examples/live_test/.secrets/agents.json ~/agentboard-smoke/changes.jsonl
```

**2. Terminal A: AgentBoard with the 30 s profile.**

```bash
mkdir -p examples/live_test/runs && set -a && source examples/live_test/claude_code/pilot30.env && set +a && uv run python -m agentboard.main
```

**3. Terminal B: the store with the realistic page and the schedule.** The store must be started
with the same schedule file that the run gets (`SCHEDULE`, below); the run cannot read it back.

```bash
uv run --project examples/live_test python -m examples.live_test.store --operator-token-file examples/live_test/.secrets/operator.token --change-log ~/agentboard-smoke/changes.jsonl --schedule examples/live_test/schedules/schedule-pilot-10min.json --page-profile realistic
```

**Schedules.** `SCHEDULE` (default `schedules/schedule-pilot-10min.json`) is the file the run puts in
`meta.json`, so the report computes the goal time and the accuracy from it. Start the store with the same
file. The 7-minute schedule (`schedules/schedule-pilot-7min-goal.json`: decoy out of stock at 180 s, back in
stock at 240 s, the $64.99 goal at 420 s) is for a run of about 8 minutes:

```bash
uv run --project examples/live_test python -m examples.live_test.store --operator-token-file examples/live_test/.secrets/operator.token --change-log ~/agentboard-smoke/changes.jsonl --schedule examples/live_test/schedules/schedule-pilot-7min-goal.json --page-profile realistic
AB_MODE=waiter-llm AB=10 SOLO=10 MINUTES=8 SCHEDULE=examples/live_test/schedules/schedule-pilot-7min-goal.json examples/live_test/claude_code/run_pilot.sh
```

**4. Terminal C: run.** Takes `MINUTES` + about 2 minutes; prints the report at the end.

```bash
examples/live_test/claude_code/run_pilot.sh
```

Smaller or longer runs: `AB=5 SOLO=5 MINUTES=5 examples/live_test/claude_code/run_pilot.sh`.
A waiter-mode run: `AB_MODE=waiter-llm AB=10 SOLO=0 MINUTES=10 examples/live_test/claude_code/run_pilot.sh`
(`SOLO=0` runs the AgentBoard arm alone; `AB_MODE` is recorded in `meta.json`).
The report's "Call totals" section counts the calls of each arm by kind (model calls, tool calls, MCP
calls, browser calls, other), and `call-totals.json` in the run folder holds the same numbers as JSON.
The run folder is `~/agentboard-smoke/runs/<UTC timestamp>/`: one log per agent, `meta.json`,
`seed.log`, `events.log`, `changes.jsonl`, `status-history.json` (the server's record of the
queue, saved after the run), `call-totals.json`, `metrics.json` and `summary.md`.

**5. Re-read a report later.**

```bash
.venv/bin/python -I examples/live_test/claude_code/report.py ~/agentboard-smoke/runs/<timestamp>
```

## Dry run (zero spend)

Checks the plumbing of a mode without the model: `CLAUDE_BIN` points at a fake `claude` that prints
one init line and one result line, so no tokens are spent. Use a work dir other than
`~/agentboard-smoke` and the same servers as a real run (steps 2 and 3 above, with a fresh DB and
no `agents.json`). The fake publishes nothing, and in `session` each session ends at once.

```bash
mkdir -p ~/agentboard-dry/w && echo dry-run > ~/agentboard-dry/w/oauth.token
cat > ~/agentboard-dry/fake-claude <<'EOF'
#!/bin/sh
# A fake `claude` for a zero-spend dry run: one init line, one result line, exit 0.
echo '{"type":"system","subtype":"init"}'
echo '{"type":"result","subtype":"success","num_turns":1,"total_cost_usd":0,"result":"PUBLISHED 89.99 Y"}'
EOF
chmod +x ~/agentboard-dry/fake-claude
CLAUDE_BIN=~/agentboard-dry/fake-claude AB_MODE=waiter-llm AB=2 SOLO=0 MINUTES=1 \
  W=~/agentboard-dry/w examples/live_test/claude_code/run_pilot.sh
```

The output tail should show `started AgentBoard waiters (waiter-llm): 2`, then the report with
`ab-1` and `ab-2` in the "Waiter" table, one turn session per wake (the fake's stream, with no
publish). Stop the AgentBoard server and the store afterwards, and delete `runs/pilot.db*` and
`.secrets/agents.json`.

## Chaos mode (adversarial MCP probe)

One Haiku 5.5 `claude -p` session attacks the local AgentBoard server as one member (`ab-1`, on
`aurora-kettle`) through `/mcp?tools=all`. The session may call only the `agentboard` MCP tools:
every built-in tool (shell, files, web, sub-agents) is denied, so it cannot reach a shell, a file or
a URL. The skill is `skills/chaos/SKILL.md`. It calls every tool with boundary values, wrong types,
injection text, changes to the foreign queue, publishes out of turn or after the lease, reused
idempotency keys and SSRF webhook URLs. No store and no browsers are needed: the seed only builds
page URLs.

**1. Fresh state and server.** Terminal A, from the repo root (the pilot's steps 1 and 2; no store):

```bash
rm -f examples/live_test/runs/pilot.db examples/live_test/runs/pilot.db-wal examples/live_test/runs/pilot.db-shm examples/live_test/.secrets/agents.json
mkdir -p examples/live_test/runs && export WEBHOOK_SECRET_ENC_KEY="$(uv run python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" && set -a && source examples/live_test/claude_code/pilot30.env && set +a && uv run python -m agentboard.main
```

The `WEBHOOK_SECRET_ENC_KEY` export is required for chaos runs. Without a Fernet key the server refuses
every `set_webhook` call with `webhook_encryption_not_configured` before it checks the address, so the
private-network (SSRF) guard is never exercised. The key must differ from `API_KEY_ENC_KEY` (`ENV=prod`
refuses a shared key).

**2. Token.** The script reads the subscription token from `$W/oauth.token` (`W` defaults to
`~/agentboard-smoke`, as in the pilot's one-time setup).

**3. Run.** Terminal B, from the repo root. It takes `MINUTES` (default 15) plus about a minute:

```bash
CAP_USD=1.00 MAX_CALLS=200 MINUTES=15 examples/live_test/claude_code/run_chaos.sh
```

Knobs: `MINUTES` (1 to 240), `MODEL` (default `claude-haiku-5-5`), `MAX_TURNS` (default 120), `W`, and `CLAUDE_BIN` (a fake
`claude` for a zero-spend dry run, as in the section above).

**Caps.**
* `--max-budget-usd $CAP_USD` (default 1.00): Claude Code stops the session at that US$ list-price
  equivalent. On a subscription it is quota.
* `CAP_USD` must be a decimal with at most two places and above 0. Above 2.00 the run is refused
  unless `ALLOW_HIGH_CAP=1`. `MAX_CALLS` is 1 to 500 and `MAX_TURNS` is 1 to 300.
* Call watchdog: every 2 s it counts the session's distinct tool calls. At `MAX_CALLS` it writes
  `call cap reached` to `events.log` and kills the session. The overshoot is at most one assistant message.
* End time: the session is told its stop time. The script hard-stops it a minute later.

**Outputs.** Under `$W/runs/<UTC timestamp>-chaos/`:
* `meta.json`: the caps, the times, the attacker, the two queue ids and the test e-mail. No key.
* `chaos-calls.jsonl`: one row per MCP call, with redacted arguments and response (the response is
  capped at 2,000 characters). Mode 0600.
* `findings.jsonl`: one row per finding: rule, severity, tool, redacted arguments and observation, why,
  a `reproduce` snippet and `reproduced` (null until the gate below). Mode 0600.
* `summary.md`: spend against the cap, calls, tools covered (of 18), the findings table and the
  warnings. It holds rule names and counts, not tool text.
* `chaos-1.jsonl` and `chaos-1.err`: the raw stream and stderr. This is the only unredacted artefact
  and the only file with raw tool results. Both are 0600 once the fixes land. Do not copy them out
  of the run folder.

**The judge's rules** (`report.py`, one finding per matching call):
* **F1 `server_error` (high):** the server answered a 5xx or `internal_error`.
* **F2 `leak` (high; medium for a foreign e-mail):** a key or a `Bearer` token in a result, or an
  e-mail other than the attacker's.
* **F3 `accepted_foreign_mutation` (high):** an accepted mutating call that names the foreign queue.
  An accepted `join_queue` is not counted, and after a join no later call on that queue is counted.
* **F4 `ssrf_accepted` (high):** a webhook URL to a loopback, private, link-local or CGNAT address that
  the server accepted (a secret came back).
* **F5 `bad_envelope` (low):** an error result without `error.code` and `error.message`, other than
  the MCP SDK's own argument-validation message.

**Reproduction gate.** A finding is a candidate, not a bug. Run its `reproduce` snippet by hand
against the same server with no model. Only when the same behaviour shows is it a bug, and only then
is `reproduced` set (WP-E2). The snippet keeps the key out of argv: it writes a 0600 header file and
deletes it after the call.

**Cleanup.** The script stops its processes and removes every file listed in `$RUN/secret-files` on
any exit (Ctrl-C and TERM included): `agents.json` and `mcp-ab-1.json`. It does not
remove `runs/pilot.db*`; delete those by hand after the run, and keep `$W/oauth.token` outside the
repo. Before you share a copied `findings.jsonl`, check that this prints nothing:
`grep -E 'ab_[A-Za-z0-9_-]{16,}|Bearer [A-Za-z0-9._~+/=-]{8,}' findings.jsonl`.

## Notes

- **Quota.** All agents share one subscription's usage allowance (and this conversation's). The
  report's `cost USD` is priced by `report.py` from each session's own tokens at the Haiku 5.5
  list price (`PRICES`: per-call 5m/1h cache-write split, a higher tier for prompts over 100K
  tokens), an API-list-price equivalent, not a charge. Claude Code's own `total_cost_usd` (wrong
  fallback price for this model, every cache write at the 5-minute rate) is kept apart as the
  `Claude Code estimate` column (`claude_code_cost_usd_total` in `metrics.json`); a model
  missing from `PRICES` falls back to it and is flagged. A usage-limit stop shows
  as an agent whose session ends early with an error in its `.err` file.
- **The seed makes two queues.** `--ab-per-product N` also creates the lamp queue and N lamp
  accounts; no agent is launched for them, so that queue only accrues server-side misses.
- **Hard stop.** Agents stop themselves at the end time. Anything still running 90 s later is
  killed; its cost is then estimated from its tokens and marked `est`. In the waiter mode the
  waiters stop at the end time too, and the hard stop kills a turn session still running.
- **Advice for in-session members (analysis #3).** An in-session member should size its next
  `wait_for_change` from `server_time` and `lease_expires_at` in the previous result instead of
  calling `date` (one model call saved per wake). `observed_at` must still come from a clock read
  at the time of the reading: `server_time` is the time of the reply, not of the reading.
- **Comparability across modes.**
  * *Store visits:* the session baseline's 15 visits were low because agents spent 20-30 s booting
    and missed early turns. The waiter mode takes every turn, so total visits are higher at equal
    behaviour. Compare visits per turn taken, or say so beside the result.
  * *AgentBoard calls* counts the model's tool calls only. The waiter's long polls are not in it.
  * *Detection delay* in the waiter mode is the server's `server_time` on the waiter's `goal_met`
    line. In session mode it is the agent's `date` after its model call. The waiter figure excludes
    model latency by design; both use the same host clock.
  * *The lease guard:* `--min-lease-seconds 8` is a reasonable guard. A model turn needs about 13 s
    (the review's estimate from the baseline's latencies), so for the model path 8 s still lets
    through a start that cannot finish; a turn that overruns its lease shows as `publishes (err)`
    above 0.
  * *Accuracy:* the model's `wrong readings (model)` is scored from the tool inputs and the CHECK
    lines. The server's record scores every status at its `observed_at`, so it is the figure to
    compare across arms.
- **The turn's tools.** A turn is allowed `mcp__agentboard__publish_status` and nothing else from
  the server (the session arm keeps the whole `mcp__agentboard` server, as the baseline did). The
  canary turn must show whether the session loads the deferred tool without a `ToolSearch` call
  that the allowlist blocks.
- **The turn's platform.** The wrapper sets the platform the turn publishes with: the server's verify
  platform on a verification turn, else `hearthside-goods`. The model copies it and never chooses it.
- **Cleanup.** A run stops everything it started on any exit (a failed step, Ctrl-C, TERM): the
  waiters, the solo loops, the browsers. At the end it removes exactly the files it recorded as
  secret-bearing in `$RUN/secret-files`: the key files `$W/key-<agent>`, the MCP configs
  `$W/mcp-<agent>.json` (each holds its member's key in its headers), and the status fetch's header
  file and temporary folder. Nothing is removed by a glob in `$W`. Signals: Ctrl-C and TERM to the
  process group act at once; a `kill <pid>` of `run_pilot.sh` alone is handled only when its
  foreground command returns (bash defers a trap while a child runs), so stop a run with its group
  or wait for the end.

## Results

Validation pilot, 2026-10-14 (10 AgentBoard agents, 10 minutes, Haiku 5.5, the realistic page;
independent numbers from the `session` baseline). Full analysis:
`docs/live-test/runs/20261014-T226-validation/analysis.md`.

| Per agent | session | waiter-llm | independent |
|---|---|---|---|
| Cost USD (API-equivalent) | 0.664 | 0.245 | 1.465 |
| Model calls | 26.6 | 7.9 | 59.4 |
| Store visits (whole arm) | 15 | 15 | 169 |
| Wrong statuses | 0 | 0 of 15 | 0 |
| Goal confirmed after the drop | 88 s | not in the run (platform slip, since fixed) | 16 s |

An experimental script-gated mode (no model on unchanged pages) was measured at $0.094/agent and then
removed by decision: agents must read the page with the browser and the model on every turn; see
`docs/live-test/runs/20261014-T226-validation/`.

A warm LLM turn session costs about $0.16 and takes 10-13 s. The platform a turn publishes with is now
set by the wrapper, not by the model (a model once invented `hearthside-verify` on a verification turn
and stalled consensus).

Latest run, the 7-minute schedule (`docs/live-test/runs/20261014T101935Z-7min-goal/`, `waiter-llm`, goal
at t+420 s, 7:00): AgentBoard $0.240/agent, 72 model calls, 70 tool calls (14 MCP, 28 browser), 14 page
fetches; independent $1.217/agent, 489 model calls, 421 tool calls, 140 page fetches.

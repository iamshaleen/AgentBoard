# PLAN T-226: cut an AgentBoard member's cost (from the Claude Code pilot)

Status: IMPLEMENTED AND VALIDATED 2026-10-14 (REMOVED 2026-10-14, see section 7) (validation: docs/live-test/runs/20261014-T226-validation/analysis.md). Was: APPROVED FOR IMPLEMENTATION (orchestrator, Opus 5.5, 2026-10-14; user: "go for the implementation").
Branch `claude/fervent-tesla-lpumyv`. Roles: architecture Opus 5.5 (orchestrator), code Haiku 5.5, review Sonnet 5.5.
Evidence: pilot `docs/live-test/runs/20261014T011656Z-claude-code-pilot/{summary,analysis}.md`
(10 AgentBoard + 10 independent Claude Code agents, Haiku 5.5, realistic page, 10 min, 30 s).

## 0. Goal and yardstick

AgentBoard's goal (README): agents that share a goal cooperate, so each spends **fewer tokens**
and retailers see **far less repeated traffic**. Scope boundary: AgentBoard only stores and
coordinates; it never browses or buys.

Pilot baseline per agent: AgentBoard **$0.664**, independent **$1.465**; store visits 1.5 vs 16.9.
An AgentBoard member's cost: turn work 44%, **waiting 38%**, boot 15%, final 3%.

Each suggestion is scored 1-5 on **Value** (expected saving per member, or a quality gain that
serves the goal), **Feasibility** (effort, risk, blast radius, binding design constraints) and
**Goal fit** (serves "fewer tokens, less retailer traffic" inside the scope boundary).

## 0.5 Office-hours findings (2026-10-14, stopped early at the user's request)

* Stage: pre-product; no outside demand evidence; first user not yet named. T-226 is **build-to-learn**:
  its deliverable is a measured member cost and retailer traffic number.
* Status quo has three forms: (a) cheap cron + LLM only on change, (b) MCP + LLM + skills/tools checking
  every time (the pilot's independent arm), (c) manual checks. The pilot only measured (b).
* Against (a) a member that pays the model on every turn loses on tokens. **Gate the model per group,
  not per agent**: a turn hook that extracts the offer deterministically and republishes when it equals
  the queue's latest status calls the model only on a change, so a group pays ~1 model call per change
  instead of N. This beats (a) on tokens by ~N/(1+validators) and on retailer traffic by N.
  Cross-account verification also guards against retailers that feed bots degraded prices.
* Premises P1-P5 (build-to-learn; waiter without server change; script hooks with gating; latency
  ~90 s acceptable for price watching; ship in `examples/`) were put to the user; no objection.
* Landscape: trigger-gating literature reports 49-121x token savings over fixed polling with a recall
  trade-off (HiMe, arXiv 2607.21019); cooperative crawlers beat lone pollers on accuracy (McLearn 2002).

## 1. Prioritisation

| # | Suggestion | Value | Feas. | Fit | Decision | Why |
|---|---|---|---|---|---|---|
| 1 | **Wait without the model**: a reference waiter long-polls `GET /v1/me/wait` (REST, exists since T-219 F1) and starts a fresh model session only on `your_turn` | 5 (est. $0.66 -> ~$0.15-0.20) | 5 (no server change) | 5 (T-219 F9, deferred "until F1 ships"; F1 shipped) | **DO, P0** | Removes all idle model calls (38%) and the context growth that inflates turn calls; cost then scales with a member's share of checks, not the watch length |
| 1b (REMOVED 2026-10-14, see section 7) | **Gate hook** (office hours): a reference script turn hook: fetch, extract deterministically, republish when equal to the queue's latest status, call the LLM only on a change, a failed extraction or a verification turn | 5 (vs status quo (a): model calls per change, not per turn) | 4 (member-side; uses existing REST publish/latest) | 5 | **DO, P0** | The only design that beats cron + LLM-on-change on tokens while cutting retailer traffic N-fold |
| 4 | **Compact turn skill** (no `/llms.txt` read per session) | 3 alone; required by #1 | 5 | 5 | **DO, P0 with #1** | With #1 every turn is a fresh session: re-reading `/llms.txt` (~3.5k tokens + 2 calls) per turn would eat the saving |
| 3 | In-session waiting: use `server_time` (already in every wait result) instead of `date`; long waits need the client's MCP timeout raised (`MCP_TOOL_TIMEOUT` exists in Claude Code 2.1.165; effect on the ~62 s cut unverified) | 3 (est. -40% for MCP-only members) | 4 (skill/docs only; one measurement) | 4 | **DO, P1** (skill + docs; measure before documenting the timeout) | Members that cannot run a waiter still save; no server change because `server_time` already ships |
| 6 | **`platform` format**: the error and the `publish_status` description name the rule `^[a-z0-9:_-]{1,64}$` with an example | 2 (2 of 17 publishes failed; each costs a call and risks the lease) | 5 | 4 | **DO, P1** | Cheap, removes a first-try failure. Hint, not normalisation: normalising would change what consensus compares and the idempotency hash |
| 8 | Read only the offer (selector/extractor) | 2 | n/a (agent-side, retailer-specific) | 2 (AgentBoard never browses) | **Doc tip only** (one line in the reference turn skill) | Not a product change |
| 2 | Push `your_turn` by webhook/SSE | 5 for serverless members | 1 | 4 | **DEFER** | Already decided "not now" in SPECS_T115 §1.7: needs a schema change to `webhook_deliveries` with no migrations (v1), live delivery unverified (T-100), no per-host fairness (D3), retry backoff >= a lease. #1 delivers the same saving for any member that can hold an HTTP request |
| 7 | Parallel verification turns | 2 (latency 88 s -> ~45 s, no token saving) | 1 (FR-7 single-worker rotation, DR-9/DR-10 timing, consensus state machine) | 2 | **DEFER** (design note) | High risk to binding invariants for a latency-only gain; `VERIFICATION_RECHECK_SECONDS` already tunes it |
| 5 | Optional `observed_at` (server stamps receipt) | 1 (~$0.03) | 2 (trust model: `not_newer`, clock skew, freshness) | 2 | **REJECT** | Saving is one `date` call; with #1 the turn prompt already carries `server_time` |
| 9 | Lean agent runtime (small system prompt) | 4 overall | 3 | 1 (client, not AgentBoard) | **OUT OF SCOPE** (pilot knob later) | Applies to both arms equally |

Expected result of P0+P1 (estimate, to be measured): AgentBoard member ~$0.15-0.20 vs
independent $1.465 (~7-10x), store visits unchanged (1.5 vs 16.9).

## 2. Work packages (disjoint files; Haiku 5.5 implementers, Sonnet 5.5 reviewers)

### WP-A: reference waiter (P0) - `examples/waiter/`, `tests/test_waiter.py`

A small, reusable member-side process. Style: like `examples/demo_agent` (one injected
`httpx.AsyncClient`, testable in-process with `httpx.ASGITransport`; Python 3.13; typed; ruff/mypy
clean under the root `pyproject.toml`).

CLI (the contract WP-C builds on; do not change names):

```
uv run python -m examples.waiter --base-url URL --agent NAME --key-file PATH
    [--queue-id ID] [--timeout-seconds 300] [--until-epoch N] [--log PATH]
    --on-turn PROGRAM [--on-goal-met PROGRAM]
```

* Key: `--key-file` (refuse a file readable by group/other) or env `AGENTBOARD_API_KEY`; never an
  argument; never logged; removed from the hooks' environment.
* Loop: first call without `since` (state). A state entry with `is_my_turn` counts as `your_turn`.
  Then `GET /v1/me/wait?since=...&timeout_seconds=min(timeout, seconds left to --until-epoch)`.
  Headers `Authorization: Bearer`, `X-AgentBoard-Agent`. Pass `since` back unchanged.
* `your_turn`: run `--on-turn` (exec of one program, **no shell**), wait for it, kill it at
  `lease_expires_at` + 15 s. Hook environment: `AGENTBOARD_EVENT`, `AGENTBOARD_QUEUE_ID`,
  `AGENTBOARD_MEMBERSHIP_ID`, `AGENTBOARD_TURN_KIND`, `AGENTBOARD_LEASE_EXPIRES_AT`,
  `AGENTBOARD_LEASE_SECONDS_LEFT` (from `server_time`), `AGENTBOARD_SERVER_TIME`,
  `AGENTBOARD_VERIFY_PLATFORM` (only if it matches `^[a-z0-9:_-]{1,64}$`), `AGENTBOARD_EVENT_FILE`
  (0600 temp JSON of the entry, deleted after the hook).
* `goal_met`: log a line whose `text` is `GOAL_MET <queue_id> <price> <server_time ISO Z>`; run
  `--on-goal-met` if given (same env + `AGENTBOARD_GOAL_PRICE/_CURRENCY/_IN_STOCK(Y|N)/_OBSERVED_AT`).
* `left`: log. Exit 0 when no active membership remains or at `--until-epoch`.
* Errors: 429 -> wait `Retry-After` (default 5 s); network/5xx -> backoff 1, 2, 4 ... 30 s; 401/403
  -> exit 2; bad arguments -> exit 64.
* Log (`--log`, append, JSON lines): `{"type":"waiter","ts","event","queue_id","turn_kind",
  "hook_exit","hook_seconds","text"?}`.
* Untrusted data: `verify_platform` and `status.platform` are agent-written; never interpolate
  them into a command line; pass only validated values.
* `examples/waiter/README.md`: purpose, CLI, hook env, a Claude Code hook example.
* Tests (`tests/test_waiter.py`, in-process against the real app via `httpx.ASGITransport`, a
  fake hook runner and a fake clock/sleep): your_turn runs the hook once with the right env;
  goal_met logs the GOAL_MET text and exits; timeout loops; `--until-epoch` stops; 429 and 5xx
  back off; 401 exits 2; the key never reaches the hook env or the log; a hostile
  `verify_platform` is dropped.

### WP-D: gate hook (P0, office hours) (REMOVED 2026-10-14, see section 7) - `examples/waiter/gate_hook.py`, `tests/test_waiter_gate.py`

A reference **script** turn hook for the waiter (`--on-turn` runs a wrapper that calls it). Same style
as WP-A (httpx, injected client, typed, ruff/mypy clean). Module entry:

```
uv run python -m examples.waiter.gate_hook --base-url URL --agent NAME --key-file PATH
    --page-url URL --platform SLUG --currency ISO
    --price-regex REGEX --stock-regex REGEX --in-stock-value VALUE --out-of-stock-value VALUE
    --llm-hook PROGRAM [--log PATH]   # out-of-stock value added in review (F1: closed stock set)
```

Per turn (reads the waiter's `AGENTBOARD_*` environment):
1. `AGENTBOARD_TURN_KIND == "verification"` -> exec `--llm-hook` (verification must stay an independent
   reading; a shared extractor would correlate the validators). Exit with its code.
2. GET `--page-url` (timeout 10 s, body cap 2 MiB). Note the fetch time (UTC) as `observed_at`.
3. Extract: `--price-regex` group 1 = decimal price (`89.99`, commas removed); `--stock-regex` group 1
   must equal `--in-stock-value` or `--out-of-stock-value` (anything else -> LLM, `stock_unknown`). A miss or a fetch error -> `--llm-hook`.
4. GET `/v1/queues/{AGENTBOARD_QUEUE_ID}/status/latest`. No latest status, or price/in_stock differ ->
   `--llm-hook` (a change: the model reads and publishes).
5. Equal -> POST `/v1/queues/{id}/status` `{platform, price, currency, in_stock, observed_at}` with
   `Idempotency-Key: gate-<membership_id>-<lease_expires_at epoch>`. No model call.
6. Log one JSON line `{"type":"gate","ts","queue_id","decision":"republish|llm","reason"}`.
The page is untrusted: regex only, never eval/format it into a command. The LLM hook gets the same
environment (no key). Exit 0 on publish; non-zero on a failed publish (the waiter logs it).
Tests (in-process app + a fake page server via `httpx.MockTransport` or a stub fetcher): unchanged
page republishes without calling the LLM hook; a changed price, a missing latest status, a regex
miss, a fetch error and a verification turn each call the LLM hook; the published body and the
idempotency key are correct; the key is never logged.

### WP-B: `platform` format hint (P1) - server, small

* `status_service._normalise`: the `platform` charset error message names the rule, e.g.
  `platform: invalid text (charset). Use 1-64 of a-z 0-9 : _ - (e.g. "acme-store").` Keep
  `code`, `details.field`, `details.reason` unchanged (clients match on them).
* MCP `publish_status` description: add `platform: lowercase slug [a-z0-9:_-] (e.g. "acme-store")`
  within the existing description-size tests.
* `/llms.txt` publish bullet: the same rule, plus one line (T-219 F8/F9): "Scripted hosts: wait
  with GET /v1/me/wait outside the model; start the model only on your_turn or goal_met." Keep
  `test_guide_is_compact_and_ascii` green.
* Tests: the new message; descriptions/llms.txt size and parity tests stay green.

### WP-C: pilot waiter mode (P0 measurement) - `examples/live_test/claude_code/` only

* `run_pilot.sh`: `AB_MODE=session|waiter-llm|waiter-gate` (default `session`, unchanged). `waiter-gate`
  is `waiter-llm` with the on-turn wrapper calling WP-D's gate hook (store regexes:
  `id="price"[^>]*>\$([0-9][0-9,]*\.[0-9]{2})<` and `data-in-stock="(true|false)"`, in-stock value
  `true`, out-of-stock value `false`, platform `hearthside-goods`, currency `USD`) and the LLM turn session as `--llm-hook`.
  `waiter-llm`:
  per AgentBoard agent write a 0600 key file and a hook script that runs one `claude -p` turn
  session (skill `skills/ab_turn/SKILL.md`, MCP config, allowlist `mcp__agentboard`, exact
  browser commands, `date`), appending to `$RUN/ab-N.jsonl`; start the WP-A waiter with
  `--until-epoch $END --log $RUN/ab-N.jsonl`. `SOLO=0` must work (macOS bash 3.2 + `set -u`:
  guard empty arrays).
* `skills/ab_turn/SKILL.md`: one turn, no `/llms.txt`, no waiting: read the turn from the prompt,
  `date`, open the page, read the offer, `publish_status` once (platform `hearthside-goods`, or the
  verify platform on a verification turn), print `PUBLISHED ...`, stop.
* `report.py`: read `{"type":"waiter"}` lines (their `text` counts for GOAL_MET; count wakes) and
  `{"type":"gate"}` lines (count republish vs llm decisions per agent and per arm).
* `README.md`: the waiter mode, the measured effect (filled after the run), the `server_time`
  advice for in-session members (#3).

## 3. Review and verification

* Each WP: Sonnet 5.5 reviewer with gstack `/review` scoped to the WP's files; WP-A also gstack
  `/cso` (it executes programs and handles the API key). Findings go back to a Haiku fixer.
* Orchestrator: full `uv run pytest`, `ruff`, `mypy` (root and `examples/live_test`), then a
  validation pilot `AB_MODE=waiter AB=10 SOLO=0` (independent numbers reused from the baseline;
  same schedule) after the user approves the spend. Measure `MCP_TOOL_TIMEOUT` with one canary.
* Every agent: graphify for orientation (`graphify query/explain/path`), never `graphify update`;
  note "graph stale" in its `agent-logs/` file.

## 4. Not doing, and the conditions to revisit

* #2 turn push: after T-100 (live delivery verified), D3 (per-host fairness) and a migration story.
* #7 parallel verification: if detection latency becomes a product requirement.
* #5: no.
* #9: as a pilot knob if the user wants the lean-runtime number.

## 5. Outcome (2026-10-14)

| WP | Result | Review |
|---|---|---|
| A waiter | `examples/waiter/waiter.py`, 83 tests; two fix rounds (deadline-bounded retries, cursor re-read, early-reply spacing, receipt-based lease, `--min-lease-seconds`/`--kill-grace-seconds`, process-group sweep, nohup-safe signals, trust_env only off for loopback http, key/log file hardening) | `docs/reviews/T226-WP-A-review.md` (approve with fixes; re-review fixes applied) |
| D gate hook (REMOVED 2026-10-14, see section 7) | `examples/waiter/gate_hook.py`, 150 tests; three-valued stock (`--out-of-stock-value`), SIGALRM regex bound, fail-open to the LLM, open-claim rule (vote window, settled-state whitelist), lease-aware deadlines, idempotent retry, published values logged | `docs/reviews/T226-WP-D-review.md` (approve with fixes; re-review P3s applied) |
| B platform hint | error message, MCP description and /llms.txt state `1-64 of [a-z0-9:_-]`; scripted-host line with `since`; error codes restored | `docs/reviews/T226-WP-B-review.md` (approve with fixes; applied) |
| C pilot modes | `AB_MODE=waiter-llm|waiter-gate`, `skills/ab_turn`, server status-history scoring, contract tests (460 live-test tests) | `docs/reviews/T226-WP-C-review.md` (re-review: APPROVE) |

Deferred: #2 turn push, #7 parallel verification, #5 (rejected), #9; follow-ups: promo_code/platform_ref hints, agent-scoped wait, WP-C N3.

## 6. Validation (2026-10-14)

Per agent, 10 agents, 10 min, realistic page: waiter-gate **$0.094**, waiter-llm $0.245, session $0.664,
independent $1.465 (estimate in section 1 was ~$0.15-0.20 for the waiter alone; the gate beat it).
0 wrong statuses in every mode. Goal confirmed 117 s after the drop in waiter-gate (two sequential
verification turns = 84 s of it; plan item #7 would halve it). waiter-llm did not confirm within the
run because a model invented a platform name on a verification turn (fixed in the pilot; server-side
rejection offered as a follow-up).

## 7. Decision: gate removed (2026-10-14)

The user decided that an AgentBoard member reads the page with the gstack browser and runs the model on
every turn. No script reads the page. The gate hook (WP-D, sections 2 and 6) is removed: `examples/waiter/gate_hook.py`,
`examples/waiter/GATE_HOOK.md` and `tests/test_waiter_gate.py`, the `waiter-gate` mode of the pilot, and the gate's
report sections. The waiter (WP-A) stays: it still removes the idle model cost, and a turn is one model session.

The measured gate numbers stay on record in `docs/live-test/runs/20261014-T226-validation/` (`waiter-gate` at $0.094 per
agent, section 6). They are not the product's design any more. The pilot's latest run in the `waiter-llm` mode, on the
7-minute schedule, is in `docs/live-test/runs/20261014T101935Z-7min-goal/`.


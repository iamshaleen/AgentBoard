# T-226 validation pilot, 2026-10-14: analysis

Same setup as the baseline pilot (`../20261014T011656Z-claude-code-pilot/`): Claude Code `claude -p`
on Haiku 5.5, subscription auth, gstack headless browser, the realistic kettle page, 10 AgentBoard
agents, 10 minutes, one check every 30 s, schedule: decoy (out of stock, $59.99) at 4:00, back to
$89.99 at 5:00, real drop to $64.99 at 8:00 (goal: <= $69.99 in stock). Independent-agent numbers
are reused from the baseline (same page, schedule and model). Costs are Claude Code's API
list-price equivalents ($3/M input, $3.75/M cache write, $0.30/M cache read, $15/M output).
Raw: `summary-*.md`, `meta-*.json`, `status-history-*.json` here; full logs in
`~/agentboard-smoke/runs/{20261014T050352Z,20261014T050552Z,20261014T051627Z}`.

## Headline

| Per agent (10 min) | session (baseline) | **waiter-llm** | **waiter-gate** | independent (baseline) |
|---|---|---|---|---|
| Cost USD | 0.664 | **0.245** | **0.094** | 1.465 |
| vs independent | 0.45x | 0.17x | **0.064x (15.6x cheaper)** | 1x |
| Model calls | 26.6 | 7.9 | **3.0** | 59.4 |
| Store visits (whole arm) | 15 | 15 | 22 | 169 |
| Checks published (whole arm) | 15 | 15 | 18 | (169 checks) |
| Wrong statuses | 0 | 0 of 15 | 0 of 18 | 0 |
| Goal confirmed after the drop | 88 s | not within the run (see below) | 117 s | 16 s (no verification) |

Arm totals: session $6.64, waiter-llm $2.45, waiter-gate **$0.94**, independent $14.65.
Validation spend (API-equivalent): canary $0.52 + gate $0.94 + llm $2.45 = $3.91.

## What each change bought

* **Waiter (no model while waiting):** 26.6 -> 7.9 model calls per agent; $0.664 -> $0.245. Every
  model call now belongs to a turn; idle agents cost nothing.
* **Gate (no model when nothing changed):** of 18 turns, 12 were republished by the gate with no model
  call; the model ran 6 times for the whole group: the first publish (`no_latest`), the three real
  changes (decoy, restore, drop) and two verification turns. $0.245 -> $0.094 per agent. The group
  paid about one model call per page change plus the verification turns, as designed.
* **Per LLM turn session:** ~$0.16 warm (~$0.36 cold, the first session of a run), 5 model calls
  (date, ToolSearch, goto, text, publish), 10-13 s, well inside the 30 s lease.

## Detection timeline (waiter-gate)

| | t (s) |
|---|---|
| Drop in the store | 480 |
| Next turn sees it (previous turn fell at 473) | 507 (+27, cadence luck) |
| Gate sees a change -> model reads and publishes the claim | 513 (+6) |
| Verification turn 1 (ab-8) / turn 2 (ab-10) | 546 / 589 |
| Quorum corroborates, `goal_met` to every member | 597 (+84 for the two verifications) |

72% of the delay is the two verification turns running one after another (deferred plan item #7,
parallel verification, would cut it to ~45 s). With the gate the check cadence tightened to ~32 s
(baseline session mode ~38 s, waiter-llm ~40 s).

## Findings

1. **Model-invented platform stalled consensus (waiter-llm).** On a verification turn ab-3 published
   `platform: "hearthside-verify"` instead of `hearthside-goods`. The server accepted it as a new claim
   on another platform, the next verifier was asked about that platform, and the goal-meeting claim
   stayed `pending` (1 of 2 agreeing votes) until the run ended. Fixed in the pilot (the wrapper now
   passes the exact platform). Product follow-up offered: reject a verification-turn publish whose
   platform differs from `verify_platform` with a clear error so the agent can retry inside its lease.
2. **Claude Code cache effect.** Loading the MCP tool through ToolSearch changes the tool set mid-session
   and forces a partial cache rewrite (~12k tokens per warm session). Loading MCP tools up front
   (Claude Code's tool-search setting) is a further client-side lever, not measured here.
3. **No wrong readings in any mode**, including the gate's regex reads on a page with 15 decoy prices;
   the out-of-stock decoy was read correctly every time (no false goal).
4. **Statuses that meet no one's goal get no validators** (`no_validators`), so routine checks cost no
   verification work; only the goal-meeting claim triggered verification turns.

## Caveats

One run per mode, one product, n = 10 agents. The independent arm is the baseline run's (cheapest
independent design: fresh session per check). The gate's extraction is site-specific (regexes for this
page); on a real retailer it needs per-site configuration, and verification turns always use the model.

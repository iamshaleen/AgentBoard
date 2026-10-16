# Claude Code pilot: 20261016T051420Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 5 AgentBoard + 5 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 4 | 16 | 11,656 | 93,711 | 782,732 | 119 | 0.030 | 0.675 | 0.000 | 4 | 4 | 4 (0) | 0 | t+520 s |
| ab-2 | 3 | 13 | 8,744 | 35,398 | 675,102 | 103 | 0.016 | 0.405 | 0.000 | 3 | 3 | 3 (0) | 0 | t+517 s |
| ab-3 | 3 | 13 | 8,744 | 35,073 | 674,507 | 105 | 0.016 | 0.398 | 0.000 | 3 | 3 | 3 (0) | 0 | t+518 s |
| ab-4 | 2 | 10 | 5,832 | 23,223 | 519,822 | 90 | 0.011 | 0.285 | 0.000 | 2 | 2 | 2 (0) | 0 | t+518 s |
| ab-5 | 2 | 8 | 5,828 | 23,386 | 414,625 | 61 | 0.010 | 0.255 | 0.000 | 2 | 2 | 2 (0) | 0 | t+519 s |
| solo-1 | 15 | 50 | 42,190 | 156,795 | 1,568,366 | 458 | 0.058 | 1.400 | 0.000 | 15 | 0 | 0 (0) | 0 | t+427 s |
| solo-2 | 15 | 53 | 42,196 | 124,797 | 1,699,660 | 497 | 0.053 | 1.300 | 0.000 | 15 | 0 | 0 (0) | 0 | t+433 s |
| solo-3 | 7 | 27 | 19,696 | 58,578 | 875,169 | 248 | 0.026 | 0.633 | 0.000 | 7 | 0 | 0 (0) | 0 | - |
| solo-4 | 15 | 50 | 42,190 | 125,457 | 1,597,715 | 462 | 0.052 | 1.286 | 0.000 | 15 | 0 | 0 (0) | 0 | t+445 s |
| solo-5 | 14 | 48 | 39,380 | 116,746 | 1,537,134 | 452 | 0.049 | 1.212 | 0.000 | 14 | 0 | 0 (0) | 0 | t+420 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 5 | 12.0 | 0.017 | 0.083 | 2.017 | 14 | 2.8 | 55,299 | 98 s (5/5 agents) |
| independent | 5 | 45.6 | 0.048 | 0.238 | 5.832 | 66 | 13.2 | 35,302 | 13 s (4/5 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 5 | 60 | 56 | 14 | 28 | 14 | 12.0 | 11.2 | 2.8 | 5.6 |
| independent | 5 | 228 | 199 | 0 | 132 | 67 | 45.6 | 39.8 | 0.0 | 26.4 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

Waiter polls (HTTP requests to `GET /v1/me/wait`, not model or MCP calls): AgentBoard 28. Per agent: see the Waiter table.

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 4 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-2 | 3 | 0 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-3 | 3 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-4 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-5 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |

- **Waiter, all agents:** 14 turns started, 0 skipped for the lease, 28 polls.

## Published statuses (the server's record)

| publisher arm | statuses | wrong | wrong share | quorum | attestation | inheritance | undecided | linked (corroborated_by) | no price or stock |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 14 | 0 | 0% | 1 | 2 | 0 | 11 | 3 | 0 |

Consensus state of the same statuses:

| publisher arm | corroborated | pending | debated | rejected | expired | no_validators | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 3 | 0 | 0 | 0 | 0 | 11 | 0 |

Every status of the queue is scored here, whichever publisher made it; scored at its `observed_at`. `decided_by` is how a claim became corroborated: `quorum` (its own validators), `attestation` (another claim's quorum), `inheritance` (a corroborated root). `undecided` is a status with no `decided_by`; the state table breaks it down (`no_validators`, `pending`, `debated`, `rejected`, `expired`). `linked` counts statuses that name the status that corroborated them.

## Tool calls (all agents of the arm)

- **AgentBoard:** date 14, browse goto 14, browse text 14, publish_status 14
- **independent:** date 66, browse goto 66, browse text 66, echo 1

# Claude Code pilot: 20261020T032742Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 5 AgentBoard + 5 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 3 | 15 | 8,808 | 81,637 | 733,024 | 137 | 0.026 | 0.588 | 0.000 | 3 | 3 | 3 (0) | 0 | t+464 s |
| ab-2 | 2 | 9 | 5,870 | 23,211 | 467,144 | 94 | 0.011 | 0.267 | 0.000 | 2 | 2 | 2 (0) | 0 | t+464 s |
| ab-3 | 3 | 14 | 8,806 | 35,110 | 727,491 | 148 | 0.016 | 0.415 | 0.000 | 3 | 3 | 3 (0) | 0 | t+466 s |
| ab-4 | 3 | 14 | 8,806 | 35,148 | 727,589 | 125 | 0.016 | 0.416 | 0.000 | 3 | 3 | 3 (0) | 0 | t+464 s |
| ab-5 | 3 | 15 | 8,808 | 35,869 | 785,656 | 122 | 0.018 | 0.445 | 0.000 | 3 | 4 | 4 (1) | 0 | t+464 s |
| solo-1 | 15 | 51 | 42,192 | 156,403 | 1,601,930 | 485 | 0.058 | 1.403 | 0.000 | 15 | 0 | 0 (0) | 0 | t+426 s |
| solo-2 | 15 | 53 | 42,196 | 125,470 | 1,700,770 | 508 | 0.053 | 1.314 | 0.000 | 15 | 0 | 0 (0) | 0 | t+432 s |
| solo-3 | 15 | 53 | 42,196 | 125,682 | 1,700,587 | 527 | 0.053 | 1.312 | 0.000 | 15 | 0 | 0 (0) | 0 | t+437 s |
| solo-4 | 15 | 50 | 42,190 | 126,094 | 1,599,703 | 470 | 0.053 | 1.295 | 0.000 | 15 | 0 | 0 (0) | 0 | t+445 s |
| solo-5 | 14 | 49 | 39,382 | 116,687 | 1,570,316 | 465 | 0.049 | 1.208 | 0.000 | 14 | 0 | 0 (0) | 0 | t+420 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 5 | 13.4 | 0.017 | 0.087 | 2.132 | 14 | 2.8 | 55,130 | 44 s (5/5 agents) |
| independent | 5 | 51.2 | 0.053 | 0.267 | 6.533 | 74 | 14.8 | 35,290 | 12 s (5/5 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 5 | 67 | 57 | 15 | 28 | 14 | 13.4 | 11.4 | 3.0 | 5.6 |
| independent | 5 | 256 | 222 | 0 | 148 | 74 | 51.2 | 44.4 | 0.0 | 29.6 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

Waiter polls (HTTP requests to `GET /v1/me/wait`, not model or MCP calls): AgentBoard 28. Per agent: see the Waiter table.

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 3 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-2 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-3 | 3 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-4 | 3 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-5 | 3 | 0 | 0 | 0 | 0 | 1 | 0 | 6 |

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

- **AgentBoard:** publish_status 15, date 14, browse goto 14, browse text 14
- **independent:** date 74, browse goto 74, browse text 74

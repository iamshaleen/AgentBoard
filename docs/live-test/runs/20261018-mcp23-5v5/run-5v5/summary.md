# Claude Code pilot: 20261018T145552Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 5 AgentBoard + 5 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 4 | 19 | 11,742 | 93,655 | 940,829 | 171 | 0.031 | 0.722 | 0.000 | 4 | 4 | 4 (0) | 0 | t+545 s |
| ab-2 | 2 | 9 | 5,870 | 23,292 | 467,112 | 75 | 0.011 | 0.269 | 0.000 | 2 | 2 | 2 (0) | 0 | t+546 s |
| ab-3 | 1 | 5 | 2,936 | 11,557 | 259,804 | 47 | 0.006 | 0.141 | 0.000 | 1 | 1 | 1 (0) | 0 | t+544 s |
| ab-4 | 5 | 24 | 14,678 | 57,951 | 1,246,619 | 243 | 0.028 | 0.699 | 0.000 | 5 | 5 | 5 (1) | 0 | t+544 s |
| ab-5 | 3 | 14 | 8,806 | 35,666 | 732,979 | 103 | 0.017 | 0.436 | 0.000 | 3 | 4 | 4 (2) | 0 | t+543 s |
| solo-1 | 15 | 54 | 42,198 | 156,418 | 1,704,453 | 523 | 0.060 | 1.435 | 0.000 | 15 | 0 | 0 (0) | 0 | t+427 s |
| solo-2 | 15 | 53 | 42,196 | 125,199 | 1,699,901 | 528 | 0.053 | 1.311 | 0.000 | 15 | 0 | 0 (0) | 0 | t+435 s |
| solo-3 | 15 | 52 | 42,194 | 125,290 | 1,666,237 | 506 | 0.053 | 1.299 | 0.000 | 15 | 0 | 0 (0) | 0 | t+440 s |
| solo-4 | 15 | 50 | 42,190 | 125,230 | 1,597,852 | 470 | 0.052 | 1.278 | 0.000 | 15 | 0 | 0 (0) | 0 | t+446 s |
| solo-5 | 14 | 52 | 39,388 | 116,195 | 1,671,751 | 537 | 0.050 | 1.238 | 0.000 | 14 | 0 | 0 (0) | 0 | t+421 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 5 | 14.2 | 0.018 | 0.092 | 2.266 | 15 | 3.0 | 55,122 | 124 s (5/5 agents) |
| independent | 5 | 52.2 | 0.053 | 0.267 | 6.561 | 74 | 14.8 | 35,247 | 15 s (5/5 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 5 | 71 | 61 | 16 | 30 | 15 | 14.2 | 12.2 | 3.2 | 6.0 |
| independent | 5 | 261 | 222 | 0 | 148 | 74 | 52.2 | 44.4 | 0.0 | 29.6 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

Waiter polls (HTTP requests to `GET /v1/me/wait`, not model or MCP calls): AgentBoard 30. Per agent: see the Waiter table.

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 4 | 0 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-2 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-3 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-4 | 5 | 1 | 0 | 0 | 0 | 1 | 0 | 8 |
| ab-5 | 3 | 0 | 0 | 0 | 0 | 1 | 0 | 6 |

- **Waiter, all agents:** 15 turns started, 0 skipped for the lease, 30 polls.

## Published statuses (the server's record)

| publisher arm | statuses | wrong | wrong share | quorum | attestation | inheritance | undecided | linked (corroborated_by) | no price or stock |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 13 | 0 | 0% | 1 | 2 | 0 | 10 | 3 | 0 |

Consensus state of the same statuses:

| publisher arm | corroborated | pending | debated | rejected | expired | no_validators | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 3 | 0 | 0 | 0 | 0 | 10 | 0 |

Every status of the queue is scored here, whichever publisher made it; scored at its `observed_at`. `decided_by` is how a claim became corroborated: `quorum` (its own validators), `attestation` (another claim's quorum), `inheritance` (a corroborated root). `undecided` is a status with no `decided_by`; the state table breaks it down (`no_validators`, `pending`, `debated`, `rejected`, `expired`). `linked` counts statuses that name the status that corroborated them.

## Tool calls (all agents of the arm)

- **AgentBoard:** publish_status 16, date 15, browse goto 15, browse text 15
- **independent:** date 74, browse goto 74, browse text 74

# Claude Code pilot: 20261014T101935Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 10 AgentBoard + 10 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 11 | 6,913 | 100,825 | 306,913 | 90 | 0.025 | 0.524 | 0.000 | 2 | 2 | 2 (0) | 0 | t+539 s |
| ab-2 | 1 | 5 | 3,456 | 23,663 | 164,124 | 76 | 0.007 | 0.160 | 0.000 | 1 | 1 | 1 (0) | 0 | t+537 s |
| ab-3 | 2 | 10 | 6,912 | 39,532 | 333,082 | 89 | 0.013 | 0.297 | 0.000 | 2 | 2 | 2 (0) | 0 | t+538 s |
| ab-4 | 1 | 5 | 3,456 | 15,629 | 169,097 | 52 | 0.006 | 0.134 | 0.000 | 1 | 1 | 1 (0) | 0 | t+538 s |
| ab-5 | 1 | 5 | 3,456 | 15,621 | 169,057 | 46 | 0.006 | 0.134 | 0.000 | 1 | 1 | 1 (0) | 0 | t+538 s |
| ab-6 | 2 | 10 | 6,912 | 42,869 | 328,285 | 101 | 0.014 | 0.309 | 0.000 | 2 | 2 | 2 (0) | 0 | t+538 s |
| ab-7 | 1 | 6 | 3,458 | 24,570 | 199,033 | 58 | 0.008 | 0.179 | 0.000 | 1 | 1 | 1 (0) | 0 | t+537 s |
| ab-8 | 1 | 5 | 3,456 | 23,925 | 164,252 | 35 | 0.007 | 0.163 | 0.000 | 1 | 1 | 1 (0) | 0 | t+539 s |
| ab-9 | 2 | 10 | 6,912 | 48,603 | 329,003 | 69 | 0.015 | 0.337 | 0.000 | 2 | 2 | 2 (0) | 0 | t+540 s |
| ab-10 | 1 | 5 | 3,456 | 23,681 | 164,141 | 71 | 0.007 | 0.160 | 0.000 | 1 | 1 | 1 (0) | 0 | t+538 s |
| solo-1 | 15 | 51 | 42,192 | 132,577 | 1,624,089 | 474 | 0.053 | 1.302 | 0.000 | 15 | 0 | 0 (0) | 0 | t+427 s |
| solo-2 | 15 | 52 | 42,194 | 131,921 | 1,657,928 | 499 | 0.054 | 1.309 | 0.000 | 15 | 0 | 0 (0) | 0 | t+429 s |
| solo-3 | 15 | 52 | 42,194 | 125,699 | 1,667,154 | 512 | 0.053 | 1.297 | 0.000 | 15 | 0 | 0 (0) | 0 | t+436 s |
| solo-4 | 15 | 53 | 42,196 | 126,039 | 1,701,014 | 507 | 0.053 | 1.316 | 0.000 | 15 | 0 | 0 (0) | 0 | t+435 s |
| solo-5 | 7 | 26 | 19,694 | 59,065 | 842,009 | 257 | 0.026 | 0.633 | 0.000 | 7 | 0 | 0 (0) | 0 | - |
| solo-6 | 15 | 54 | 42,198 | 125,480 | 1,734,527 | 533 | 0.053 | 1.319 | 0.000 | 15 | 0 | 0 (0) | 0 | t+442 s |
| solo-7 | 15 | 54 | 42,198 | 124,707 | 1,733,729 | 545 | 0.053 | 1.301 | 0.000 | 15 | 0 | 0 (0) | 0 | t+445 s |
| solo-8 | 15 | 52 | 42,194 | 125,216 | 1,666,819 | 500 | 0.052 | 1.282 | 0.000 | 15 | 0 | 0 (0) | 0 | t+448 s |
| solo-9 | 14 | 48 | 39,380 | 117,484 | 1,537,629 | 465 | 0.049 | 1.207 | 0.000 | 14 | 0 | 0 (0) | 0 | t+421 s |
| solo-10 | 14 | 47 | 39,378 | 118,013 | 1,504,610 | 446 | 0.049 | 1.209 | 0.000 | 14 | 0 | 0 (0) | 0 | t+426 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 10 | 7.2 | 0.011 | 0.107 | 2.398 | 14 | 1.4 | 37,994 | 118 s (10/10 agents) |
| independent | 10 | 48.9 | 0.049 | 0.495 | 12.175 | 140 | 14.0 | 35,293 | 15 s (9/10 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 10 | 72 | 70 | 14 | 28 | 28 | 7.2 | 7.0 | 1.4 | 2.8 |
| independent | 10 | 489 | 421 | 0 | 280 | 141 | 48.9 | 42.1 | 0.0 | 28.0 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| ab-2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| ab-3 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| ab-4 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| ab-5 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| ab-6 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 0 |
| ab-7 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| ab-8 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| ab-9 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 0 |
| ab-10 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |

- **Waiter, all agents:** 14 turns started, 0 skipped for the lease, 0 polls.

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

- **AgentBoard:** date 14, browse goto 14, ToolSearch 14, browse text 14, publish_status 14
- **independent:** date 140, browse goto 140, browse text 140, echo 1

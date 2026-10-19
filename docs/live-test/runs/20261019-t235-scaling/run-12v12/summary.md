# Claude Code pilot: 20261019T124631Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 12 AgentBoard + 12 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 9 | 5,870 | 23,149 | 466,925 | 98 | 0.011 | 0.266 | 0.000 | 2 | 2 | 2 (0) | 0 | t+500 s |
| ab-2 | 1 | 4 | 2,934 | 11,785 | 207,417 | 29 | 0.005 | 0.129 | 0.000 | 1 | 1 | 1 (0) | 0 | t+497 s |
| ab-3 | 2 | 9 | 5,870 | 23,220 | 466,897 | 94 | 0.011 | 0.267 | 0.000 | 2 | 2 | 2 (0) | 0 | t+502 s |
| ab-4 | 1 | 4 | 2,934 | 11,684 | 207,244 | 32 | 0.005 | 0.127 | 0.000 | 1 | 1 | 1 (0) | 0 | t+498 s |
| ab-5 | 1 | 5 | 2,936 | 11,625 | 259,994 | 45 | 0.006 | 0.143 | 0.000 | 1 | 1 | 1 (0) | 0 | t+497 s |
| ab-6 | 1 | 5 | 2,936 | 11,625 | 259,782 | 45 | 0.006 | 0.142 | 0.000 | 1 | 1 | 1 (0) | 0 | t+498 s |
| ab-7 | 1 | 4 | 2,934 | 11,736 | 207,404 | 29 | 0.005 | 0.128 | 0.000 | 1 | 1 | 1 (0) | 0 | t+497 s |
| ab-8 | 1 | 4 | 2,934 | 11,480 | 206,920 | 47 | 0.005 | 0.123 | 0.000 | 1 | 1 | 1 (0) | 0 | t+497 s |
| ab-9 | 1 | 5 | 2,936 | 11,788 | 260,403 | 45 | 0.006 | 0.146 | 0.000 | 1 | 1 | 1 (0) | 0 | t+499 s |
| ab-10 | 1 | 5 | 2,936 | 11,745 | 260,163 | 45 | 0.006 | 0.145 | 0.000 | 1 | 1 | 1 (0) | 0 | t+498 s |
| ab-11 | 1 | 4 | 2,934 | 11,824 | 207,526 | 32 | 0.005 | 0.130 | 0.000 | 1 | 1 | 1 (0) | 0 | t+498 s |
| ab-12 | 1 | 4 | 2,934 | 11,769 | 207,423 | 30 | 0.005 | 0.129 | 0.000 | 1 | 1 | 1 (0) | 0 | t+497 s |
| solo-1 | 15 | 50 | 42,190 | 122,691 | 1,601,939 | 489 | 0.052 | 1.276 | 0.000 | 15 | 0 | 0 (0) | 0 | t+427 s |
| solo-2 | 15 | 49 | 42,188 | 124,919 | 1,563,340 | 446 | 0.051 | 1.259 | 0.000 | 15 | 0 | 0 (0) | 0 | t+430 s |
| solo-3 | 15 | 50 | 42,190 | 121,870 | 1,600,729 | 484 | 0.051 | 1.256 | 0.000 | 15 | 0 | 0 (0) | 0 | t+432 s |
| solo-4 | 15 | 55 | 42,200 | 125,544 | 1,768,369 | 552 | 0.054 | 1.344 | 0.000 | 15 | 0 | 0 (0) | 0 | t+435 s |
| solo-5 | 15 | 53 | 42,196 | 121,952 | 1,702,772 | 533 | 0.052 | 1.288 | 0.000 | 15 | 0 | 0 (0) | 0 | t+437 s |
| solo-6 | 15 | 53 | 42,196 | 122,162 | 1,708,107 | 517 | 0.052 | 1.296 | 0.000 | 15 | 0 | 0 (0) | 0 | t+439 s |
| solo-7 | 15 | 52 | 42,194 | 122,329 | 1,669,735 | 522 | 0.052 | 1.293 | 0.000 | 15 | 0 | 0 (0) | 0 | t+442 s |
| solo-8 | 15 | 48 | 42,186 | 119,799 | 1,536,923 | 457 | 0.051 | 1.247 | 0.000 | 15 | 0 | 0 (0) | 0 | t+443 s |
| solo-9 | 15 | 54 | 42,198 | 125,447 | 1,739,092 | 532 | 0.054 | 1.327 | 0.000 | 15 | 0 | 0 (0) | 0 | t+446 s |
| solo-10 | 15 | 53 | 42,196 | 125,039 | 1,699,968 | 518 | 0.053 | 1.295 | 0.000 | 15 | 0 | 0 (0) | 2 | t+448 s |
| solo-11 | 14 | 47 | 39,378 | 117,053 | 1,503,559 | 436 | 0.049 | 1.202 | 0.000 | 14 | 0 | 0 (0) | 0 | t+421 s |
| solo-12 | 14 | 47 | 39,378 | 113,793 | 1,506,370 | 447 | 0.048 | 1.183 | 0.000 | 14 | 0 | 0 (0) | 0 | t+424 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 12 | 5.2 | 0.006 | 0.075 | 1.874 | 14 | 1.2 | 55,254 | 78 s (12/12 agents) |
| independent | 12 | 50.9 | 0.052 | 0.618 | 15.264 | 178 | 14.8 | 35,305 | 17 s (12/12 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 12 | 62 | 56 | 14 | 28 | 14 | 5.2 | 4.7 | 1.2 | 2.3 |
| independent | 12 | 611 | 536 | 0 | 356 | 180 | 50.9 | 44.7 | 0.0 | 29.7 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

Waiter polls (HTTP requests to `GET /v1/me/wait`, not model or MCP calls): AgentBoard 58. Per agent: see the Waiter table.

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-3 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-4 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-5 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-6 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-7 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-8 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-9 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-10 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-11 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-12 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |

- **Waiter, all agents:** 14 turns started, 0 skipped for the lease, 58 polls.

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
- **independent:** date 178, browse goto 178, browse text 178, echo 2

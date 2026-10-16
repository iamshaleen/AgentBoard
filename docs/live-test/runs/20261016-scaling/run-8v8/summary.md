# Claude Code pilot: 20261016T052332Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 8 AgentBoard + 8 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 9 | 5,830 | 23,321 | 467,295 | 103 | 0.011 | 0.270 | 0.000 | 2 | 2 | 2 (0) | 0 | t+505 s |
| ab-2 | 2 | 10 | 5,832 | 23,852 | 525,510 | 119 | 0.012 | 0.296 | 0.000 | 2 | 3 | 3 (1) | 0 | t+506 s |
| ab-3 | 3 | 14 | 8,746 | 34,997 | 727,489 | 123 | 0.016 | 0.414 | 0.000 | 3 | 3 | 3 (0) | 0 | t+505 s |
| ab-4 | 1 | 4 | 2,914 | 11,651 | 207,210 | 30 | 0.005 | 0.127 | 0.000 | 1 | 1 | 1 (0) | 0 | t+505 s |
| ab-5 | 1 | 4 | 2,914 | 11,705 | 207,117 | 29 | 0.005 | 0.128 | 0.000 | 1 | 1 | 1 (0) | 0 | t+506 s |
| ab-6 | 1 | 4 | 2,914 | 11,471 | 206,943 | 44 | 0.005 | 0.123 | 0.000 | 1 | 1 | 1 (0) | 0 | t+506 s |
| ab-7 | 3 | 15 | 8,748 | 35,089 | 780,320 | 140 | 0.017 | 0.432 | 0.000 | 3 | 3 | 3 (0) | 0 | t+508 s |
| ab-8 | 1 | 4 | 2,914 | 11,540 | 207,074 | 29 | 0.005 | 0.124 | 0.000 | 1 | 1 | 1 (0) | 0 | t+507 s |
| solo-1 | 15 | 53 | 42,196 | 124,716 | 1,699,396 | 516 | 0.053 | 1.299 | 0.000 | 15 | 0 | 0 (0) | 0 | t+425 s |
| solo-2 | 15 | 53 | 42,196 | 125,303 | 1,699,982 | 503 | 0.053 | 1.312 | 0.000 | 15 | 0 | 0 (0) | 0 | t+431 s |
| solo-3 | 15 | 52 | 42,194 | 125,041 | 1,665,690 | 483 | 0.053 | 1.306 | 0.000 | 15 | 0 | 0 (0) | 0 | t+434 s |
| solo-4 | 15 | 49 | 42,188 | 125,195 | 1,563,899 | 422 | 0.052 | 1.265 | 0.000 | 15 | 0 | 0 (0) | 0 | t+437 s |
| solo-5 | 15 | 51 | 42,192 | 125,433 | 1,632,085 | 485 | 0.053 | 1.296 | 0.000 | 15 | 0 | 0 (0) | 0 | t+440 s |
| solo-6 | 15 | 51 | 42,192 | 125,200 | 1,631,464 | 460 | 0.052 | 1.286 | 0.000 | 15 | 0 | 0 (0) | 0 | t+444 s |
| solo-7 | 15 | 52 | 42,194 | 125,132 | 1,665,976 | 505 | 0.053 | 1.295 | 0.000 | 15 | 0 | 0 (0) | 1 | t+449 s |
| solo-8 | 14 | 49 | 39,382 | 116,519 | 1,570,210 | 464 | 0.049 | 1.217 | 0.000 | 14 | 0 | 0 (0) | 0 | t+422 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 8 | 8.0 | 0.010 | 0.076 | 1.913 | 14 | 1.8 | 55,297 | 86 s (8/8 agents) |
| independent | 8 | 51.2 | 0.052 | 0.417 | 10.275 | 119 | 14.9 | 35,268 | 17 s (8/8 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 8 | 64 | 57 | 15 | 28 | 14 | 8.0 | 7.1 | 1.9 | 3.5 |
| independent | 8 | 410 | 357 | 0 | 238 | 119 | 51.2 | 44.6 | 0.0 | 29.8 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

Waiter polls (HTTP requests to `GET /v1/me/wait`, not model or MCP calls): AgentBoard 39. Per agent: see the Waiter table.

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-2 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-3 | 3 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-4 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-5 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-6 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-7 | 3 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-8 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |

- **Waiter, all agents:** 14 turns started, 0 skipped for the lease, 39 polls.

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
- **independent:** date 119, browse goto 119, browse text 119

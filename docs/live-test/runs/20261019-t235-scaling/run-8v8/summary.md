# Claude Code pilot: 20261019T122948Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 8 AgentBoard + 8 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 11 | 5,874 | 70,934 | 531,544 | 102 | 0.021 | 0.479 | 0.000 | 2 | 3 | 3 (1) | 0 | t+481 s |
| ab-2 | 2 | 9 | 5,870 | 23,176 | 466,783 | 89 | 0.011 | 0.267 | 0.000 | 2 | 2 | 2 (0) | 0 | t+479 s |
| ab-3 | 2 | 8 | 5,868 | 23,034 | 413,893 | 87 | 0.010 | 0.247 | 0.000 | 2 | 2 | 2 (0) | 0 | t+480 s |
| ab-4 | 2 | 9 | 5,870 | 23,206 | 467,021 | 97 | 0.011 | 0.267 | 0.000 | 2 | 2 | 2 (0) | 0 | t+481 s |
| ab-5 | 1 | 5 | 2,936 | 11,723 | 260,109 | 49 | 0.006 | 0.144 | 0.000 | 1 | 1 | 1 (0) | 0 | t+480 s |
| ab-6 | 2 | 9 | 5,870 | 23,210 | 466,733 | 98 | 0.011 | 0.267 | 0.000 | 2 | 2 | 2 (0) | 0 | t+483 s |
| ab-7 | 1 | 5 | 2,936 | 11,696 | 259,971 | 45 | 0.006 | 0.144 | 0.000 | 1 | 1 | 1 (0) | 0 | t+480 s |
| ab-8 | 2 | 8 | 5,868 | 23,460 | 414,419 | 61 | 0.010 | 0.255 | 0.000 | 2 | 2 | 2 (0) | 0 | t+479 s |
| solo-1 | 15 | 49 | 42,188 | 155,997 | 1,533,302 | 457 | 0.058 | 1.379 | 0.000 | 15 | 0 | 0 (0) | 0 | t+427 s |
| solo-2 | 15 | 51 | 42,192 | 125,229 | 1,631,668 | 488 | 0.052 | 1.282 | 0.000 | 15 | 0 | 0 (0) | 0 | t+430 s |
| solo-3 | 15 | 50 | 42,190 | 125,073 | 1,602,304 | 478 | 0.052 | 1.266 | 0.000 | 15 | 0 | 0 (0) | 0 | t+434 s |
| solo-4 | 15 | 54 | 42,198 | 125,408 | 1,734,405 | 526 | 0.053 | 1.317 | 0.000 | 15 | 0 | 0 (0) | 0 | t+440 s |
| solo-5 | 15 | 50 | 42,190 | 122,033 | 1,601,297 | 483 | 0.051 | 1.255 | 0.000 | 15 | 0 | 0 (0) | 0 | t+443 s |
| solo-6 | 15 | 50 | 42,190 | 122,764 | 1,602,198 | 472 | 0.052 | 1.286 | 0.000 | 15 | 0 | 0 (0) | 0 | t+446 s |
| solo-7 | 15 | 49 | 42,188 | 122,060 | 1,567,502 | 466 | 0.051 | 1.258 | 0.000 | 15 | 0 | 0 (0) | 0 | t+450 s |
| solo-8 | 14 | 50 | 39,384 | 114,479 | 1,609,211 | 495 | 0.050 | 1.230 | 0.000 | 14 | 0 | 0 (0) | 0 | t+424 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 8 | 8.0 | 0.011 | 0.085 | 2.071 | 14 | 1.8 | 55,172 | 60 s (8/8 agents) |
| independent | 8 | 50.4 | 0.052 | 0.418 | 10.273 | 119 | 14.9 | 35,320 | 20 s (8/8 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 8 | 64 | 57 | 15 | 28 | 14 | 8.0 | 7.1 | 1.9 | 3.5 |
| independent | 8 | 403 | 358 | 0 | 238 | 120 | 50.4 | 44.8 | 0.0 | 29.8 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

Waiter polls (HTTP requests to `GET /v1/me/wait`, not model or MCP calls): AgentBoard 37. Per agent: see the Waiter table.

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-2 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-3 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-4 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-5 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-6 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-7 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-8 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |

- **Waiter, all agents:** 14 turns started, 0 skipped for the lease, 37 polls.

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
- **independent:** date 119, browse goto 119, browse text 119, echo 1

# Claude Code pilot: 20261016T053420Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 10 AgentBoard + 10 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 9 | 5,830 | 23,304 | 467,224 | 75 | 0.011 | 0.270 | 0.000 | 2 | 2 | 2 (0) | 0 | t+509 s |
| ab-2 | 1 | 4 | 2,914 | 11,476 | 206,944 | 47 | 0.005 | 0.123 | 0.000 | 1 | 1 | 1 (0) | 0 | t+508 s |
| ab-3 | 1 | 5 | 2,916 | 11,595 | 259,804 | 45 | 0.006 | 0.142 | 0.000 | 1 | 1 | 1 (0) | 0 | t+509 s |
| ab-4 | 1 | 4 | 2,914 | 11,470 | 206,930 | 44 | 0.005 | 0.123 | 0.000 | 1 | 1 | 1 (0) | 0 | t+510 s |
| ab-5 | 1 | 4 | 2,914 | 11,677 | 207,286 | 29 | 0.005 | 0.127 | 0.000 | 1 | 1 | 1 (0) | 0 | t+509 s |
| ab-6 | 2 | 8 | 5,828 | 23,030 | 413,886 | 88 | 0.010 | 0.248 | 0.000 | 2 | 2 | 2 (0) | 0 | t+511 s |
| ab-7 | 1 | 4 | 2,914 | 11,737 | 207,426 | 29 | 0.005 | 0.128 | 0.000 | 1 | 1 | 1 (0) | 0 | t+508 s |
| ab-8 | 1 | 5 | 2,916 | 11,657 | 260,023 | 50 | 0.006 | 0.143 | 0.000 | 1 | 1 | 1 (0) | 0 | t+508 s |
| ab-9 | 2 | 10 | 5,832 | 23,249 | 519,927 | 94 | 0.011 | 0.285 | 0.000 | 2 | 2 | 2 (0) | 0 | t+510 s |
| ab-10 | 2 | 9 | 5,830 | 23,294 | 467,156 | 76 | 0.011 | 0.269 | 0.000 | 2 | 2 | 2 (0) | 0 | t+508 s |
| solo-1 | 15 | 50 | 42,190 | 125,500 | 1,598,245 | 456 | 0.052 | 1.291 | 0.000 | 15 | 0 | 0 (0) | 0 | t+426 s |
| solo-2 | 15 | 52 | 42,194 | 125,095 | 1,665,921 | 518 | 0.053 | 1.305 | 0.000 | 15 | 0 | 0 (0) | 0 | t+428 s |
| solo-3 | 15 | 51 | 42,192 | 124,805 | 1,631,181 | 475 | 0.052 | 1.279 | 0.000 | 15 | 0 | 0 (0) | 0 | t+432 s |
| solo-4 | 15 | 52 | 42,194 | 124,797 | 1,665,008 | 489 | 0.052 | 1.286 | 0.000 | 15 | 0 | 0 (0) | 0 | t+435 s |
| solo-5 | 4 | 14 | 11,252 | 33,591 | 448,997 | 140 | 0.014 | 0.349 | 0.000 | 4 | 0 | 0 (0) | 0 | - |
| solo-6 | 15 | 51 | 42,192 | 124,812 | 1,631,638 | 466 | 0.052 | 1.283 | 0.000 | 15 | 0 | 0 (0) | 0 | t+441 s |
| solo-7 | 15 | 54 | 42,198 | 123,992 | 1,732,151 | 527 | 0.052 | 1.288 | 0.000 | 15 | 0 | 0 (0) | 0 | t+445 s |
| solo-8 | 15 | 54 | 42,198 | 124,939 | 1,733,914 | 537 | 0.053 | 1.312 | 0.000 | 15 | 0 | 0 (0) | 0 | t+447 s |
| solo-9 | 14 | 51 | 39,386 | 116,272 | 1,638,052 | 519 | 0.050 | 1.231 | 0.000 | 14 | 0 | 0 (0) | 1 | t+420 s |
| solo-10 | 14 | 49 | 39,382 | 116,760 | 1,570,650 | 468 | 0.049 | 1.220 | 0.000 | 14 | 0 | 0 (0) | 0 | t+422 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 10 | 6.2 | 0.007 | 0.074 | 1.859 | 14 | 1.4 | 55,206 | 89 s (10/10 agents) |
| independent | 10 | 47.8 | 0.048 | 0.480 | 11.845 | 137 | 13.7 | 35,247 | 12 s (9/10 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 10 | 62 | 56 | 14 | 28 | 14 | 6.2 | 5.6 | 1.4 | 2.8 |
| independent | 10 | 478 | 411 | 0 | 274 | 137 | 47.8 | 41.1 | 0.0 | 27.4 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

Waiter polls (HTTP requests to `GET /v1/me/wait`, not model or MCP calls): AgentBoard 51. Per agent: see the Waiter table.

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-3 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-4 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-5 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-6 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-7 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-8 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-9 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-10 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 6 |

- **Waiter, all agents:** 14 turns started, 0 skipped for the lease, 51 polls.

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
- **independent:** date 137, browse goto 137, browse text 137

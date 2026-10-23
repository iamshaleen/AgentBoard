# Claude Code pilot: 20261019T123809Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 10 AgentBoard + 10 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 3 | 12 | 8,802 | 34,918 | 621,315 | 130 | 0.015 | 0.378 | 0.000 | 3 | 3 | 3 (0) | 0 | t+480 s |
| ab-2 | 1 | 4 | 2,934 | 11,792 | 207,407 | 34 | 0.005 | 0.129 | 0.000 | 1 | 1 | 1 (0) | 0 | t+477 s |
| ab-3 | 1 | 5 | 2,936 | 11,750 | 260,130 | 50 | 0.006 | 0.145 | 0.000 | 1 | 1 | 1 (0) | 0 | t+479 s |
| ab-4 | 2 | 8 | 5,868 | 23,608 | 414,756 | 63 | 0.010 | 0.258 | 0.000 | 2 | 2 | 2 (0) | 0 | t+478 s |
| ab-5 | 1 | 5 | 2,936 | 11,619 | 259,932 | 45 | 0.006 | 0.142 | 0.000 | 1 | 1 | 1 (0) | 0 | t+478 s |
| ab-6 | 1 | 5 | 2,936 | 11,640 | 259,968 | 45 | 0.006 | 0.143 | 0.000 | 1 | 1 | 1 (0) | 0 | t+478 s |
| ab-7 | 1 | 4 | 2,934 | 11,784 | 207,209 | 29 | 0.005 | 0.129 | 0.000 | 1 | 1 | 1 (0) | 0 | t+478 s |
| ab-8 | 1 | 4 | 2,934 | 11,679 | 207,032 | 29 | 0.005 | 0.127 | 0.000 | 1 | 1 | 1 (0) | 0 | t+478 s |
| ab-9 | 1 | 4 | 2,934 | 11,798 | 207,388 | 31 | 0.005 | 0.129 | 0.000 | 1 | 1 | 1 (0) | 0 | t+478 s |
| ab-10 | 2 | 9 | 5,870 | 24,148 | 473,050 | 76 | 0.011 | 0.285 | 0.000 | 2 | 3 | 3 (1) | 0 | t+480 s |
| solo-1 | 15 | 49 | 42,188 | 119,187 | 1,570,097 | 504 | 0.050 | 1.246 | 0.000 | 15 | 0 | 0 (0) | 0 | t+429 s |
| solo-2 | 15 | 51 | 42,192 | 125,450 | 1,632,954 | 474 | 0.052 | 1.286 | 0.000 | 15 | 0 | 0 (0) | 0 | t+431 s |
| solo-3 | 15 | 54 | 42,198 | 122,267 | 1,737,631 | 549 | 0.053 | 1.316 | 0.000 | 15 | 0 | 0 (0) | 0 | t+432 s |
| solo-4 | 15 | 51 | 42,192 | 122,367 | 1,635,644 | 493 | 0.052 | 1.281 | 0.000 | 15 | 0 | 0 (0) | 0 | t+435 s |
| solo-5 | 15 | 54 | 42,198 | 125,422 | 1,734,618 | 520 | 0.054 | 1.325 | 0.000 | 15 | 0 | 0 (0) | 0 | t+439 s |
| solo-6 | 15 | 49 | 42,188 | 125,401 | 1,564,236 | 452 | 0.052 | 1.265 | 0.000 | 15 | 0 | 0 (0) | 0 | t+441 s |
| solo-7 | 15 | 54 | 42,198 | 122,176 | 1,737,559 | 553 | 0.053 | 1.301 | 0.000 | 15 | 0 | 0 (0) | 0 | t+445 s |
| solo-8 | 15 | 51 | 42,192 | 121,909 | 1,634,476 | 491 | 0.052 | 1.275 | 0.000 | 15 | 0 | 0 (0) | 0 | t+447 s |
| solo-9 | 14 | 46 | 39,376 | 117,099 | 1,469,313 | 424 | 0.048 | 1.188 | 0.000 | 14 | 0 | 0 (0) | 0 | t+420 s |
| solo-10 | 14 | 47 | 39,378 | 113,434 | 1,505,080 | 450 | 0.048 | 1.174 | 0.000 | 14 | 0 | 0 (0) | 0 | t+424 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 10 | 6.0 | 0.007 | 0.074 | 1.863 | 14 | 1.4 | 55,366 | 58 s (10/10 agents) |
| independent | 10 | 50.6 | 0.051 | 0.513 | 12.658 | 148 | 14.8 | 35,294 | 15 s (10/10 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 10 | 60 | 57 | 15 | 28 | 14 | 6.0 | 5.7 | 1.5 | 2.8 |
| independent | 10 | 506 | 444 | 0 | 296 | 148 | 50.6 | 44.4 | 0.0 | 29.6 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

Waiter polls (HTTP requests to `GET /v1/me/wait`, not model or MCP calls): AgentBoard 50. Per agent: see the Waiter table.

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 3 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-3 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-4 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-5 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-6 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-7 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-8 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-9 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-10 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |

- **Waiter, all agents:** 14 turns started, 0 skipped for the lease, 50 polls.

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
- **independent:** date 148, browse goto 148, browse text 148

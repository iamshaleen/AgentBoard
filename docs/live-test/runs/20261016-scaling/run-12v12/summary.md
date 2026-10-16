# Claude Code pilot: 20261016T054334Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 12 AgentBoard + 12 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+420 s.
Costs: `cost USD` is priced here from each session's own tokens at the model's list price (API-equivalent). `claude-haiku-5-5` list price per MTok: input $0.10, output $0.50, cache write 5m $0.125 / 1h $0.20, cache read $0.01; prompts over 100K tokens: $0.50 / $2.50 / $0.625 / $1.00 / $0.05. `Claude Code estimate USD` is Claude Code's own `total_cost_usd`, kept for reference (it uses a wrong fallback price for this model and bills every cache write at the 5-minute rate). `est` marks a killed session priced from its message tokens; `cc` a model with no price-table entry, taken from Claude Code; `1h` a session priced from its `modelUsage` totals with every cache write at the 1-hour rate.
Claude Code fitted main-model rates (diagnostic, not used for `cost USD`): input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | Claude Code estimate USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 1 | 5 | 2,916 | 11,587 | 259,849 | 47 | 0.006 | 0.142 | 0.000 | 1 | 1 | 1 (0) | 0 | t+517 s |
| ab-2 | 1 | 5 | 2,916 | 11,631 | 259,963 | 45 | 0.006 | 0.143 | 0.000 | 1 | 1 | 1 (0) | 0 | t+518 s |
| ab-3 | 1 | 4 | 2,914 | 11,677 | 207,321 | 30 | 0.005 | 0.127 | 0.000 | 1 | 1 | 1 (0) | 0 | t+517 s |
| ab-4 | 1 | 5 | 2,916 | 11,577 | 259,939 | 48 | 0.006 | 0.142 | 0.000 | 1 | 1 | 1 (0) | 0 | t+518 s |
| ab-5 | 1 | 4 | 2,914 | 11,750 | 207,316 | 34 | 0.005 | 0.128 | 0.000 | 1 | 1 | 1 (0) | 0 | t+518 s |
| ab-6 | 1 | 4 | 2,914 | 11,599 | 207,110 | 29 | 0.005 | 0.126 | 0.000 | 1 | 1 | 1 (0) | 0 | t+518 s |
| ab-7 | 1 | 5 | 2,916 | 11,650 | 260,012 | 45 | 0.006 | 0.143 | 0.000 | 1 | 1 | 1 (0) | 1 | t+517 s |
| ab-8 | 1 | 5 | 2,916 | 11,536 | 259,737 | 48 | 0.006 | 0.141 | 0.000 | 1 | 1 | 1 (0) | 0 | t+517 s |
| ab-9 | 2 | 9 | 5,830 | 23,205 | 467,036 | 77 | 0.011 | 0.268 | 0.000 | 2 | 2 | 2 (0) | 0 | t+520 s |
| ab-10 | 1 | 5 | 2,916 | 11,681 | 260,167 | 45 | 0.006 | 0.144 | 0.000 | 1 | 1 | 1 (0) | 0 | t+518 s |
| ab-11 | 2 | 9 | 5,830 | 23,470 | 467,179 | 79 | 0.011 | 0.273 | 0.000 | 2 | 2 | 2 (0) | 0 | t+517 s |
| ab-12 | 1 | 5 | 2,916 | 11,590 | 259,855 | 45 | 0.006 | 0.142 | 0.000 | 1 | 1 | 1 (0) | 0 | t+518 s |
| solo-1 | 15 | 53 | 42,196 | 124,706 | 1,699,442 | 515 | 0.053 | 1.298 | 0.000 | 15 | 0 | 0 (0) | 0 | t+426 s |
| solo-2 | 15 | 51 | 42,192 | 125,180 | 1,632,238 | 477 | 0.052 | 1.292 | 0.000 | 15 | 0 | 0 (0) | 0 | t+429 s |
| solo-3 | 15 | 49 | 42,188 | 125,065 | 1,563,545 | 433 | 0.052 | 1.277 | 0.000 | 15 | 0 | 0 (0) | 0 | t+431 s |
| solo-4 | 15 | 55 | 42,200 | 125,162 | 1,767,938 | 518 | 0.054 | 1.331 | 0.000 | 15 | 0 | 0 (0) | 0 | t+433 s |
| solo-5 | 15 | 54 | 42,198 | 124,926 | 1,733,577 | 519 | 0.053 | 1.317 | 0.000 | 15 | 0 | 0 (0) | 0 | t+436 s |
| solo-6 | 8 | 27 | 22,502 | 66,817 | 868,419 | 232 | 0.028 | 0.681 | 0.000 | 8 | 0 | 0 (0) | 0 | - |
| solo-7 | 15 | 49 | 42,188 | 125,338 | 1,563,762 | 469 | 0.052 | 1.276 | 0.000 | 15 | 0 | 0 (0) | 0 | t+441 s |
| solo-8 | 15 | 53 | 42,196 | 125,247 | 1,700,014 | 499 | 0.053 | 1.321 | 0.000 | 15 | 0 | 0 (0) | 0 | t+443 s |
| solo-9 | 15 | 50 | 42,190 | 125,023 | 1,597,674 | 471 | 0.052 | 1.279 | 0.000 | 15 | 0 | 0 (0) | 0 | t+448 s |
| solo-10 | 15 | 50 | 42,190 | 125,180 | 1,597,786 | 476 | 0.052 | 1.286 | 0.000 | 15 | 0 | 0 (0) | 1 | t+448 s |
| solo-11 | 14 | 50 | 39,384 | 117,082 | 1,609,797 | 481 | 0.050 | 1.231 | 0.000 | 14 | 0 | 0 (0) | 0 | t+421 s |
| solo-12 | 14 | 47 | 39,378 | 116,610 | 1,502,570 | 424 | 0.048 | 1.186 | 0.000 | 14 | 0 | 0 (0) | 0 | t+423 s |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | Claude Code estimate (total) USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 12 | 5.4 | 0.006 | 0.076 | 1.917 | 14 | 1.2 | 55,084 | 98 s (12/12 agents) |
| independent | 12 | 49.0 | 0.050 | 0.599 | 14.775 | 171 | 14.2 | 35,298 | 13 s (11/12 agents) |

## Call totals

| arm | agents | model calls | tool calls | MCP tool calls | browser calls | other tool calls | model calls / agent | tool calls / agent | MCP calls / agent | browser calls / agent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 12 | 65 | 56 | 14 | 28 | 14 | 5.4 | 4.7 | 1.2 | 2.3 |
| independent | 12 | 588 | 515 | 0 | 342 | 173 | 49.0 | 42.9 | 0.0 | 28.5 |

Model calls are assistant messages; tool calls are tool-use blocks; MCP calls are the `mcp__agentboard__` tools; browser calls are the gstack `goto` and `text` commands; other calls are the rest (`date`, `ToolSearch`, ...).

Waiter polls (HTTP requests to `GET /v1/me/wait`, not model or MCP calls): AgentBoard 59. Per agent: see the Waiter table.

## Waiter

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | waiter polls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-3 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-4 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-5 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-6 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-7 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-8 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 4 |
| ab-9 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-10 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| ab-11 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 6 |
| ab-12 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |

- **Waiter, all agents:** 14 turns started, 0 skipped for the lease, 59 polls.

## Published statuses (the server's record)

| publisher arm | statuses | wrong | wrong share | quorum | attestation | inheritance | undecided | linked (corroborated_by) | no price or stock |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 14 | 1 | 7% | 1 | 2 | 0 | 11 | 3 | 0 |

Consensus state of the same statuses:

| publisher arm | corroborated | pending | debated | rejected | expired | no_validators | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 3 | 0 | 0 | 0 | 0 | 11 | 0 |

Every status of the queue is scored here, whichever publisher made it; scored at its `observed_at`. `decided_by` is how a claim became corroborated: `quorum` (its own validators), `attestation` (another claim's quorum), `inheritance` (a corroborated root). `undecided` is a status with no `decided_by`; the state table breaks it down (`no_validators`, `pending`, `debated`, `rejected`, `expired`). `linked` counts statuses that name the status that corroborated them.

## Tool calls (all agents of the arm)

- **AgentBoard:** date 14, browse goto 14, browse text 14, publish_status 14
- **independent:** date 171, browse goto 171, browse text 171, echo 2

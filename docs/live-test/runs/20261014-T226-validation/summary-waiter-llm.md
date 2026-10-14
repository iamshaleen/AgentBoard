# Claude Code pilot: 20261014T051627Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 10 AgentBoard + 0 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+480 s. Costs are API list-price equivalents.
Fitted main-model rates: input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 10 | 6,912 | 47,391 | 328,164 | 130 | 0.323 | 0.000 | 2 | 2 | 2 (0) | 0 | - |
| ab-2 | 1 | 5 | 3,456 | 23,663 | 163,906 | 47 | 0.162 | 0.000 | 1 | 1 | 1 (0) | 0 | - |
| ab-3 | 2 | 10 | 6,912 | 47,113 | 327,814 | 121 | 0.325 | 0.000 | 2 | 2 | 2 (0) | 0 | - |
| ab-4 | 2 | 11 | 6,914 | 47,724 | 362,431 | 132 | 0.335 | 0.000 | 2 | 2 | 2 (0) | 0 | - |
| ab-5 | 2 | 11 | 6,914 | 47,505 | 362,126 | 144 | 0.332 | 0.000 | 2 | 2 | 2 (0) | 0 | - |
| ab-6 | 1 | 6 | 3,458 | 24,476 | 199,005 | 79 | 0.178 | 0.000 | 1 | 1 | 1 (0) | 0 | - |
| ab-7 | 1 | 5 | 3,456 | 23,653 | 163,956 | 54 | 0.162 | 0.000 | 1 | 1 | 1 (0) | 0 | - |
| ab-8 | 2 | 10 | 6,912 | 39,144 | 332,782 | 83 | 0.296 | 0.000 | 2 | 2 | 2 (0) | 0 | - |
| ab-9 | 1 | 6 | 3,458 | 24,216 | 198,604 | 70 | 0.175 | 0.000 | 1 | 1 | 1 (0) | 0 | - |
| ab-10 | 1 | 5 | 3,456 | 23,522 | 163,906 | 79 | 0.160 | 0.000 | 1 | 1 | 1 (0) | 0 | - |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 10 | 7.9 | 0.245 | 2.448 | 15 | 1.5 | 38,035 | - |

## Waiter and gate

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | gate republish | gate llm | gate publish failed | gate warn | gate error | gate page fetches | gate reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |
| ab-2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |
| ab-3 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |
| ab-4 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |
| ab-5 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |
| ab-6 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |
| ab-7 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |
| ab-8 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |
| ab-9 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |
| ab-10 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |

## Published statuses (the server's record)

| publisher arm | statuses | wrong | wrong share | quorum | attestation | inheritance | undecided | linked (corroborated_by) | no price or stock |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 15 | 0 | 0% | 0 | 0 | 0 | 15 | 0 | 0 |

Consensus state of the same statuses:

| publisher arm | corroborated | pending | debated | rejected | expired | no_validators | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 0 | 3 | 0 | 0 | 0 | 12 | 0 |

Every status of the queue, model and gate publishes alike (the server does not say which), scored at its `observed_at`. `decided_by` is how a claim became corroborated: `quorum` (its own validators), `attestation` (another claim's quorum), `inheritance` (a corroborated root). `undecided` is a status with no `decided_by`; the state table breaks it down (`no_validators`, `pending`, `debated`, `rejected`, `expired`). `linked` counts statuses that name the status that corroborated them.

## Tool calls (all agents of the arm)

- **AgentBoard:** date 15, browse goto 15, browse text 15, ToolSearch 15, publish_status 15
- **independent:** -

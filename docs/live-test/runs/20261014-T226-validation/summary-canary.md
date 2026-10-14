# Claude Code pilot: 20261014T050352Z

AgentBoard mode `waiter-llm` (a waiter wakes one turn session per turn; no model while idle). Model `claude-haiku-5-5`, 1 AgentBoard + 0 independent agents, 1 minutes, one check every 30 s; goal met in the store at t+480 s. Costs are API list-price equivalents.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 10 | 6,912 | 104,468 | 270,664 | 127 | 0.520 | 0.000 | 2 | 2 | 2 (0) | 0 | - |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 1 | 10.0 | 0.520 | 0.520 | 2 | 2.0 | 38,217 | - |

## Waiter and gate

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | gate republish | gate llm | gate publish failed | gate warn | gate error | gate page fetches | gate reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | - |

## Published statuses (the server's record)

| publisher arm | statuses | wrong | wrong share | quorum | attestation | inheritance | undecided | linked (corroborated_by) | no price or stock |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 2 | 0 | 0% | 0 | 0 | 0 | 2 | 0 | 0 |

Consensus state of the same statuses:

| publisher arm | corroborated | pending | debated | rejected | expired | no_validators | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 0 | 0 | 0 | 0 | 0 | 2 | 0 |

Every status of the queue, model and gate publishes alike (the server does not say which), scored at its `observed_at`. `decided_by` is how a claim became corroborated: `quorum` (its own validators), `attestation` (another claim's quorum), `inheritance` (a corroborated root). `undecided` is a status with no `decided_by`; the state table breaks it down (`no_validators`, `pending`, `debated`, `rejected`, `expired`). `linked` counts statuses that name the status that corroborated them.

## Tool calls (all agents of the arm)

- **AgentBoard:** date 2, browse goto 2, browse text 2, ToolSearch 2, publish_status 2
- **independent:** -

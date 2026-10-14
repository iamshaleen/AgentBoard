# Claude Code pilot: 20261014T050552Z

AgentBoard mode `waiter-gate` (as waiter-llm, but the gate republishes an unchanged page without a model). Model `claude-haiku-5-5`, 10 AgentBoard + 0 independent agents, 10 minutes, one check every 30 s; goal met in the store at t+480 s. Costs are API list-price equivalents.
Fitted main-model rates: input $3.00/M, cache write $3.75/M, cache read $0.30/M, output $15.00/M.

## Per agent

| agent | sessions | model calls | input | cache write | cache read | output | cost USD | side calls USD | store visits | AgentBoard calls | publishes (err) | wrong readings (model) | first GOAL_MET |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 1 | 5 | 3,456 | 23,649 | 163,934 | 52 | 0.162 | 0.000 | 3 | 1 | 1 (0) | 0 | t+598 s |
| ab-2 | 1 | 5 | 3,456 | 23,590 | 163,978 | 74 | 0.161 | 0.000 | 2 | 1 | 1 (0) | 0 | t+598 s |
| ab-3 | 0 | 0 | 0 | 0 | 0 | 0 | 0.000 | 0.000 | 1 | 0 | 0 (0) | 0 | t+597 s |
| ab-4 | 0 | 0 | 0 | 0 | 0 | 0 | 0.000 | 0.000 | 2 | 0 | 0 (0) | 0 | t+597 s |
| ab-5 | 1 | 5 | 3,456 | 23,572 | 163,961 | 71 | 0.160 | 0.000 | 3 | 1 | 1 (0) | 0 | t+598 s |
| ab-6 | 0 | 0 | 0 | 0 | 0 | 0 | 0.000 | 0.000 | 2 | 0 | 0 (0) | 0 | t+597 s |
| ab-7 | 1 | 5 | 3,456 | 23,682 | 163,959 | 49 | 0.162 | 0.000 | 2 | 1 | 1 (0) | 0 | t+598 s |
| ab-8 | 1 | 5 | 3,456 | 15,578 | 168,934 | 32 | 0.135 | 0.000 | 3 | 1 | 1 (0) | 0 | t+597 s |
| ab-9 | 0 | 0 | 0 | 0 | 0 | 0 | 0.000 | 0.000 | 2 | 0 | 0 (0) | 0 | t+597 s |
| ab-10 | 1 | 5 | 3,456 | 23,782 | 163,968 | 55 | 0.162 | 0.000 | 2 | 1 | 1 (0) | 0 | - |

## Per arm

|  | agents | model calls / agent | cost / agent USD | total cost USD | store visits (total) | sessions / agent | avg tokens per call | median detection delay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 10 | 3.0 | 0.094 | 0.942 | 22 | 0.6 | 22,873 | 117 s (9/10 agents) |

## Waiter and gate

| agent | wakes (turns started) | verification wakes | hook failures | skipped turns (lease) | waiter errors | exits | interrupted lines | gate republish | gate llm | gate publish failed | gate warn | gate error | gate page fetches | gate reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ab-1 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 1 | 0 | 0 | 0 | 2 | no_latest 1, unchanged 1 |
| ab-2 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 1 | changed 1 |
| ab-3 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 1 | unchanged 1 |
| ab-4 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 2 | 0 | 0 | 0 | 0 | 2 | unchanged 2 |
| ab-5 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 1 | 0 | 0 | 0 | 2 | changed 1, unchanged 1 |
| ab-6 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 2 | 0 | 0 | 0 | 0 | 2 | unchanged 2 |
| ab-7 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 1 | changed 1 |
| ab-8 | 3 | 1 | 0 | 0 | 0 | 1 | 0 | 2 | 1 | 0 | 0 | 0 | 2 | unchanged 2, verification_turn 1 |
| ab-9 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 2 | 0 | 0 | 0 | 0 | 2 | unchanged 2 |
| ab-10 | 2 | 1 | 0 | 0 | 0 | 1 | 0 | 1 | 1 | 0 | 0 | 0 | 1 | unchanged 1, verification_turn 1 |

- **Gate, all agents:** 12 republish and 6 llm decisions: 67% of the decisions answered without a model; 12 successful republishes over 18 wakes (67% of the wakes); 16 page fetches by the gate.

## Gate republishes against the store

| agent | republishes scored | wrong (price or stock) | unscored |
| --- | --- | --- | --- |
| ab-1 | 1 | 0 | 0 |
| ab-3 | 1 | 0 | 0 |
| ab-4 | 2 | 0 | 0 |
| ab-5 | 1 | 0 | 0 |
| ab-6 | 2 | 0 | 0 |
| ab-8 | 2 | 0 | 0 |
| ab-9 | 2 | 0 | 0 |
| ab-10 | 1 | 0 | 0 |

Scored at the line's `ts` (the gate's clock when it published, a few seconds after the reading). The `unscored` column counts `unchanged` lines without a price and stock (a gate from before the values were logged).

## Published statuses (the server's record)

| publisher arm | statuses | wrong | wrong share | quorum | attestation | inheritance | undecided | linked (corroborated_by) | no price or stock |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 18 | 0 | 0% | 1 | 2 | 0 | 15 | 3 | 0 |

Consensus state of the same statuses:

| publisher arm | corroborated | pending | debated | rejected | expired | no_validators | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AgentBoard | 3 | 0 | 0 | 0 | 0 | 15 | 0 |

Every status of the queue, model and gate publishes alike (the server does not say which), scored at its `observed_at`. `decided_by` is how a claim became corroborated: `quorum` (its own validators), `attestation` (another claim's quorum), `inheritance` (a corroborated root). `undecided` is a status with no `decided_by`; the state table breaks it down (`no_validators`, `pending`, `debated`, `rejected`, `expired`). `linked` counts statuses that name the status that corroborated them.

## Tool calls (all agents of the arm)

- **AgentBoard:** date 6, browse goto 6, browse text 6, ToolSearch 6, publish_status 6
- **independent:** -

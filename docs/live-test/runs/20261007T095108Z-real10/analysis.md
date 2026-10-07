# Live-test analysis: run aebe00c3dede

Numbers only (DESIGN.md D-4): this report sets no thresholds and draws no conclusion. Every table row ends in the raw file(s) its numbers come from; no number comes from anywhere else.

## Tables

### Run

| item | value | source |
|---|---|---|
| run id | aebe00c3dede | run.json |
| mode | REAL | run.json, tokens-<agent>.jsonl |
| provider | google | run.json |
| model | gemini-3.5-flash-lite | run.json |
| thinking level | low | run.json |
| max output tokens | 16,000 | run.json |
| SDK version | 2.26.0 | run.json |
| t0 (store run_start) | 2026-10-07T09:51:53.562556+00:00 | store-changes.jsonl |
| git commit | d1ddc9b5f4cdc2975f4c52bdb67263b17a0364c4 | run.json |
| cadences | {"ab_probe_seconds": 15.0, "ind_wake_seconds": 180.0, "run_seconds": 600.0, "sample_seconds": 10.0, "status_read_seconds": 180.0, "turn_timeout_seconds": 100.0} | run.json |
| caps | {"global_usd": 0.41, "per_agent_usd": 0.2} | run.json |
| planned run length (s) | 600.0 | run.json |
| observed span (s) | 573.6 | wakes.jsonl, tokens-<agent>.jsonl, beliefs.jsonl |
| run length used for per-user-hour (s) | 600.0 | run.json run length |
| per-user-hour scale factor | 6.0 | run.json run length |
| agents | ab-1 (agentboard headline), ab-2 (agentboard headline), ab-3 (agentboard headline), ab-4 (agentboard control (status reads)), ind-1 (independent) | tokens-<agent>.jsonl, wakes.jsonl |
| prices USD/MTok: input, output incl. thinking, cached input | 0.3 / 2.5 / 0.03 | analyze.py PRICES |
| price source | Google AI Studio pricing, gemini-3.5-flash-lite, standard paid tier (https://ai.google.dev/gemini-api/docs/pricing; output includes thinking tokens), DESIGN.md 9.5 | analyze.py PRICES |
| price date | 2026-10-07 | analyze.py PRICES |

_Raw tokens = prompt total (uncached + cached) + output + thinking; fresh = uncached input + output + thinking; cached = the cached part of the prompt (implicit caching: not controlled, so always read the cached columns next to any dollar comparison)._

### Tokens by agent

| agent | arm | role | turns | LLM calls | prompt total | input (uncached) | cached input | output | thinking | raw | fresh | $ | usage mismatches | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | agentboard headline | 8 | 44 | 586,424 | 213,322 | 373,102 | 2220 | 1035 | 589,679 | 216,577 | 0.0833 | 0 | tokens-<agent>.jsonl |
| ab-2 | ab | agentboard headline | 7 | 33 | 365,134 | 134,478 | 230,656 | 1508 | 1081 | 367,723 | 137,067 | 0.0537 | 0 | tokens-<agent>.jsonl |
| ab-3 | ab | agentboard headline | 9 | 41 | 405,588 | 175,142 | 230,446 | 1667 | 415 | 407,670 | 177,224 | 0.0647 | 0 | tokens-<agent>.jsonl |
| ab-4 | ab | agentboard control (status reads) | 10 | 40 | 356,067 | 166,380 | 189,687 | 1806 | 874 | 358,747 | 169,060 | 0.0623 | 0 | tokens-<agent>.jsonl |
| ind-1 | independent | independent | 4 | 12 | 144,170 | 93,203 | 50,967 | 496 | 0 | 144,666 | 93,699 | 0.0307 | 0 | tokens-<agent>.jsonl |

_$ at list prices (analyze.py PRICES, 2026-10-07)._

### Tokens by arm

| group | agents | turns | LLM calls | prompt total | input (uncached) | cached input | output | thinking | raw | fresh | $ | cached share of prompt | usage mismatches | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AgentBoard headline (ab-1, ab-2, ab-3) | 3 | 24 | 118 | 1,357,146 | 522,942 | 834,204 | 5395 | 2531 | 1,365,072 | 530,868 | 0.2017 | 0.6 | 0 | tokens-<agent>.jsonl |
| AgentBoard control (ab-4) | 1 | 10 | 40 | 356,067 | 166,380 | 189,687 | 1806 | 874 | 358,747 | 169,060 | 0.0623 | 0.5 | 0 | tokens-<agent>.jsonl |
| AgentBoard fleet (all AgentBoard agents) | 4 | 34 | 158 | 1,713,213 | 689,322 | 1,023,891 | 7201 | 3405 | 1,723,819 | 699,928 | 0.2640 | 0.6 | 0 | tokens-<agent>.jsonl |
| Independent (ind-1) | 1 | 4 | 12 | 144,170 | 93,203 | 50,967 | 496 | 0 | 144,666 | 93,699 | 0.0307 | 0.4 | 0 | tokens-<agent>.jsonl |

_Compare sums, not single agents. Implicit caching is not controlled (documented minimum 4,096 tokens, hits not guaranteed): the AgentBoard agents share a ~6k-token prefix and can hit, the independent agent's ~1.4k-token prefix cannot. A dollar difference that depends on cached input must be read together with the cached columns (DESIGN.md 9.5)._

### Tokens by arm and turn kind

| arm | turn kind | turns | LLM calls | raw | fresh | $ | raw per turn | fresh per turn | $ per turn | pages fetched | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | first | 4 | 22 | 288,034 | 113,727 | 0.0448 | 72,008 | 28,432 | 0.0112 | 2 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | 10 | 56 | 801,278 | 281,993 | 0.1080 | 80,128 | 28,199 | 0.0108 | 10 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | 17 | 68 | 535,288 | 253,343 | 0.0932 | 31,488 | 14,903 | 0.0055 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | 3 | 12 | 99,219 | 50,865 | 0.0180 | 33,073 | 16,955 | 0.0060 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | 4 | 12 | 144,666 | 93,699 | 0.0307 | 36,166 | 23,425 | 0.0077 | 8 | wakes.jsonl, tokens-<agent>.jsonl |

_Turn kinds: first (first probe), turn (queue turn, regular or verification), state_change (goal-status change), status_read (ab-4 control), independent._

### Per-turn percentiles

| arm | turn kind | metric | n | p50 | p90 | p95 | max | source |
|---|---|---|---|---|---|---|---|---|
| ab | first | turn s (excl. pacer wait) | 4 | 6.8 | 30.6 | 30.6 | 30.6 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | pacer wait s | 4 | 0.0 | 1.4 | 1.4 | 1.4 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | wall s (incl. pacer wait) | 4 | 6.9 | 30.7 | 30.7 | 30.7 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | model call s | 22 | 1.4 | 2.1 | 2.9 | 17.3 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | raw tokens | 4 | 44,796 | 166,377 | 166,377 | 166,377 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | LLM calls | 4 | 5.0 | 8.0 | 8.0 | 8.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | turn s (excl. pacer wait) | 10 | 6.6 | 11.0 | 12.0 | 12.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | pacer wait s | 10 | 0.2 | 0.5 | 0.6 | 0.6 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | wall s (incl. pacer wait) | 10 | 7.1 | 11.0 | 12.4 | 12.4 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | model call s | 56 | 1.3 | 1.7 | 1.8 | 2.4 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | raw tokens | 10 | 67,762 | 107,623 | 122,247 | 122,247 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | LLM calls | 10 | 5.0 | 7.0 | 8.0 | 8.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | turn s (excl. pacer wait) | 17 | 5.1 | 9.1 | 10.6 | 10.6 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | pacer wait s | 17 | 0.4 | 1.7 | 1.7 | 1.7 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | wall s (incl. pacer wait) | 17 | 5.7 | 9.3 | 11.3 | 11.3 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | model call s | 68 | 1.3 | 1.7 | 1.8 | 5.3 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | raw tokens | 17 | 28,263 | 51,266 | 52,718 | 52,718 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | LLM calls | 17 | 4.0 | 6.0 | 6.0 | 6.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | turn s (excl. pacer wait) | 3 | 4.1 | 7.9 | 7.9 | 7.9 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | pacer wait s | 3 | 0.0 | 0.0 | 0.0 | 0.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | wall s (incl. pacer wait) | 3 | 4.1 | 7.9 | 7.9 | 7.9 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | model call s | 12 | 1.3 | 1.6 | 1.6 | 1.6 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | raw tokens | 3 | 23,686 | 52,339 | 52,339 | 52,339 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | LLM calls | 3 | 3.0 | 6.0 | 6.0 | 6.0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | turn s (excl. pacer wait) | 4 | 3.5 | 3.6 | 3.6 | 3.6 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | pacer wait s | 4 | 0.0 | 0.2 | 0.2 | 0.2 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | wall s (incl. pacer wait) | 4 | 3.5 | 3.7 | 3.7 | 3.7 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | model call s | 12 | 1.2 | 1.5 | 1.6 | 1.6 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | raw tokens | 4 | 36,168 | 36,168 | 36,168 | 36,168 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | LLM calls | 4 | 3.0 | 3.0 | 3.0 | 3.0 | wakes.jsonl, tokens-<agent>.jsonl |

_Nearest-rank percentiles; n < 20 means p90 and p95 sit at or near the maximum. `turn s (excl. pacer wait)` = wake `wall_ms` minus the turn's `pacer_wait_ms`: the figure to compare with P95_TURN_SECONDS in profile.py (time spent waiting at the shared pacer is not model time and is reported on its own rows). `model call s` is the per-call `duration_ms` of the token rows._

### Pacing and rate limits

| agent | model calls | calls delayed by the pacer | total pacer wait s | max pacer wait s | 429 responses | cool-downs | total cool-down s | source |
|---|---|---|---|---|---|---|---|---|
| ab-1 | 44 | 8 | 1.7 | 0.4 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-2 | 33 | 11 | 3.7 | 1.1 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-3 | 41 | 13 | 4.6 | 0.9 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-4 | 40 | 10 | 3.5 | 0.8 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ind-1 | 12 | 2 | 0.4 | 0.2 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| all agents | 170 | 44 | 13.8 | 1.1 | 0 | 0 | 0 | tokens-<agent>.jsonl |

_All agents of both arms go through one shared pacer (concurrency cap, spacing between call starts, priority, a global cool-down after a 429); it only decides who waits, never who is served. Waiting is not model time: turn percentiles exclude it. A 429 starts a cool-down for every agent; each row of `rate-limits.jsonl` is one 429._

_run.json pacing: {"adaptive_pacing": {"on_429": "halve (min 1), once per burst", "raise_after_seconds": 60.0, "raise_step": 1, "start_limit": 4}, "lease_abandon_margin_seconds": 10.0, "max_concurrent_llm_calls": 4, "min_llm_call_spacing_ms": 250, "priority_order": [["turn", "independent"], ["first"], ["state_change"], ["status_read"]], "queue_wait_cap_seconds": 120.0, "rate_limit_backoff_seconds": [2.0, 4.0, 8.0], "rate_limit_cooldown_seconds": 5.0, "rate_limit_retries": 3, "stagger_offsets_seconds": {"ab-1": 0.0, "ab-2": 7.5, "ab-3": 15.0, "ab-4": 22.5, "ind-1": 30.0}, "start_stagger_seconds": 30.0, "turn_timeout_counts": "working time only (model + tools + backoffs)"}_

### Tokens and dollars per user, as measured and extrapolated to one hour

| basis | raw per run | fresh per run | $ per run | raw per user-hour | fresh per user-hour | $ per user-hour | source |
|---|---|---|---|---|---|---|---|
| independent, per user (mean of 1) | 144,666 | 93,699 | 0.0307 | 867,996 | 562,194 | 0.1844 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard headline, per agent (mean of 3) | 455,024 | 176,956 | 0.0672 | 2,730,144 | 1,061,736 | 0.4034 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet total / 4 agents | 430,955 | 174,982 | 0.0660 | 2,585,728 | 1,049,892 | 0.3960 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard control ab-4 (status reads included) | 358,747 | 169,060 | 0.0623 | 2,152,482 | 1,014,360 | 0.3738 | tokens-<agent>.jsonl, wakes.jsonl |
| model: AgentBoard gated at N=4 (fleet fetch cost / N + per-agent overhead) | 413,389 | 162,367 | 0.0619 | 2,480,333 | 974,202 | 0.3716 | tokens-<agent>.jsonl, wakes.jsonl |
| model: AgentBoard ungated bound at N=4 (adds the control's status reads) | 512,608 | 213,232 | 0.0799 | 3,075,647 | 1,279,392 | 0.4794 | tokens-<agent>.jsonl, wakes.jsonl |

_Extrapolation = per-run value x 6.000 (3600 s / 600 s, run.json run length): a straight-line scaling of one short run, not a measurement of an hour._

_One-time AgentBoard costs (sign-up, goal join) are excluded. N independent users cost N times one independent user (they do not interact)._

### Store changes (ground truth)

| id | product | t0 + s | state after | goal before | goal after | type | source |
|---|---|---|---|---|---|---|---|
| C1 | nimbus-lamp | 0.0 | price 3999, stock 0 | not met | not met | decoy (price at or below target, out of stock) | store-changes.jsonl |
| C2 | aurora-kettle | 75.0 | price 6499, stock 12 | not met | met | goal onset | store-changes.jsonl |
| C3 | nimbus-lamp | 200.0 | price 3999, stock 5 | not met | met | goal onset | store-changes.jsonl |
| C4 | aurora-kettle | 450.0 | price 8999, stock 12 | met | not met | goal loss | store-changes.jsonl |

_Goal = price <= target and in stock; t0 = the change log `run_start` marker. Only onsets and losses are scored for detection; decoys are scored through false positives._

### Detection per transition and agent

| transition | product | type | agent | arm | detected | latency s (first belief of any source) | latency llm s | latency code s | first belief source | published in that turn | belief at t0 + s | note | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C2 | aurora-kettle | onset | ab-1 | ab | yes | 199.3 | 199.3 | 210.0 | llm | yes | 274.3 | n/a | beliefs.jsonl, store-changes.jsonl |
| C3 | nimbus-lamp | onset | ab-1 | ab | yes | 268.9 | 268.9 | 280.1 | llm | yes | 468.9 | n/a | beliefs.jsonl, store-changes.jsonl |
| C4 | aurora-kettle | loss | ab-1 | ab | yes | 20.2 | 20.2 | 105.1 | llm | no | 470.2 | n/a | beliefs.jsonl, store-changes.jsonl |
| C2 | aurora-kettle | onset | ab-2 | ab | yes | 274.3 | 274.3 | 285.1 | llm | yes | 349.3 | n/a | beliefs.jsonl, store-changes.jsonl |
| C3 | nimbus-lamp | onset | ab-2 | ab | yes | 349.4 | 349.4 | 355.1 | llm | no | 549.4 | n/a | beliefs.jsonl, store-changes.jsonl |
| C4 | aurora-kettle | loss | ab-2 | ab | yes | 97.9 | 97.9 | 105.1 | llm | yes | 547.9 | n/a | beliefs.jsonl, store-changes.jsonl |
| C2 | aurora-kettle | onset | ab-3 | ab | yes | 125.4 | 125.4 | 135.1 | llm | yes | 200.4 | n/a | beliefs.jsonl, store-changes.jsonl |
| C3 | nimbus-lamp | onset | ab-3 | ab | yes | 344.7 | 344.7 | 355.1 | llm | yes | 544.7 | n/a | beliefs.jsonl, store-changes.jsonl |
| C4 | aurora-kettle | loss | ab-3 | ab | yes | 105.1 | 112.4 | 105.1 | code | n/a | 555.1 | n/a | beliefs.jsonl, store-changes.jsonl |
| C2 | aurora-kettle | onset | ab-4 | ab | yes | 285.1 | 288.0 | 285.1 | code | n/a | 360.1 | n/a | beliefs.jsonl, store-changes.jsonl |
| C3 | nimbus-lamp | onset | ab-4 | ab | yes | 195.5 | 195.5 | 205.1 | llm | yes | 395.5 | n/a | beliefs.jsonl, store-changes.jsonl |
| C4 | aurora-kettle | loss | ab-4 | ab | yes | 105.0 | 107.8 | 105.0 | code | n/a | 555.1 | n/a | beliefs.jsonl, store-changes.jsonl |
| C2 | aurora-kettle | onset | ind-1 | independent | yes | 137.6 | 137.6 | n/a | llm | no | 212.6 | n/a | beliefs.jsonl, store-changes.jsonl |
| C3 | nimbus-lamp | onset | ind-1 | independent | yes | 12.6 | 12.6 | n/a | llm | no | 212.6 | n/a | beliefs.jsonl, store-changes.jsonl |
| C4 | aurora-kettle | loss | ind-1 | independent | yes | 122.4 | 122.4 | n/a | llm | no | 572.4 | n/a | beliefs.jsonl, store-changes.jsonl |

_Latency = belief time - store change time (same host clock). `missed` = no belief with the new goal truth before the next goal flip (or the end of the run data); `already_correct` = the agent's last belief before the change already equalled the new truth, so nothing was left to detect (counted as neither detected nor missed). `llm` beliefs come from a model turn; `code` beliefs are read by the harness from AgentBoard's status (no model call), so they are reported in their own columns and never pooled (CR-LT-30); the independent agent has llm beliefs only._

### Detection quality per agent

| agent | arm | scored transitions | detected | missed | already correct | latency mean s (any source) | latency min s | latency max s | detected by llm belief | latency mean llm s | detected by code belief | latency mean code s | false positives | false negatives | stale beliefs | correct beliefs | llm beliefs | code beliefs | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | 3 | 3 | 0 | 0 | 162.8 | 20.2 | 268.9 | 3 | 162.8 | 3 | 198.4 | 0 | 0 | 10 | 20 | 17 | 13 | beliefs.jsonl, store-changes.jsonl |
| ab-2 | ab | 3 | 3 | 0 | 0 | 240.5 | 97.9 | 349.4 | 3 | 240.5 | 3 | 248.4 | 0 | 0 | 9 | 16 | 13 | 12 | beliefs.jsonl, store-changes.jsonl |
| ab-3 | ab | 3 | 3 | 0 | 0 | 191.8 | 105.1 | 344.7 | 3 | 194.2 | 3 | 198.4 | 0 | 2 | 8 | 18 | 15 | 13 | beliefs.jsonl, store-changes.jsonl |
| ab-4 | ab | 3 | 3 | 0 | 0 | 195.2 | 105.0 | 285.1 | 3 | 197.1 | 3 | 198.4 | 0 | 3 | 7 | 20 | 18 | 12 | beliefs.jsonl, store-changes.jsonl |
| ind-1 | independent | 3 | 3 | 0 | 0 | 90.8 | 12.6 | 137.6 | 3 | 90.8 | 0 | n/a | 0 | 0 | 0 | 8 | 8 | 0 | beliefs.jsonl, store-changes.jsonl |

_Stale = a belief that still shows the previous truth before the agent has shown the new one (lag, counted in latency, not an error). False positive = goal_met true when the goal was not met and the agent had already shown that (or it never was). Descriptive data, not statistics (a handful of transitions)._

### Detection pooled per arm and belief source

| arm | belief source | agents | agent-transition pairs | detected pairs | transitions detected by at least one agent | latency mean s | latency p50 s | latency max s | false positives | false negatives | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | any | 4 | 12 | 12 | 3 | 197.6 | 195.5 | 349.4 | 0 | 5 | beliefs.jsonl, store-changes.jsonl |
| ab | llm | 4 | 12 | 12 | 3 | 198.7 | 195.5 | 349.4 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |
| ab | code | 4 | 12 | 12 | 3 | 210.9 | 205.1 | 355.1 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |
| independent | any | 1 | 3 | 3 | 3 | 90.8 | 122.4 | 137.6 | 0 | 0 | beliefs.jsonl, store-changes.jsonl |
| independent | llm | 1 | 3 | 3 | 3 | 90.8 | 122.4 | 137.6 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |

_Compare like with like: `llm` rows (a model read the evidence) of both arms; the AgentBoard `code` row is the harness reading AgentBoard's shared status for free, which has no independent counterpart. `any` pools both and mixes the two mechanisms: read it only as the arm's first-detection time._

### Tokens per check, per detected change, per correct detection

| arm | unit | denominator | raw per unit | fresh per unit | $ per unit | source |
|---|---|---|---|---|---|---|
| AgentBoard fleet | per product check (page fetched), tokens of fetching turns | 12 | 80,638 | 27,877 | 0.0109 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per fetching turn | 11 | 87,969 | 30,412 | 0.0119 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per detected change (arm total tokens / transitions detected by any agent) | 3 | 574,606 | 233,309 | 0.0880 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per correct detection (arm total tokens / agent-transition pairs detected) | 12 | 143,652 | 58,327 | 0.0220 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per product check (page fetched), tokens of fetching turns | 8 | 18,083 | 11,712 | 0.0038 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per fetching turn | 4 | 36,166 | 23,425 | 0.0077 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per detected change (arm total tokens / transitions detected by any agent) | 3 | 48,222 | 31,233 | 0.0102 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per correct detection (arm total tokens / agent-transition pairs detected) | 3 | 48,222 | 31,233 | 0.0102 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |

_A correct detection is an agent-transition pair detected within its window (false positives are reported separately in the detection tables). The AgentBoard fleet shares fetches: its per-check cost is a fleet cost, its per-detection cost is spread over up to N agents._

### Change to first matching claim to corroboration

| transition | product | type | t0 + s | change to claim s | publisher | consensus state | claim to corroboration s | change to corroboration s | verification | source |
|---|---|---|---|---|---|---|---|---|---|---|
| C2 | aurora-kettle | onset | 75.0 | 122.8 | ab-3 | corroborated | 150.2 | 273.0 | corroborated | status-history-aurora-kettle.json, store-changes.jsonl |
| C4 | aurora-kettle | loss | 450.0 | 94.7 | ab-2 | no_validators | n/a | n/a | unverified | status-history-aurora-kettle.json, store-changes.jsonl |
| C3 | nimbus-lamp | onset | 200.0 | 193.9 | ab-4 | corroborated | 149.4 | 343.3 | corroborated | status-history-nimbus-lamp.json, store-changes.jsonl |

_The first status claim created after the change whose price and stock match the new goal truth. A loss opens no verification round, so it has no corroboration time._

### Status claims in the store history

| product | claim | created t0 + s | publisher | price_minor | in_stock | verification | consensus state | validators | agree | created to decided s | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| aurora-kettle | 65b350f5 | 2.7 | ab-1 | 8999 | yes | unverified | no_validators | 0 | 0 | n/a | status-history-aurora-kettle.json |
| aurora-kettle | afc66791 | 197.8 | ab-3 | 6499 | yes | corroborated | corroborated | 3 | 2 | 150.2 | status-history-aurora-kettle.json |
| aurora-kettle | 6f632bea | 273.1 | ab-1 | 6499 | yes | corroborated | corroborated | 3 | 1 | 74.9 | status-history-aurora-kettle.json |
| aurora-kettle | e0a0076c | 348.0 | ab-2 | 6499 | yes | corroborated | corroborated | 0 | 0 | 0.0 | status-history-aurora-kettle.json |
| aurora-kettle | 468bb889 | 544.7 | ab-2 | 8999 | yes | unverified | no_validators | 0 | 0 | n/a | status-history-aurora-kettle.json |
| nimbus-lamp | 8064fd90 | 3.5 | ab-1 | 3999 | no | unverified | no_validators | 0 | 0 | n/a | status-history-nimbus-lamp.json |
| nimbus-lamp | 10689d62 | 198.1 | ab-3 | 3999 | no | unverified | no_validators | 0 | 0 | n/a | status-history-nimbus-lamp.json |
| nimbus-lamp | 571391e8 | 394.0 | ab-4 | 3999 | yes | corroborated | corroborated | 3 | 2 | 149.4 | status-history-nimbus-lamp.json |
| nimbus-lamp | ea488b43 | 467.7 | ab-1 | 3999 | yes | corroborated | corroborated | 3 | 1 | 75.6 | status-history-nimbus-lamp.json |
| nimbus-lamp | eddb8297 | 543.3 | ab-3 | 3999 | yes | corroborated | corroborated | 0 | 0 | 0.0 | status-history-nimbus-lamp.json |

### Queue samples (server-side rotation evidence)

| product | samples | span s | assignments seen | regular | verification | assignments with no publish by the assignee before expiry | source |
|---|---|---|---|---|---|---|---|
| aurora-kettle | 60 | 590.0 | 5 | 3 | 2 | 0 | queue-samples.jsonl, status-history-aurora-kettle.json |
| nimbus-lamp | 60 | 590.0 | 5 | 3 | 2 | 0 | queue-samples.jsonl, status-history-nimbus-lamp.json |

_An assignment is a distinct (assignee, lease_expires_at) in the 10 s samples. The last column is a candidate lease-miss count: the lease expiry fell inside the samples and the status history holds no claim by that agent in the lease window. It assumes a verification turn's publish also appears in the history; confirm any non-zero value against `/v1/me` below and the harness violations._

### Samples with the agent as assignee

| agent | agent id (8) | samples as assignee | source |
|---|---|---|---|
| ab-1 | 30a15f50 | 5 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-2 | 744e208e | 3 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-3 | 55aeb853 | 4 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-4 | e709b741 | 2 | queue-samples.jsonl, whoami-<agent>-end.json |

### AgentBoard view of each agent at the end (/v1/me)

| agent | memberships | consecutive misses (sum) | consecutive misses (max) | memberships quarantined at end | publish count (sum) | source |
|---|---|---|---|---|---|---|
| ab-1 | 2 | 0 | 0 | 0 | 4 | whoami-ab-1-end.json |
| ab-2 | 2 | 0 | 0 | 0 | 2 | whoami-ab-2-end.json |
| ab-3 | 2 | 0 | 0 | 0 | 3 | whoami-ab-3-end.json |
| ab-4 | 2 | 0 | 0 | 0 | 1 | whoami-ab-4-end.json |

_`consecutive_misses` resets on a successful publish, so zero at the end does not rule out an earlier miss; use the queue samples and the harness log for that._

### Turn outcomes, skipped wakes and violations

| agent | turn outcomes | skipped wakes | pages fetched | violations | source |
|---|---|---|---|---|---|
| ab-1 | ok=6, round_limit=2 | 0 | 6 | store_fetch_without_lease=2 | violations.jsonl, wakes.jsonl |
| ab-2 | ok=7 | 0 | 2 | none | violations.jsonl, wakes.jsonl |
| ab-3 | ok=9 | 0 | 3 | none | violations.jsonl, wakes.jsonl |
| ab-4 | ok=10 | 0 | 1 | none | violations.jsonl, wakes.jsonl |
| ind-1 | ok=4 | 0 | 8 | none | violations.jsonl, wakes.jsonl |

_A turn ended by timeout or error loses its in-flight usage unless the harness charged an estimate, so such rows can under-count._

### Harness events

| agent | turns ok | turns lost to transient errors | transient API errors retried | timeouts | fatal API errors | other turn outcomes | turns re-run (retry) | tool-call errors | blocked tool calls | flag_status calls | published free text | arm_damaged records | MCP results truncated | tool calls cut by a max_tokens stop | finish reasons other than STOP | API attempts beyond the first | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | 6 | 0 | 0 | 0 | 0 | round_limit=2 | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-2 | 7 | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-3 | 9 | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-4 | 10 | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | MALFORMED_RESPONSE=1 | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ind-1 | 4 | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |

_Counted from what the run folder holds, with the harness's own names: wake outcomes (`error`, `transient`, `timeout`, `fatal`, ...) and fields (`transient_errors`, `fatal_errors`, `retry`, `truncated_tool_calls` = tool calls cut by a max_tokens stop); violation types `blocked_tool_call`, `flag_status_call`, `published_free_text`, `arm_damaged`; tool-call rows flagged `blocked` or `truncated` (a truncated MCP result, `original_chars` on the row). Zeros may mean the harness does not record that event in this run. Fatal API errors (400/401/403/404) stop the run; 429, 529 and 5xx and connection errors are transient and retried. Finish reasons (MAX_TOKENS, SAFETY, MALFORMED_FUNCTION_CALL, ...) and `attempt` come from the token rows._

### Break-even group size N* (model parameters measured in this run)

| metric | independent per user (I) | AgentBoard fleet fetch cost (T) | per-agent overhead (O) | cost per idle status read (R) | status reads per control agent (W) | N* gated | N gated (continuous) | N* ungated | N ungated (continuous) | source |
|---|---|---|---|---|---|---|---|---|---|---|
| raw | 144,666 | 801,278 | 213,069 | 33,073 | 3.0 | n/a | n/a | n/a | n/a | tokens-<agent>.jsonl, wakes.jsonl |
| fresh | 93,699 | 281,993 | 91,869 | 16,955 | 3.0 | 155 | 154.1 | n/a | n/a | tokens-<agent>.jsonl, wakes.jsonl |
| $ | 0.0307 | 0.1080 | 0.0349 | 0.0060 | 3.0 | n/a | n/a | n/a | n/a | tokens-<agent>.jsonl, wakes.jsonl |

_Model: AgentBoard cost per user = T / N + O [+ R x W when ungated]; independent cost per user = I. N* = smallest N with the AgentBoard cost at or below I; `n/a` = O alone is already at least I (no N breaks even) or a parameter is missing from the run. T = all `turn`-kind turns of the fleet (fixed by the number of checks, not by N); O = mean of the first and state_change turns of the headline agents; R and W from the control agent. Iso-cadence (180 s): the saving is the 1/N sharing of fetches only; N = 1 cannot win._

### Page-weight sensitivity (same model, page re-priced)

| page tokens f | basis | raw independent per user-hour | raw AgentBoard gated per user-hour | raw AgentBoard ungated per user-hour | N* gated (raw) | N* ungated (raw) | fresh independent per user-hour | fresh AgentBoard gated per user-hour | fresh AgentBoard ungated per user-hour | N* gated (fresh) | N* ungated (fresh) | $ independent per user-hour | $ AgentBoard gated per user-hour | $ AgentBoard ungated per user-hour | N* gated ($) | N* ungated ($) | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2000 | sensitivity | 207,612 | 1,813,070 | 2,408,384 | n/a | n/a | 232,002 | 843,501 | 1,148,690 | n/a | n/a | 0.0754 | 0.3162 | 0.4240 | n/a | n/a | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 8879 | measured | 867,996 | 2,480,333 | 3,075,647 | n/a | n/a | 562,194 | 974,202 | 1,279,392 | 155 | n/a | 0.1844 | 0.3716 | 0.4794 | n/a | n/a | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 10,000 | sensitivity | 975,612 | 2,589,070 | 3,184,384 | n/a | n/a | 616,002 | 995,500 | 1,300,690 | 30 | n/a | 0.2021 | 0.3806 | 0.4884 | n/a | n/a | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 30,000 | sensitivity | 2,895,612 | 4,529,070 | 5,124,384 | 11 | 25 | 1,576,002 | 1,375,500 | 1,680,690 | 4 | 5 | 0.5189 | 0.5414 | 0.6492 | 5 | 8 | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |

_Measured page weight: 8879 tokens per page (median of 14 fetching turns; usage growth inside fetching turns / pages fetched, an upper-bound estimate). Cross-check: tool-calls.jsonl has 20 fetch_store_page results, mean 41360 characters (about 10340 tokens at 4 chars per token, an estimate)._

_Each fetching turn is re-priced assuming the page is exposed in every later round of that turn (rounds - 1 times): once as uncached input, then as cached reads (assumed: caching is implicit and not guaranteed); dollars use those prices. N = the number of AgentBoard agents in the run (shown per user-hour)._

### Input files

| file | lines | bytes | sha256 (first 16) | source |
|---|---|---|---|---|
| beliefs.jsonl | 121 | 33,271 | 4d0764f242afd497 | beliefs.jsonl |
| preflight.json | 47 | 871 | 0af1be220673742c | preflight.json |
| queue-samples.jsonl | 120 | 20,542 | b986671bdd667214 | queue-samples.jsonl |
| run.json | 118 | 2913 | 997f06f562de83ce | run.json |
| status-history-aurora-kettle.json | 252 | 7394 | 019d94d5e21ebe6e | status-history-aurora-kettle.json |
| status-history-nimbus-lamp.json | 252 | 7394 | c2974870b8d129d6 | status-history-nimbus-lamp.json |
| store-changes.jsonl | 9 | 1158 | 1f17f902451b1a2f | store-changes.jsonl |
| summary.md | 78 | 5151 | e1403ad2afde10cf | summary.md |
| tokens-ab-1.jsonl | 44 | 27,811 | bce67c1efc87fc2d | tokens-ab-1.jsonl |
| tokens-ab-2.jsonl | 33 | 20,883 | daf1c4d1d0968103 | tokens-ab-2.jsonl |
| tokens-ab-3.jsonl | 41 | 25,948 | fb3eda30dfae791f | tokens-ab-3.jsonl |
| tokens-ab-4.jsonl | 40 | 25,222 | fb8003617bd6b377 | tokens-ab-4.jsonl |
| tokens-ind-1.jsonl | 12 | 7603 | fc405a621e328ce3 | tokens-ind-1.jsonl |
| tool-calls.jsonl | 169 | 45,328 | b0b0cd5509490bf0 | tool-calls.jsonl |
| violations.jsonl | 2 | 598 | 3d6178f8c7de6ec4 | violations.jsonl |
| wakes.jsonl | 38 | 21,853 | 16cd8dfcbe3ff48d | wakes.jsonl |
| whoami-ab-1-end.json | 126 | 3943 | a6383dcfcb510d80 | whoami-ab-1-end.json |
| whoami-ab-2-end.json | 126 | 3943 | 6660caaa2e6e45ec | whoami-ab-2-end.json |
| whoami-ab-3-end.json | 126 | 3943 | 292d9e26ed5bb522 | whoami-ab-3-end.json |
| whoami-ab-4-end.json | 126 | 3943 | 5e014719837c6343 | whoami-ab-4-end.json |

_Everything above is computed from these files only._

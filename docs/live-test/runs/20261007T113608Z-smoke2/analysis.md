# Live-test analysis: run ce01760e2dd1

Numbers only (DESIGN.md D-4): this report sets no thresholds and draws no conclusion. Every table row ends in the raw file(s) its numbers come from; no number comes from anywhere else.

## Tables

### Run

| item | value | source |
|---|---|---|
| run id | ce01760e2dd1 | run.json |
| mode | REAL | run.json, tokens-<agent>.jsonl |
| provider | google | run.json |
| model | gemini-3.5-flash-lite | run.json |
| thinking level | low | run.json |
| max output tokens | 16,000 | run.json |
| SDK version | 2.26.0 | run.json |
| t0 (store run_start) | 2026-10-07T11:37:55.167072+00:00 | store-changes.jsonl |
| git commit | cb71f33e4259f5099b93af7a7aea0e1da1262e4f | run.json |
| cadences | {"ab_probe_seconds": 15.0, "ind_wake_seconds": 180.0, "run_seconds": 300.0, "sample_seconds": 10.0, "status_read_seconds": 180.0, "turn_timeout_seconds": 100.0} | run.json |
| caps | {"global_usd": 0.5, "per_agent_usd": 0.25} | run.json |
| declared tools | agentboard: 5 MCP + 2 harness tools, 6494 chars (whoami, get_queue, get_latest_status, get_status_history, publish_status, fetch_store_page, report_belief); independent: 0 MCP + 2 harness tools, 1145 chars (fetch_store_page, report_belief) | run.json |
| turn policy | one at a time (T-216) | run.json |
| planned run length (s) | 300.0 | run.json |
| observed span (s) | 285.1 | wakes.jsonl, tokens-<agent>.jsonl, beliefs.jsonl |
| run length used for per-user-hour (s) | 300.0 | run.json run length |
| per-user-hour scale factor | 12.0 | run.json run length |
| agents | ab-1 (agentboard headline), ab-2 (agentboard headline), ab-3 (agentboard headline), ab-4 (agentboard control (status reads)), ind-1 (independent) | tokens-<agent>.jsonl, wakes.jsonl |
| prices USD/MTok: input, output incl. thinking, cached input | 0.3 / 2.5 / 0.03 | analyze.py PRICES |
| price source | Google AI Studio pricing, gemini-3.5-flash-lite, standard paid tier (https://ai.google.dev/gemini-api/docs/pricing; output includes thinking tokens), DESIGN.md 9.5 | analyze.py PRICES |
| price date | 2026-10-07 | analyze.py PRICES |

_Raw tokens = prompt total (uncached + cached) + output + thinking; fresh = uncached input + output + thinking; cached = the cached part of the prompt (implicit caching: not controlled, so always read the cached columns next to any dollar comparison)._

### Tokens by agent

| agent | arm | role | turns | LLM calls | prompt total | input (uncached) | cached input | output | thinking | raw | fresh | $ | usage mismatches | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | agentboard headline | 3 | 7 | 47,215 | 39,089 | 8126 | 710 | 0 | 47,925 | 39,799 | 0.0137 | 0 | tokens-<agent>.jsonl |
| ab-2 | ab | agentboard headline | 4 | 6 | 21,959 | 21,959 | 0 | 459 | 0 | 22,418 | 22,418 | 0.0077 | 0 | tokens-<agent>.jsonl |
| ab-3 | ab | agentboard headline | 4 | 7 | 42,880 | 34,758 | 8122 | 795 | 0 | 43,675 | 35,553 | 0.0127 | 0 | tokens-<agent>.jsonl |
| ab-4 | ab | agentboard control (status reads) | 6 | 12 | 74,262 | 58,008 | 16,254 | 1281 | 0 | 75,543 | 59,289 | 0.0211 | 0 | tokens-<agent>.jsonl |
| ind-1 | independent | independent | 2 | 4 | 37,006 | 37,006 | 0 | 248 | 0 | 37,254 | 37,254 | 0.0117 | 0 | tokens-<agent>.jsonl |

_$ at list prices (analyze.py PRICES, 2026-10-07)._

### Tokens by arm

| group | agents | turns | LLM calls | prompt total | input (uncached) | cached input | output | thinking | raw | fresh | $ | cached share of prompt | usage mismatches | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AgentBoard headline (ab-1, ab-2, ab-3) | 3 | 11 | 20 | 112,054 | 95,806 | 16,248 | 1964 | 0 | 114,018 | 97,770 | 0.0341 | 0.1 | 0 | tokens-<agent>.jsonl |
| AgentBoard control (ab-4) | 1 | 6 | 12 | 74,262 | 58,008 | 16,254 | 1281 | 0 | 75,543 | 59,289 | 0.0211 | 0.2 | 0 | tokens-<agent>.jsonl |
| AgentBoard fleet (all AgentBoard agents) | 4 | 17 | 32 | 186,316 | 153,814 | 32,502 | 3245 | 0 | 189,561 | 157,059 | 0.0552 | 0.2 | 0 | tokens-<agent>.jsonl |
| Independent (ind-1) | 1 | 2 | 4 | 37,006 | 37,006 | 0 | 248 | 0 | 37,254 | 37,254 | 0.0117 | 0.0 | 0 | tokens-<agent>.jsonl |

_Compare sums, not single agents. Implicit caching is not controlled (documented minimum 4,096 tokens, hits not guaranteed): the AgentBoard agents share one prefix (system prompt, server instructions, the five declared tools; ~6.4k characters of declarations since T-217, so it may now be below the minimum) and can hit if it is long enough, the independent agent's shorter prefix cannot. A dollar difference that depends on cached input must be read together with the cached columns (DESIGN.md 9.5)._

### Tokens by arm and turn kind

| arm | turn kind | turns | LLM calls | raw | fresh | $ | raw per turn | fresh per turn | $ per turn | pages fetched | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | first | 4 | 8 | 31,069 | 31,069 | 0.0109 | 7,767 | 7,767 | 0.0027 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | 5 | 14 | 120,246 | 87,744 | 0.0310 | 24,049 | 17,549 | 0.0062 | 5 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | 4 | 8 | 30,214 | 30,214 | 0.0105 | 7,554 | 7,554 | 0.0026 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | 1 | 2 | 8032 | 8032 | 0.0028 | 8,032 | 8,032 | 0.0028 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | 2 | 4 | 37,254 | 37,254 | 0.0117 | 18,627 | 18,627 | 0.0059 | 4 | wakes.jsonl, tokens-<agent>.jsonl |

_Turn kinds: first (first probe), turn (queue turn, regular or verification), state_change (goal-status change), status_read (ab-4 control), independent. Only turns that reached the model count here (a turn with no model call - superseded, preempted before a call, coalesced, skipped_backlog, lease_expired_waiting - is in the turn outcomes table)._

### Per-turn percentiles

| arm | turn kind | metric | n | p50 | p90 | p95 | max | source |
|---|---|---|---|---|---|---|---|---|
| ab | first | turn s (excl. pacer wait) | 4 | 2.5 | 2.6 | 2.6 | 2.6 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | pacer wait s | 4 | 0.0 | 0.3 | 0.3 | 0.3 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | gate wait s | 4 | 0.0 | 7.2 | 7.2 | 7.2 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | wall s (incl. pacer wait) | 4 | 2.5 | 2.9 | 2.9 | 2.9 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | model call s | 8 | 1.1 | 1.4 | 1.4 | 1.4 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | raw tokens | 4 | 7,768 | 7,769 | 7,769 | 7,769 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | LLM calls | 4 | 2.0 | 2.0 | 2.0 | 2.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | turn s (excl. pacer wait) | 5 | 4.0 | 4.7 | 4.7 | 4.7 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | pacer wait s | 5 | 0.0 | 0.0 | 0.0 | 0.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | gate wait s | 5 | 0.0 | 3.3 | 3.3 | 3.3 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | wall s (incl. pacer wait) | 5 | 4.0 | 4.7 | 4.7 | 4.7 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | model call s | 14 | 1.4 | 1.7 | 1.7 | 1.7 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | raw tokens | 5 | 25,894 | 28,127 | 28,127 | 28,127 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | LLM calls | 5 | 3.0 | 3.0 | 3.0 | 3.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | turn s (excl. pacer wait) | 4 | 2.6 | 3.1 | 3.1 | 3.1 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | pacer wait s | 4 | 0.0 | 0.4 | 0.4 | 0.4 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | gate wait s | 4 | 0.0 | 2.5 | 2.5 | 2.5 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | wall s (incl. pacer wait) | 4 | 2.9 | 3.1 | 3.1 | 3.1 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | model call s | 8 | 1.4 | 1.8 | 1.8 | 1.8 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | raw tokens | 4 | 7,780 | 7,780 | 7,780 | 7,780 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | LLM calls | 4 | 2.0 | 2.0 | 2.0 | 2.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | turn s (excl. pacer wait) | 1 | 2.9 | 2.9 | 2.9 | 2.9 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | pacer wait s | 1 | 0.0 | 0.0 | 0.0 | 0.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | gate wait s | 1 | 0.0 | 0.0 | 0.0 | 0.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | wall s (incl. pacer wait) | 1 | 2.9 | 2.9 | 2.9 | 2.9 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | model call s | 2 | 1.4 | 1.4 | 1.4 | 1.4 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | raw tokens | 1 | 8,032 | 8,032 | 8,032 | 8,032 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | LLM calls | 1 | 2.0 | 2.0 | 2.0 | 2.0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | turn s (excl. pacer wait) | 2 | 2.8 | 2.8 | 2.8 | 2.8 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | pacer wait s | 2 | 0.0 | 0.0 | 0.0 | 0.0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | gate wait s | 2 | 0.0 | 0.0 | 0.0 | 0.0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | wall s (incl. pacer wait) | 2 | 2.8 | 2.8 | 2.8 | 2.8 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | model call s | 4 | 1.4 | 1.5 | 1.5 | 1.5 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | raw tokens | 2 | 18,627 | 18,627 | 18,627 | 18,627 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | LLM calls | 2 | 2.0 | 2.0 | 2.0 | 2.0 | wakes.jsonl, tokens-<agent>.jsonl |

_Nearest-rank percentiles; n < 20 means p90 and p95 sit at or near the maximum. `turn s (excl. pacer wait)` = wake `wall_ms` minus the turn's `pacer_wait_ms`: the figure to compare with P95_TURN_SECONDS in profile.py (time spent waiting at the shared pacer is not model time and is reported on its own rows). `model call s` is the per-call `duration_ms` of the token rows. `gate wait s` = time a turn waited for its agent's previous turn (one model turn per agent at a time, T-216; `gate_wait_ms`, 0 when the run predates it). Only turns that reached the model are counted._

### Pacing and rate limits

| agent | model calls | calls delayed by the pacer | total pacer wait s | max pacer wait s | 429 responses | cool-downs | total cool-down s | source |
|---|---|---|---|---|---|---|---|---|
| ab-1 | 7 | 0 | 0.0 | 0.0 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-2 | 6 | 3 | 0.7 | 0.4 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-3 | 7 | 0 | 0.0 | 0.0 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-4 | 12 | 2 | 0.3 | 0.2 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ind-1 | 4 | 0 | 0.0 | 0.0 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| all agents | 36 | 5 | 1.0 | 0.4 | 0 | 0 | 0 | tokens-<agent>.jsonl |

_All agents of both arms go through one shared pacer (concurrency cap, spacing between call starts, priority, a global cool-down after a 429); it only decides who waits, never who is served. Waiting is not model time: turn percentiles exclude it. A 429 starts a cool-down for every agent; each row of `rate-limits.jsonl` is one 429._

_run.json pacing: {"adaptive_pacing": {"on_429": "halve (min 1), once per burst", "raise_after_seconds": 60.0, "raise_step": 1, "start_limit": 4}, "held_preempt_lease_seconds": 60.0, "lease_abandon_margin_seconds": 10.0, "max_admission_deferrals": 2, "max_concurrent_llm_calls": 4, "min_llm_call_spacing_ms": 250, "priority_order": [["turn", "independent"], ["first"], ["state_change"], ["status_read"]], "queue_wait_cap_seconds": 120.0, "rate_limit_backoff_seconds": [2.0, 4.0, 8.0], "rate_limit_cooldown_seconds": 5.0, "rate_limit_retries": 3, "stagger_offsets_seconds": {"ab-1": 0.0, "ab-2": 7.5, "ab-3": 15.0, "ab-4": 22.5, "ind-1": 30.0}, "start_stagger_seconds": 30.0, "turn_timeout_counts": "working time only (model + tools + backoffs)", "turns_per_agent": "one at a time (T-216)"}_

### Tokens and dollars per user, as measured and extrapolated to one hour

| basis | raw per run | fresh per run | $ per run | raw per user-hour | fresh per user-hour | $ per user-hour | source |
|---|---|---|---|---|---|---|---|
| independent, per user (mean of 1) | 37,254 | 37,254 | 0.0117 | 447,048 | 447,048 | 0.1407 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard headline, per agent (mean of 3) | 38,006 | 32,590 | 0.0114 | 456,072 | 391,080 | 0.1366 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet total / 4 agents | 47,390 | 39,265 | 0.0138 | 568,683 | 471,177 | 0.1657 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard control ab-4 (status reads included) | 75,543 | 59,289 | 0.0211 | 906,516 | 711,468 | 0.2531 | tokens-<agent>.jsonl, wakes.jsonl |
| model: AgentBoard gated at N=4 (fleet fetch cost / N + per-agent overhead) | 45,306 | 37,181 | 0.0131 | 543,678 | 446,172 | 0.1568 | tokens-<agent>.jsonl, wakes.jsonl |
| model: AgentBoard ungated bound at N=4 (adds the control's status reads) | 53,338 | 45,213 | 0.0159 | 640,062 | 542,556 | 0.1905 | tokens-<agent>.jsonl, wakes.jsonl |

_Extrapolation = per-run value x 12.000 (3600 s / 300 s, run.json run length): a straight-line scaling of one short run, not a measurement of an hour._

_One-time AgentBoard costs (sign-up, goal join) are excluded. N independent users cost N times one independent user (they do not interact)._

### Store changes (ground truth)

| id | product | t0 + s | state after | goal before | goal after | type | source |
|---|---|---|---|---|---|---|---|
| C1 | aurora-kettle | 0.0 | price 6499, stock 12 | not met | met | goal onset | store-changes.jsonl |

_Goal = price <= target and in stock; t0 = the change log `run_start` marker. Only onsets and losses are scored for detection; decoys are scored through false positives._

### Detection per transition and agent

| transition | product | type | agent | arm | detected | latency s (first belief of any source) | latency llm s | latency code s | first belief source | published in that turn | belief at t0 + s | note | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | aurora-kettle | onset | ab-1 | ab | yes | 3.3 | 3.3 | 15.1 | llm | yes | 3.3 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-2 | ab | yes | 165.1 | 167.8 | 165.1 | code | n/a | 165.1 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-3 | ab | yes | 78.1 | 78.1 | 90.1 | llm | no | 78.1 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-4 | ab | yes | 152.9 | 152.9 | 165.0 | llm | no | 152.9 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ind-1 | independent | yes | 32.8 | 32.8 | n/a | llm | no | 32.8 | n/a | beliefs.jsonl, store-changes.jsonl |

_Latency = belief time - store change time (same host clock). `missed` = no belief with the new goal truth before the next goal flip (or the end of the run data); `already_correct` = the agent's last belief before the change already equalled the new truth, so nothing was left to detect (counted as neither detected nor missed). `llm` beliefs come from a model turn; `code` beliefs are read by the harness from AgentBoard's status (no model call), so they are reported in their own columns and never pooled (CR-LT-30); the independent agent has llm beliefs only._

### Detection quality per agent

| agent | arm | scored transitions | detected | missed | already correct | latency mean s (any source) | latency min s | latency max s | detected by llm belief | latency mean llm s | detected by code belief | latency mean code s | false positives | false negatives | stale beliefs | correct beliefs | llm beliefs | code beliefs | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | 1 | 1 | 0 | 0 | 3.3 | 3.3 | 3.3 | 1 | 3.3 | 1 | 15.1 | 1 | 1 | 1 | 7 | 4 | 6 | beliefs.jsonl, store-changes.jsonl |
| ab-2 | ab | 1 | 1 | 0 | 0 | 165.1 | 165.1 | 165.1 | 1 | 167.8 | 1 | 165.1 | 0 | 0 | 4 | 7 | 5 | 6 | beliefs.jsonl, store-changes.jsonl |
| ab-3 | ab | 1 | 1 | 0 | 0 | 78.1 | 78.1 | 78.1 | 1 | 78.1 | 1 | 90.1 | 1 | 0 | 4 | 8 | 6 | 7 | beliefs.jsonl, store-changes.jsonl |
| ab-4 | ab | 1 | 1 | 0 | 0 | 152.9 | 152.9 | 152.9 | 1 | 152.9 | 1 | 165.0 | 1 | 0 | 4 | 9 | 8 | 6 | beliefs.jsonl, store-changes.jsonl |
| ind-1 | independent | 1 | 1 | 0 | 0 | 32.8 | 32.8 | 32.8 | 1 | 32.8 | 0 | n/a | 0 | 0 | 0 | 4 | 4 | 0 | beliefs.jsonl, store-changes.jsonl |

_Stale = a belief that still shows the previous truth before the agent has shown the new one (lag, counted in latency, not an error). False positive = goal_met true when the goal was not met and the agent had already shown that (or it never was). Descriptive data, not statistics (a handful of transitions)._

### Detection pooled per arm and belief source

| arm | belief source | agents | agent-transition pairs | detected pairs | transitions detected by at least one agent | latency mean s | latency p50 s | latency max s | false positives | false negatives | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | any | 4 | 4 | 4 | 1 | 99.8 | 78.1 | 165.1 | 3 | 1 | beliefs.jsonl, store-changes.jsonl |
| ab | llm | 4 | 4 | 4 | 1 | 100.5 | 78.1 | 167.8 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |
| ab | code | 4 | 4 | 4 | 1 | 108.8 | 90.1 | 165.1 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |
| independent | any | 1 | 1 | 1 | 1 | 32.8 | 32.8 | 32.8 | 0 | 0 | beliefs.jsonl, store-changes.jsonl |
| independent | llm | 1 | 1 | 1 | 1 | 32.8 | 32.8 | 32.8 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |

_Compare like with like: `llm` rows (a model read the evidence) of both arms; the AgentBoard `code` row is the harness reading AgentBoard's shared status for free, which has no independent counterpart. `any` pools both and mixes the two mechanisms: read it only as the arm's first-detection time._

### Tokens per check, per detected change, per correct detection

| arm | unit | denominator | raw per unit | fresh per unit | $ per unit | source |
|---|---|---|---|---|---|---|
| AgentBoard fleet | per product check (page fetched), tokens of fetching turns | 5 | 24,049 | 17,549 | 0.0062 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per fetching turn | 5 | 24,049 | 17,549 | 0.0062 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per detected change (arm total tokens / transitions detected by any agent) | 1 | 189,561 | 157,059 | 0.0552 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per correct detection (arm total tokens / agent-transition pairs detected) | 4 | 47,390 | 39,265 | 0.0138 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per product check (page fetched), tokens of fetching turns | 4 | 9,314 | 9,314 | 0.0029 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per fetching turn | 2 | 18,627 | 18,627 | 0.0059 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per detected change (arm total tokens / transitions detected by any agent) | 1 | 37,254 | 37,254 | 0.0117 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per correct detection (arm total tokens / agent-transition pairs detected) | 1 | 37,254 | 37,254 | 0.0117 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |

_A correct detection is an agent-transition pair detected within its window (false positives are reported separately in the detection tables). The AgentBoard fleet shares fetches: its per-check cost is a fleet cost, its per-detection cost is spread over up to N agents._

### Change to first matching claim to corroboration

| transition | product | type | t0 + s | change to claim s | publisher | consensus state | claim to corroboration s | change to corroboration s | verification | source |
|---|---|---|---|---|---|---|---|---|---|---|
| C1 | aurora-kettle | onset | 0.0 | 3.3 | ab-1 | corroborated | 151.1 | 154.4 | corroborated | status-history-aurora-kettle.json, store-changes.jsonl |

_The first status claim created after the change whose price and stock match the new goal truth. A loss opens no verification round, so it has no corroboration time._

### Status claims in the store history

| product | claim | created t0 + s | publisher | price_minor | in_stock | verification | consensus state | validators | agree | created to decided s | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| aurora-kettle | 2da3df77 | 3.3 | ab-1 | 6499 | yes | corroborated | corroborated | 3 | 2 | 151.1 | status-history-aurora-kettle.json |
| aurora-kettle | 1d8253fc | 79.8 | ab-3 | 6499 | yes | corroborated | corroborated | 3 | 1 | 74.6 | status-history-aurora-kettle.json |
| aurora-kettle | 386e9396 | 154.4 | ab-4 | 6499 | yes | corroborated | corroborated | 0 | 0 | 0.0 | status-history-aurora-kettle.json |
| nimbus-lamp | 05397275 | 7.3 | ab-1 | 5999 | yes | unverified | no_validators | 0 | 0 | n/a | status-history-nimbus-lamp.json |
| nimbus-lamp | e0f33542 | 198.9 | ab-4 | 5999 | yes | unverified | no_validators | 0 | 0 | n/a | status-history-nimbus-lamp.json |

### Queue samples (server-side rotation evidence)

| product | samples | span s | assignments seen | regular | verification | assignments with no publish by the assignee before expiry | source |
|---|---|---|---|---|---|---|---|
| aurora-kettle | 30 | 290.0 | 3 | 1 | 2 | 0 | queue-samples.jsonl, status-history-aurora-kettle.json |
| nimbus-lamp | 30 | 290.0 | 2 | 2 | 0 | 0 | queue-samples.jsonl, status-history-nimbus-lamp.json |

_An assignment is a distinct (assignee, lease_expires_at) in the 10 s samples. The last column is a candidate lease-miss count: the lease expiry fell inside the samples and the status history holds no claim by that agent in the lease window. It assumes a verification turn's publish also appears in the history; confirm any non-zero value against `/v1/me` below and the harness violations._

### Samples with the agent as assignee

| agent | agent id (8) | samples as assignee | source |
|---|---|---|---|
| ab-1 | 36cff3c3 | 2 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-2 | ff349359 | 0 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-3 | 32b00694 | 1 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-4 | 3bfdd9ed | 2 | queue-samples.jsonl, whoami-<agent>-end.json |

### AgentBoard view of each agent at the end (/v1/me)

| agent | memberships | consecutive misses (sum) | consecutive misses (max) | memberships quarantined at end | publish count (sum) | source |
|---|---|---|---|---|---|---|
| ab-1 | 2 | 0 | 0 | 0 | 2 | whoami-ab-1-end.json |
| ab-2 | 2 | 0 | 0 | 0 | 0 | whoami-ab-2-end.json |
| ab-3 | 2 | 0 | 0 | 0 | 1 | whoami-ab-3-end.json |
| ab-4 | 2 | 0 | 0 | 0 | 2 | whoami-ab-4-end.json |

_`consecutive_misses` resets on a successful publish, so zero at the end does not rule out an earlier miss; use the queue samples and the harness log for that._

### Turn outcomes, skipped wakes and violations

| agent | turn outcomes | skipped wakes | pages fetched | violations | source |
|---|---|---|---|---|---|
| ab-1 | ok=3 | 0 | 2 | belief_mismatch=2, published_free_text=1 | violations.jsonl, wakes.jsonl |
| ab-2 | coalesced=1, ok=3 | 0 | 0 | none | violations.jsonl, wakes.jsonl |
| ab-3 | coalesced=1, ok=3 | 0 | 1 | belief_mismatch=1 | violations.jsonl, wakes.jsonl |
| ab-4 | coalesced=1, ok=5 | 0 | 2 | belief_mismatch=1, published_free_text=2 | violations.jsonl, wakes.jsonl |
| ind-1 | ok=2 | 0 | 4 | none | violations.jsonl, wakes.jsonl |

_A turn ended by timeout or error loses its in-flight usage unless the harness charged an estimate, so such rows can under-count._

### Harness events

| agent | turns ok | turns lost to transient errors | transient API errors retried | timeouts | fatal API errors | other turn outcomes | turns re-run (retry) | tool-call errors | blocked tool calls | flag_status calls | published free text | arm_damaged records | belief mismatches | MCP results truncated | tool calls cut by a max_tokens stop | finish reasons other than STOP | API attempts beyond the first | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | 3 | 0 | 0 | 0 | 0 | n/a | 0 | 1 | 0 | 0 | 1 | 0 | 2 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-2 | 3 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-3 | 3 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-4 | 5 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 2 | 0 | 0 | 2 | 0 | 1 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ind-1 | 2 | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |

_Counted from what the run folder holds, with the harness's own names: wake outcomes (`error`, `transient`, `timeout`, `fatal`, ...) and fields (`transient_errors`, `fatal_errors`, `retry`, `truncated_tool_calls` = tool calls cut by a max_tokens stop); violation types `blocked_tool_call`, `flag_status_call`, `published_free_text`, `arm_damaged`, `belief_mismatch` (an accepted report that contradicts what the agent observed; it does not change detection scoring); tool-call rows flagged `blocked` or `truncated` (a truncated MCP result, `original_chars` on the row). Zeros may mean the harness does not record that event in this run. Fatal API errors (400/401/403/404) stop the run; 429, 529 and 5xx and connection errors are transient and retried. Finish reasons (MAX_TOKENS, SAFETY, MALFORMED_FUNCTION_CALL, ...) and `attempt` come from the token rows._

### Break-even group size N* (model parameters measured in this run)

| metric | independent per user (I) | AgentBoard fleet fetch cost (T) | per-agent overhead (O) | cost per idle status read (R) | status reads per control agent (W) | N* gated | N gated (continuous) | N* ungated | N ungated (continuous) | source |
|---|---|---|---|---|---|---|---|---|---|---|
| raw | 37,254 | 120,246 | 15,245 | 8,032 | 1.0 | 6 | 5.5 | 9 | 8.6 | tokens-<agent>.jsonl, wakes.jsonl |
| fresh | 37,254 | 87,744 | 15,245 | 8,032 | 1.0 | 4 | 4.0 | 7 | 6.3 | tokens-<agent>.jsonl, wakes.jsonl |
| $ | 0.0117 | 0.0310 | 0.0053 | 0.0028 | 1.0 | 5 | 4.8 | 9 | 8.6 | tokens-<agent>.jsonl, wakes.jsonl |

_Model: AgentBoard cost per user = T / N + O [+ R x W when ungated]; independent cost per user = I. N* = smallest N with the AgentBoard cost at or below I; `n/a` = O alone is already at least I (no N breaks even) or a parameter is missing from the run. T = all `turn`-kind turns of the fleet (fixed by the number of checks, not by N); O = mean of the first and state_change turns of the headline agents; R and W from the control agent. Iso-cadence (180 s): the saving is the 1/N sharing of fetches only; N = 1 cannot win._

### Page-weight sensitivity (same model, page re-priced)

| page tokens f | basis | raw independent per user-hour | raw AgentBoard gated per user-hour | raw AgentBoard ungated per user-hour | N* gated (raw) | N* ungated (raw) | fresh independent per user-hour | fresh AgentBoard gated per user-hour | fresh AgentBoard ungated per user-hour | N* gated (fresh) | N* ungated (fresh) | $ independent per user-hour | $ AgentBoard gated per user-hour | $ AgentBoard ungated per user-hour | N* gated ($) | N* ungated ($) | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2000 | sensitivity | 136,488 | 368,988 | 465,372 | n/a | n/a | 136,488 | 349,122 | 445,506 | n/a | n/a | 0.0475 | 0.1253 | 0.1591 | n/a | n/a | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 8470 | measured | 447,048 | 543,678 | 640,062 | 6 | 9 | 447,048 | 446,172 | 542,556 | 4 | 7 | 0.1407 | 0.1568 | 0.1905 | 5 | 9 | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 10,000 | sensitivity | 520,488 | 584,988 | 681,372 | 5 | 7 | 520,488 | 469,122 | 565,506 | 4 | 5 | 0.1627 | 0.1642 | 0.1980 | 5 | 7 | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 30,000 | sensitivity | 1,480,488 | 1,124,988 | 1,221,372 | 3 | 4 | 1,480,488 | 769,122 | 865,506 | 2 | 2 | 0.4507 | 0.2614 | 0.2952 | 3 | 3 | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |

_Measured page weight: 8470 tokens per page (median of 7 fetching turns; usage growth inside fetching turns / pages fetched, an upper-bound estimate). Cross-check: tool-calls.jsonl has 9 fetch_store_page results, mean 41372 characters (about 10343 tokens at 4 chars per token, an estimate)._

_Each fetching turn is re-priced assuming the page is exposed in every later round of that turn (rounds - 1 times): once as uncached input, then as cached reads (assumed: caching is implicit and not guaranteed); dollars use those prices. N = the number of AgentBoard agents in the run (shown per user-hour)._

### Input files

| file | lines | bytes | sha256 (first 16) | source |
|---|---|---|---|---|
| beliefs.jsonl | 52 | 17,270 | 081051c4e0ff5941 | beliefs.jsonl |
| preflight.json | 47 | 871 | 02ac1ef96b2e8d6a | preflight.json |
| queue-samples.jsonl | 60 | 10,130 | c8c0e5ec24a7e04b | queue-samples.jsonl |
| run.json | 150 | 3637 | 72516cec2e8cfad5 | run.json |
| status-history-aurora-kettle.json | 154 | 4607 | 424677e4dbfc52fe | status-history-aurora-kettle.json |
| status-history-nimbus-lamp.json | 105 | 2907 | 3a20ab774cd11231 | status-history-nimbus-lamp.json |
| store-changes.jsonl | 6 | 752 | 3fdff0d11f090df7 | store-changes.jsonl |
| summary.md | 78 | 5357 | c92720dd9fa9c465 | summary.md |
| tokens-ab-1.jsonl | 7 | 4370 | 32b2ba7c5ff31070 | tokens-ab-1.jsonl |
| tokens-ab-2.jsonl | 6 | 3752 | ac8aa9dcbbaa2765 | tokens-ab-2.jsonl |
| tokens-ab-3.jsonl | 7 | 4368 | 0250e89ed208c700 | tokens-ab-3.jsonl |
| tokens-ab-4.jsonl | 12 | 7497 | 9e3074efe44c9860 | tokens-ab-4.jsonl |
| tokens-ind-1.jsonl | 4 | 2528 | c104ad660b540804 | tokens-ind-1.jsonl |
| tool-calls.jsonl | 63 | 16,775 | 5ac17c35bcf3f0e7 | tool-calls.jsonl |
| violations.jsonl | 7 | 1942 | 22f06aa4ba7cec22 | violations.jsonl |
| wakes.jsonl | 19 | 12,768 | 7bee1017f0ce6764 | wakes.jsonl |
| whoami-ab-1-end.json | 126 | 3941 | 14803006b13b490e | whoami-ab-1-end.json |
| whoami-ab-2-end.json | 126 | 3941 | 1daaab9d7d5763c6 | whoami-ab-2-end.json |
| whoami-ab-3-end.json | 126 | 3941 | 4d54288064ded49f | whoami-ab-3-end.json |
| whoami-ab-4-end.json | 126 | 3941 | 7ebe0a58dcfabe0d | whoami-ab-4-end.json |

_Everything above is computed from these files only._

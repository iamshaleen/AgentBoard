# Live-test analysis: run 3156cb0986c0

Numbers only (DESIGN.md D-4): this report sets no thresholds and draws no conclusion. Every table row ends in the raw file(s) its numbers come from; no number comes from anywhere else.

## Tables

### Run

| item | value | source |
|---|---|---|
| run id | 3156cb0986c0 | run.json |
| mode | REAL | run.json, tokens-<agent>.jsonl |
| provider | google | run.json |
| model | gemini-3.5-flash-lite | run.json |
| thinking level | low | run.json |
| max output tokens | 16,000 | run.json |
| SDK version | 2.26.0 | run.json |
| t0 (store run_start) | 2026-10-07T13:15:23.557221+00:00 | store-changes.jsonl |
| git commit | 152caef26229af5bbf79ecec01705529abc36f31 | run.json |
| cadences | {"ab_probe_seconds": 15.0, "ind_wake_seconds": 180.0, "run_seconds": 480.0, "sample_seconds": 10.0, "status_read_seconds": 180.0, "turn_timeout_seconds": 100.0} | run.json |
| caps | {"global_usd": 0.5, "per_agent_usd": 0.1} | run.json |
| declared tools | agentboard: 5 MCP + 2 harness tools, 6494 chars (whoami, get_queue, get_latest_status, get_status_history, publish_status, fetch_store_page, report_belief); independent: 0 MCP + 2 harness tools, 1145 chars (fetch_store_page, report_belief) | run.json |
| turn policy | one at a time (T-216) | run.json |
| planned run length (s) | 480.0 | run.json |
| observed span (s) | 465.2 | wakes.jsonl, tokens-<agent>.jsonl, beliefs.jsonl |
| run length used for per-user-hour (s) | 480.0 | run.json run length |
| per-user-hour scale factor | 7.5 | run.json run length |
| agents | ab-1 (agentboard headline), ab-2 (agentboard headline), ab-3 (agentboard headline), ab-4 (agentboard headline), ab-5 (agentboard headline), ab-6 (agentboard headline), ab-7 (agentboard headline), ab-8 (agentboard headline), ab-9 (agentboard headline), ab-10 (agentboard control (status reads)), ind-1 (independent) | tokens-<agent>.jsonl, wakes.jsonl |
| prices USD/MTok: input, output incl. thinking, cached input | 0.3 / 2.5 / 0.03 | analyze.py PRICES |
| price source | Google AI Studio pricing, gemini-3.5-flash-lite, standard paid tier (https://ai.google.dev/gemini-api/docs/pricing; output includes thinking tokens), DESIGN.md 9.5 | analyze.py PRICES |
| price date | 2026-10-07 | analyze.py PRICES |

_Raw tokens = prompt total (uncached + cached) + output + thinking; fresh = uncached input + output + thinking; cached = the cached part of the prompt (implicit caching: not controlled, so always read the cached columns next to any dollar comparison)._

### Tokens by agent

| agent | arm | role | turns | LLM calls | prompt total | input (uncached) | cached input | output | thinking | raw | fresh | $ | usage mismatches | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | agentboard headline | 3 | 6 | 36,881 | 36,881 | 0 | 586 | 0 | 37,467 | 37,467 | 0.0125 | 0 | tokens-<agent>.jsonl |
| ab-2 | ab | agentboard headline | 4 | 6 | 22,306 | 22,306 | 0 | 455 | 0 | 22,761 | 22,761 | 0.0078 | 0 | tokens-<agent>.jsonl |
| ab-3 | ab | agentboard headline | 5 | 8 | 45,811 | 45,811 | 0 | 808 | 0 | 46,619 | 46,619 | 0.0158 | 0 | tokens-<agent>.jsonl |
| ab-4 | ab | agentboard headline | 4 | 6 | 23,146 | 23,146 | 0 | 458 | 0 | 23,604 | 23,604 | 0.0081 | 0 | tokens-<agent>.jsonl |
| ab-5 | ab | agentboard headline | 4 | 6 | 31,403 | 31,403 | 0 | 615 | 0 | 32,018 | 32,018 | 0.0110 | 0 | tokens-<agent>.jsonl |
| ab-6 | ab | agentboard headline | 4 | 6 | 23,148 | 23,148 | 0 | 458 | 0 | 23,606 | 23,606 | 0.0081 | 0 | tokens-<agent>.jsonl |
| ab-7 | ab | agentboard headline | 4 | 6 | 30,461 | 30,461 | 0 | 561 | 0 | 31,022 | 31,022 | 0.0105 | 0 | tokens-<agent>.jsonl |
| ab-8 | ab | agentboard headline | 4 | 6 | 23,148 | 23,148 | 0 | 458 | 0 | 23,606 | 23,606 | 0.0081 | 0 | tokens-<agent>.jsonl |
| ab-9 | ab | agentboard headline | 4 | 6 | 32,375 | 32,375 | 0 | 709 | 0 | 33,084 | 33,084 | 0.0115 | 0 | tokens-<agent>.jsonl |
| ab-10 | ab | agentboard control (status reads) | 7 | 12 | 61,765 | 61,765 | 0 | 1177 | 0 | 62,942 | 62,942 | 0.0215 | 0 | tokens-<agent>.jsonl |
| ind-1 | independent | independent | 3 | 6 | 56,013 | 56,013 | 0 | 372 | 0 | 56,385 | 56,385 | 0.0177 | 0 | tokens-<agent>.jsonl |

_$ at list prices (analyze.py PRICES, 2026-10-07)._

### Tokens by arm

| group | agents | turns | LLM calls | prompt total | input (uncached) | cached input | output | thinking | raw | fresh | $ | cached share of prompt | usage mismatches | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AgentBoard headline (ab-1, ab-2, ab-3, ab-4, ab-5, ab-6, ab-7, ab-8, ab-9) | 9 | 36 | 56 | 268,679 | 268,679 | 0 | 5108 | 0 | 273,787 | 273,787 | 0.0934 | 0.0 | 0 | tokens-<agent>.jsonl |
| AgentBoard control (ab-10) | 1 | 7 | 12 | 61,765 | 61,765 | 0 | 1177 | 0 | 62,942 | 62,942 | 0.0215 | 0.0 | 0 | tokens-<agent>.jsonl |
| AgentBoard fleet (all AgentBoard agents) | 10 | 43 | 68 | 330,444 | 330,444 | 0 | 6285 | 0 | 336,729 | 336,729 | 0.1148 | 0.0 | 0 | tokens-<agent>.jsonl |
| Independent (ind-1) | 1 | 3 | 6 | 56,013 | 56,013 | 0 | 372 | 0 | 56,385 | 56,385 | 0.0177 | 0.0 | 0 | tokens-<agent>.jsonl |

_Compare sums, not single agents. Implicit caching is not controlled (documented minimum 4,096 tokens, hits not guaranteed): the AgentBoard agents share one prefix (system prompt, server instructions, the five declared tools; ~6.4k characters of declarations since T-217, so it may now be below the minimum) and can hit if it is long enough, the independent agent's shorter prefix cannot. A dollar difference that depends on cached input must be read together with the cached columns (DESIGN.md 9.5)._

### Tokens by arm and turn kind

| arm | turn kind | turns | LLM calls | raw | fresh | $ | raw per turn | fresh per turn | $ per turn | pages fetched | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | first | 10 | 20 | 80,758 | 80,758 | 0.0283 | 8,076 | 8,076 | 0.0028 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | 9 | 18 | 137,011 | 137,011 | 0.0456 | 15,223 | 15,223 | 0.0051 | 9 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn: regular | 4 | 8 | 58,517 | 58,517 | 0.0193 | 14,629 | 14,629 | 0.0048 | 4 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn: verification | 5 | 10 | 78,494 | 78,494 | 0.0263 | 15,699 | 15,699 | 0.0053 | 5 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | 13 | 26 | 102,645 | 102,645 | 0.0352 | 7,896 | 7,896 | 0.0027 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | 2 | 4 | 16,315 | 16,315 | 0.0057 | 8,158 | 8,158 | 0.0029 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | 3 | 6 | 56,385 | 56,385 | 0.0177 | 18,795 | 18,795 | 0.0059 | 6 | wakes.jsonl, tokens-<agent>.jsonl |

_Turn kinds: first (first probe), turn (queue turn, regular or verification; the `turn: regular` / `turn: verification` rows split it by the wake `turn_kind` and sum to the `turn` row), state_change (goal-status change), status_read (control agent), independent. Only turns that reached the model count here (a turn with no model call - superseded, preempted before a call, coalesced, skipped_backlog, lease_expired_waiting - is in the turn outcomes table)._

### Per-turn percentiles

| arm | turn kind | metric | n | p50 | p90 | p95 | max | source |
|---|---|---|---|---|---|---|---|---|
| ab | first | turn s (excl. pacer wait) | 10 | 2.6 | 3.0 | 3.1 | 3.1 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | pacer wait s | 10 | 0.0 | 0.2 | 0.4 | 0.4 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | gate wait s | 10 | 0.0 | 3.5 | 5.3 | 5.3 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | wall s (incl. pacer wait) | 10 | 2.8 | 3.0 | 3.1 | 3.1 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | model call s | 20 | 1.3 | 1.5 | 1.5 | 1.7 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | raw tokens | 10 | 8,161 | 8,161 | 8,162 | 8,162 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | LLM calls | 10 | 2.0 | 2.0 | 2.0 | 2.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | turn s (excl. pacer wait) | 9 | 2.7 | 3.2 | 3.2 | 3.2 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | pacer wait s | 9 | 0.0 | 0.4 | 0.4 | 0.4 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | gate wait s | 9 | 0.0 | 2.9 | 2.9 | 2.9 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | wall s (incl. pacer wait) | 9 | 2.8 | 3.2 | 3.2 | 3.2 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | model call s | 18 | 1.4 | 1.6 | 1.7 | 1.7 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | raw tokens | 9 | 14,695 | 16,750 | 16,750 | 16,750 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | LLM calls | 9 | 2.0 | 2.0 | 2.0 | 2.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | turn s (excl. pacer wait) | 13 | 2.6 | 2.9 | 3.0 | 3.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | pacer wait s | 13 | 1.8 | 4.3 | 4.8 | 4.8 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | gate wait s | 13 | 0.0 | 0.0 | 2.9 | 2.9 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | wall s (incl. pacer wait) | 13 | 3.8 | 6.6 | 7.8 | 7.8 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | model call s | 26 | 1.3 | 1.5 | 1.5 | 1.6 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | raw tokens | 13 | 8,173 | 8,173 | 8,173 | 8,173 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | LLM calls | 13 | 2.0 | 2.0 | 2.0 | 2.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | turn s (excl. pacer wait) | 2 | 2.1 | 2.5 | 2.5 | 2.5 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | pacer wait s | 2 | 0.0 | 0.0 | 0.0 | 0.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | gate wait s | 2 | 0.0 | 0.0 | 0.0 | 0.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | wall s (incl. pacer wait) | 2 | 2.1 | 2.5 | 2.5 | 2.5 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | model call s | 4 | 1.0 | 1.5 | 1.5 | 1.5 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | raw tokens | 2 | 8,153 | 8,162 | 8,162 | 8,162 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | LLM calls | 2 | 2.0 | 2.0 | 2.0 | 2.0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | turn s (excl. pacer wait) | 3 | 2.4 | 2.5 | 2.5 | 2.5 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | pacer wait s | 3 | 0.0 | 0.2 | 0.2 | 0.2 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | gate wait s | 3 | 0.0 | 0.0 | 0.0 | 0.0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | wall s (incl. pacer wait) | 3 | 2.4 | 2.7 | 2.7 | 2.7 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | model call s | 6 | 0.9 | 1.7 | 1.7 | 1.7 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | raw tokens | 3 | 18,795 | 18,795 | 18,795 | 18,795 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | LLM calls | 3 | 2.0 | 2.0 | 2.0 | 2.0 | wakes.jsonl, tokens-<agent>.jsonl |

_Nearest-rank percentiles; n < 20 means p90 and p95 sit at or near the maximum. `turn s (excl. pacer wait)` = wake `wall_ms` minus the turn's `pacer_wait_ms`: the figure to compare with P95_TURN_SECONDS in profile.py (time spent waiting at the shared pacer is not model time and is reported on its own rows). `model call s` is the per-call `duration_ms` of the token rows. `gate wait s` = time a turn waited for its agent's previous turn (one model turn per agent at a time, T-216; `gate_wait_ms`, 0 when the run predates it). Only turns that reached the model are counted._

### Pacing and rate limits

| agent | model calls | calls delayed by the pacer | total pacer wait s | max pacer wait s | 429 responses | cool-downs | total cool-down s | source |
|---|---|---|---|---|---|---|---|---|
| ab-1 | 6 | 0 | 0.0 | 0.0 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-2 | 6 | 5 | 3.5 | 1.3 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-3 | 8 | 2 | 4.8 | 3.7 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-4 | 6 | 4 | 4.7 | 3.3 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-5 | 6 | 2 | 1.0 | 0.5 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-6 | 6 | 5 | 5.6 | 2.9 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-7 | 6 | 3 | 3.9 | 3.5 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-8 | 6 | 6 | 1.8 | 0.7 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-9 | 6 | 2 | 4.3 | 3.9 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ab-10 | 12 | 3 | 0.9 | 0.5 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| ind-1 | 6 | 1 | 0.2 | 0.2 | 0 | 0 | 0 | tokens-<agent>.jsonl |
| all agents | 74 | 33 | 30.9 | 3.9 | 0 | 0 | 0 | tokens-<agent>.jsonl |

_All agents of both arms go through one shared pacer (concurrency cap, spacing between call starts, priority, a global cool-down after a 429); it only decides who waits, never who is served. Waiting is not model time: turn percentiles exclude it. A 429 starts a cool-down for every agent; each row of `rate-limits.jsonl` is one 429._

_run.json pacing: {"adaptive_pacing": {"on_429": "halve (min 1), once per burst", "raise_after_seconds": 60.0, "raise_step": 1, "start_limit": 4}, "held_preempt_lease_seconds": 60.0, "lease_abandon_margin_seconds": 10.0, "max_admission_deferrals": 2, "max_concurrent_llm_calls": 4, "min_llm_call_spacing_ms": 250, "priority_order": [["turn", "independent"], ["first"], ["state_change"], ["status_read"]], "queue_wait_cap_seconds": 120.0, "rate_limit_backoff_seconds": [2.0, 4.0, 8.0], "rate_limit_cooldown_seconds": 5.0, "rate_limit_retries": 3, "stagger_offsets_seconds": {"ab-1": 0.0, "ab-10": 27.0, "ab-2": 3.0, "ab-3": 6.0, "ab-4": 9.0, "ab-5": 12.0, "ab-6": 15.0, "ab-7": 18.0, "ab-8": 21.0, "ab-9": 24.0, "ind-1": 30.0}, "start_stagger_seconds": 30.0, "turn_timeout_counts": "working time only (model + tools + backoffs)", "turns_per_agent": "one at a time (T-216)"}_

### Tokens and dollars per user, as measured and extrapolated to one hour

| basis | raw per run | fresh per run | $ per run | raw per user-hour | fresh per user-hour | $ per user-hour | source |
|---|---|---|---|---|---|---|---|
| independent, per user (mean of 1) | 56,385 | 56,385 | 0.0177 | 422,888 | 422,888 | 0.1330 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard headline, per agent (mean of 9) | 30,421 | 30,421 | 0.0104 | 228,156 | 228,156 | 0.0778 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet total / 10 agents | 33,673 | 33,673 | 0.0115 | 252,547 | 252,547 | 0.0861 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard control ab-10 (status reads included) | 62,942 | 62,942 | 0.0215 | 472,065 | 472,065 | 0.1610 | tokens-<agent>.jsonl, wakes.jsonl |
| model: AgentBoard gated at N=10 (fleet fetch cost / N + per-agent overhead) | 32,264 | 32,264 | 0.0110 | 241,982 | 241,982 | 0.0824 | tokens-<agent>.jsonl, wakes.jsonl |
| model: AgentBoard ungated bound at N=10 (adds the control's status reads) | 48,579 | 48,579 | 0.0167 | 364,345 | 364,345 | 0.1252 | tokens-<agent>.jsonl, wakes.jsonl |

_Extrapolation = per-run value x 7.500 (3600 s / 480 s, run.json run length): a straight-line scaling of one short run, not a measurement of an hour._

_One-time AgentBoard costs (sign-up, goal join) are excluded. N independent users cost N times one independent user (they do not interact)._

### Store changes (ground truth)

| id | product | t0 + s | state after | goal before | goal after | type | source |
|---|---|---|---|---|---|---|---|
| C1 | aurora-kettle | 0.0 | price 6499, stock 12 | not met | met | goal onset | store-changes.jsonl |

_Goal = price <= target and in stock; t0 = the change log `run_start` marker. Only onsets and losses are scored for detection; decoys are scored through false positives._

### Detection per transition and agent

| transition | product | type | agent | arm | detected | latency s (first belief of any source) | latency llm s | latency code s | first belief source | published in that turn | belief at t0 + s | note | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | aurora-kettle | onset | ab-1 | ab | yes | 2.9 | 2.9 | 15.2 | llm | yes | 2.9 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-2 | ab | yes | 390.1 | 393.7 | 390.1 | code | n/a | 390.1 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-3 | ab | yes | 77.8 | 77.8 | 90.1 | llm | yes | 77.8 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-4 | ab | yes | 390.1 | 393.3 | 390.1 | code | n/a | 390.1 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-5 | ab | yes | 302.9 | 302.9 | 315.2 | llm | yes | 302.9 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-6 | ab | yes | 390.2 | 395.8 | 390.2 | code | n/a | 390.2 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-7 | ab | yes | 378.1 | 378.1 | 390.2 | llm | yes | 378.1 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-8 | ab | yes | 390.1 | 393.1 | 390.1 | code | n/a | 390.1 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-9 | ab | yes | 227.8 | 227.8 | 240.1 | llm | yes | 227.8 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-10 | ab | yes | 153.4 | 153.4 | 165.2 | llm | yes | 153.4 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ind-1 | independent | yes | 32.0 | 32.0 | n/a | llm | no | 32.0 | n/a | beliefs.jsonl, store-changes.jsonl |

_Latency = belief time - store change time (same host clock). `missed` = no belief with the new goal truth before the next goal flip (or the end of the run data); `already_correct` = the agent's last belief before the change already equalled the new truth, so nothing was left to detect (counted as neither detected nor missed). `llm` beliefs come from a model turn; `code` beliefs are read by the harness from AgentBoard's status (no model call), so they are reported in their own columns and never pooled (CR-LT-30); the independent agent has llm beliefs only._

### Detection quality per agent

| agent | arm | scored transitions | detected | missed | already correct | latency mean s (any source) | latency min s | latency max s | detected by llm belief | latency mean llm s | detected by code belief | latency mean code s | false positives | false negatives | stale beliefs | correct beliefs | llm beliefs | code beliefs | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | 1 | 1 | 0 | 0 | 2.9 | 2.9 | 2.9 | 1 | 2.9 | 1 | 15.2 | 0 | 0 | 1 | 11 | 4 | 8 | beliefs.jsonl, store-changes.jsonl |
| ab-2 | ab | 1 | 1 | 0 | 0 | 390.1 | 390.1 | 390.1 | 1 | 393.7 | 1 | 390.1 | 0 | 0 | 5 | 8 | 5 | 8 | beliefs.jsonl, store-changes.jsonl |
| ab-3 | ab | 1 | 1 | 0 | 0 | 77.8 | 77.8 | 77.8 | 1 | 77.8 | 1 | 90.1 | 0 | 0 | 4 | 11 | 6 | 9 | beliefs.jsonl, store-changes.jsonl |
| ab-4 | ab | 1 | 1 | 0 | 0 | 390.1 | 390.1 | 390.1 | 1 | 393.3 | 1 | 390.1 | 0 | 0 | 5 | 8 | 5 | 8 | beliefs.jsonl, store-changes.jsonl |
| ab-5 | ab | 1 | 1 | 0 | 0 | 302.9 | 302.9 | 302.9 | 1 | 302.9 | 1 | 315.2 | 0 | 0 | 5 | 8 | 5 | 8 | beliefs.jsonl, store-changes.jsonl |
| ab-6 | ab | 1 | 1 | 0 | 0 | 390.2 | 390.2 | 390.2 | 1 | 395.8 | 1 | 390.2 | 0 | 0 | 5 | 8 | 5 | 8 | beliefs.jsonl, store-changes.jsonl |
| ab-7 | ab | 1 | 1 | 0 | 0 | 378.1 | 378.1 | 378.1 | 1 | 378.1 | 1 | 390.2 | 0 | 0 | 5 | 8 | 5 | 8 | beliefs.jsonl, store-changes.jsonl |
| ab-8 | ab | 1 | 1 | 0 | 0 | 390.1 | 390.1 | 390.1 | 1 | 393.1 | 1 | 390.1 | 0 | 0 | 5 | 8 | 5 | 8 | beliefs.jsonl, store-changes.jsonl |
| ab-9 | ab | 1 | 1 | 0 | 0 | 227.8 | 227.8 | 227.8 | 1 | 227.8 | 1 | 240.1 | 0 | 0 | 5 | 10 | 6 | 9 | beliefs.jsonl, store-changes.jsonl |
| ab-10 | ab | 1 | 1 | 0 | 0 | 153.4 | 153.4 | 153.4 | 1 | 153.4 | 1 | 165.2 | 0 | 0 | 4 | 14 | 10 | 8 | beliefs.jsonl, store-changes.jsonl |
| ind-1 | independent | 1 | 1 | 0 | 0 | 32.0 | 32.0 | 32.0 | 1 | 32.0 | 0 | n/a | 0 | 0 | 0 | 6 | 6 | 0 | beliefs.jsonl, store-changes.jsonl |

_Stale = a belief that still shows the previous truth before the agent has shown the new one (lag, counted in latency, not an error). False positive = goal_met true when the goal was not met and the agent had already shown that (or it never was). Descriptive data, not statistics (a handful of transitions)._

### Detection pooled per arm and belief source

| arm | belief source | agents | agent-transition pairs | detected pairs | transitions detected by at least one agent | latency mean s | latency p50 s | latency max s | false positives | false negatives | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | any | 10 | 10 | 10 | 1 | 270.3 | 302.9 | 390.2 | 0 | 0 | beliefs.jsonl, store-changes.jsonl |
| ab | llm | 10 | 10 | 10 | 1 | 271.9 | 302.9 | 395.8 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |
| ab | code | 10 | 10 | 10 | 1 | 277.6 | 315.2 | 390.2 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |
| independent | any | 1 | 1 | 1 | 1 | 32.0 | 32.0 | 32.0 | 0 | 0 | beliefs.jsonl, store-changes.jsonl |
| independent | llm | 1 | 1 | 1 | 1 | 32.0 | 32.0 | 32.0 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |

_Compare like with like: `llm` rows (a model read the evidence) of both arms; the AgentBoard `code` row is the harness reading AgentBoard's shared status for free, which has no independent counterpart. `any` pools both and mixes the two mechanisms: read it only as the arm's first-detection time._

### Tokens per check, per detected change, per correct detection

| arm | unit | denominator | raw per unit | fresh per unit | $ per unit | source |
|---|---|---|---|---|---|---|
| AgentBoard fleet | per product check (page fetched), tokens of fetching turns | 9 | 15,223 | 15,223 | 0.0051 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per fetching turn | 9 | 15,223 | 15,223 | 0.0051 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per detected change (arm total tokens / transitions detected by any agent) | 1 | 336,729 | 336,729 | 0.1148 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per correct detection (arm total tokens / agent-transition pairs detected) | 10 | 33,673 | 33,673 | 0.0115 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per product check (page fetched), tokens of fetching turns | 6 | 9,398 | 9,398 | 0.0030 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per fetching turn | 3 | 18,795 | 18,795 | 0.0059 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per detected change (arm total tokens / transitions detected by any agent) | 1 | 56,385 | 56,385 | 0.0177 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per correct detection (arm total tokens / agent-transition pairs detected) | 1 | 56,385 | 56,385 | 0.0177 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |

_A correct detection is an agent-transition pair detected within its window (false positives are reported separately in the detection tables). The AgentBoard fleet shares fetches: its per-check cost is a fleet cost, its per-detection cost is spread over up to N agents._

### Change to first matching claim to corroboration

| transition | product | type | t0 + s | change to claim s | publisher | consensus state | claim to corroboration s | change to corroboration s | verification | source |
|---|---|---|---|---|---|---|---|---|---|---|
| C1 | aurora-kettle | onset | 0.0 | 2.9 | ab-1 | corroborated | 375.2 | 378.1 | corroborated | status-history-aurora-kettle.json, store-changes.jsonl |

_The first status claim created after the change whose price and stock match the new goal truth. A loss opens no verification round, so it has no corroboration time._

### Status claims in the store history

| product | claim | created t0 + s | publisher | price_minor | in_stock | verification | consensus state | validators | required | agree | created to decided s | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| aurora-kettle | 60d08e02 | 2.9 | ab-1 | 6499 | yes | corroborated | corroborated | 9 | 5 | 5 | 375.2 | status-history-aurora-kettle.json |
| aurora-kettle | 39d77884 | 77.8 | ab-3 | 6499 | yes | corroborated | corroborated | 9 | 5 | 4 | 300.3 | status-history-aurora-kettle.json |
| aurora-kettle | 9592f455 | 153.4 | ab-10 | 6499 | yes | corroborated | corroborated | 9 | 5 | 3 | 224.7 | status-history-aurora-kettle.json |
| aurora-kettle | 8e535d46 | 227.7 | ab-9 | 6499 | yes | corroborated | corroborated | 9 | 5 | 2 | 150.3 | status-history-aurora-kettle.json |
| aurora-kettle | 8fde964d | 302.9 | ab-5 | 6499 | yes | corroborated | corroborated | 9 | 5 | 1 | 75.2 | status-history-aurora-kettle.json |
| aurora-kettle | a4a13050 | 378.1 | ab-7 | 6499 | yes | corroborated | corroborated | 0 | 0 | 0 | 0.0 | status-history-aurora-kettle.json |
| nimbus-lamp | 4b875f1b | 5.3 | ab-1 | 5999 | yes | unverified | no_validators | 0 | 0 | 0 | n/a | status-history-nimbus-lamp.json |
| nimbus-lamp | ee77bd75 | 197.9 | ab-3 | 5999 | yes | unverified | no_validators | 0 | 0 | 0 | n/a | status-history-nimbus-lamp.json |
| nimbus-lamp | 05d3cdd0 | 393.1 | ab-10 | 5999 | yes | unverified | no_validators | 0 | 0 | 0 | n/a | status-history-nimbus-lamp.json |

### Queue samples (server-side rotation evidence)

| product | samples | span s | assignments seen | regular | verification | assignments with no publish by the assignee before expiry | source |
|---|---|---|---|---|---|---|---|
| aurora-kettle | 48 | 470.0 | 6 | 1 | 5 | 0 | queue-samples.jsonl, status-history-aurora-kettle.json |
| nimbus-lamp | 48 | 470.0 | 3 | 3 | 0 | 0 | queue-samples.jsonl, status-history-nimbus-lamp.json |

_An assignment is a distinct (assignee, lease_expires_at) in the 10 s samples. The last column is a candidate lease-miss count: the lease expiry fell inside the samples and the status history holds no claim by that agent in the lease window. It assumes a verification turn's publish also appears in the history; confirm any non-zero value against `/v1/me` below and the harness violations._

### Samples with the agent as assignee

| agent | agent id (8) | samples as assignee | source |
|---|---|---|---|
| ab-1 | 16d9144a | 2 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-2 | f964cd30 | 0 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-3 | 5c43bc79 | 2 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-4 | 4ec4c32a | 0 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-5 | 6a29e40a | 2 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-6 | 626b44aa | 0 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-7 | 21502675 | 1 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-8 | 1d10614d | 0 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-9 | d3caa2fd | 1 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-10 | ee5fcce2 | 4 | queue-samples.jsonl, whoami-<agent>-end.json |

### AgentBoard view of each agent at the end (/v1/me)

| agent | memberships | consecutive misses (sum) | consecutive misses (max) | memberships quarantined at end | publish count (sum) | source |
|---|---|---|---|---|---|---|
| ab-1 | 2 | 0 | 0 | 0 | 2 | whoami-ab-1-end.json |
| ab-2 | 2 | 0 | 0 | 0 | 0 | whoami-ab-2-end.json |
| ab-3 | 2 | 0 | 0 | 0 | 2 | whoami-ab-3-end.json |
| ab-4 | 2 | 0 | 0 | 0 | 0 | whoami-ab-4-end.json |
| ab-5 | 2 | 0 | 0 | 0 | 1 | whoami-ab-5-end.json |
| ab-6 | 2 | 0 | 0 | 0 | 0 | whoami-ab-6-end.json |
| ab-7 | 2 | 0 | 0 | 0 | 1 | whoami-ab-7-end.json |
| ab-8 | 2 | 0 | 0 | 0 | 0 | whoami-ab-8-end.json |
| ab-9 | 2 | 0 | 0 | 0 | 1 | whoami-ab-9-end.json |
| ab-10 | 2 | 0 | 0 | 0 | 2 | whoami-ab-10-end.json |

_`consecutive_misses` resets on a successful publish, so zero at the end does not rule out an earlier miss; use the queue samples and the harness log for that._

### Turn outcomes, skipped wakes and violations

| agent | turn outcomes | skipped wakes | pages fetched | violations | source |
|---|---|---|---|---|---|
| ab-1 | ok=3 | 0 | 2 | none | violations.jsonl, wakes.jsonl |
| ab-2 | coalesced=1, ok=3 | 0 | 0 | none | violations.jsonl, wakes.jsonl |
| ab-3 | coalesced=1, ok=4 | 0 | 2 | none | violations.jsonl, wakes.jsonl |
| ab-4 | coalesced=1, ok=3 | 0 | 0 | none | violations.jsonl, wakes.jsonl |
| ab-5 | coalesced=1, ok=3 | 0 | 1 | none | violations.jsonl, wakes.jsonl |
| ab-6 | coalesced=1, ok=3 | 0 | 0 | none | violations.jsonl, wakes.jsonl |
| ab-7 | coalesced=1, ok=3 | 0 | 1 | none | violations.jsonl, wakes.jsonl |
| ab-8 | coalesced=1, ok=3 | 0 | 0 | none | violations.jsonl, wakes.jsonl |
| ab-9 | coalesced=1, ok=3 | 0 | 1 | none | violations.jsonl, wakes.jsonl |
| ab-10 | coalesced=1, ok=6 | 0 | 2 | none | violations.jsonl, wakes.jsonl |
| ind-1 | ok=3 | 0 | 6 | none | violations.jsonl, wakes.jsonl |

_A turn ended by timeout or error loses its in-flight usage unless the harness charged an estimate, so such rows can under-count._

### Harness events

| agent | turns ok | turns lost to transient errors | transient API errors retried | timeouts | fatal API errors | other turn outcomes | turns re-run (retry) | tool-call errors | blocked tool calls | flag_status calls | published free text | arm_damaged records | belief mismatches | MCP results truncated | tool calls cut by a max_tokens stop | finish reasons other than STOP | API attempts beyond the first | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | 3 | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-2 | 3 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-3 | 4 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-4 | 3 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-5 | 3 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-6 | 3 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-7 | 3 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-8 | 3 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-9 | 3 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-10 | 6 | 0 | 0 | 0 | 0 | coalesced=1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ind-1 | 3 | 0 | 0 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |

_Counted from what the run folder holds, with the harness's own names: wake outcomes (`error`, `transient`, `timeout`, `fatal`, ...) and fields (`transient_errors`, `fatal_errors`, `retry`, `truncated_tool_calls` = tool calls cut by a max_tokens stop); violation types `blocked_tool_call`, `flag_status_call`, `published_free_text`, `arm_damaged`, `belief_mismatch` (an accepted report that contradicts what the agent observed; it does not change detection scoring); tool-call rows flagged `blocked` or `truncated` (a truncated MCP result, `original_chars` on the row). Zeros may mean the harness does not record that event in this run. Fatal API errors (400/401/403/404) stop the run; 429, 529 and 5xx and connection errors are transient and retried. Finish reasons (MAX_TOKENS, SAFETY, MALFORMED_FUNCTION_CALL, ...) and `attempt` come from the token rows._

### Break-even group size N* (model parameters measured in this run)

| metric | independent per user (I) | AgentBoard fleet fetch cost (T) | per-agent overhead (O) | cost per idle status read (R) | status reads per control agent (W) | N* gated | N gated (continuous) | N* ungated | N ungated (continuous) | regular fetch cost (T_regular) | verification fetch cost (T_verification) | agrees per round at this N (q) | N* gated, consensus-scaled | N* ungated, consensus-scaled | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| raw | 56,385 | 137,011 | 18,563 | 8,158 | 2.0 | 4 | 3.6 | 7 | 6.4 | 58,517 | 78,494 | 5 | 3 | 5 | tokens-<agent>.jsonl, wakes.jsonl |
| fresh | 56,385 | 137,011 | 18,563 | 8,158 | 2.0 | 4 | 3.6 | 7 | 6.4 | 58,517 | 78,494 | 5 | 3 | 5 | tokens-<agent>.jsonl, wakes.jsonl |
| $ | 0.0177 | 0.0456 | 0.0064 | 0.0029 | 2.0 | 5 | 4.0 | 9 | 8.1 | 0.0193 | 0.0263 | 5 | 3 | 8 | tokens-<agent>.jsonl, wakes.jsonl |

_Model: AgentBoard cost per user = T / N + O [+ R x W when ungated]; independent cost per user = I. N* = smallest N with the AgentBoard cost at or below I; `n/a` = O alone is already at least I (no N breaks even) or a parameter is missing from the run. T = all `turn`-kind turns of the fleet (fixed by the number of checks, not by N); O = mean of the first and state_change turns of the headline agents; R and W from the control agent. Iso-cadence (180 s): the saving is the 1/N sharing of fetches only; N = 1 cannot win. Consensus-scaled columns: T is split into regular and verification turns (`T_regular`, `T_verification`) and T(N) = T_regular + T_verification x q(N) / q(run), q(N) = agrees a round needs at N agents (K = 10 validator seats, majority and the minimum of 2); N* is the first N in 1..50 where the scaled cost is at or below I. It assumes every validator agrees and every member's goal is met; `n/a` when the run had no verification turns, no consensus round at its N, or no N up to 50 gets there._

### Page-weight sensitivity (same model, page re-priced)

| page tokens f | basis | raw independent per user-hour | raw AgentBoard gated per user-hour | raw AgentBoard ungated per user-hour | N* gated (raw) | N* ungated (raw) | fresh independent per user-hour | fresh AgentBoard gated per user-hour | fresh AgentBoard ungated per user-hour | N* gated (fresh) | N* ungated (fresh) | $ independent per user-hour | $ AgentBoard gated per user-hour | $ AgentBoard ungated per user-hour | N* gated ($) | N* ungated ($) | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2000 | sensitivity | 133,942 | 198,641 | 321,003 | n/a | n/a | 133,942 | 198,641 | 321,003 | n/a | n/a | 0.0463 | 0.0694 | 0.1122 | n/a | n/a | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 8421 | measured | 422,888 | 241,982 | 364,345 | 4 | 7 | 422,888 | 241,982 | 364,345 | 4 | 7 | 0.1330 | 0.0824 | 0.1252 | 5 | 9 | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 10,000 | sensitivity | 493,942 | 252,641 | 375,003 | 4 | 5 | 493,942 | 252,641 | 375,003 | 4 | 5 | 0.1543 | 0.0856 | 0.1284 | 4 | 6 | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 30,000 | sensitivity | 1,393,942 | 387,641 | 510,003 | 2 | 3 | 1,393,942 | 387,641 | 510,003 | 2 | 3 | 0.4243 | 0.1261 | 0.1689 | 3 | 3 | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |

_Measured page weight: 8421 tokens per page (median of 12 fetching turns; usage growth inside fetching turns / pages fetched, an upper-bound estimate). Cross-check: tool-calls.jsonl has 15 fetch_store_page results, mean 41381 characters (about 10345 tokens at 4 chars per token, an estimate)._

_Each fetching turn is re-priced assuming the page is exposed in every later round of that turn (rounds - 1 times): once as uncached input, then as cached reads (assumed: caching is implicit and not guaranteed); dollars use those prices. N = the number of AgentBoard agents in the run (shown per user-hour)._

### Input files

| file | lines | bytes | sha256 (first 16) | source |
|---|---|---|---|---|
| beliefs.jsonl | 144 | 47,236 | 4f02664f52b67633 | beliefs.jsonl |
| preflight.json | 89 | 1577 | 90f136ae14d26e07 | preflight.json |
| queue-samples.jsonl | 96 | 16,499 | cbb3630a841fe806 | queue-samples.jsonl |
| run.json | 177 | 4214 | b1fe48e29e51603a | run.json |
| status-history-aurora-kettle.json | 301 | 9099 | 9a0ace9f942d9ac4 | status-history-aurora-kettle.json |
| status-history-nimbus-lamp.json | 154 | 4301 | a54a05835e59c0e1 | status-history-nimbus-lamp.json |
| store-changes.jsonl | 6 | 752 | 3cb7d7c9870e8f23 | store-changes.jsonl |
| summary.md | 110 | 7258 | f08bf5b59df6da8f | summary.md |
| tokens-ab-1.jsonl | 6 | 3739 | f4c6b3f8f52045e1 | tokens-ab-1.jsonl |
| tokens-ab-10.jsonl | 12 | 7495 | 95a10df04831269b | tokens-ab-10.jsonl |
| tokens-ab-2.jsonl | 6 | 3758 | 302a40158448d829 | tokens-ab-2.jsonl |
| tokens-ab-3.jsonl | 8 | 4994 | 82cd7d60d69895fb | tokens-ab-3.jsonl |
| tokens-ab-4.jsonl | 6 | 3756 | 87d7fbc9e0cf14d4 | tokens-ab-4.jsonl |
| tokens-ab-5.jsonl | 6 | 3739 | 2359e1b9c3a1831f | tokens-ab-5.jsonl |
| tokens-ab-6.jsonl | 6 | 3760 | a0f2106bd980c959 | tokens-ab-6.jsonl |
| tokens-ab-7.jsonl | 6 | 3743 | a37f40927eea29ae | tokens-ab-7.jsonl |
| tokens-ab-8.jsonl | 6 | 3758 | b1dea68f95935cc1 | tokens-ab-8.jsonl |
| tokens-ab-9.jsonl | 6 | 3741 | cb44c5796013925f | tokens-ab-9.jsonl |
| tokens-ind-1.jsonl | 6 | 3791 | 5e317b552d06a4cd | tokens-ind-1.jsonl |
| tool-calls.jsonl | 137 | 36,503 | 6130d7d61e94d613 | tool-calls.jsonl |
| wakes.jsonl | 46 | 30,644 | 7f12b3a4186147d5 | wakes.jsonl |
| whoami-ab-1-end.json | 126 | 3941 | eab7896d3e2c61d2 | whoami-ab-1-end.json |
| whoami-ab-10-end.json | 126 | 3947 | f25dc1dbd35f4849 | whoami-ab-10-end.json |
| whoami-ab-2-end.json | 126 | 3941 | 3cc945ac36a82705 | whoami-ab-2-end.json |
| whoami-ab-3-end.json | 126 | 3941 | 210faeeeb577cca7 | whoami-ab-3-end.json |
| whoami-ab-4-end.json | 126 | 3941 | 32e203e2f62f0d79 | whoami-ab-4-end.json |
| whoami-ab-5-end.json | 126 | 3941 | 717fe19d793b7e23 | whoami-ab-5-end.json |
| whoami-ab-6-end.json | 126 | 3941 | fd0fdd67bc8eda72 | whoami-ab-6-end.json |
| whoami-ab-7-end.json | 126 | 3941 | c7aca3709ff4a8f3 | whoami-ab-7-end.json |
| whoami-ab-8-end.json | 126 | 3941 | bd0259dba7390a21 | whoami-ab-8-end.json |
| whoami-ab-9-end.json | 126 | 3941 | 659d43eba778f7e2 | whoami-ab-9-end.json |

_Everything above is computed from these files only._

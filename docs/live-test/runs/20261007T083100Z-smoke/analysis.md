# Live-test analysis: run bc423bb6e4af

Numbers only (DESIGN.md D-4): this report sets no thresholds and draws no conclusion. Every table row ends in the raw file(s) its numbers come from; no number comes from anywhere else.

## Tables

### Run

| item | value | source |
|---|---|---|
| run id | bc423bb6e4af | run.json |
| mode | REAL | run.json, tokens-<agent>.jsonl |
| provider | google | run.json |
| model | gemini-3.5-flash-lite | run.json |
| thinking level | low | run.json |
| max output tokens | 16,000 | run.json |
| SDK version | 2.26.0 | run.json |
| t0 (store run_start) | 2026-10-07T08:36:34.889107+00:00 | store-changes.jsonl |
| git commit | 364b4877ed971c08269e7f648f2073751da3a3f8 | run.json |
| cadences | {"ab_probe_seconds": 15.0, "ind_wake_seconds": 180.0, "run_seconds": 300.0, "sample_seconds": 10.0, "status_read_seconds": 180.0, "turn_timeout_seconds": 100.0} | run.json |
| caps | {"global_usd": 0.5, "per_agent_usd": 0.25} | run.json |
| planned run length (s) | 300.0 | run.json |
| observed span (s) | 270.1 | wakes.jsonl, tokens-<agent>.jsonl, beliefs.jsonl |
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
| ab-1 | ab | agentboard headline | 5 | 17 | 160,672 | 96,074 | 64,598 | 801 | 386 | 161,859 | 97,261 | 0.0337 | 0 | tokens-<agent>.jsonl |
| ab-2 | ab | agentboard headline | 5 | 12 | 119,518 | 50,746 | 68,772 | 542 | 0 | 120,060 | 51,288 | 0.0186 | 0 | tokens-<agent>.jsonl |
| ab-3 | ab | agentboard headline | 4 | 7 | 79,294 | 34,759 | 44,535 | 461 | 837 | 80,592 | 36,057 | 0.0150 | 0 | tokens-<agent>.jsonl |
| ab-4 | ab | agentboard control (status reads) | 5 | 13 | 139,950 | 54,958 | 84,992 | 670 | 0 | 140,620 | 55,628 | 0.0207 | 0 | tokens-<agent>.jsonl |
| ind-1 | independent | independent | 2 | 5 | 54,361 | 42,129 | 12,232 | 248 | 0 | 54,609 | 42,377 | 0.0136 | 0 | tokens-<agent>.jsonl |

_$ at list prices (analyze.py PRICES, 2026-10-07)._

### Tokens by arm

| group | agents | turns | LLM calls | prompt total | input (uncached) | cached input | output | thinking | raw | fresh | $ | cached share of prompt | usage mismatches | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AgentBoard headline (ab-1, ab-2, ab-3) | 3 | 14 | 36 | 359,484 | 181,579 | 177,905 | 1804 | 1223 | 362,511 | 184,606 | 0.0674 | 0.5 | 0 | tokens-<agent>.jsonl |
| AgentBoard control (ab-4) | 1 | 5 | 13 | 139,950 | 54,958 | 84,992 | 670 | 0 | 140,620 | 55,628 | 0.0207 | 0.6 | 0 | tokens-<agent>.jsonl |
| AgentBoard fleet (all AgentBoard agents) | 4 | 19 | 49 | 499,434 | 236,537 | 262,897 | 2474 | 1223 | 503,131 | 240,234 | 0.0881 | 0.5 | 0 | tokens-<agent>.jsonl |
| Independent (ind-1) | 1 | 2 | 5 | 54,361 | 42,129 | 12,232 | 248 | 0 | 54,609 | 42,377 | 0.0136 | 0.2 | 0 | tokens-<agent>.jsonl |

_Compare sums, not single agents. Implicit caching is not controlled (documented minimum 4,096 tokens, hits not guaranteed): the AgentBoard agents share a ~6k-token prefix and can hit, the independent agent's ~1.4k-token prefix cannot. A dollar difference that depends on cached input must be read together with the cached columns (DESIGN.md 9.5)._

### Tokens by arm and turn kind

| arm | turn kind | turns | LLM calls | raw | fresh | $ | raw per turn | fresh per turn | $ per turn | pages fetched | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | first | 4 | 14 | 106,967 | 58,632 | 0.0212 | 26,742 | 14,658 | 0.0053 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | 5 | 21 | 284,084 | 129,961 | 0.0474 | 56,817 | 25,992 | 0.0095 | 5 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | 9 | 11 | 88,347 | 39,993 | 0.0152 | 9,816 | 4,444 | 0.0017 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | 1 | 3 | 23,733 | 11,648 | 0.0043 | 23,733 | 11,648 | 0.0043 | 0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | 2 | 5 | 54,609 | 42,377 | 0.0136 | 27,304 | 21,188 | 0.0068 | 4 | wakes.jsonl, tokens-<agent>.jsonl |

_Turn kinds: first (first probe), turn (queue turn, regular or verification), state_change (goal-status change), status_read (ab-4 control), independent._

### Per-turn percentiles

| arm | turn kind | metric | n | p50 | p90 | p95 | max | source |
|---|---|---|---|---|---|---|---|---|
| ab | first | wall s | 4 | 8.5 | 8.7 | 8.7 | 8.7 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | raw tokens | 4 | 23,841 | 31,178 | 31,178 | 31,178 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | first | LLM calls | 4 | 3.0 | 4.0 | 4.0 | 4.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | wall s | 5 | 7.3 | 8.9 | 8.9 | 8.9 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | raw tokens | 5 | 56,751 | 86,798 | 86,798 | 86,798 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | turn | LLM calls | 5 | 4.0 | 6.0 | 6.0 | 6.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | wall s | 9 | 4.6 | 7.0 | 7.0 | 7.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | raw tokens | 9 | 0.0 | 45,309 | 45,309 | 45,309 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | state_change | LLM calls | 9 | 0.0 | 5.0 | 5.0 | 5.0 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | wall s | 1 | 3.6 | 3.6 | 3.6 | 3.6 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | raw tokens | 1 | 23,733 | 23,733 | 23,733 | 23,733 | wakes.jsonl, tokens-<agent>.jsonl |
| ab | status_read | LLM calls | 1 | 3.0 | 3.0 | 3.0 | 3.0 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | wall s | 2 | 3.1 | 8.5 | 8.5 | 8.5 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | raw tokens | 2 | 18,441 | 36,168 | 36,168 | 36,168 | wakes.jsonl, tokens-<agent>.jsonl |
| independent | independent | LLM calls | 2 | 2.0 | 3.0 | 3.0 | 3.0 | wakes.jsonl, tokens-<agent>.jsonl |

_Nearest-rank percentiles; n < 20 means p90 and p95 sit at or near the maximum. Wall time is the wake `wall_ms` (compare with P95_TURN_SECONDS in profile.py)._

### Tokens and dollars per user, as measured and extrapolated to one hour

| basis | raw per run | fresh per run | $ per run | raw per user-hour | fresh per user-hour | $ per user-hour | source |
|---|---|---|---|---|---|---|---|
| independent, per user (mean of 1) | 54,609 | 42,377 | 0.0136 | 655,308 | 508,524 | 0.1635 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard headline, per agent (mean of 3) | 120,837 | 61,535 | 0.0225 | 1,450,044 | 738,424 | 0.2695 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet total / 4 agents | 125,783 | 60,058 | 0.0220 | 1,509,393 | 720,702 | 0.2643 | tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard control ab-4 (status reads included) | 140,620 | 55,628 | 0.0207 | 1,687,440 | 667,536 | 0.2485 | tokens-<agent>.jsonl, wakes.jsonl |
| model: AgentBoard gated at N=4 (fleet fetch cost / N + per-agent overhead) | 126,096 | 60,705 | 0.0223 | 1,513,152 | 728,463 | 0.2678 | tokens-<agent>.jsonl, wakes.jsonl |
| model: AgentBoard ungated bound at N=4 (adds the control's status reads) | 149,829 | 72,353 | 0.0266 | 1,797,948 | 868,239 | 0.3190 | tokens-<agent>.jsonl, wakes.jsonl |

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
| C1 | aurora-kettle | onset | ab-1 | ab | yes | 3.9 | 3.9 | 15.0 | llm | yes | 3.9 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-2 | ab | yes | 165.0 | 167.7 | 165.0 | code | n/a | 165.0 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-3 | ab | yes | 80.7 | 80.7 | 90.1 | llm | yes | 80.7 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ab-4 | ab | yes | 155.6 | 155.6 | 165.0 | llm | yes | 155.6 | n/a | beliefs.jsonl, store-changes.jsonl |
| C1 | aurora-kettle | onset | ind-1 | independent | yes | 3.7 | 3.7 | n/a | llm | no | 3.7 | n/a | beliefs.jsonl, store-changes.jsonl |

_Latency = belief time - store change time (same host clock). `missed` = no belief with the new goal truth before the next goal flip (or the end of the run data); `already_correct` = the agent's last belief before the change already equalled the new truth, so nothing was left to detect (counted as neither detected nor missed). `llm` beliefs come from a model turn; `code` beliefs are read by the harness from AgentBoard's status (no model call), so they are reported in their own columns and never pooled (CR-LT-30); the independent agent has llm beliefs only._

### Detection quality per agent

| agent | arm | scored transitions | detected | missed | already correct | latency mean s (any source) | latency min s | latency max s | detected by llm belief | latency mean llm s | detected by code belief | latency mean code s | false positives | false negatives | stale beliefs | correct beliefs | llm beliefs | code beliefs | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | 1 | 1 | 0 | 0 | 3.9 | 3.9 | 3.9 | 1 | 3.9 | 1 | 15.0 | 0 | 2 | 1 | 9 | 5 | 7 | beliefs.jsonl, store-changes.jsonl |
| ab-2 | ab | 1 | 1 | 0 | 0 | 165.0 | 165.0 | 165.0 | 1 | 167.7 | 1 | 165.0 | 0 | 1 | 3 | 7 | 5 | 6 | beliefs.jsonl, store-changes.jsonl |
| ab-3 | ab | 1 | 1 | 0 | 0 | 80.7 | 80.7 | 80.7 | 1 | 80.7 | 1 | 90.1 | 0 | 0 | 3 | 8 | 4 | 7 | beliefs.jsonl, store-changes.jsonl |
| ab-4 | ab | 1 | 1 | 0 | 0 | 155.6 | 155.6 | 155.6 | 1 | 155.6 | 1 | 165.0 | 0 | 0 | 3 | 8 | 5 | 6 | beliefs.jsonl, store-changes.jsonl |
| ind-1 | independent | 1 | 1 | 0 | 0 | 3.7 | 3.7 | 3.7 | 1 | 3.7 | 0 | n/a | 0 | 0 | 0 | 4 | 4 | 0 | beliefs.jsonl, store-changes.jsonl |

_Stale = a belief that still shows the previous truth before the agent has shown the new one (lag, counted in latency, not an error). False positive = goal_met true when the goal was not met and the agent had already shown that (or it never was). Descriptive data, not statistics (a handful of transitions)._

### Detection pooled per arm and belief source

| arm | belief source | agents | agent-transition pairs | detected pairs | transitions detected by at least one agent | latency mean s | latency p50 s | latency max s | false positives | false negatives | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | any | 4 | 4 | 4 | 1 | 101.3 | 80.7 | 165.0 | 0 | 3 | beliefs.jsonl, store-changes.jsonl |
| ab | llm | 4 | 4 | 4 | 1 | 102.0 | 80.7 | 167.7 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |
| ab | code | 4 | 4 | 4 | 1 | 108.8 | 90.1 | 165.0 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |
| independent | any | 1 | 1 | 1 | 1 | 3.7 | 3.7 | 3.7 | 0 | 0 | beliefs.jsonl, store-changes.jsonl |
| independent | llm | 1 | 1 | 1 | 1 | 3.7 | 3.7 | 3.7 | n/a | n/a | beliefs.jsonl, store-changes.jsonl |

_Compare like with like: `llm` rows (a model read the evidence) of both arms; the AgentBoard `code` row is the harness reading AgentBoard's shared status for free, which has no independent counterpart. `any` pools both and mixes the two mechanisms: read it only as the arm's first-detection time._

### Tokens per check, per detected change, per correct detection

| arm | unit | denominator | raw per unit | fresh per unit | $ per unit | source |
|---|---|---|---|---|---|---|
| AgentBoard fleet | per product check (page fetched), tokens of fetching turns | 5 | 56,817 | 25,992 | 0.0095 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per fetching turn | 5 | 56,817 | 25,992 | 0.0095 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per detected change (arm total tokens / transitions detected by any agent) | 1 | 503,131 | 240,234 | 0.0881 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| AgentBoard fleet | per correct detection (arm total tokens / agent-transition pairs detected) | 4 | 125,783 | 60,058 | 0.0220 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per product check (page fetched), tokens of fetching turns | 4 | 13,652 | 10,594 | 0.0034 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per fetching turn | 2 | 27,304 | 21,188 | 0.0068 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per detected change (arm total tokens / transitions detected by any agent) | 1 | 54,609 | 42,377 | 0.0136 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |
| independent | per correct detection (arm total tokens / agent-transition pairs detected) | 1 | 54,609 | 42,377 | 0.0136 | beliefs.jsonl, store-changes.jsonl, tokens-<agent>.jsonl, wakes.jsonl |

_A correct detection is an agent-transition pair detected within its window (false positives are reported separately in the detection tables). The AgentBoard fleet shares fetches: its per-check cost is a fleet cost, its per-detection cost is spread over up to N agents._

### Change to first matching claim to corroboration

| transition | product | type | t0 + s | change to claim s | publisher | consensus state | claim to corroboration s | change to corroboration s | verification | source |
|---|---|---|---|---|---|---|---|---|---|---|
| C1 | aurora-kettle | onset | 0.0 | 2.6 | ab-1 | corroborated | 150.3 | 152.9 | corroborated | status-history-aurora-kettle.json, store-changes.jsonl |

_The first status claim created after the change whose price and stock match the new goal truth. A loss opens no verification round, so it has no corroboration time._

### Status claims in the store history

| product | claim | created t0 + s | publisher | price_minor | in_stock | verification | consensus state | validators | agree | created to decided s | source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| aurora-kettle | 8f776b50 | 2.6 | ab-1 | 6499 | yes | corroborated | corroborated | 3 | 2 | 150.3 | status-history-aurora-kettle.json |
| aurora-kettle | e716a4cc | 78.6 | ab-3 | 6499 | yes | corroborated | corroborated | 3 | 1 | 74.3 | status-history-aurora-kettle.json |
| aurora-kettle | 1b3524c9 | 152.9 | ab-4 | 6499 | yes | corroborated | corroborated | 0 | 0 | 0.0 | status-history-aurora-kettle.json |
| nimbus-lamp | cbfdc244 | 3.2 | ab-1 | 5999 | yes | unverified | no_validators | 0 | 0 | n/a | status-history-nimbus-lamp.json |
| nimbus-lamp | 38555c68 | 197.7 | ab-2 | 5999 | yes | unverified | no_validators | 0 | 0 | n/a | status-history-nimbus-lamp.json |

### Queue samples (server-side rotation evidence)

| product | samples | span s | assignments seen | regular | verification | assignments with no publish by the assignee before expiry | source |
|---|---|---|---|---|---|---|---|
| aurora-kettle | 30 | 290.0 | 3 | 1 | 2 | 0 | queue-samples.jsonl, status-history-aurora-kettle.json |
| nimbus-lamp | 30 | 290.0 | 2 | 2 | 0 | 0 | queue-samples.jsonl, status-history-nimbus-lamp.json |

_An assignment is a distinct (assignee, lease_expires_at) in the 10 s samples. The last column is a candidate lease-miss count: the lease expiry fell inside the samples and the status history holds no claim by that agent in the lease window. It assumes a verification turn's publish also appears in the history; confirm any non-zero value against `/v1/me` below and the harness violations._

### Samples with the agent as assignee

| agent | agent id (8) | samples as assignee | source |
|---|---|---|---|
| ab-1 | 6bc8f400 | 2 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-2 | 4bd2249f | 1 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-3 | 1e0890d5 | 1 | queue-samples.jsonl, whoami-<agent>-end.json |
| ab-4 | 0b96ba96 | 2 | queue-samples.jsonl, whoami-<agent>-end.json |

### AgentBoard view of each agent at the end (/v1/me)

| agent | memberships | consecutive misses (sum) | consecutive misses (max) | memberships quarantined at end | publish count (sum) | source |
|---|---|---|---|---|---|---|
| ab-1 | 2 | 0 | 0 | 0 | 2 | whoami-ab-1-end.json |
| ab-2 | 2 | 0 | 0 | 0 | 1 | whoami-ab-2-end.json |
| ab-3 | 2 | 0 | 0 | 0 | 1 | whoami-ab-3-end.json |
| ab-4 | 2 | 0 | 0 | 0 | 1 | whoami-ab-4-end.json |

_`consecutive_misses` resets on a successful publish, so zero at the end does not rule out an earlier miss; use the queue samples and the harness log for that._

### Turn outcomes, skipped wakes and violations

| agent | turn outcomes | skipped wakes | pages fetched | violations | source |
|---|---|---|---|---|---|
| ab-1 | ok=2, transient=3 | 0 | 2 | none | violations.jsonl, wakes.jsonl |
| ab-2 | ok=3, transient=2 | 0 | 1 | none | violations.jsonl, wakes.jsonl |
| ab-3 | ok=1, transient=3 | 0 | 1 | none | violations.jsonl, wakes.jsonl |
| ab-4 | ok=2, transient=3 | 0 | 1 | published_free_text=1 | violations.jsonl, wakes.jsonl |
| ind-1 | ok=1, transient=1 | 0 | 4 | none | violations.jsonl, wakes.jsonl |

_A turn ended by timeout or error loses its in-flight usage unless the harness charged an estimate, so such rows can under-count._

### Harness events

| agent | turns ok | turns lost to transient errors | transient API errors retried | timeouts | fatal API errors | other turn outcomes | turns re-run (retry) | tool-call errors | blocked tool calls | flag_status calls | published free text | arm_damaged records | MCP results truncated | tool calls cut by a max_tokens stop | finish reasons other than STOP | API attempts beyond the first | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | 2 | 3 | 6 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-2 | 3 | 2 | 4 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-3 | 1 | 3 | 6 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ab-4 | 2 | 3 | 6 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |
| ind-1 | 1 | 1 | 2 | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 0 | tokens-<agent>.jsonl, tool-calls.jsonl, violations.jsonl, wakes.jsonl |

_Counted from what the run folder holds, with the harness's own names: wake outcomes (`error`, `transient`, `timeout`, `fatal`, ...) and fields (`transient_errors`, `fatal_errors`, `retry`, `truncated_tool_calls` = tool calls cut by a max_tokens stop); violation types `blocked_tool_call`, `flag_status_call`, `published_free_text`, `arm_damaged`; tool-call rows flagged `blocked` or `truncated` (a truncated MCP result, `original_chars` on the row). Zeros may mean the harness does not record that event in this run. Fatal API errors (400/401/403/404) stop the run; 429, 529 and 5xx and connection errors are transient and retried. Finish reasons (MAX_TOKENS, SAFETY, MALFORMED_FUNCTION_CALL, ...) and `attempt` come from the token rows._

### Break-even group size N* (model parameters measured in this run)

| metric | independent per user (I) | AgentBoard fleet fetch cost (T) | per-agent overhead (O) | cost per idle status read (R) | status reads per control agent (W) | N* gated | N gated (continuous) | N* ungated | N ungated (continuous) | source |
|---|---|---|---|---|---|---|---|---|---|---|
| raw | 54,609 | 284,084 | 55,075 | 23,733 | 1.0 | n/a | n/a | n/a | n/a | tokens-<agent>.jsonl, wakes.jsonl |
| fresh | 42,377 | 129,961 | 28,215 | 11,648 | 1.0 | 10 | 9.2 | 52 | 51.7 | tokens-<agent>.jsonl, wakes.jsonl |
| $ | 0.0136 | 0.0474 | 0.0105 | 0.0043 | 1.0 | 16 | 15.0 | n/a | n/a | tokens-<agent>.jsonl, wakes.jsonl |

_Model: AgentBoard cost per user = T / N + O [+ R x W when ungated]; independent cost per user = I. N* = smallest N with the AgentBoard cost at or below I; `n/a` = O alone is already at least I (no N breaks even) or a parameter is missing from the run. T = all `turn`-kind turns of the fleet (fixed by the number of checks, not by N); O = mean of the first and state_change turns of the headline agents; R and W from the control agent. Iso-cadence (180 s): the saving is the 1/N sharing of fetches only; N = 1 cannot win._

### Page-weight sensitivity (same model, page re-priced)

| page tokens f | basis | raw independent per user-hour | raw AgentBoard gated per user-hour | raw AgentBoard ungated per user-hour | N* gated (raw) | N* ungated (raw) | fresh independent per user-hour | fresh AgentBoard gated per user-hour | fresh AgentBoard ungated per user-hour | N* gated (fresh) | N* ungated (fresh) | $ independent per user-hour | $ AgentBoard gated per user-hour | $ AgentBoard ungated per user-hour | N* gated ($) | N* ungated ($) | source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2000 | sensitivity | 159,948 | 1,182,912 | 1,467,708 | n/a | n/a | 178,284 | 625,263 | 765,039 | n/a | n/a | 0.0595 | 0.2301 | 0.2812 | n/a | n/a | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 8880 | measured | 655,308 | 1,513,152 | 1,797,948 | n/a | n/a | 508,524 | 728,463 | 868,239 | 10 | 52 | 0.1635 | 0.2678 | 0.3190 | 16 | n/a | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 10,000 | sensitivity | 735,948 | 1,566,912 | 1,851,708 | 49 | n/a | 562,284 | 745,263 | 885,039 | 8 | 20 | 0.1804 | 0.2740 | 0.3251 | 11 | 163 | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |
| 30,000 | sensitivity | 2,175,948 | 2,526,912 | 2,811,708 | 5 | 7 | 1,522,284 | 1,045,263 | 1,185,039 | 3 | 3 | 0.4828 | 0.3838 | 0.4349 | 3 | 4 | tokens-<agent>.jsonl, tool-calls.jsonl, wakes.jsonl |

_Measured page weight: 8880 tokens per page (median of 7 fetching turns; usage growth inside fetching turns / pages fetched, an upper-bound estimate). Cross-check: tool-calls.jsonl has 9 fetch_store_page results, mean 41372 characters (about 10343 tokens at 4 chars per token, an estimate)._

_Each fetching turn is re-priced assuming the page is exposed in every later round of that turn (rounds - 1 times): once as uncached input, then as cached reads (assumed: caching is implicit and not guaranteed); dollars use those prices. N = the number of AgentBoard agents in the run (shown per user-hour)._

### Input files

| file | lines | bytes | sha256 (first 16) | source |
|---|---|---|---|---|
| beliefs.jsonl | 49 | 13,582 | 7d3116820ebbb1fa | beliefs.jsonl |
| preflight.json | 47 | 871 | 2396739e124ec001 | preflight.json |
| queue-samples.jsonl | 60 | 10,203 | a91b6f2da75d5192 | queue-samples.jsonl |
| run.json | 75 | 1994 | 356a7a63c16502fc | run.json |
| status-history-aurora-kettle.json | 154 | 4618 | b2a815a260ffe8e3 | status-history-aurora-kettle.json |
| status-history-nimbus-lamp.json | 105 | 2907 | b2871bac02359a19 | status-history-nimbus-lamp.json |
| store-changes.jsonl | 6 | 752 | faa2c82391aa0532 | store-changes.jsonl |
| summary.md | 78 | 4747 | ab4dab32bdd88e37 | summary.md |
| tokens-ab-1.jsonl | 17 | 10,410 | fb36cff24810c770 | tokens-ab-1.jsonl |
| tokens-ab-2.jsonl | 12 | 7299 | 3626fc3f94d32dac | tokens-ab-2.jsonl |
| tokens-ab-3.jsonl | 7 | 4260 | 7abcf6361ff98cfd | tokens-ab-3.jsonl |
| tokens-ab-4.jsonl | 13 | 7893 | 7dcb018b7b0c8672 | tokens-ab-4.jsonl |
| tokens-ind-1.jsonl | 5 | 3064 | 6932d9cb44ef4ca1 | tokens-ind-1.jsonl |
| tool-calls.jsonl | 59 | 15,744 | 171a311c0a7b2f27 | tool-calls.jsonl |
| violations.jsonl | 1 | 193 | 566fc263da6e6391 | violations.jsonl |
| wakes.jsonl | 21 | 11,375 | 8f91db94993eba40 | wakes.jsonl |
| whoami-ab-1-end.json | 126 | 3941 | 5dfd08590188d9f2 | whoami-ab-1-end.json |
| whoami-ab-2-end.json | 126 | 3941 | 18eb28c39addc043 | whoami-ab-2-end.json |
| whoami-ab-3-end.json | 126 | 3941 | c51780edafb014f3 | whoami-ab-3-end.json |
| whoami-ab-4-end.json | 126 | 3941 | c254ba637dd00872 | whoami-ab-4-end.json |

_Everything above is computed from these files only._

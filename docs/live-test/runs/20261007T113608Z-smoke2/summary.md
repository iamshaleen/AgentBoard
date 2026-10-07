# Live-test summary

- Mode: **REAL (Gemini API usage)**
- Model: `gemini-3.5-flash-lite` (all agents), provider `google`, thinking level `low`, max output tokens 16000
- Stop reason: **completed**
- Started: 2026-10-07T11:37:55.057011+00:00  Ended: 2026-10-07T11:42:55.217923+00:00  (300s, 16 model turn(s))
- Estimated cost: **$0.0670** of cap $0.50 (per-agent sub-cap $0.25)
- Prices (USD/MTok): input 0.3, output incl. thinking 2.5, cached input 0.03 - source: https://ai.google.dev/gemini-api/docs/pricing (standard tier), as of 2026-10-07
- Pacing: 5 of 36 model call(s) delayed, total wait 1.0s (max 0.4s), max 3 in flight, concurrency limit 4 of 4 (lowest 4, 0 adjustment(s)), 0 HTTP 429, 0 cool-down(s) (0s in total), 0 wait(s) given up
- Declared tools: AgentBoard 5 MCP + 2 harness (6494 chars), independent 0 MCP + 2 harness (1145 chars)
- **published_free_text: 3 publish(es) carried free text**
- **queue waits: 0 held lease turn(s) abandoned while waiting (lease_expired_waiting), 0 wake(s) dropped after queuing too long (skipped_backlog), 3 state_change turn(s) merged (coalesced); none counts toward the breaker**
- **turn gate: 0 held turn(s) superseded (lease already used), 0 non-held turn(s) preempted for a held turn, 1 admission deferral(s) behind a lease over 10 admission check(s); none counts toward the breaker**

## Per agent

| agent | kind | turns | LLM calls | tool calls | store fetches | publishes | violations | mismatches | timeouts | skipped | total input | fresh input | cached input | output | thinking | est. $ |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | 3 | 7 | 11 | 2 | 2 | 0 | 0 | 0 | 0 | 47215 | 39089 | 8126 | 710 | 0 | $0.0137 |
| ab-2 | ab | 3 | 6 | 10 | 0 | 0 | 0 | 0 | 0 | 0 | 21959 | 21959 | 0 | 459 | 0 | $0.0077 |
| ab-3 | ab | 3 | 7 | 14 | 1 | 1 | 0 | 0 | 0 | 0 | 42880 | 34758 | 8122 | 795 | 0 | $0.0127 |
| ab-4 | ab | 5 | 12 | 20 | 2 | 2 | 0 | 0 | 0 | 0 | 74262 | 58008 | 16254 | 1281 | 0 | $0.0211 |
| ind-1 | independent | 2 | 4 | 8 | 4 | 0 | 0 | 0 | 0 | 0 | 37006 | 37006 | 0 | 248 | 0 | $0.0117 |

## By model-turn kind

| agent | wake kind | turns | calls | total input | output + thinking | mean wall s | est. $ |
|---|---|---|---|---|---|---|---|
| ab-1 | first | 1 | 2 | 7585 | 184 | 2.5 | $0.0027 |
| ab-1 | turn | 2 | 5 | 39630 | 526 | 3.6 | $0.0110 |
| ab-2 | first | 1 | 2 | 7580 | 184 | 2.9 | $0.0027 |
| ab-2 | state_change | 2 | 4 | 14379 | 275 | 2.8 | $0.0050 |
| ab-3 | first | 1 | 2 | 7584 | 184 | 2.6 | $0.0027 |
| ab-3 | state_change | 1 | 2 | 7596 | 184 | 3.1 | $0.0027 |
| ab-3 | turn | 1 | 3 | 27700 | 427 | 4.7 | $0.0072 |
| ab-4 | first | 1 | 2 | 7584 | 184 | 2.0 | $0.0027 |
| ab-4 | state_change | 1 | 2 | 7596 | 184 | 2.9 | $0.0027 |
| ab-4 | status_read | 1 | 2 | 7848 | 184 | 2.9 | $0.0028 |
| ab-4 | turn | 2 | 6 | 51234 | 729 | 4.1 | $0.0128 |
| ind-1 | independent | 2 | 4 | 37006 | 248 | 2.8 | $0.0117 |

## AgentBoard agents vs independent agents (mean per agent)

| kind | agents | mean raw tokens | mean fresh tokens | mean total input | mean fresh input | mean cached input | cached share | mean output | mean thinking | mean store fetches | mean est. $ |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | 4 | 47390 | 39265 | 46579 | 38454 | 8126 | 17% | 811 | 0 | 1.2 | $0.0138 |
| independent | 1 | 37254 | 37254 | 37006 | 37006 | 0 | 0% | 248 | 0 | 4.0 | $0.0117 |

## Usage consistency and finish reasons

| agent | usage_mismatch | finish reasons | malformed function calls | largest tool declaration payload (chars) |
|---|---|---|---|---|
| ab-1 | 0 | STOP=7 | 0 | 6494 |
| ab-2 | 0 | STOP=6 | 0 | 6494 |
| ab-3 | 0 | STOP=7 | 0 | 6494 |
| ab-4 | 0 | STOP=12 | 0 | 6494 |
| ind-1 | 0 | STOP=4 | 0 | 1145 |

## Code probes (no tokens) and guards

| agent | whoami probes | status reads | probe errors | probes skipped | REST lease checks | max_tokens stops | refusals | truncated tool calls | aborted turns | agent cap | beliefs refused | turns ended by the harness |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | 20 | 42 | 0 | 0 | 4 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-2 | 20 | 41 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-3 | 20 | 41 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-4 | 20 | 42 | 0 | 0 | 4 | 0 | 0 | 0 | 0 | no | 0 | 5 |
| ind-1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no | 0 | 2 |

## Tool result sizes (characters returned to the model, per tool)

| tool | characters |
|---|---|
| fetch_store_page | 372351 |
| get_latest_status | 45733 |
| publish_status | 7545 |
| report_belief | 973 |

Token counts are the API `usage_metadata` fields summed over every LLM call: total input = fresh input + cached input (the API's prompt count includes the cached part); output and thinking are separate columns and both are billed at the output rate. raw tokens = total input + output + thinking; fresh tokens = fresh input + output + thinking. Implicit caching is not controlled by the harness: report the cached share next to every total and sum agents, never compare single agents (the AgentBoard agents share one prompt prefix). A turn aborted by the turn timeout or the kill switch loses the usage of its in-flight call (not reported by the API): a conservative estimate (input estimate + max_output_tokens) is charged instead, is included in est. $ and is flagged above.

# Live-test summary

- Mode: **REAL (Gemini API usage)**
- Model: `gemini-3.5-flash-lite` (all agents), provider `google`, thinking level `low`, max output tokens 16000
- Stop reason: **completed**
- Started: 2026-10-07T13:15:23.342666+00:00  Ended: 2026-10-07T13:23:23.619175+00:00  (480s, 37 model turn(s))
- Estimated cost: **$0.1326** of cap $0.50 (per-agent sub-cap $0.10)
- Prices (USD/MTok): input 0.3, output incl. thinking 2.5, cached input 0.03 - source: https://ai.google.dev/gemini-api/docs/pricing (standard tier), as of 2026-10-07
- Pacing: 33 of 74 model call(s) delayed, total wait 30.9s (max 3.9s), max 4 in flight, concurrency limit 4 of 4 (lowest 4, 0 adjustment(s)), 0 HTTP 429, 0 cool-down(s) (0s in total), 0 wait(s) given up
- Declared tools: AgentBoard 5 MCP + 2 harness (6494 chars), independent 0 MCP + 2 harness (1145 chars)
- **queue waits: 0 held lease turn(s) abandoned while waiting (lease_expired_waiting), 0 wake(s) dropped after queuing too long (skipped_backlog), 9 state_change turn(s) merged (coalesced); none counts toward the breaker**
- **turn gate: 0 held turn(s) superseded (lease already used), 0 non-held turn(s) preempted for a held turn, 1 admission deferral(s) behind a lease over 26 admission check(s); none counts toward the breaker**

## Per agent

| agent | kind | turns | LLM calls | tool calls | store fetches | publishes | violations | mismatches | timeouts | skipped | total input | fresh input | cached input | output | thinking | est. $ |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | 3 | 6 | 10 | 2 | 2 | 0 | 0 | 0 | 0 | 36881 | 36881 | 0 | 586 | 0 | $0.0125 |
| ab-2 | ab | 3 | 6 | 10 | 0 | 0 | 0 | 0 | 0 | 0 | 22306 | 22306 | 0 | 455 | 0 | $0.0078 |
| ab-3 | ab | 4 | 8 | 15 | 2 | 2 | 0 | 0 | 0 | 0 | 45811 | 45811 | 0 | 808 | 0 | $0.0158 |
| ab-4 | ab | 3 | 6 | 10 | 0 | 0 | 0 | 0 | 0 | 0 | 23146 | 23146 | 0 | 458 | 0 | $0.0081 |
| ab-5 | ab | 3 | 6 | 12 | 1 | 1 | 0 | 0 | 0 | 0 | 31403 | 31403 | 0 | 615 | 0 | $0.0110 |
| ab-6 | ab | 3 | 6 | 10 | 0 | 0 | 0 | 0 | 0 | 0 | 23148 | 23148 | 0 | 458 | 0 | $0.0081 |
| ab-7 | ab | 3 | 6 | 11 | 1 | 1 | 0 | 0 | 0 | 0 | 30461 | 30461 | 0 | 561 | 0 | $0.0105 |
| ab-8 | ab | 3 | 6 | 10 | 0 | 0 | 0 | 0 | 0 | 0 | 23148 | 23148 | 0 | 458 | 0 | $0.0081 |
| ab-9 | ab | 3 | 6 | 14 | 1 | 1 | 0 | 0 | 0 | 0 | 32375 | 32375 | 0 | 709 | 0 | $0.0115 |
| ab-10 | ab | 6 | 12 | 23 | 2 | 2 | 0 | 0 | 0 | 0 | 61765 | 61765 | 0 | 1177 | 0 | $0.0215 |
| ind-1 | independent | 3 | 6 | 12 | 6 | 0 | 0 | 0 | 0 | 0 | 56013 | 56013 | 0 | 372 | 0 | $0.0177 |

## By model-turn kind

| agent | wake kind | turns | calls | total input | output + thinking | mean wall s | est. $ |
|---|---|---|---|---|---|---|---|
| ab-1 | first | 1 | 2 | 7978 | 184 | 2.3 | $0.0029 |
| ab-1 | turn | 2 | 4 | 28903 | 402 | 2.6 | $0.0097 |
| ab-2 | first | 1 | 2 | 7135 | 181 | 2.8 | $0.0026 |
| ab-2 | state_change | 2 | 4 | 15171 | 274 | 3.7 | $0.0052 |
| ab-3 | first | 1 | 2 | 7973 | 184 | 2.6 | $0.0029 |
| ab-3 | state_change | 1 | 2 | 7989 | 184 | 7.8 | $0.0029 |
| ab-3 | turn | 2 | 4 | 29849 | 440 | 2.7 | $0.0101 |
| ab-4 | first | 1 | 2 | 7975 | 184 | 3.0 | $0.0029 |
| ab-4 | state_change | 2 | 4 | 15171 | 274 | 4.8 | $0.0052 |
| ab-5 | first | 1 | 2 | 7975 | 184 | 2.4 | $0.0029 |
| ab-5 | state_change | 1 | 2 | 7989 | 184 | 3.7 | $0.0029 |
| ab-5 | turn | 1 | 2 | 15439 | 247 | 2.8 | $0.0052 |
| ab-6 | first | 1 | 2 | 7977 | 184 | 2.9 | $0.0029 |
| ab-6 | state_change | 2 | 4 | 15171 | 274 | 5.3 | $0.0052 |
| ab-7 | first | 1 | 2 | 7977 | 184 | 3.0 | $0.0029 |
| ab-7 | state_change | 1 | 2 | 7989 | 184 | 6.3 | $0.0029 |
| ab-7 | turn | 1 | 2 | 14495 | 193 | 3.0 | $0.0048 |
| ab-8 | first | 1 | 2 | 7977 | 184 | 2.5 | $0.0029 |
| ab-8 | state_change | 2 | 4 | 15171 | 274 | 3.2 | $0.0052 |
| ab-9 | first | 1 | 2 | 7977 | 184 | 3.1 | $0.0029 |
| ab-9 | state_change | 1 | 2 | 7989 | 184 | 6.6 | $0.0029 |
| ab-9 | turn | 1 | 2 | 16409 | 341 | 2.6 | $0.0058 |
| ab-10 | first | 1 | 2 | 7977 | 184 | 2.9 | $0.0029 |
| ab-10 | state_change | 1 | 2 | 7989 | 184 | 3.3 | $0.0029 |
| ab-10 | status_read | 2 | 4 | 15947 | 368 | 2.3 | $0.0057 |
| ab-10 | turn | 2 | 4 | 29852 | 441 | 3.1 | $0.0101 |
| ind-1 | independent | 3 | 6 | 56013 | 372 | 2.4 | $0.0177 |

## AgentBoard agents vs independent agents (mean per agent)

| kind | agents | mean raw tokens | mean fresh tokens | mean total input | mean fresh input | mean cached input | cached share | mean output | mean thinking | mean store fetches | mean est. $ |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | 10 | 33673 | 33673 | 33044 | 33044 | 0 | 0% | 628 | 0 | 0.9 | $0.0115 |
| independent | 1 | 56385 | 56385 | 56013 | 56013 | 0 | 0% | 372 | 0 | 6.0 | $0.0177 |

## Usage consistency and finish reasons

| agent | usage_mismatch | finish reasons | malformed function calls | largest tool declaration payload (chars) |
|---|---|---|---|---|
| ab-1 | 0 | STOP=6 | 0 | 6494 |
| ab-2 | 0 | STOP=6 | 0 | 6494 |
| ab-3 | 0 | STOP=8 | 0 | 6494 |
| ab-4 | 0 | STOP=6 | 0 | 6494 |
| ab-5 | 0 | STOP=6 | 0 | 6494 |
| ab-6 | 0 | STOP=6 | 0 | 6494 |
| ab-7 | 0 | STOP=6 | 0 | 6494 |
| ab-8 | 0 | STOP=6 | 0 | 6494 |
| ab-9 | 0 | STOP=6 | 0 | 6494 |
| ab-10 | 0 | STOP=12 | 0 | 6494 |
| ind-1 | 0 | STOP=6 | 0 | 1145 |

## Code probes (no tokens) and guards

| agent | whoami probes | status reads | probe errors | probes skipped | REST lease checks | max_tokens stops | refusals | truncated tool calls | aborted turns | agent cap | beliefs refused | turns ended by the harness |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | 32 | 66 | 0 | 0 | 4 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-2 | 32 | 65 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-3 | 32 | 66 | 0 | 0 | 4 | 0 | 0 | 0 | 0 | no | 0 | 4 |
| ab-4 | 32 | 65 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-5 | 32 | 65 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-6 | 32 | 65 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-7 | 32 | 65 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-8 | 32 | 65 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-9 | 32 | 65 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | no | 0 | 3 |
| ab-10 | 32 | 66 | 0 | 0 | 4 | 0 | 0 | 0 | 0 | no | 0 | 6 |
| ind-1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no | 0 | 3 |

## Tool result sizes (characters returned to the model, per tool)

| tool | characters |
|---|---|
| fetch_store_page | 620715 |
| get_latest_status | 127069 |
| publish_status | 12207 |
| report_belief | 2238 |

Token counts are the API `usage_metadata` fields summed over every LLM call: total input = fresh input + cached input (the API's prompt count includes the cached part); output and thinking are separate columns and both are billed at the output rate. raw tokens = total input + output + thinking; fresh tokens = fresh input + output + thinking. Implicit caching is not controlled by the harness: report the cached share next to every total and sum agents, never compare single agents (the AgentBoard agents share one prompt prefix). A turn aborted by the turn timeout or the kill switch loses the usage of its in-flight call (not reported by the API): a conservative estimate (input estimate + max_output_tokens) is charged instead, is included in est. $ and is flagged above.

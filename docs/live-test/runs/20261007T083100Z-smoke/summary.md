# Live-test summary

- Mode: **REAL (Gemini API usage)**
- Model: `gemini-3.5-flash-lite` (all agents), provider `google`, thinking level `low`, max output tokens 16000
- Stop reason: **completed**
- Started: 2026-10-07T08:36:34.795773+00:00  Ended: 2026-10-07T08:41:34.931432+00:00  (300s, 21 model turn(s))
- Estimated cost: **$0.1017** of cap $0.50 (per-agent sub-cap $0.25)
- Prices (USD/MTok): input 0.3, output incl. thinking 2.5, cached input 0.03 - source: https://ai.google.dev/gemini-api/docs/pricing (standard tier), as of 2026-10-07
- **published_free_text: 1 publish(es) carried free text**
- **transient API failures: 12 retried, 12 turn(s) lost**

## Per agent

| agent | kind | turns | LLM calls | tool calls | store fetches | publishes | violations | mismatches | timeouts | skipped | total input | fresh input | cached input | output | thinking | est. $ |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | 5 | 17 | 17 | 2 | 2 | 0 | 0 | 0 | 0 | 160672 | 96074 | 64598 | 801 | 386 | $0.0337 |
| ab-2 | ab | 5 | 12 | 11 | 1 | 1 | 0 | 0 | 0 | 0 | 119518 | 50746 | 68772 | 542 | 0 | $0.0186 |
| ab-3 | ab | 4 | 7 | 10 | 1 | 1 | 0 | 0 | 0 | 0 | 79294 | 34759 | 44535 | 461 | 837 | $0.0150 |
| ab-4 | ab | 5 | 13 | 13 | 1 | 1 | 0 | 0 | 0 | 0 | 139950 | 54958 | 84992 | 670 | 0 | $0.0207 |
| ind-1 | independent | 2 | 5 | 8 | 4 | 0 | 0 | 0 | 0 | 0 | 54361 | 42129 | 12232 | 248 | 0 | $0.0136 |

## By model-turn kind

| agent | wake kind | turns | calls | total input | output + thinking | mean wall s | est. $ |
|---|---|---|---|---|---|---|---|
| ab-1 | first | 1 | 3 | 21741 | 118 | 8.5 | $0.0046 |
| ab-1 | state_change | 2 | 8 | 66116 | 700 | 5.6 | $0.0118 |
| ab-1 | turn | 2 | 6 | 72815 | 369 | 8.1 | $0.0173 |
| ab-2 | first | 1 | 4 | 30988 | 190 | 4.4 | $0.0065 |
| ab-2 | state_change | 3 | 3 | 21414 | 117 | 4.1 | $0.0035 |
| ab-2 | turn | 1 | 5 | 67116 | 235 | 6.1 | $0.0087 |
| ab-3 | first | 1 | 3 | 23328 | 513 | 8.7 | $0.0050 |
| ab-3 | state_change | 2 | 0 | 0 | 0 | 4.0 | $0.0000 |
| ab-3 | turn | 1 | 4 | 55966 | 785 | 6.7 | $0.0100 |
| ab-4 | first | 1 | 4 | 29933 | 156 | 8.6 | $0.0050 |
| ab-4 | state_change | 2 | 0 | 0 | 0 | 5.1 | $0.0000 |
| ab-4 | status_read | 1 | 3 | 23549 | 184 | 3.6 | $0.0043 |
| ab-4 | turn | 1 | 6 | 86468 | 330 | 7.6 | $0.0114 |
| ind-1 | independent | 2 | 5 | 54361 | 248 | 5.8 | $0.0136 |

## AgentBoard agents vs independent agents (mean per agent)

| kind | agents | mean raw tokens | mean fresh tokens | mean total input | mean fresh input | mean cached input | cached share | mean output | mean thinking | mean store fetches | mean est. $ |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | 4 | 125783 | 60058 | 124858 | 59134 | 65724 | 53% | 618 | 306 | 1.2 | $0.0220 |
| independent | 1 | 54609 | 42377 | 54361 | 42129 | 12232 | 23% | 248 | 0 | 4.0 | $0.0136 |

## Usage consistency and finish reasons

| agent | usage_mismatch | finish reasons | malformed function calls | largest tool declaration payload (chars) |
|---|---|---|---|---|
| ab-1 | 0 | STOP=17 | 0 | 20787 |
| ab-2 | 0 | STOP=12 | 0 | 20787 |
| ab-3 | 0 | STOP=7 | 0 | 20787 |
| ab-4 | 0 | STOP=13 | 0 | 20787 |
| ind-1 | 0 | STOP=5 | 0 | 1145 |

## Code probes (no tokens) and guards

| agent | whoami probes | status reads | probe errors | probes skipped | REST lease checks | max_tokens stops | refusals | truncated tool calls | aborted turns | agent cap |
|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | 20 | 44 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | no |
| ab-2 | 20 | 44 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | no |
| ab-3 | 20 | 43 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | no |
| ab-4 | 20 | 43 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | no |
| ind-1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no |

## Tool result sizes (characters returned to the model, per tool)

| tool | characters |
|---|---|
| fetch_store_page | 372351 |
| get_latest_status | 34608 |
| publish_status | 6842 |
| report_belief | 831 |
| whoami | 18794 |

Token counts are the API `usage_metadata` fields summed over every LLM call: total input = fresh input + cached input (the API's prompt count includes the cached part); output and thinking are separate columns and both are billed at the output rate. raw tokens = total input + output + thinking; fresh tokens = fresh input + output + thinking. Implicit caching is not controlled by the harness: report the cached share next to every total and sum agents, never compare single agents (the AgentBoard agents share one prompt prefix). A turn aborted by the turn timeout or the kill switch loses the usage of its in-flight call (not reported by the API): a conservative estimate (input estimate + max_output_tokens) is charged instead, is included in est. $ and is flagged above.

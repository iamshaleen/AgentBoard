# Live-test summary

- Mode: **REAL (Gemini API usage)**
- Model: `gemini-3.5-flash-lite` (all agents), provider `google`, thinking level `low`, max output tokens 16000
- Stop reason: **completed**
- Started: 2026-10-07T09:51:53.456383+00:00  Ended: 2026-10-07T10:01:53.611991+00:00  (600s, 38 model turn(s))
- Estimated cost: **$0.2948** of cap $0.41 (per-agent sub-cap $0.20)
- Prices (USD/MTok): input 0.3, output incl. thinking 2.5, cached input 0.03 - source: https://ai.google.dev/gemini-api/docs/pricing (standard tier), as of 2026-10-07
- Pacing: 44 of 170 model call(s) delayed, total wait 13.8s (max 1.1s), max 4 in flight, concurrency limit 4 of 4 (lowest 4, 0 adjustment(s)), 0 HTTP 429, 0 cool-down(s) (0s in total), 0 wait(s) given up
- **queue waits: 0 held lease turn(s) abandoned while waiting (lease_expired_waiting), 0 wake(s) dropped after queuing too long (skipped_backlog), 4 state_change turn(s) merged (coalesced); none counts toward the breaker**

## Per agent

| agent | kind | turns | LLM calls | tool calls | store fetches | publishes | violations | mismatches | timeouts | skipped | total input | fresh input | cached input | output | thinking | est. $ |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | ab | 8 | 44 | 43 | 6 | 4 | 2 | 0 | 0 | 0 | 586424 | 213322 | 373102 | 2220 | 1035 | $0.0833 |
| ab-2 | ab | 7 | 33 | 33 | 2 | 2 | 0 | 0 | 0 | 0 | 365134 | 134478 | 230656 | 1508 | 1081 | $0.0537 |
| ab-3 | ab | 9 | 41 | 35 | 3 | 3 | 0 | 0 | 0 | 0 | 405588 | 175142 | 230446 | 1667 | 415 | $0.0647 |
| ab-4 | ab | 10 | 40 | 42 | 1 | 1 | 0 | 0 | 0 | 0 | 356067 | 166380 | 189687 | 1806 | 874 | $0.0623 |
| ind-1 | independent | 4 | 12 | 16 | 8 | 0 | 0 | 0 | 0 | 0 | 144170 | 93203 | 50967 | 496 | 0 | $0.0307 |

## By model-turn kind

| agent | wake kind | turns | calls | total input | output + thinking | mean wall s | est. $ |
|---|---|---|---|---|---|---|---|
| ab-1 | first | 1 | 8 | 164690 | 1687 | 30.7 | $0.0229 |
| ab-1 | state_change | 3 | 13 | 98216 | 477 | 6.1 | $0.0165 |
| ab-1 | turn | 4 | 23 | 323518 | 1091 | 7.7 | $0.0439 |
| ab-2 | first | 1 | 5 | 44398 | 398 | 6.9 | $0.0078 |
| ab-2 | state_change | 4 | 14 | 110557 | 1082 | 5.8 | $0.0185 |
| ab-2 | turn | 2 | 14 | 210179 | 1109 | 11.0 | $0.0275 |
| ab-3 | first | 1 | 6 | 51005 | 200 | 9.1 | $0.0093 |
| ab-3 | state_change | 5 | 21 | 165273 | 1225 | 7.0 | $0.0298 |
| ab-3 | turn | 3 | 14 | 189310 | 657 | 6.5 | $0.0256 |
| ab-4 | first | 1 | 3 | 25456 | 200 | 4.0 | $0.0049 |
| ab-4 | state_change | 5 | 20 | 157269 | 1189 | 6.0 | $0.0284 |
| ab-4 | status_read | 3 | 12 | 98648 | 571 | 5.4 | $0.0180 |
| ab-4 | turn | 1 | 5 | 74694 | 720 | 7.8 | $0.0111 |
| ind-1 | independent | 4 | 12 | 144170 | 496 | 3.6 | $0.0307 |

## AgentBoard agents vs independent agents (mean per agent)

| kind | agents | mean raw tokens | mean fresh tokens | mean total input | mean fresh input | mean cached input | cached share | mean output | mean thinking | mean store fetches | mean est. $ |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ab | 4 | 430955 | 174982 | 428303 | 172330 | 255973 | 60% | 1800 | 851 | 3.0 | $0.0660 |
| independent | 1 | 144666 | 93699 | 144170 | 93203 | 50967 | 35% | 496 | 0 | 8.0 | $0.0307 |

## Usage consistency and finish reasons

| agent | usage_mismatch | finish reasons | malformed function calls | largest tool declaration payload (chars) |
|---|---|---|---|---|
| ab-1 | 0 | STOP=44 | 0 | 20787 |
| ab-2 | 0 | STOP=33 | 0 | 20787 |
| ab-3 | 0 | STOP=41 | 0 | 20787 |
| ab-4 | 0 | MALFORMED_RESPONSE=1, STOP=39 | 0 | 20787 |
| ind-1 | 0 | STOP=12 | 0 | 1145 |

## Code probes (no tokens) and guards

| agent | whoami probes | status reads | probe errors | probes skipped | REST lease checks | max_tokens stops | refusals | truncated tool calls | aborted turns | agent cap |
|---|---|---|---|---|---|---|---|---|---|---|
| ab-1 | 40 | 87 | 0 | 0 | 6 | 0 | 0 | 0 | 0 | no |
| ab-2 | 40 | 85 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | no |
| ab-3 | 40 | 87 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | no |
| ab-4 | 40 | 84 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | no |
| ind-1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | no |

## Tool result sizes (characters returned to the model, per tool)

| tool | characters |
|---|---|
| fetch_store_page | 827194 |
| get_latest_status | 121199 |
| publish_status | 13988 |
| report_belief | 2551 |
| whoami | 56612 |

Token counts are the API `usage_metadata` fields summed over every LLM call: total input = fresh input + cached input (the API's prompt count includes the cached part); output and thinking are separate columns and both are billed at the output rate. raw tokens = total input + output + thinking; fresh tokens = fresh input + output + thinking. Implicit caching is not controlled by the harness: report the cached share next to every total and sum agents, never compare single agents (the AgentBoard agents share one prompt prefix). A turn aborted by the turn timeout or the kill switch loses the usage of its in-flight call (not reported by the API): a conservative estimate (input estimate + max_output_tokens) is charged instead, is included in est. $ and is flagged above.

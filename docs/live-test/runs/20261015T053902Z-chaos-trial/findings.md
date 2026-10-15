# Findings and reproduction verdicts (chaos trial 20261015T053902Z)

The judge (`report.py`, rules F1 to F5) produced no findings. Reproduction was therefore not needed. Error responses the session received were checked by hand against the redacted call log.

| # | Finding | Severity | Verdict | Evidence |
|---|---|---|---|---|
| - | none | - | - | judge output empty |

Error classes seen (39 MCP calls, 18 of them error envelopes, all with `error.code`, none 5xx):

| Code | Count | Tool(s) | Judgement |
|---|---|---|---|
| `webhook_encryption_not_configured` | 8 (+1 in join_queue `webhook_error`) | set_webhook, join_queue | Correct refusal of the trial server (no `WEBHOOK_SECRET_ENC_KEY`). Coverage gap, not a bug: the SSRF guard on the URL was never reached, so the SSRF probes gave no evidence. |
| `not_your_turn` | 2 | publish_status | Correct |
| `not_a_member` | 3 | publish_status, set_goal, leave_queue | Correct |
| `invalid_text` / `invalid_amount` / `invalid_source_url` | 7 | publish_status, create_queue, set_goal | Correct input validation |
| `invalid_request` | 2 | set_preferences | Correct (interval bounds 30 to 86400) |
| `status_not_found` | 1 | flag_status | Correct (all-zero id) |
| `webhook_not_found` | 1 | remove_webhook | Correct |

Notes for the next run (not findings):
- The SSRF path (`set_webhook` to loopback, private, numeric hosts) needs `WEBHOOK_SECRET_ENC_KEY` set on the chaos server, or the guard is never exercised. Set it for the next run and re-check.
- The session used 39 calls for US$ 0.98 and stopped itself after about 2 minutes, leaving 98% of the cap unused in time. The cap was nearly exhausted per call, so cost per call is high (about US$ 0.025).

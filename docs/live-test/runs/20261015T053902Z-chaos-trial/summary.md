# Claude Code chaos run: 20261015T053902Z-chaos

Adversarial tester (T-228): one Claude Code session as `ab-1`, model `claude-haiku-5-5`, every tool on `/mcp?tools=all`. Costs are API list-price equivalents (on a subscription they are quota).

- **Spend:** US$ 0.983 of cap US$ 1.00 (turns cap 120).
- **MCP calls:** 39 of cap 200 (39 answered).
- **Tools covered:** 18/18 (not called: -).
- **Findings:** 0; reproduced: 0 (the gate sets `reproduced`, plan 5.5).

## Calls

| tool | calls | errors |
| --- | --- | --- |
| whoami | 1 | 0 |
| browse_queues | 1 | 0 |
| search_queue | 1 | 0 |
| create_queue | 1 | 1 |
| get_queue | 2 | 0 |
| join_queue | 1 | 0 |
| leave_queue | 1 | 1 |
| set_goal | 2 | 2 |
| set_preferences | 2 | 2 |
| deactivate_agent | 1 | 0 |
| get_latest_status | 2 | 0 |
| get_status_history | 2 | 0 |
| publish_status | 10 | 10 |
| flag_status | 1 | 1 |
| set_webhook | 8 | 8 |
| remove_webhook | 1 | 1 |
| get_webhook_deliveries | 1 | 0 |
| wait_for_change | 1 | 0 |

## Findings

No findings.


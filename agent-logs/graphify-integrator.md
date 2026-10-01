# graphify-integrator log

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

## What was done
- Read graphify SKILL.md, references/hooks.md, references/query.md.
- Native `graphify claude install` exists ("write graphify section to CLAUDE.md + PreToolUse hook") but it would also write a PreToolUse hook into `.claude/settings.json` (outside my allowed write set), so I did NOT run it. Wrote the section by hand into new `/Users/shaleen/Desktop/Claude-Workspace/AgentBoard/CLAUDE.md` (did not exist), delimited by `<!-- graphify:begin -->` / `<!-- graphify:end -->`. No git hook installed (not a git repo). Global CLAUDE.md untouched.

## Tested commands (cwd = repo root; CLI at ~/.local/bin/graphify; interpreter in graphify-out/.graphify_python = /Users/shaleen/.local/share/uv/tools/graphifyy/bin/python)
- `graphify god-nodes --top 8` -> exit 0: Settings(183), Actor(140), make_agent()(116), make_queue()(94), get_settings()(86), ...
- `graphify query "how does publishing a status reach webhook delivery"` -> exit 0. 470 nodes, truncated to 62 at default 2000-token budget. Start nodes were noisy (agent-logs/coder-wp-a.md "Status", tests), though WebhookDelivery, delivery_worker.py, webhooks.py present.
- `graphify query "status_service publish webhook delivery" --budget 1200` -> exit 0. Better: starts at `publish()` [status_service.py L361], delivery_worker.py, webhooks.py, sender.py, WebhookDelivery. Lesson: use identifiers; docs/agent-logs nodes pollute.
- `graphify path "status_service.py" "delivery_worker.py"` -> exit 0 but "No directed path found ... Re-run with --undirected". With `--undirected` -> 2 hops via a junk `collections_abc` node (stdlib import hub; not meaningful).
- `graphify path "status_service.py" "WebhookDelivery"` -> exit 0: `status_service.py --imports [EXTRACTED]--> WebhookDelivery` (1 hop). (Note: no-path results still exit 0; ambiguity warnings appear for `publish()`.)
- `graphify explain "WebhookDelivery"` -> exit 0: src/agentboard/models/webhook_delivery.py L21, degree 17; imported by status_service.py, sender.py, delivery_worker.py, models/__init__.py; called by `_insert_deliveries()` (sender.py L404); uses WebhookDeliveryState, WebhookEventType.
- `graphify affected "WebhookDelivery"` -> exit 0 (reverse deps listed).
- Fallback: `$(cat graphify-out/.graphify_python) -m graphify explain "WebhookDelivery"` and `... -m graphify path "status_service.py" "WebhookDelivery"` -> exit 0, identical output. Direct load of graph.json via networkx node_link_graph(edges='links') -> 4107 nodes / 11113 edges, keys: directed, multigraph, graph, nodes, links, hyperedges.

## Side effect to disclose
I ran `graphify reflect --if-stale` while testing; it created `graphify-out/reflections/LESSONS.md` (did not exist before). I immediately deleted that directory (`graphify-out/reflections`); graphify-out is otherwise unchanged. The CLAUDE.md section tells agents not to run `reflect`.

## Graph build time / coverage
- Built 2026-09-29 19:09-19:10 (manifest max `seen` 19:09:34; graph.json/GRAPH_REPORT.md mtime 19:10). Report header date 2026-09-29.
- 181 files (~204,807 words), 4107 nodes, 11113 edges, 194 communities; 88% EXTRACTED / 12% INFERRED. Code AST only (0 LLM tokens). Corpus includes src, tests, examples, docs, agent-logs.
- Current time at check: 2026-09-30 07:47.

## Stale / missing (metadata comparison against manifest)
Modified after build (30): src/agentboard/api/{agents,deps,errors,operations,queues,schemas,status,webhooks}.py, mcp_server/server.py, web/{llms_txt,routes}.py, webhooks/{__init__,delivery_worker,sender,signer,ssrf_guard}.py, wiring.py; tests/{test_auth,test_error_format,test_html_ui,test_llms_txt,test_mcp_tools,test_rest_api,test_rotation_simulation,test_ssrf_guard,test_webhook_delivery,test_webhook_signing}.py; agent-logs coder-fx-3/coder-ui/orchestrator.
Not in graph at all (26 new): src/agentboard/{admin,maintenance}.py, api/webhook_bridge.py, api/ebhooks.py (0-byte, likely typo'd stray file - orchestrator should look/delete), tests/test_{admin_cli,agent_service,maintenance,parity,queue_params,queue_service,ui_*}.py, tests/test_ui_stub/*, docs/UI.md, docs/reviews/gate-w2.md, several agent-logs.
Deleted since build but still in graph: src/agentboard/services/errors.py.
=> Web/UI (web/routes.py, llms_txt.py), admin/maintenance, webhook bridge, and much of the webhook/api layer are stale or absent. A `/graphify update .` is warranted once the current wave settles.

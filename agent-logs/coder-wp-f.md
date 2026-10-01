# coder-wp-f log (Sonnet 5.5) - WP-F: HTML UI, /llms.txt, demo agent, README

- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** `claude-sonnet-5-5`

## 2026-09-29 - session 1

### Task received
Implement only WP-F: `src/agentboard/web/**`, `/llms.txt`, `examples/demo_agent/**` (mock retailer
only), root `README.md`, and `tests/test_{html_ui,llms_txt,demo_agent}.py`. Packages A-E done.

### Key decisions (and rejected alternatives)
- **Reuse WP-D's dependencies** (`api.deps.ReadAgent/ReadQueue/Session`) and operations
  (`ops.browse_queues/get_queue/get_latest_status/get_status_history`) so 401/rate-limit/lazy
  rotation are identical to REST and the JSON alternate is the very same DTO. Rejected: own auth
  dependency + direct service calls (drift risk).
- **Security headers via a helper on the response**, not a router dependency: FastAPI drops
  headers set on the injected `Response` when the handler returns its own `Response`. Headers are
  applied to both HTML and JSON alternates. CSP is `default-src 'none'` plus
  `style-src 'sha256-<hash of the static inline CSS>'` (no `unsafe-inline`), `base-uri 'none'`,
  `form-action 'none'`, `frame-ancestors 'none'`.
- **Autoescape on** (`Environment(autoescape=True, StrictUndefined)`), no `|safe` anywhere; the
  only `Markup` is the static CSS constant. `source_url` is rendered as text + `data-*` only,
  never as an `<a href>` (its validation only requires `http(s)://host`, so it can contain quotes).
- **Viewer section** on queue detail (`data-viewer-is-member`, `data-viewer-is-assignee`, own
  goal): only the caller's own private data; other members' goals/webhooks are never loaded.
- **Content negotiation**: `?format=json|html` wins, else JSON iff `Accept` lists
  `application/json` before `text/html`; `*/*` means HTML.
- **/llms.txt** is a static module constant (no Jinja), open (amendment A-1), relative URLs only
  (no Host-header reflection), ~5.6 KB.
- **Demo agent**: one injected `httpx.AsyncClient`, `clock`, `sleep`. Only the assignee runs the
  mock check; everyone reads `status/latest` for its own `goal_reached`. Consumer path polls
  because the SSRF guard blocks local webhook targets (guard untouched); webhook verification is
  an offline `WebhookReceiver` demo using `agentboard.webhooks.signer.verify`.
  Server rule `lease_seconds <= check_interval_seconds` (>=30 / >=10) surfaced a 422 on first run
  -> agent defaults lease 20s. Live run surfaced a `ReadError` on the exact-5s poll (uvicorn
  keep-alive timeout race) -> `keepalive_expiry=2s` in the CLI client and one retry for GET/PUT.
- Concurrency test uses a temp-file SQLite engine (shared `StaticPool` `:memory:` connection
  cannot host concurrent writers - same reason as WP-D's race test).

### Files created
`src/agentboard/web/{__init__,routes,llms_txt}.py`, `src/agentboard/web/templates/{base,board,queue}.html`,
`examples/{__init__}.py`, `examples/demo_agent/{__init__,__main__,agent,mock_retailer}.py`,
`examples/demo_agent/README.md`, `README.md`, `tests/{test_html_ui,test_llms_txt,test_demo_agent}.py`.
No other file touched; no dependency added.

### Verification
See the final report (ruff, format, mypy src+examples, pytest, live 2-agent run against uvicorn).

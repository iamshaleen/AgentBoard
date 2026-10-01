# Graph Report - AgentBoard  (2026-10-01)

## Corpus Check
- 300 files · ~379,064 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 9 file(s) not represented in the graph (top: (none) 2, .example 1, .bak-20260930T181906Z 1)

## Summary
- 6215 nodes · 17601 edges · 341 communities (234 shown, 107 thin omitted)
- Extraction: 90% EXTRACTED · 10% INFERRED · 0% AMBIGUOUS · INFERRED: 1719 edges (avg confidence: 0.91)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- operations.py
- models/__init__.py
- Actor
- mcp_server/server.py
- test_rotation_simulation.py
- Mcp
- model.test.mjs
- h
- get_settings()
- advance_rotation
- agentboard/errors.py
- verify()
- SettingsFactory
- app.js
- auth.py
- test_background_failure_backoff.py
- make_agent
- make_world
- generate_api_key
- UpdateLike
- status_service.py
- rate_limit.py
- security-reviewer-logic.md
- recover_after_downtime
- test_admin_cli.py
- create_or_get
- Orchestrator Log
- dom.js
- T-115 DR-1, DR-2, DR-10, DR-11
- test_ui_static_lint.py
- run_tick_once()
- AgentBoard — Architecture
- TaskQueue
- test_html_ui.py
- test_llms_txt.py
- Agent
- make_client()
- ssrf_guard.py
- test_text_policy.py
- Path
- agentboard/errors.py (2)
- rest_create_queue
- flag
- test_webhook_delivery.py
- make_membership
- api_harness.py
- test_rest_api.py
- _edge_app
- Scope
- _process
- _Request
- Recorder
- validate_webhook_url
- SettingsFactory (2)
- AgentBoard Task List (single source of truth)
- SettingsFactory (3)
- board.js
- settings
- rotation_key
- get_default_store
- canonical_key
- test_demo_agent.py
- assert_envelope
- run_once()
- test_admin_invalid_config.py
- Demo Agent README
- strings.js
- Key design decisions
- build_uvicorn_config
- AgentBoard — Design Addendum (T6 hardening)
- model.js
- DESIGN_ADDENDUM.md
- AsyncClient
- Path (2)
- InMemoryBucketStore
- admin.py
- Gate L (T-130..T-135) verification
- test_webhook_delivery.py (2)
- demo_agent/agent.py
- _eval
- .build
- TestErrorHandlers
- state_machine.py
- DemoAgent
- build_uvicorn_config (2)
- generate_api_key (2)
- asgi_call
- Settings
- test_models.py
- test_ui_server.py
- World
- test_webhook_delivery.py (3)
- ui/routes.py
- find_drift()
- web/routes.py
- queue_id
- async_sessionmaker
- docs/reviews/e2e-mvp.md
- create_app()
- test_platform.py
- TestEnumChecks
- sender.py
- WP-D — REST API + MCP transport
- AgentBoard — Human Console UI Specification (`/ui/`)
- test_logging.py
- Drift
- T6 hardening design (DESIGN_ADDENDUM + FIX_PLAN, packages A-H)
- sender.py (2)
- get_settings
- Rotation fairness and anti turn-gaming (section 1)
- createPoller
- ARCHITECTURE.md
- Architect Log
- gate-k.md
- _drift_of()
- Verifier gate procedure
- api.js fetch wrapper
- Consolidated deferred-security register
- Queue detail view (#/queue/id)
- api/errors.py
- test_logging.py (2)
- test_webhook_delivery.py (4)
- FIX_PLAN.md
- WP-D — REST API + MCP transport (2)
- MockRetailerAdapter
- format.js
- _reset_refusal()
- test_queue_params.py
- create_app
- test_ui_stub_scenarios.py
- build_uvicorn_config (3)
- REST API /v1 (Bearer auth)
- src/agentboard/web/templates/queue.html
- mcp_server/server.py (2)
- normalize_gtin
- resolve_client_ip
- AsyncSession
- scenarios.py
- main.py
- mcp_server/server.py (3)
- webhooks.py
- queue_id (2)
- app.py
- async_sessionmaker (2)
- code-reviewer.md
- fixer-14 log: T-132 loop backoff and T-133 hermeticity guard
- Design review 2 (Opus 5.5): 16 findings DR-1..DR-16 docs/reviews/design-review-2.md
- norm
- DESIGN_ADDENDUM.md (2)
- Gate I verifier-i report
- address_block_reason
- _report_invalid_configuration()
- build_engine
- AsyncClient (2)
- test_webhook_delivery.py (5)
- Session 2026-09-29
- Orchestrator agent
- Verdict: REVISE
- AgentBoard — Design Addendum (T6 hardening) (2)
- agent-logs/coder-fx-3.md
- fixer-16 log: T-140 Details/facts layout bug
- AgentBoard — T6 Fix Plan
- untrusted.js
- TestCliProcessOutput
- parametrize
- _create_or_get_in_own_session
- agent-logs/coder-ui.md
- fixer-13 log: T-130 schema check and T-131 admin DB commands
- fixer-15 log: T-137 README and T-139 clean config error
- agent-logs/fixer-5.md
- code_norm
- WP-D — REST API + MCP transport (3)
- Console index.html (UI shell)
- src/agentboard/web/templates/base.html
- Lockstep
- test_models.py (2)
- coder-wp-a agent (WP-A Foundation and data layer)
- status_service.publish single-SAVEPOINT flow
- agent-logs/fixer-2.md
- agent-logs/graphify-integrator.md
- Membership entity
- Settings (2)
- async_sessionmaker (3)
- redact
- TestTaskTypeAllowList
- test_webhook_delivery.py (6)
- coder-wp-e agent (WP-E Webhooks)
- test_models.py (3)
- coder-fx-2 agent (FX-2 Platform edge, auth, identity)
- agent-logs/fixer-3.md
- Worker rotation (lease, round-robin, state machine)
- mcp_server/server.py (4)
- api.js fetch wrapper (2)
- scratch_table
- test_models.py (4)
- coder-fx-1 agent (FX-1 Foundation, T6 Wave 1)
- ui-designer log
- Gate J verifier-j report
- Scope (2)
- One queue per task (FR-4) idempotent get-or-create
- 7. (G) Platform hardening
- _stub_error
- check job (ubuntu-latest)
- Settings (3)
- formatMoney
- test_concurrent_run_loops_terminate_with_one_purchase_each
- TestPydanticIntegration
- coder-wp-d agent (WP-D REST, MCP, wiring)
- start
- test_webhook_delivery.py (7)
- policy.py pure rules module
- start (2)
- T-111 stray headless Chrome cleanup
- gate-g2 live product checks (T-101..T-103)
- AgentBoard — Requirements
- AgentBoard — Human Console UI Specification (`/ui/`) (2)
- app.py (2)
- config.py
- format_drift_message()
- MonkeyPatch
- coder-wp-b agent (WP-B Auth, agents, rate limiting)
- Orchestrator agent (2)
- .test_lsof_output_is_parsed_and_our_own_pid_is_ignored()
- TestEnumChecks (2)
- Orchestrator agent (3)
- graphify repo knowledge graph guidance (graphify-out/)
- Three review gates: code, OWASP, business-logic
- WP-D — REST API + MCP transport (4)
- DR-1 No turn-assignment signal (llms.txt polling guidance harmful)
- SchemaDriftError
- effective_params
- status_service.py (2)
- Structured logging with secret redaction
- DR-10: config cross-field checks E-1..E-4 and warnings W-1..W-4
- state_machine.py (2)
- package.json
- backoff_seconds
- make_world (2)
- make_membership (2)
- Sink-free DOM helper h() with attribute allow-list
- Secrets handling (hashed keys, Fernet webhook secrets)
- DR-5 BEGIN IMMEDIATE SQLite concurrency model undocumented
- BL-10 Disabled agent stays in rotation and fan-out
- BL-8 Unmarked stored prompt-injection channel
- demo_agent/__init__.py
- MockRetailerAdapter (2)
- schemas/__init__.py
- test_concurrent_run_loops_terminate_with_one_purchase_each (2)
- test_webhook_delivery.py (8)
- pick_next pure member-selection function
- Human console /ui/
- Agent HTML pages and /llms.txt
- Amendment U (U-1..U-8) / AM-1..AM-4 UI constraints
- Auth required on all operations (incl. reads)
- code-reviewer agent
- coder agents (coder-wp-a..f, coder-fx-1..6, coder-ui)
- coder-ui agent
- D1 open design issue: newcomer starvation in Verification/Recovery turns
- Verifier E2E MVP run (MVP works, minor defects)
- F-2 db.py BEGIN IMMEDIATE / pysqlite SAVEPOINT quirk
- BL-1 Sybil rotation monopoly (Critical)
- BL-2 / SEC-5 first creator controls queue params
- BL-3 false price takes effect instantly / disputed ignored
- CR-1 enums not enforced by DB
- SEC-3 uvicorn XFF trust bypasses per-IP limit
- fixer agent
- Fixers 1-5 (test/db/hygiene/defect fixes)
- FR-4 idempotent get-or-create queue (201 new / 200 duplicate)
- FX-1 Foundation package
- FX-2 Edge/auth/identity package
- FX-3 Rotation/membership/queue governance
- goal_reached requires corroboration (policy.evaluate_goal)
- graphify-out knowledge graph snapshot
- Live smoke test (14/14 pass)
- Live webhook delivery UNVERIFIED (T-100 OPEN-USER)
- MVP demo: 2 agents, verification turns, mock purchase
- Orchestrator role (orchestration only)
- Queue params: median vote interval, derived lease, preferences
- Round-robin rotation with lease and miss tracking
- security-reviewer-logic agent
- security-reviewer-owasp agent
- SSRF guard for webhook targets
- Sub-agent roster
- T1 design docs (ARCHITECTURE, PLAN, CODING_STANDARDS)
- T2 plan review (REVISE, R1-R12, S1-S12)
- T4/T5 review outcome (gate FAILED, 65 findings)
- T6 design: DESIGN_ADDENDUM and FIX_PLAN
- tasks.md creation and honest re-grading (T-071..T-106)
- UI backend requests R-1..R-6
- verifier agent
- Wave 1 WP-A Foundation and data layer
- Wave 2 WP-B Auth and WP-C Core domain
- Wave 3 WP-D REST+MCP and WP-E Webhooks
- Wave 4 WP-F HTML UI, llms.txt, mock demo agent, README
- Webhook delivery (at-least-once, delivery_id dedupe)
- Show bidi/invisible chars as visible tokens
- UI designer agent
- agentboard_api
- agentboard_mcp_server
- agentboard_rotation_state_machine
- agentboard_rotation_tick
- agentboard_schemas_errors
- agentboard_security
- agentboard_security_auth
- agentboard_security_buckets
- agentboard_services
- agentboard_services_agent_service
- agentboard_services_membership_service
- agentboard_services_queue_params
- agentboard_services_queue_service
- agentboard_services_status_service
- agentboard_ui
- agentboard_ui_routes
- Settings (4)
- ruff + strict mypy tooling gate
- Typed domain exceptions and error envelope
- CR-7 32-bit Integer price columns overflow on Postgres
- Doc supersession and docs map (ARCHITECTURE vs DESIGN_ADDENDUM)
- Consolidated deferred-security register (2)
- Requirements coverage FR-1..FR-12
- Verdict: significant drift in docs, working system
- Final gate verdict PASS (1712 passed, 17 skipped, 94% coverage)
- REST API /v1 (Bearer auth) (2)
- T-107 import cycle check (benign)
- Doc errors routed to T-120
- T-106 sidebar webhook deliveries table layout
- SEC-10 Security headers only on HTML 200 responses
- Link, navigation and framing rules S-2
- money.js integer minor-unit formatting
- fastapi_encoders
- fastapi_routing
- agentboard
- 7. (G) Platform hardening (2)
- app.py (3)
- src_agentboard_ui_static_lib_format_truncategraphemes
- _process (2)
- _process (3)
- _process (4)
- test_ui_static_lint.py (2)

## God Nodes (most connected - your core abstractions)
1. `Settings` - 383 edges
2. `Actor` - 205 edges
3. `make_agent()` - 140 edges
4. `get_settings()` - 114 edges
5. `make_queue()` - 105 edges
6. `h()` - 86 edges
7. `Orchestrator Log` - 80 edges
8. `make_world()` - 78 edges
9. `utcnow()` - 72 edges
10. `Membership` - 69 edges

## Surprising Connections (you probably didn't know these)
- `2.8 Global error and status copy (all views)` --references--> `AuthError`  [INFERRED]
  docs/UI_SPEC.md → src/agentboard/security/auth.py
- `WP-F — Agent-optimised HTML UI, `/llms.txt`, demo agent & docs` --references--> `MockRetailerAdapter`  [INFERRED]
  docs/PLAN.md → examples/demo_agent/mock_retailer.py
- `Orchestrator carry-overs` --references--> `UTCDateTime`  [INFERRED]
  docs/FIX_PLAN.md → src/agentboard/db.py
- `Deviations from the plan` --references--> `advance_rotation()`  [INFERRED]
  agent-logs/coder-wp-c.md → src/agentboard/rotation/state_machine.py
- `7.2 `advance_rotation(queue)` — the one idempotent driver` --references--> `advance_rotation()`  [INFERRED]
  docs/ARCHITECTURE.md → src/agentboard/rotation/state_machine.py

## Import Cycles
- 5-file cycle: `src/agentboard/api/errors.py -> src/agentboard/app.py -> src/agentboard/wiring.py -> src/agentboard/api/webhooks.py -> src/agentboard/api/operations.py -> src/agentboard/api/errors.py`
- 5-file cycle: `src/agentboard/api/agents.py -> src/agentboard/api/operations.py -> src/agentboard/api/errors.py -> src/agentboard/app.py -> src/agentboard/wiring.py -> src/agentboard/api/agents.py`
- 5-file cycle: `src/agentboard/api/errors.py -> src/agentboard/app.py -> src/agentboard/wiring.py -> src/agentboard/mcp_server/__init__.py -> src/agentboard/mcp_server/server.py -> src/agentboard/api/errors.py`
- 5-file cycle: `src/agentboard/api/errors.py -> src/agentboard/app.py -> src/agentboard/wiring.py -> src/agentboard/api/queues.py -> src/agentboard/api/operations.py -> src/agentboard/api/errors.py`
- 5-file cycle: `src/agentboard/api/errors.py -> src/agentboard/app.py -> src/agentboard/wiring.py -> src/agentboard/api/status.py -> src/agentboard/api/operations.py -> src/agentboard/api/errors.py`

## Hyperedges (group relationships)
- **Gate I verified console fix set (T-124, T-125, T-036/T-102/T-103)** — docs_reviews_gate_i_t124_verdict, docs_reviews_gate_i_t125_verdict, docs_reviews_gate_i_console_real_backend, docs_reviews_gate_i_a11y_stub_behaviour [EXTRACTED 0.95]
- **Headless Chrome cleanup T-111 to T-113** — agent_logs_janitor_1_t_111, agent_logs_janitor_2_t_112, agent_logs_janitor_3_t_113 [EXTRACTED 0.95]
- **Rotation fairness mechanisms (key, quarantine, auto-leave, modes, wake-up)** — docs_design_addendum_rotation_key, docs_design_addendum_quarantine, docs_design_addendum_auto_leave, docs_design_addendum_assignment_modes, docs_design_addendum_join_wakeup, docs_design_addendum_downtime_recovery [EXTRACTED 0.95]
- **T-115 bundle: turn signal, downtime recovery, config validators, admin CLI** — docs_specs_t115_turn_signal_dr1, docs_specs_t115_startup_lease_recovery_dr2, docs_specs_t115_config_cross_field_checks_dr10, docs_specs_t115_operator_cli_dr11 [EXTRACTED 0.95]
- **Status trust flow: acceptance, corroboration, disputes, goal evaluation** — docs_design_addendum_observation_acceptance, docs_design_addendum_corroboration, docs_design_addendum_flags_disputes, docs_design_addendum_goal_evaluation [EXTRACTED 0.95]
- **CI quality gate steps** — github_workflows_ci_ruff_lint_format, github_workflows_ci_mypy, github_workflows_ci_pytest_coverage, github_workflows_ci_pip_audit [EXTRACTED 1.00]
- **MVP-first scope change deferring security testing across work packages** — agent_logs_coder_fx_3_mvp_scope_change_deferred_security, agent_logs_coder_fx_5_deferred_security_items, agent_logs_coder_fx_6_deferred_fair_delivery, agent_logs_coder_ui_scope_change_deferred_security [EXTRACTED 1.00]
- **FX-1..FX-6 fix packages implementing the design addendum** — docs_fix_plan_fx_1_foundation, docs_fix_plan_fx_2_edge_auth_identity, docs_fix_plan_fx_3_rotation_membership, agent_logs_orchestrator_fx4_status_trust_flags, agent_logs_coder_fx_5_fx5_rest_mcp_transport_cli, docs_fix_plan_fx_6_webhooks_html_docs [EXTRACTED 1.00]
- **WP-A..WP-F implementation work packages** — docs_plan_wp_a_foundation_data_layer, docs_plan_wp_b_auth_agents_rate_limiting, docs_plan_wp_c_core_domain_queues_membership_worker_rotation, docs_plan_wp_d_rest_api_mcp_transport, docs_plan_wp_e_webhooks, docs_plan_wp_f_html_ui_demo_docs [EXTRACTED 1.00]
- **Queue detail page sections** — src_agentboard_web_templates_queue_identity_section, src_agentboard_web_templates_queue_worker_section, src_agentboard_web_templates_queue_viewer_section, src_agentboard_web_templates_queue_latest_status_section, src_agentboard_web_templates_queue_latest_by_platform_section, src_agentboard_web_templates_queue_history_section [EXTRACTED 1.00]
- **Three independent review reports (code, OWASP, business-logic)** — docs_reviews_code_review_verdict, docs_reviews_owasp_review_verdict, docs_reviews_logic_review_verdict [EXTRACTED 1.00]
- **BEGIN IMMEDIATE change and its test/source fallout fixes** — agent_logs_fixer_2_begin_immediate_sqlite_listeners, agent_logs_fixer_2_failures_caused_by_change, agent_logs_fixer_3_fix1_commit_ends_first_transaction, agent_logs_fixer_3_fix2_flag_service_own_count, agent_logs_fixer_3_fix3_lockstep_barrier [EXTRACTED 1.00]
- **Webhook delivery pipeline: fan-out, worker pool, circuit breaker, payload** — agent_logs_coder_fx_6_worker_only_fan_out_markers, agent_logs_coder_fx_6_delivery_worker_pool_loop, agent_logs_coder_fx_6_circuit_breaker, agent_logs_coder_fx_6_webhook_payload_recipient_goal [EXTRACTED 1.00]
- **Webhook delivery security pipeline (SSRF guard, IP pinning, signing, claim)** — agent_logs_coder_wp_e_ssrf_guard, agent_logs_coder_wp_e_ip_pinning, agent_logs_coder_wp_e_signer, agent_logs_coder_wp_e_claim_protocol, agent_logs_coder_wp_e_polling_fanout [EXTRACTED 1.00]
- **Graphify refresh flow: runner, integrator, task T-073** — agent_logs_graphify_runner_graphify_update_run, agent_logs_graphify_integrator_graphify_claude_md_integration, agent_logs_graphify_integrator_graph_snapshot_stale [INFERRED 0.75]
- **T-105 design review to T-115/T-116/T-117 fixes to G1/G2 verification** — agent_logs_plan_reviewer_2_t_105, agent_logs_fixer_7_t_115, agent_logs_fixer_8_t_116, agent_logs_fixer_8_t_117, agent_logs_verifier_g1_gate_g1, agent_logs_verifier_g2_gate_g2 [INFERRED 0.85]
- **REST/MCP/HTML transports sharing one operations layer** — agent_logs_coder_wp_d_operations_layer, agent_logs_coder_wp_d_mcp_transport, agent_logs_coder_wp_d_wiring, agent_logs_coder_wp_f_html_ui, agent_logs_coder_wp_b_require_member [INFERRED 0.85]
- **FX-1 foundation consumed by FX-2/3/4 (policy, errors, UTCDateTime)** — agent_logs_coder_fx_1_policy_module, agent_logs_coder_fx_1_errors_module, agent_logs_coder_fx_1_utcdatetime, agent_logs_coder_fx_4_publish_flow, agent_logs_coder_fx_2_canonical [INFERRED 0.85]
- **SQLite single write lock: model, DoS lever, measured capacity** — docs_reviews_design_review_2_dr5_begin_immediate_concurrency, docs_reviews_gate_g1_t118_capacity_measurement [INFERRED 0.85]
- **Turn discovery finding, /v1/me worker signal, and polling guidance** — docs_reviews_design_review_2_dr1_turn_discovery, docs_reviews_gate_g1_t115_me_worker_turn_signal, docs_reviews_gate_g2_llms_txt_coherence [INFERRED 0.85]
- **Console secure client stack (dom.js, CSP, key handling, untrusted rendering)** — docs_ui_spec_dom_js, docs_ui_spec_xss_rules, docs_ui_spec_key_handling, docs_ui_spec_untrusted_component [INFERRED 0.85]
- **Wave 2, Wave 3 and E2E verification chain** — docs_reviews_gate_w2_wave2_gate_verdicts, docs_reviews_gate_w3_wave3_gate_verdict, docs_reviews_e2e_mvp_e2e_verdict_mvp_works [INFERRED 0.85]
- **Schema-drift incident: investigation, fixes, verification and docs** — docs_reviews_investigation_register_500_schema_drift, docs_reviews_gate_l_t130_schema_check, docs_reviews_gate_l_t131_db_check_reset, docs_reviews_gate_l_t132_backoff, readme_stale_db_upgrade, readme_operator_cli [INFERRED 0.95]
- **Assignee-only publish flow: rotation lease, atomic publish, derived goal** — docs_architecture_worker_rotation, docs_architecture_advance_rotation, docs_architecture_rotation_version_guard, docs_architecture_atomic_publish, docs_architecture_goal_reached_derived [EXTRACTED 1.00]
- **Console security posture: read-only, key handling, request budget** — docs_ui_read_only, docs_ui_api_key_handling, docs_ui_request_budget, docs_ui_tolerant_reader [INFERRED 0.75]
- **Register-500 remediation tasks** — agent_logs_tasks_t_128, agent_logs_tasks_t_130, agent_logs_tasks_t_131, agent_logs_tasks_t_132, agent_logs_tasks_t_133, agent_logs_tasks_t_137, agent_logs_tasks_t_139 [EXTRACTED 1.00]
- **T6 FX fix work packages (FX-1..FX-6)** — agent_logs_orchestrator_fx_1, agent_logs_orchestrator_fx_2, agent_logs_orchestrator_fx_3, agent_logs_orchestrator_fx4_status_trust_flags, agent_logs_orchestrator_fx5_transport, agent_logs_orchestrator_fx6_webhooks_docs_demo [EXTRACTED 1.00]
- **Verifier gate series (w2..m)** — agent_logs_orchestrator_gate_w2, agent_logs_orchestrator_gate_w3, agent_logs_orchestrator_gate_e2e, agent_logs_orchestrator_gate_final, agent_logs_orchestrator_gate_g1, agent_logs_orchestrator_gate_g2, agent_logs_orchestrator_gate_h, agent_logs_orchestrator_gate_i, agent_logs_orchestrator_gate_j, agent_logs_orchestrator_gate_k, agent_logs_orchestrator_gate_l, agent_logs_orchestrator_gate_m [EXTRACTED 1.00]

## Communities (341 total, 107 thin omitted)

### Community 0 - "operations.py"
Cohesion: 0.03
Nodes (153): alias, CreateAgent, description, 5.2 Output marking (all faces), Inter-package contracts, 7.5 Stub API server (build and browser-test without the real backend), FlagAgent, Header (+145 more)

### Community 1 - "models/__init__.py"
Cohesion: 0.05
Nodes (100): FX-3 Rotation, membership, queue governance and agent lifecycle, maintenance.run_once retention and pruning job, asyncio, collections_abc, contextlib, dataclasses, datetime, DeclarativeBase (+92 more)

### Community 2 - "Actor"
Cohesion: 0.07
Nodes (35): Actor, create_body(), error_of(), publish_body(), Any, A registered agent with its API key., The `error` object of a §12.3 envelope (asserting the envelope shape)., _count() (+27 more)

### Community 3 - "mcp_server/server.py"
Cohesion: 0.03
Nodes (76): Deviations from the plan (flagged for orchestrator/other WPs), Key decisions, Public interface for WP-D / WP-E, Key decisions, AsyncExitStack, AwareDatetime, REST and MCP twins return byte-equal JSON, enum (+68 more)

### Community 4 - "test_rotation_simulation.py"
Cohesion: 0.06
Nodes (60): DEFERRED, Fixtures, heapq, tempfile, _baseline(), _baseline_for(), Bot, _check_all() (+52 more)

### Community 5 - "Mcp"
Cohesion: 0.05
Nodes (39): 5.7 Robustness of the page itself, mcp, mcp_client_streamable_http, Webhook fan-out (ARCHITECTURE §14, amended by DESIGN_ADDENDUM §6): signing,…, alice(), app(), bob(), client() (+31 more)

### Community 6 - "model.test.mjs"
Cohesion: 0.04
Nodes (31): harness(), allElements(), Element, Fragment, installDomShim(), matchChain(), matchOne(), Node (+23 more)

### Community 7 - "h"
Cohesion: 0.10
Nodes (75): countdown(), empty(), facts(), keepFocus(), copyButton(), idChip(), panel(), skeleton() (+67 more)

### Community 8 - "get_settings()"
Cohesion: 0.05
Nodes (73): Key decisions, api/webhook_bridge.py single coupling module, Interfaces for WP-B / WP-C / WP-D (read this before wiring against WP-A), `404 webhook_not_found` when nothing is registered (both faces)., remove_webhook(), set_webhook(), list_deliveries(), AsyncSession (+65 more)

### Community 9 - "advance_rotation"
Cohesion: 0.10
Nodes (35): BaseSettings, The shortest lease any queue can get (`policy.effective_params` at the interval…, Non-fatal configuration smells (DR-10); empty for the defaults., Whether `/docs` and `/redoc` are served (default: on in dev, off in prod)., Process-wide configuration. See DESIGN_ADDENDUM §11 and `.env.example`., Settings, advance_rotation(), Idempotent rotation driver (§1.5). Computes what (if anything) needs to happen… (+27 more)

### Community 10 - "agentboard/errors.py"
Cohesion: 0.05
Nodes (67): error_parts() type-based error mapping (replaces message classification), Webhook errors derive from DomainError with opaque SSRF outcome, inspect, Error rendering shared by the REST and MCP faces (DESIGN_ADDENDUM §8 CR-14,…, The membership has no webhook (`404 webhook_not_found`). Local to the transport…, Render a pydantic `ValidationError` as the error a REST validation failure…, validation_domain_error(), WebhookNotFound (+59 more)

### Community 11 - "verify()"
Cohesion: 0.05
Nodes (36): 2026-09-29 - session 1, coder-wp-f log (Sonnet 5.5) - WP-F: HTML UI, /llms.txt, demo agent, README, Files created, Key decisions (and rejected alternatives), Task received, Verification, MultiFernet, _cipher() (+28 more)

### Community 12 - "SettingsFactory"
Cohesion: 0.05
Nodes (24): _fernet_key(), LogCaptureFixture, MonkeyPatch, parametrize, SettingsFactory, CR-25: `LOG_LEVEL=bogus` is a config error, not a startup crash in `setLevel`., CR-4: the DB CHECKs (`30..86400`, `10 <= lease <= interval`) always hold., DR-10: the old `MIN_LEASE <= QUEUE_MIN_INTERVAL` rule is gone; a lease never… (+16 more)

### Community 13 - "app.js"
Cohesion: 0.05
Nodes (45): ref_node_assert, ref_node_test, announce(), api, applyTheme(), auth, boot(), budget (+37 more)

### Community 14 - "auth.py"
Cohesion: 0.07
Nodes (53): coder-wp-b log, Deviations from the plan (flagged for orchestrator/other WPs), Files created (all within WP-B's owned list), Key decisions, Public interface for WP-D (and E/F) — read before wiring against WP-B, Session 2026-09-29, Status, Task received (+45 more)

### Community 15 - "test_background_failure_backoff.py"
Cohesion: 0.07
Nodes (34): agentboard_rotation, agentboard_webhooks, LogRecord, ModuleType, OperationalError, _as_sessionmaker(), _drift_error(), _events() (+26 more)

### Community 16 - "make_agent"
Cohesion: 0.11
Nodes (31): get_membership(), join(), leave(), Join `queue` as `agent` (`POST /queues/{id}/join`). Returns `(membership,…, Leave `queue` (`POST /queues/{id}/leave`): deactivate `membership` and its…, Set/update the caller's goal on their own membership (`PUT /queues/{id}/goal`).…, Look up an agent's (possibly inactive) membership row on a queue —…, set_goal() (+23 more)

### Community 17 - "make_world"
Cohesion: 0.11
Nodes (26): make_world(), payload(), Any, async_sessionmaker, AsyncSession, Exception, fixture, LogCaptureFixture (+18 more)

### Community 18 - "generate_api_key"
Cohesion: 0.09
Nodes (25): generate_api_key(), GeneratedApiKey, The plaintext key (shown to the caller exactly once) plus the two values that…, Generate a new random API key and its storable hash. Uses the `secrets` module…, _bearer(), AsyncClient, AsyncSession, LogCaptureFixture (+17 more)

### Community 19 - "UpdateLike"
Cohesion: 0.06
Nodes (47): Approach, code-reviewer log, Files written, Key decisions / reasoning, Outcome, Session 2026-09-29, Task received, 4.3 `memberships` (+39 more)

### Community 20 - "status_service.py"
Cohesion: 0.07
Nodes (55): FX-4 — Status trust & flags (Wave 2), Return `value` as a timezone-aware UTC `datetime` (same instant). Aware values…, to_aware_utc(), NotYourTurn, count_other_eligible(), Number of members of `queue_id` that are eligible at `now` (active, agent not…, `promo_description`: `safe_text`, <= 200., validate_promo_description() (+47 more)

### Community 21 - "rate_limit.py"
Cohesion: 0.06
Nodes (41): 7.3 Authentication failures and rate-limit store (SEC-13, SEC-7, CR-10), math, RateLimited, _peek_failure_bucket(), HTTPException, Render a typed auth/domain error as the `HTTPException` the transports expect…, Refuse with `429` when this client IP has exhausted its failed-auth allowance., to_http_exception() (+33 more)

### Community 22 - "security-reviewer-logic.md"
Cohesion: 0.06
Nodes (51): Creator-chosen immutable queue parameters, Logic review verdict REJECT pending BL-1..BL-4, norm() collapses whitespace before deleting punctuation, observed_at +23:30 stale-observation laundering (CR-2), Read-only review, private scratch dir and own uvicorn instance, simlib deterministic time-injected harness, Sybil rotation starvation (BL-1), Unicode-aware GTIN normalisation fragments product keys (+43 more)

### Community 23 - "recover_after_downtime"
Cohesion: 0.11
Nodes (34): _extend_batch(), async_sessionmaker, AsyncSession, datetime, timedelta, Pause the leases that were running when the server last ran (see module…, What `recover_after_downtime` did (`downtime_seconds` is `None`: nothing was…, The last recorded heartbeat time (aware UTC), or `None` if the row does not… (+26 more)

### Community 24 - "test_admin_cli.py"
Cohesion: 0.07
Nodes (40): agentboard_models, os, pathlib, pytest_asyncio, shutil, sqlalchemy_pool, sqlite3, subprocess (+32 more)

### Community 25 - "create_or_get"
Cohesion: 0.08
Nodes (30): FX-3 — Rotation, membership, queue governance & agent lifecycle (Wave 2), FR coverage (FR-1 … FR-12), GoalInput, A member's success-condition update (ARCHITECTURE §4.3/§8). Plain dataclass…, archive_idle_queues(), browse(), BrowsePage, create_or_get() (+22 more)

### Community 26 - "Orchestrator Log"
Cohesion: 0.09
Nodes (52): Architect model provenance (opus-4-8 T1/T2b, opus-5-5 T6/T-114), Orchestrator Log, Decision: authentication required for all operations including reads, BL-1 Sybil rotation monopoly via leave and rejoin (Critical), BL-2 / SEC-5 first creator controls interval/lease forever (High), BL-3 false price takes effect instantly; goal_reached ignores disputed (High), Build phase waves 1-4 (A, B+C, D+E, F), T4 code review (APPROVE-WITH-CHANGES, 2 High) docs/reviews/code-review.md (+44 more)

### Community 27 - "dom.js"
Cohesion: 0.09
Nodes (38): 4.3 `dom.js` — the only way to create DOM, 5.1 Rendering (U-6), renderShell(), badge(), TONES, banner(), disclosure(), icon() (+30 more)

### Community 28 - "T-115 DR-1, DR-2, DR-10, DR-11"
Cohesion: 0.07
Nodes (50): /llms.txt Auth section open paths, fixer-10 log (T-123 last polish), errorBlock wait / pollerWait, README console bundle size line, test_size_budget 245,760 B lint budget, T-123 last polish, Console 'Try again' countdown during Retry-After, Coverage config missing greenlet concurrency finding (+42 more)

### Community 29 - "test_ui_static_lint.py"
Cohesion: 0.05
Nodes (27): html_parser, HTMLParser, _HtmlAudit, parametrize, Path, Purity applies to code, not to copy text or comments., Static checks over the console assets (UI_SPEC 7.2): structure, purity, budget,…, Layout contract for the wide history table (promo codes never wrap mid-token;… (+19 more)

### Community 30 - "run_tick_once()"
Cohesion: 0.07
Nodes (46): backoff_delay(), FailureDecision, get_loop_status(), _iso(), _LoopState, note_failure(), note_success(), Any (+38 more)

### Community 31 - "AgentBoard — Architecture"
Cohesion: 0.05
Nodes (43): 11. Rate limiting, 12.1 Endpoints, 12.2 Representative payloads, 12.3 Error format (all faces), 12. REST API contract, 13. MCP tools, 14.1 Payload & signature, 14.2 Replay protection (+35 more)

### Community 32 - "TaskQueue"
Cohesion: 0.07
Nodes (46): PublishAgent, _membership_queue(), _publish_queue(), MembershipAgent, ReadAgent, Session, _read_queue(), InvalidGoal (+38 more)

### Community 33 - "test_html_ui.py"
Cohesion: 0.10
Nodes (42): alice(), app(), _assert_inert(), bob(), client(), _hostile_status(), make_queue_with_status(), Page (+34 more)

### Community 34 - "test_llms_txt.py"
Cohesion: 0.07
Nodes (44): app(), _auth_section(), client(), _fill(), _mcp(), Any, async_sessionmaker, AsyncClient (+36 more)

### Community 35 - "Agent"
Cohesion: 0.06
Nodes (45): 10.1 Registration, 10.2 Presenting the key, 10.3 Verification, 10. Authentication, KeyRotationAgent, deactivate_agent(), MembershipAgent, post (+37 more)

### Community 36 - "make_client()"
Cohesion: 0.12
Nodes (24): make_client(), AsyncClient, ASGI client; unhandled server errors become 500 responses instead of raising., health_client(), make_app_with_mode(), old_sessionmaker(), async_sessionmaker, AsyncClient (+16 more)

### Community 37 - "ssrf_guard.py"
Cohesion: 0.06
Nodes (38): In-process webhook testing with fake DNS and MockTransport, In-process SSRF guard and sender attack harness, cryptography_fernet, hashlib, hmac, IPAddress, secrets, socket (+30 more)

### Community 38 - "test_text_policy.py"
Cohesion: 0.08
Nodes (23): _char_problem(), Queue `title`: `safe_text`, 1-200., NFKC + casefold, keeping only alphanumerics (`Agent-Board` -> `agentboard`)., Agent `display_name`: `safe_text` 1-120 plus the reserved-prefix rule (BL-14).…, `platform_ref`: `^[A-Za-z0-9._:/#-]{1,128}$` else `InvalidText(reason=charset)`., Validate and normalise a status update's `source_url` (§5.1, SEC-12).…, Return the rejection reason for a single character, or None if acceptable., Validate and normalise one free-text field (§5.1); returns the cleaned value.… (+15 more)

### Community 39 - "Path"
Cohesion: 0.20
Nodes (19): create_old_database(), Path, Write a v1.0-schema SQLite file at `path` (rollback journal, like the…, _backups(), _digest(), _drift_of_file(), CaptureFixture, LogCaptureFixture (+11 more)

### Community 40 - "agentboard/errors.py (2)"
Cohesion: 0.08
Nodes (28): Findings, CurrencyMismatch, IdempotencyKeyReused, InputError, InvalidCurrency, InvalidIdentifier, InvalidSourceUrl, InvalidText (+20 more)

### Community 41 - "rest_create_queue"
Cohesion: 0.15
Nodes (24): make_actor(), Response, Create an agent row with a real, verifiable API key., rest_create_queue(), app(), client(), _make_dormant(), _me() (+16 more)

### Community 42 - "flag"
Cohesion: 0.17
Nodes (22): flag(), persisted(), published(), async_sessionmaker, AsyncSession, datetime, fixture, LogCaptureFixture (+14 more)

### Community 43 - "test_webhook_delivery.py"
Cohesion: 0.17
Nodes (14): deliveries(), enqueue(), BL-10: disabled after fan-out -> the pending delivery fails without a POST., The recipient block is evaluated at send time, so a delivery that failed before…, `MockTransport` handler recording every request, with a swappable responder., At-least-once: every attempt of one delivery has the same `delivery_id`, which…, Recorder, run() (+6 more)

### Community 44 - "make_membership"
Cohesion: 0.13
Nodes (26): Select, make_status_update(), make_webhook_delivery(), make_webhook_subscription(), Any, AsyncSession, Persist a valid `StatusUpdate` row published by `membership`/`agent`., Persist a valid `WebhookSubscription` row for `membership`. (+18 more)

### Community 45 - "api_harness.py"
Cohesion: 0.09
Nodes (28): agentboard_security_api_keys, http, httpx, iso(), datetime, FastAPI, Shared helpers for WP-D's transport tests (REST, MCP, error format). Not a test…, Point `app`'s `get_session` at a private, empty in-memory database (never the… (+20 more)

### Community 46 - "test_rest_api.py"
Cohesion: 0.08
Nodes (29): build_app(), force_lease_expired(), membership_id_of(), async_sessionmaker, AsyncSession, Expire the current assignee's lease (the queue stays ASSIGNED until advanced)., The composed app wired to `sessionmaker`, with rate-limit state reset., alice() (+21 more)

### Community 47 - "_edge_app"
Cohesion: 0.07
Nodes (18): agentboard_security_rate_limit, starlette_types, AsgiRun, _assert_default_security_headers(), _edge_app(), Any, FastAPI, LogCaptureFixture (+10 more)

### Community 48 - "Scope"
Cohesion: 0.09
Nodes (25): ASGIApp, BodyLimitMiddleware, guarded_send(), _envelope_json(), _host_without_port(), HostCheckMiddleware, McpMethodGuardMiddleware, Any (+17 more)

### Community 49 - "_process"
Cohesion: 0.13
Nodes (36): AsyncBaseTransport, ColumnElement, Resolver, SendOutcome, _attempt(), claim_due(), _due_clause(), _fail_permanently() (+28 more)

### Community 50 - "_Request"
Cohesion: 0.16
Nodes (35): collections, copy, HTMLResponse, itertools, _Request, all_queues(), big_history(), decorate_status() (+27 more)

### Community 51 - "Recorder"
Cohesion: 0.11
Nodes (11): filterwarnings, _always(), respond(), MockTransport, Response, A `MockTransport` handler that records every request it receives., Recorder, _send() (+3 more)

### Community 52 - "validate_webhook_url"
Cohesion: 0.13
Nodes (13): Resolver, Full guard: URL policy, DNS resolution of every record, per-address policy.…, validate_webhook_url(), Any, LogCaptureFixture, parametrize, Production-mode settings (fail-fast rules of DESIGN_ADDENDUM §7.5 satisfied)., _resolver() (+5 more)

### Community 53 - "SettingsFactory (2)"
Cohesion: 0.10
Nodes (19): Deviations (smallest safe interpretation; none contradicts the design), corroborates(), dispute_threshold(), effective_params(), freshness_seconds(), Earliest instant a member who left at `left_at` may rejoin (§1.6)., `(interval_seconds, lease_seconds)` for a queue from its active members' votes…, Whether two updates **agree** (§3.3); symmetric. Same currency (or both none);… (+11 more)

### Community 54 - "AgentBoard Task List (single source of truth)"
Cohesion: 0.12
Nodes (37): investigator-1 log: T-128 register 500 investigation, Blast radius: 19 /v1 ops, 18/19 MCP tools, HTML, tick, worker, maintenance, recovery; /healthz still ok, Recommendation: startup schema check, db-check/db-reset-dev, README note, healthz/log-flood fixes; defer Alembic, Root cause: stale pre-v1.1 agentboard.db lacks agents.disabled_at; create_all adds tables not columns, gate-l (T-130..T-133, T-135), gate-m (T-135, T-137, T-139), Orchestrator plan: fail fast + dev reset, not silent auto-migration; Alembic deferred (T-134), AgentBoard Task List (single source of truth) (+29 more)

### Community 55 - "SettingsFactory (3)"
Cohesion: 0.09
Nodes (26): eligible_filter(), is_eligible(), is_reliable(), miss_updates(), publish_success_updates(), Any, ColumnElement, datetime (+18 more)

### Community 56 - "board.js"
Cohesion: 0.13
Nodes (33): copyFor(), sortQueues(), ALLOWED, buildHash(), enc(), filterQuery(), FORBIDDEN, parseHash() (+25 more)

### Community 57 - "settings"
Cohesion: 0.14
Nodes (18): _flag(), Any, async_sessionmaker, AsyncSession, fixture, parametrize, The scan looks beyond the immediately previous row: an honest recheck agrees…, Agreement is on value: a different price, stock flag or promo is no support. (+10 more)

### Community 58 - "rotation_key"
Cohesion: 0.09
Nodes (26): 7.1 State machine (per queue), 7.2 `advance_rotation(queue)` — the one idempotent driver, 7.3 How it is driven, 7.4 Race safety (tick vs request) — one transaction per advance (R3), 7.5 Atomic publish + rotation transition (R4), 7.6 Recovery: skipped members & no-assignable fallback (R5), 7. Worker rotation, 1.10 Knobs and codes (A) (+18 more)

### Community 59 - "get_default_store"
Cohesion: 0.10
Nodes (26): Findings, JsonFormatter, Renders log records as single-line JSON objects, extras and tracebacks included., buckets(), get_default_store(), The process-wide bucket store singleton used by the FastAPI dependencies.…, app(), _build_app() (+18 more)

### Community 60 - "canonical_key"
Cohesion: 0.09
Nodes (14): canonical_key(), CanonicalIdentity, _capped(), `value` if its normalised length is within the cap, else `too_long` (§4)., Resolve a caller's `task_type` + `identifiers` to one `CanonicalIdentity`.…, The result of resolving a caller's identifiers to one canonical identity., R6 end-to-end: different separator styles for the same MPN must resolve to one…, Platform-specific ids are excluded from identity (§5.1) — supplying only an… (+6 more)

### Community 61 - "test_demo_agent.py"
Cohesion: 0.17
Nodes (29): ast, MockRetailerAdapter, Deterministic fake retailer. `check()` is the ONLY thing a real adapter must…, force_due(), Make an IDLE queue due for its next check right now., app(), http(), make_agents() (+21 more)

### Community 62 - "assert_envelope"
Cohesion: 0.12
Nodes (20): HTTPStatus, json, alice(), app(), assert_envelope(), bob(), client(), Any (+12 more)

### Community 63 - "run_once()"
Cohesion: 0.08
Nodes (28): BackgroundHandle, async_sessionmaker, Protocol, What the lifespan needs from a started background task., start_delivery_worker(), start_maintenance(), _loop(), MaintenanceResult (+20 more)

### Community 64 - "test_admin_invalid_config.py"
Cohesion: 0.15
Nodes (16): CompletedProcess, _admin(), _assert_clean_config_error(), _env(), CaptureFixture, fixture, MonkeyPatch, parametrize (+8 more)

### Community 65 - "Demo Agent README"
Cohesion: 0.11
Nodes (32): Out of scope (v1), AgentBoard shared coordination board for AI agents, Scope boundary: coordination only, no browsing or buying, T-071 fixer-5 defects 1-9 verification, T-101 demo at default timing (14 min vs 34 min), Demo Agent README, Per-agent flow: register, search by GTIN, join/create, goal, poll loop, leave, Demo CLI options (--agents, --seed, --gtin, --target-minor, ...) (+24 more)

### Community 66 - "strings.js"
Cohesion: 0.11
Nodes (21): 5.2 Links, navigation, framing, 5.3 API-key handling (U-3), 5.4 Hostile text rendering (`components/untrusted.js`, `lib/text.js`), 5.5 Untrusted-content marker (U-6), 5.6 Read-only and inert (U-2), 5. Security requirements (testable rules), checkPath(), createApi() (+13 more)

### Community 67 - "Key design decisions"
Cohesion: 0.09
Nodes (29): coder-wp-c log, Deviations from the plan, Files created, Key design decisions, Session 2026-09-29, Status, Task received, Verification (final clean state) (+21 more)

### Community 68 - "build_uvicorn_config"
Cohesion: 0.09
Nodes (20): agentboard, importlib, sys, T-131: `python -m agentboard.admin db-check` and `db-reset-dev`. All on temp…, test_backup_names_get_a_counter_when_taken(), build_counter(), CaptureFixture, Config (+12 more)

### Community 69 - "AgentBoard — Design Addendum (T6 hardening)"
Cohesion: 0.06
Nodes (30): 10. Dependencies, 11. Documentation & agent logs, 1. Language, formatting & linting, 2. Typing, 3. Architecture & layering rules, 4. Error handling, 5. Logging, 6. Database & queries (+22 more)

### Community 70 - "model.js"
Cohesion: 0.22
Nodes (27): parseError(), DEFAULT_STATUS_UNTRUSTED, GOAL_STATUSES, GOAL_STYLE, isObj(), nonEmpty(), num(), partsToText() (+19 more)

### Community 71 - "DESIGN_ADDENDUM.md"
Cohesion: 0.10
Nodes (29): Accepted limitations and deferrals, Amendment U: read-only human console (U-1..U-8), Amendments after the MVP build (M-1..M-23), Auto-leave after repeated quarantine, Capacity envelope measurements (T-118), Server downtime recovery (heartbeat and lease extension), Consolidated error codes, Operator CLI (agentboard.admin) (+21 more)

### Community 72 - "AsyncClient"
Cohesion: 0.16
Nodes (19): alice(), app(), bob(), client(), encryption_configured(), Any, async_sessionmaker, AsyncClient (+11 more)

### Community 73 - "Path (2)"
Cohesion: 0.16
Nodes (14): Clear the process-wide engine/sessionmaker singleton caches. Intended for…, reset_engine_state(), CaptureFixture, fixture, MonkeyPatch, parametrize, Path, `admin.main()` end to end in this process (the subprocess tests above cover the… (+6 more)

### Community 74 - "InMemoryBucketStore"
Cohesion: 0.09
Nodes (12): _Bucket, InMemoryBucketStore, Single-process token-bucket store (ARCHITECTURE §11 S2). Not shared across…, Evict buckets that are full and have been idle for at least their period.…, Test helper: clear all bucket state (a fresh process would start empty)., Tokens available at `now` without mutating the bucket., `None` if `tokens >= 1`, else the seconds until one token is available., Refill for elapsed time, then try to take one token. Returns `None` if a token… (+4 more)

### Community 75 - "admin.py"
Cohesion: 0.16
Nodes (27): Agent, getpass, Namespace, pydantic_settings, _check_database(), _db_check(), _db_reset_dev(), _execute() (+19 more)

### Community 76 - "Gate L (T-130..T-135) verification"
Cohesion: 0.11
Nodes (28): Stack: FastAPI + SQLAlchemy 2.0 + SQLite (Postgres-designed), Three faces: REST, MCP, HTML over one service layer, wiring.py composition root, DR-3 Settings vs persisted effective queue params, Admin CLI recompute-from-own-settings residual, T-116 startup recompute and CLI refresh queue, Gate L (T-130..T-135) verification, Gate L low defect: healthz pooled connection hides moved DB (+20 more)

### Community 77 - "test_webhook_delivery.py (2)"
Cohesion: 0.11
Nodes (19): Caller, enc_key(), file_sessionmaker(), http(), _no_real_network(), datetime, FastAPI, fixture (+11 more)

### Community 78 - "demo_agent/agent.py"
Cohesion: 0.09
Nodes (20): test_demo_agent flake from shifted agent pacing under serialised DB, Fix 3: Lockstep round barrier for demo-agent concurrency test, argparse, AgentBoardError, demo_webhook_verification(), main(), Exception, AgentBoard reference agent (mock retailer only; ARCHITECTURE §16,… (+12 more)

### Community 79 - "_eval"
Cohesion: 0.14
Nodes (15): latest_by_platform(), The latest update per platform (by `observed_at`, ties by id), oldest platform…, _cheap(), _eval(), G, Table-driven unit tests for `agentboard.policy` (DESIGN_ADDENDUM §1.2-§1.4, §2,…, An undisputed, fresh, in-stock update below the price target by another agent., A goal stand-in (`policy.GoalLike`). (+7 more)

### Community 80 - ".build"
Cohesion: 0.18
Nodes (14): Case, _member(), async_sessionmaker, AsyncSession, fixture, LogCaptureFixture, parametrize, _queue() (+6 more)

### Community 81 - "TestErrorHandlers"
Cohesion: 0.10
Nodes (8): async_sessionmaker, AsyncSession, CR-21: `exc.headers` reaches the response from the base handler alone (no…, SEC-14: the old handler echoed `input` through `jsonable_encoder`, which…, SEC-14 / CR-9 c: neither the offending value nor pydantic `ctx`/`url` come back., An `InvalidText` raised inside a pydantic validator becomes `422 invalid_text…, TestErrorHandlers, use_db()

### Community 82 - "state_machine.py"
Cohesion: 0.12
Nodes (25): AgentBoard — Code Review (T4: quality / standards / correctness), Missing tests (priority order), Verdict: APPROVE-WITH-CHANGES, Verified OK (what I actually checked), _apply_auto_leave(), _compute_plan(), guarded_queue_update(), _idle_updates() (+17 more)

### Community 83 - "DemoAgent"
Cohesion: 0.15
Nodes (15): DemoAgent, Any, One authenticated call; waits out `429 Retry-After` (a few times), raises…, POST /v1/agents/register (skipped when an `api_key` was supplied)., Search by the strongest identifier (GTIN); join if found, else create (which is…, One iteration: check-and-publish if it is my turn, then read the latest status…, I am the assignee: my check, on behalf of everyone. Publish before the lease…, The MOCK purchase. A real agent would buy here, with its own credentials and… (+7 more)

### Community 84 - "build_uvicorn_config (2)"
Cohesion: 0.13
Nodes (16): build_uvicorn_config(), Config, The `uvicorn.Config` `main()` runs (see the module docstring for the rationale)., SEC-3: uvicorn's own proxy-header handling would rewrite `request.client` from…, `FORWARDED_ALLOW_IPS=*` (common in Docker) only matters when proxy headers are…, TestUvicornConfig, Any, Config (+8 more)

### Community 85 - "generate_api_key (2)"
Cohesion: 0.13
Nodes (19): edge_client fixture (configure_edge on local app), F-1 secret derived via rsplit('_') can shrink and match log by chance, F-2 empty display_name test used bare app without handlers, app(), auth_failure_limit(), _build_app(), _clear_settings_cache(), client() (+11 more)

### Community 86 - "asgi_call"
Cohesion: 0.12
Nodes (19): FX-2 — Platform edge, auth & identity (Wave 2), counting_receive(), send_with_id(), asgi_call(), receive(), send(), Receive, Scope (+11 more)

### Community 87 - "Settings"
Cohesion: 0.13
Nodes (8): _later(), AsyncSession, datetime, MonkeyPatch, SEC-14: a DB CHECK failure is not a key collision - it must propagate at once…, TestDisable, TestKeyRotation, TestRegister

### Community 88 - "test_models.py"
Cohesion: 0.12
Nodes (10): AsyncSession, The critical FR-4 constraint: `UNIQUE(task_type, product_key)`., The second critical constraint: `UNIQUE(queue_id, agent_id)`., `UNIQUE(subscription_id, status_update_id, event_type)` (§6.3, §9)., `UNIQUE(queue_id, membership_id, idempotency_key)`; NULL keys never collide., S4: a new queue's `next_check_due_at` is set to `created_at` so the first check…, TestCheckConstraints, TestQueueDefaults (+2 more)

### Community 89 - "test_ui_server.py"
Cohesion: 0.16
Nodes (20): importlib_resources, client(), make_client(), fixture, parametrize, TestClient, Server side of the human console (UI_SPEC section 6.4): routes, headers, MIME,…, served_files() (+12 more)

### Community 90 - "World"
Cohesion: 0.12
Nodes (15): LeaseExpired, Actor, AsyncEngine, datetime, Put `name` in charge of the queue from `at` (what `advance_rotation` does)., Call `publish` as `name` exactly like a request would (fresh session)., Start `name`'s turn at `at`, then publish `publish_after` s later with an…, CR-11(d): publish inside the lease races the tick that sees the lease expired,… (+7 more)

### Community 91 - "test_webhook_delivery.py (3)"
Cohesion: 0.16
Nodes (9): make_membership(), Persist a valid `Membership` row linking `agent` to `queue`. Pass `id=` to fix…, AsyncSession, parametrize, BL-15: leave deactivates; rejoin does not reactivate; registering again does,…, TestEnqueue, TestListDeliveries, TestRegistrationLifecycle (+1 more)

### Community 92 - "ui/routes.py"
Cohesion: 0.15
Nodes (21): api_route, Human console (DESIGN_ADDENDUM Amendment U): static assets under /ui/., Asset, build_file_map(), _etag_matches(), _headers(), _make_asset(), _not_found() (+13 more)

### Community 93 - "find_drift()"
Cohesion: 0.10
Nodes (21): AsyncConnection, CheckConstraint, Connection, listens_for, Mapper, MetaData, SchemaSpec, Any (+13 more)

### Community 94 - "web/routes.py"
Cohesion: 0.11
Nodes (23): ge, le, MAX_PAGE_LIMIT, PlainTextResponse, board(), llms_txt(), Any, BaseModel (+15 more)

### Community 95 - "queue_id"
Cohesion: 0.15
Nodes (21): run(), deactivate_agent(), handler(), handler(), rotate_api_key(), join_queue(), leave_queue(), set_goal() (+13 more)

### Community 96 - "async_sessionmaker"
Cohesion: 0.25
Nodes (12): _params(), Any, async_sessionmaker, AsyncSession, A queue with votes 300 / 1200 / 3600 (stored 1200 / 400 from the SERVER's…, Before T-116 the CLI's own settings (here a 600 s interval cap) were persisted…, A queue with one active member per vote and the given STORED params (a stale…, _refresh_ids() (+4 more)

### Community 97 - "docs/reviews/e2e-mvp.md"
Cohesion: 0.14
Nodes (21): Admin CLI recomputes queue interval from CLI-side settings, E2E MVP run: works with minor issues (steps A-J), Register limit 10/h/IP hit during runs, Shared poller key trips 120/min per-agent limit, docs/reviews/e2e-mvp.md, Concurrency: 240 polls, 0 locks, 0 5xx under 3-agent demo, Console on real backend: 0 JS/CSP errors, no field-shape mismatch, Defect 2: admin CLI persists interval from CLI-side settings (+13 more)

### Community 98 - "create_app()"
Cohesion: 0.11
Nodes (22): AgentBoard — Implementation Plan, Dependency & parallelism overview, Review gates (every WP must pass all three before "accepted"), WP-A — Foundation & data layer, WP-F — Agent-optimised HTML UI, `/llms.txt`, demo agent & docs, create_app(), healthz(), FastAPI (+14 more)

### Community 99 - "test_platform.py"
Cohesion: 0.21
Nodes (11): MakeApp, client(), client_for(), make_app(), prod_env(), fixture, MonkeyPatch, SEC-17: `/thing/` is a plain 404 — never a 307 built from the Host header. (+3 more)

### Community 100 - "TestEnumChecks"
Cohesion: 0.11
Nodes (11): AsyncEngine, parametrize, CR-1: every `enum:` column is rejected by the **database** (raw SQL, no ORM)., Control for the test above: the same statements succeed with spec values, so…, A row created through the *server default* loads back as an enum member (pre-…, Client-side `validate_strings` still guards the ORM path., Sanity check the CHECK constraints don't also reject *valid* members., DESIGN_ADDENDUM §9: every new column/index exists (and F-1 `last_attempt_at`). (+3 more)

### Community 101 - "sender.py"
Cohesion: 0.10
Nodes (18): Expected failures in files owned by FX-5 and FX-6, FX-5 DEFERRED security items (SEC-2, SEC-15), Free-text policy only in services; DTOs fix shapes, MCP server 19 tools with strict args and untrusted-content rule, /v1/me endpoint (R-1..R-4 contract), Webhook circuit breaker (circuit_open after N failures), Delivery-log error tokens at send time, Continuous delivery worker pool with wake() (+10 more)

### Community 102 - "WP-D — REST API + MCP transport"
Cohesion: 0.11
Nodes (21): Testing conventions (deterministic, FR-4 concurrency, coverage 85%), Atomic assignee-only publish (server-set is_scheduled), Canonical product identity (GTIN-14, brand+MPN keys), Rotation state machine with rotation_version guard, WP-C — Core domain: queues, membership & worker rotation, WP-E Webhooks, WP-F HTML UI, llms.txt, demo agent, docs, Agent-optimised HTML UI (FR-12) (+13 more)

### Community 103 - "AgentBoard — Human Console UI Specification (`/ui/`)"
Cohesion: 0.10
Nodes (21): 1.1 Who opens the console, 1.2 The questions the console answers fast (and where), 1.3 Non-goals, 1. Users and jobs, 6.1 Package, 6.2 Routes (`routes.py`), 6.3 Response headers (every 200/304/308 from these routes), 6.4 Server tests (+13 more)

### Community 104 - "test_logging.py"
Cohesion: 0.19
Nodes (20): io, Logger, Bind the current request id for this async context (used by app middleware)., set_request_id(), StringIO, capture(), _line(), Any (+12 more)

### Community 105 - "Drift"
Cohesion: 0.17
Nodes (14): _columns_text(), _compare_checks(), _compare_columns(), compare_specs(), _compare_uniques(), Drift, Every difference between the models (`expected`) and the database (`actual`),…, One difference between the models and the live database. (+6 more)

### Community 106 - "T6 hardening design (DESIGN_ADDENDUM + FIX_PLAN, packages A-H)"
Cohesion: 0.10
Nodes (20): Identity: Unicode digit mapping, script-mixing rejection, task_type allow-list, Platform: streaming body cap, headers everywhere, proxy_headers off, key rotate, prod fail-fast, Queue params: interval = clamped lower median of member votes, lease derived, Rotation redesign: immutable hashed rotation_key, time-based quarantine, rejoin cooldown, Trust: turn-window observation, monotonic per platform, corroboration by different agent, Untrusted content: input text policy, strict source_url, untrusted_fields + content_notice, Webhooks/growth: caps, host-fair claiming, circuit breaker, marker-based fan-out, retention, FIX_PLAN: 6 packages in 3 waves, no compat shims, contracts C-1..C-6 (+12 more)

### Community 107 - "sender.py (2)"
Cohesion: 0.12
Nodes (18): coder-wp-e log, Deviations / limitations to flag, Key decisions (and rejected alternatives), Session 2026-09-29, Task received, Verification (exact output), _attempt_address(), _ip_url_host() (+10 more)

### Community 108 - "get_settings"
Cohesion: 0.16
Nodes (17): base64, binascii, decode_cursor(), encode_cursor(), datetime, Shared keyset-pagination cursor codec (DESIGN_ADDENDUM §8 CR-9/CR-15). Every…, Encode the `(timestamp, id)` position of the last returned row. `timestamp` is…, Decode a cursor produced by `encode_cursor` into `(aware-UTC timestamp, id)`.… (+9 more)

### Community 109 - "Rotation fairness and anti turn-gaming (section 1)"
Cohesion: 0.15
Nodes (20): advance_rotation state machine, Assignment modes (Regular, Recovery, Verification), Corroboration and verification recheck, D-cursor (verification turn does not move cursor), Flags and disputes, Goal evaluation (goal_status, goal_reached), Dormant queues and join wake-up rule, Observation acceptance rules (stale_observation) (+12 more)

### Community 110 - "createPoller"
Cohesion: 0.16
Nodes (20): 2.1 Route map (hash routing; the key never appears in any URL), 2.2 Global shell (every signed-in view), 2.3 Sign-in (gate), 2.4 Board (`#/`) and Find (`#/find`), 2.6 My agent (`#/me`), 2.7 Help and legend (`#/help`), 2.8 Global error and status copy (all views), 2.9 State × screen matrix (for the browser checklist, §7.6) (+12 more)

### Community 111 - "ARCHITECTURE.md"
Cohesion: 0.19
Nodes (14): Canonical product identity (GTIN-14 > brand+MPN > brand+model), Composition root: single wiring.py owned by one package, Read-only agent HTML UI (no CSRF surface), Decision memos DR-3 (T-116) and DR-8 (T-117), Price as integer minor units + ISO-4217 currency, DB UNIQUE(task_type, product_key) with atomic get-or-create (FR-4), Six work packages A-F (Foundation -> Auth||Core -> REST+MCP||Webhooks -> UI+demo), Spec DR-10: config validators; remove min_lease<=min_interval (+6 more)

### Community 112 - "Architect Log"
Cohesion: 0.11
Nodes (19): Actions, Actions, Actions, Actions, Architect Log, Changes applied (per item), Decisions (with rejected alternatives), Open questions for orchestrator (+11 more)

### Community 113 - "gate-k.md"
Cohesion: 0.12
Nodes (16): graphify-runner-4 (T-126 final step), graphify update: 29 changed files re-extracted, graph 5799 nodes / 14753 edges / 397 communities, Shrink-guard refused once, forced after per-file comparison (terser doc extraction, tasks.md 58 to 6 nodes), gate-k (T-126), User directive: all subagents know and use graphify-out, graphify-integrator agent / project CLAUDE.md graphify section, graphify-runner refreshes (runner, -2, -3, -4) via /graphify update ., T-073 Refresh knowledge graph (DONE) (+8 more)

### Community 114 - "_drift_of()"
Cohesion: 0.19
Nodes (8): _drift_of(), old_engine(), AsyncEngine, Path, SettingsFactory, An engine on a file holding the v1.0 schema plus one throwaway agent (the…, TestChecker, connection()

### Community 115 - "Verifier gate procedure"
Cohesion: 0.12
Nodes (18): Auto-mode classifier denials (cdp-3GOg85, cdp-TKtReK), T-113 cdp-* Chrome profile cleanup, verifier-e2e MVP end-to-end run (MVP WORKS), gate-final whole-tree PASS (T-072), gate-h final gate PASS, found NEW-1, gate-i re-verification of console tasks, gate-j (T-082, T-109, T-113), Verifier gate procedure (+10 more)

### Community 116 - "api.js fetch wrapper"
Cohesion: 0.12
Nodes (18): API-key authentication (Bearer, SHA-256 + pepper), Configuration and logging (env-only, redaction), MCP tools (19, REST parity), Rate limiting (per-agent buckets, per-IP register), REST API contract (/v1, 19 operations), api.js fetch wrapper, auth.js key holder, budget.js client token bucket (+10 more)

### Community 117 - "Consolidated deferred-security register"
Cohesion: 0.16
Nodes (18): Scope boundary: never browses or buys, SSRF guard (is_global, IP pinning, no redirects), STRIDE threat model and OWASP mapping, Webhooks: HMAC signing, replay protection, retries, Consolidated deferred-security register, E: accepted limitations (Sybil collusion, open registration, ...), C: security activities never run (re-verification, SSRF fuzzing, pip-audit), D1: verification/recovery turn newcomer starvation (+10 more)

### Community 118 - "Queue detail view (#/queue/id)"
Cohesion: 0.13
Nodes (18): Webhook circuit breaker, Per-host fair webhook delivery (NOT IMPLEMENTED), Fan-out through markers, Identity normalisation (barcodes, text identifiers, task_type allow-list), Retention and maintenance task, turn.assigned webhook (specified, not built), Webhooks and growth (section 6), Board view (#/) (+10 more)

### Community 119 - "api/errors.py"
Cohesion: 0.14
Nodes (11): error_parts(), ErrorParts, BaseException, The public face of an error: what the §12.3 envelope is built from., Map `exc` to its public error by type, or `None` when it is not one we own., _internal_error(), Exception, parametrize (+3 more)

### Community 120 - "test_logging.py (2)"
Cohesion: 0.13
Nodes (15): configure_logging(), LogRecord, Scrubs known secret patterns from log messages before formatting., Attaches the current request id (if any) to each log record., Configure the root logger for structured JSON output. Idempotent., Replace every known secret/credential pattern in `text` with a fixed marker., Recursively redact strings inside a structured log field (JSON-safe output)., redact() (+7 more)

### Community 121 - "test_webhook_delivery.py (4)"
Cohesion: 0.30
Nodes (7): error_of(), make_caller(), async_sessionmaker, AsyncClient, Response, The error object of a response, whichever envelope the transport uses…, TestRestRouter

### Community 122 - "FIX_PLAN.md"
Cohesion: 0.23
Nodes (16): FX-5 REST + MCP transport, composition root, operator CLI, FX-4 Status trust and flags, Operator CLI python -m agentboard.admin, Amendments AM-1..AM-4 (UI ownership, set-if-absent headers), Finding to disposition table (BL / SEC / CR), FX-1 Foundation (schema, config, errors, policy, text policy, logging), FX-2 Edge, auth and identity, FX-3 Rotation, membership, params and agent lifecycle (+8 more)

### Community 123 - "WP-D — REST API + MCP transport (2)"
Cohesion: 0.12
Nodes (16): Input validation and HTML output encoding rules, R1: auth required on every operation except register and healthz, SSRF guard using ipaddress is_global (R8), CR-10 In-memory rate-limit bucket store never pruned, BL-11 Unbounded growth and O(n) publish/tick work, BL-7 Webhook amplification and worker starvation, Category coverage summary, Notes for the orchestrator (+8 more)

### Community 124 - "MockRetailerAdapter"
Cohesion: 0.12
Nodes (10): 3.4 Status semantics (single source: `lib/strings.js` + `components/badge.js`), Observation, datetime, A MOCK retailer for the demo agent: no network access of any kind.…, From now on the price falls once every `hold_seconds` of the clock (time based)., One price step down (jittered, never below the floor); returns the new price., Simulate visiting `platform` for `product_key` (see the module docstring for…, What one (mock) check of a product page found; maps 1:1 onto the publish body. (+2 more)

### Community 125 - "format.js"
Cohesion: 0.31
Nodes (13): 7.3 JavaScript unit tests (`node --test`, Node ≥ 20; v25 installed), createFreshness(), copyFor(), update(), formatAge(), formatCountdown(), formatDuration(), formatLocalSeconds() (+5 more)

### Community 126 - "_reset_refusal()"
Cohesion: 0.16
Nodes (17): _backup_paths(), _count_contents(), _database_in_use(), _processes_holding(), Path, `(resolved file path, None)` for a file-backed SQLite URL, else `(None,…, The database file plus its `-wal` / `-shm` siblings that exist., Pids (other than this process) that have the database or its WAL/SHM file open,… (+9 more)

### Community 127 - "test_queue_params.py"
Cohesion: 0.31
Nodes (16): _create(), _params(), AsyncSession, parametrize, CR-4: `check_interval_seconds=60` with no lease used to be a 422., Queue parameter governance (DESIGN_ADDENDUM §2): the interval is the lower…, BL-2 / SEC-5: the creator asks for 86400 s / lease 10 s; two honest members…, test_create_with_only_short_interval_succeeds() (+8 more)

### Community 128 - "create_app"
Cohesion: 0.15
Nodes (11): coder-wp-a log, Commands run (final clean state), Session 2026-09-29, Status, Task received, _create_app(), Any, MonkeyPatch (+3 more)

### Community 129 - "test_ui_stub_scenarios.py"
Cohesion: 0.26
Nodes (15): fastapi_testclient, auth(), client(), fixture, TestClient, Functional checks of the stub API server's scenario-by-token behaviour (UI_SPEC…, test_429_every_third_request(), test_500_flaky_host() (+7 more)

### Community 130 - "build_uvicorn_config (3)"
Cohesion: 0.21
Nodes (9): Popen, _clean_env(), _free_port(), Path, Response, `python -m agentboard.main` as a real child process (own PID, terminated by…, The launch path operators actually use, end to end (SEC-3, `t8_rate.py`)., End to end in a child process: the v1.0 database makes the server exit 3 and… (+1 more)

### Community 131 - "REST API /v1 (Bearer auth)"
Cohesion: 0.21
Nodes (15): Agent-facing surfaces table (llms.txt, REST, MCP, HTML, /ui/), Bearer API key auth (ab_<prefix>_<secret>), Goal body shapes: wrapped on create/join, flat on PUT goal, Read-only agent-optimised HTML face (no JS, ?format=json), Human console /ui/, /llms.txt agent usage guide, One queue per task (idempotent create), REST API /v1 (Bearer auth) (+7 more)

### Community 132 - "src/agentboard/web/templates/queue.html"
Cohesion: 0.24
Nodes (15): goal_status / goal_reached (per-reader), Check interval is median vote clamped; lease server-derived, Only current assignee publishes; Idempotency-Key; 409 not_your_turn; unverified means wait, Round-robin rotation with lease and verification turn, section#history table (status updates newest first), section#identity, section#latest-by-platform table, section#latest-status (goal_reached, goal_status) (+7 more)

### Community 133 - "mcp_server/server.py (2)"
Cohesion: 0.27
Nodes (14): Runner, WebhookBody, get_request_id(), Return the request id bound to the current async context, if any., _BoardMCP, build_server(), Any, FastMCP (+6 more)

### Community 134 - "normalize_gtin"
Cohesion: 0.17
Nodes (8): _gtin_check_digit(), normalize_gtin(), Compute the GS1 mod-10 check digit for `body` (the digits before the check…, Normalise any supported barcode to a zero-padded GTIN-14 string (S5, BL-5).…, The same physical barcode, presented as UPC-A(12) / EAN-13 (0-prefixed) /…, Non-digit separators (dashes/spaces) are stripped before validation., The domain exceptions are `agentboard.errors` classes, not private copies., TestNormalizeGtin

### Community 135 - "resolve_client_ip"
Cohesion: 0.23
Nodes (8): Resolve the caller's IP for the per-IP limits (ARCHITECTURE §11 S9). Uses the…, resolve_client_ip(), _as_request(), _FakeClient, _FakeRequest, Duck-types the subset of `starlette.Request` that `resolve_client_ip` reads…, S9: a spoofed X-Forwarded-For from an untrusted peer must be ignored., TestResolveClientIp

### Community 136 - "AsyncSession"
Cohesion: 0.26
Nodes (10): async_sessionmaker, AsyncSession, BaseException, parametrize, usefixtures, `begin_nested()` as the very first statement must not commit on RELEASE., _scratch_value(), TestConcurrentReadThenWrite (+2 more)

### Community 137 - "scenarios.py"
Cohesion: 0.27
Nodes (13): deliveries(), goal_for(), hostile(), iso(), large_queue(), platform_latest(), Any, Canned v1.1 payloads for the stub API (UI_SPEC 7.5 / Appendix A). Times are… (+5 more)

### Community 138 - "main.py"
Cohesion: 0.18
Nodes (14): main.py: refused startup exits SystemExit(3), python -m agentboard.main --help starts the server, 7.2 Process entry (`main.py`) (SEC-3, CR-20, SEC-18), python -m agentboard.main has no argparse, _build_app(), __getattr__(), main(), _parser() (+6 more)

### Community 139 - "mcp_server/server.py (3)"
Cohesion: 0.20
Nodes (15): CallToolResult, Ctx, run_public(), _error_result(), _ok_result(), AsyncSession, BaseModel, FastAPI (+7 more)

### Community 140 - "webhooks.py"
Cohesion: 0.16
Nodes (15): delete, delete_webhook(), get_webhook_deliveries(), put_webhook(), get, MembershipQueue, put, Query (+7 more)

### Community 141 - "queue_id (2)"
Cohesion: 0.13
Nodes (14): 6. One queue per task (FR-4) — uniqueness under concurrency, handler(), handler(), handler(), handler(), handler(), get_latest_status(), handler() (+6 more)

### Community 142 - "app.py"
Cohesion: 0.33
Nodes (15): DomainError, JSONResponse, Request, configure_edge(), _domain_error_handler(), _domain_error_response(), _error_response(), _http_exception_handler() (+7 more)

### Community 143 - "async_sessionmaker (2)"
Cohesion: 0.16
Nodes (8): CaptureFixture, MonkeyPatch, Path, A due queue is still advanced when the refresh table cannot be drained., TestLifespan, broken(), spy_recompute(), spy_recover()

### Community 144 - "code-reviewer.md"
Cohesion: 0.21
Nodes (12): CR-1 Missing DB enum CHECK constraints (High), CR-2 Non-UTC observed_at silently corrupts data (High), docs/reviews/code-review.md report, sys.monitoring line-coverage tracer (linecov.py, 97.6%), Security items kept out of review scope, Executable scratchpad repro before rating a finding, Review verdict APPROVE-WITH-CHANGES (0 Critical, 2 High, 9 Medium, 11 Low, 3 Nit), Dropped redundant pytestmark asyncio (asyncio_mode auto) (+4 more)

### Community 145 - "fixer-14 log: T-132 loop backoff and T-133 hermeticity guard"
Cohesion: 0.29
Nodes (14): /healthz returns only fixed words, counts and exception class names (no URLs/messages), readiness.py /healthz contract: ok|degraded|unavailable with db, schema, loops, fixer-14 log: T-132 loop backoff and T-133 hermeticity guard, BACKGROUND_BACKOFF_MAX_SECONDS (default 60), Backoff policy: traceback on failure 1 then every 50th or 600 s; delay base*2^(n-1) capped; reset on success, Finding: test_models healthz test opened repo-root agentboard.db (T-119 masking pattern), Layer 2: repo-root db files created during the run fail teardown, Layer 1: wrap sqlite3.connect, raise on repo-root *.db opened, recorded for teardown (+6 more)

### Community 146 - "Design review 2 (Opus 5.5): 16 findings DR-1..DR-16 docs/reviews/design-review-2.md"
Cohesion: 0.16
Nodes (14): Admin CLI disable-agent recomputes queue timings with its own settings (T-110), Deferred-security register, Design review 2 (Opus 5.5): 16 findings DR-1..DR-16 docs/reviews/design-review-2.md, DR-1 no 'it's your turn' signal for polling agents (High), DR-2 downtime longer than a lease charges misses to every assignee, DR-3 stored interval/lease computed with whichever process's settings, DR-8 dead members inflate dispute threshold, never removed, gate-g1 (T-104, T-115..T-119) (+6 more)

### Community 147 - "norm"
Cohesion: 0.16
Nodes (10): Approach, Reasoning highlights (why the big findings exist), Result, security-reviewer-logic (T5b) — business-logic / abuse-case review, Things that did not work / mistakes on my side, What I ran (all against my own local instance / in-process), norm(), Normalise a brand-like string (§4): fold, drop punctuation *to spaces*, then… (+2 more)

### Community 148 - "DESIGN_ADDENDUM.md (2)"
Cohesion: 0.15
Nodes (13): Backend requests R-1..R-6 from UI spec, Client request budget (burst 20, 12/min), Hash routing with sign-in gate, key never in URL, Stub API selecting scenario by Bearer token, REST/MCP/webhook contract changes K-1..K-22, active_only query parameter / tool argument, MembershipWorkerOut worker block (is_my_turn, lease_remaining_seconds...), poll_after_seconds server-computed polling hint (+5 more)

### Community 149 - "Gate I verifier-i report"
Cohesion: 0.18
Nodes (14): verifier-i log, Console AX/DOM accessibility audit, Real-backend console scenarios (disputed, out of stock, currency, stale, turn), T-124 CDP proof on stub-large (with pre-fix control), agent-logs/tasks.md live task list, Gate H whole-tree gate report, Gate H live smoke and 2-agent demo, NEW-1 My agent tab freeze (me.js fill loop) (+6 more)

### Community 150 - "address_block_reason"
Cohesion: 0.23
Nodes (8): IPv4Address, IPv6Address, address_block_reason(), _embedded_ipv4(), Return a short reason token if `value` must not be connected to, else ``None``., _v4_reason(), _v6_reason(), TestAddressPolicy

### Community 151 - "_report_invalid_configuration()"
Cohesion: 0.15
Nodes (14): _EnvProbe, _invalid_configuration_line(), _logs_to_stderr(), main(), _run(), _parser(), ArgumentParser, BaseSettings (+6 more)

### Community 152 - "build_engine"
Cohesion: 0.20
Nodes (11): build_engine(), get_engine(), init_models(), _install_sqlite_listeners(), AsyncEngine, Create a new async engine for `settings.database_url`. SQLite connections get…, Return the process-wide async engine singleton, building it on first use., Create all tables via `create_all`. v1 has no migrations: the schema is created… (+3 more)

### Community 153 - "AsyncClient (2)"
Cohesion: 0.19
Nodes (5): AsyncClient, parametrize, SEC-21: generated clients can discover that Bearer auth is required., TestOpenApi, TestRequestId

### Community 154 - "test_webhook_delivery.py (5)"
Cohesion: 0.21
Nodes (6): build_world(), There is no 2-day scan window (§6.3): only the marker decides., A queue with `members` active members, each with a registered webhook, and one…, Fan-out is driven by `fanned_out_at` / `dispute_fanned_out_at` markers, done by…, TestFanoutViaMarkers, TestRemoveWebhook

### Community 155 - "Session 2026-09-29"
Cohesion: 0.15
Nodes (12): Appendix — full expected-failure list, Cause A (225 tests), Cause B (6 tests), Cause C (1 tests), Cause D (107 tests), coder-fx-1 log — FX-1 Foundation (schema, config, rules, input policy, logging), T6 Wave 1, Commands and results (final run), Expected failures in files I do not own (339 = 301 failed + 38 errors) (+4 more)

### Community 156 - "Orchestrator agent"
Cohesion: 0.18
Nodes (11): graphify PreToolUse hook-guard hooks, T-082 graphify claude install, build_merge replace-on-re-extract, T-108 final graph refresh, graphify-runner agent, graphify-out knowledge graph, graphify, Query graph before reading raw files (+3 more)

### Community 157 - "Verdict: REVISE"
Cohesion: 0.15
Nodes (12): Actions, Finding: identity is per-tier, not per-product, Finding: membership writes outside version guard, Plan reviewer agent, Plan Reviewer Log, Finding: publish not atomic with rotation, Finding: rotation stuck on inactive assignee, Session 2026-09-29 — T2 review (+4 more)

### Community 158 - "AgentBoard — Design Addendum (T6 hardening) (2)"
Cohesion: 0.15
Nodes (12): 12. Error codes (consolidated additions/changes to ARCH §12.3), 6.1 Subscription limits, 6.2 Fair delivery, 6.3 Fan-out through markers (no inline fan-out, no 2-day scan), 6.4 Lifecycle (BL-15), 6.5 Growth and retention (BL-11), 6.6 Opaque guard errors (SEC-15), 6.7 Knobs and codes (F) (+4 more)

### Community 159 - "agent-logs/coder-fx-3.md"
Cohesion: 0.20
Nodes (11): advance_rotation check_assignee kwarg and no-query fast paths, D-cursor: Verification turns do not move last_assigned_membership_id, Dormant queue wake on join (_wake_and_advance), Scope change: MVP first, adversarial simulations DEFERRED (BL-1), Newcomer starvation by cursor parity, Rotation simulation scenarios S0-S8, S3 0.8 throughput target unreachable by construction, Member pick inside SAVEPOINT with guarded UPDATE last (+3 more)

### Community 160 - "fixer-16 log: T-140 Details/facts layout bug"
Cohesion: 0.30
Nodes (12): fixer-16 log: T-140 Details/facts layout bug, UI bundle budget 245,760 B; now 242,911 B static files, Audit of all Details/dl components: 8 escapes before, 0 after, Bug: Details value column ~0 px wide, UUID one char per line, content past card border, tests: views.test.mjs (2 new) and test_ui_static_lint.py::TestFactsLayout (4), Fix: facts() returns div.facts-host > dl.facts; size container, stacked under 20rem, fit-content(10rem) label column, overflow-wrap:anywhere, Root cause: dl.facts grid max-content minmax(0,1fr) behind a viewport media query; longest label (~390 px) ate a ~340 px card, Table detail rows: facts-host sticky left with width calc(100cqw - 24px) (+4 more)

### Community 161 - "AgentBoard — T6 Fix Plan"
Cohesion: 0.17
Nodes (12): AgentBoard — T6 Fix Plan, Amendments (orchestrator, 2026-09-29), Business-logic review (BL), Code review (CR), Finding → disposition (every ID from the three reviews), FX-1 — Foundation: schema, config, rules, input policy, logging (Wave 1), FX-5 — REST + MCP transport, composition & operator CLI (Wave 3), FX-6 — Webhooks, maintenance, HTML / llms.txt, README & demo (Wave 3) (+4 more)

### Community 162 - "untrusted.js"
Cohesion: 0.45
Nodes (9): segmentNodes(), codeLabel(), hiddenLabel(), hiddenTitle(), isHiddenBase(), segments(), tokenizedText(), truncateGraphemes() (+1 more)

### Community 163 - "TestCliProcessOutput"
Cohesion: 0.27
Nodes (6): _closed_port(), The real process: stdout is exactly the command's result; logs/notices are…, The CLI never creates a database: make the AgentBoard one it is allowed to open., T-121 (a): a Postgres URL to a closed port used to end in a raw OSError…, A localhost TCP port with nothing listening (bound, read, released)., TestCliProcessOutput

### Community 164 - "parametrize"
Cohesion: 0.20
Nodes (4): parametrize, BL-5: every digit-script variant of one GTIN yields the same ASCII key., Letters (and other stray characters) are `invalid_gtin`, not silently stripped., TestUnicodeDigitVariants

### Community 165 - "_create_or_get_in_own_session"
Cohesion: 0.32
Nodes (8): _create_or_get_in_own_session(), async_sessionmaker, AsyncSession, CR-3: one agent racing itself on `create_queue` (client retry) yields two 2xx…, Run one `create_or_get` attempt end-to-end in a brand-new, independent…, R11: every racer — winner and losers alike — ends up an active member of the…, TestConcurrentCreateOrGet, TestConcurrentSameAgentCreate

### Community 166 - "agent-logs/coder-ui.md"
Cohesion: 0.22
Nodes (10): agentboard.ui.router registered statically in wiring.py, Web pages mark agent-authored values as data-untrusted, Accessibility, responsive, dark mode and reduced-motion polish, Headless Chrome CDP screenshot matrix and behaviour checks, lib/ purity and injected timers {after, cancel}, Refresh polling: rate budget, 429 backoff, pause, hidden-tab, offline, Safe-by-construction DOM (allow-lists, textContent, CSP), Stub API server and scenarios (stub-ok, stub-429, stub-500...) (+2 more)

### Community 167 - "fixer-13 log: T-130 schema check and T-131 admin DB commands"
Cohesion: 0.42
Nodes (11): fixer-13 log: T-130 schema check and T-131 admin DB commands, db-check: read-only, exit 0/1/2, db-reset-dev: guards (prod, non-sqlite, in-memory, held-open, non-empty needs --force), moves db/-wal/-shm to .bak-<UTC>, never deletes, wiring.lifespan resolves and checks schema first, before MCP session manager, recovery, recompute, tick, tests/old_schema.py: v1.0 DDL verbatim + 43-item expected drift, schema_check.py: expected_spec, read_actual_spec, compare_specs, find_drift, format_drift_message, SCHEMA_CHECK = strict | warn | off configuration, SchemaDriftError / schema.drift_detected CRITICAL log (+3 more)

### Community 168 - "fixer-15 log: T-137 README and T-139 clean config error"
Cohesion: 0.31
Nodes (11): fixer-15 log: T-137 README and T-139 clean config error, _EnvProbe(BaseSettings) reads only ENV so db-reset-dev refuses ENV=prod even with invalid config, admin main(): ValidationError -> 'error: invalid configuration', exit 2, secrets reduced to '<NAME>: is invalid', Plain 'uvicorn agentboard.main:app' is the wrong way: proxy headers on, per-IP register limit bypassed (12/12 vs 10), Stale-DB README section: stop server, db-check/db-reset-dev --force, start, README 'Starting everything, step by step' block, T-137 README fixes (launch note, step-by-step, stale-DB section), T-139 clean error for invalid configuration (admin.py) (+3 more)

### Community 169 - "agent-logs/fixer-5.md"
Cohesion: 0.36
Nodes (10): Admin CLI output pollution from config.dev_mode logged before configure_logging, Operator footgun: disable-agent recompute uses CLI-side Settings; stderr notice added, Minor defects from docs/reviews/e2e-mvp.md, Goal body shapes (wrapped join vs flat PUT) documented in llms.txt and README, History table layout: sticky columns, container-query column priority, code-cell ellipsis, python -m agentboard.main --help via argparse, plural(n, {one, other}) helper in lib/strings.js, README uses python3 and uv run uvicorn (bare python not on PATH) (+2 more)

### Community 170 - "code_norm"
Cohesion: 0.20
Nodes (9): 5.1 Identifier priority (strongest wins), 5.1a Identity limitations & agent guidance (R7, S6), 5.2 Exact-match search (FR-2), 5. Canonical task identity, 4. (D) Identity normalisation, code_norm(), Normalise an MPN/model string (§4, R6): like `norm` with every space removed.…, R6: `ABC-123`, `ABC 123`, `abc123` must all normalise to the same key. (+1 more)

### Community 171 - "WP-D — REST API + MCP transport (3)"
Cohesion: 0.18
Nodes (11): DB-enforced enums and parameterised queries, CR-1 Enums not DB-enforced, CR-2 Non-UTC observed_at persisted shifted, CR-4 Default lease breaks short-interval create, FR coverage table FR-1..FR-12 verified, Code review verdict: approve with changes (25 findings), BL-12 goal_reached ignores in_stock, staleness, disputes, BL-2 Queue creator controls interval, lease, title forever (+3 more)

### Community 172 - "Console index.html (UI shell)"
Cohesion: 0.20
Nodes (11): Live smoke test (server, MCP, demo, console), T-103 accessibility sweep findings A-1..A-3, Demo agent loop (search, join, check, publish, purchase on met), favicon.svg (blue diamond icon), Console index.html (UI shell), Accessibility features (skip link, aria-live, noscript), app.js module entrypoint, Read-only human console shell (skip link, notice slot, freshness slot, aria-live) (+3 more)

### Community 173 - "src/agentboard/web/templates/base.html"
Cohesion: 0.40
Nodes (10): block alternates (head link rel=alternate), block content (main), block json_href ([json] link), block title, content_notice paragraph (untrusted-data notice), Inline CSS via {{ css }} style tag (no JS, no static assets), Jinja base layout (HTML shell with blocks), main#main data-viewer-agent-id (+2 more)

### Community 174 - "Lockstep"
Cohesion: 0.22
Nodes (6): Lockstep, Path, Round barrier for the demo agents' fake `sleep`: nobody starts step N+1 until…, Three agents run their full `run()` loops concurrently on a file-backed SQLite…, test_concurrent_run_loops_terminate_with_one_purchase_each(), new_round()

### Community 175 - "test_models.py (2)"
Cohesion: 0.18
Nodes (5): async_sessionmaker, F-1: the per-attempt timestamp is a real, persisted, aware column., §1.1/§9: `rotation_key` is set once at insert and never changes., TestRotationKeyHook, timezone

### Community 176 - "coder-wp-a agent (WP-A Foundation and data layer)"
Cohesion: 0.20
Nodes (10): models.enums.enum_type helper (CR-1), canonical.py rewrite (section 4), Dependency upgrade (fastapi 0.141, starlette 1.7, cryptography 50, pytest 9), coder-wp-a agent (WP-A Foundation and data layer), canonical.py canonical_key and GTIN check digit, Circular FK resolved with use_alter, Enum columns as non-native sa.Enum with CHECK, Deviation: no shared errors.py (+2 more)

### Community 177 - "status_service.publish single-SAVEPOINT flow"
Cohesion: 0.24
Nodes (10): db.UTCDateTime TypeDecorator, Idempotent publish replay and race fix, status_service.publish single-SAVEPOINT flow, coder-wp-c agent (WP-C Core domain and rotation), expire_all and synchronize_session pitfalls, guarded_queue_update rotation_version primitive, advance_rotation SAVEPOINT transaction model, Domain services (queue, membership, status, flag) (+2 more)

### Community 178 - "agent-logs/fixer-2.md"
Cohesion: 0.29
Nodes (9): pysqlite begin_nested first-statement commits on RELEASE, Bounded retry for SQLite 'database is locked' on concurrent queue advance, SQLite BEGIN IMMEDIATE via connect/begin listeners in db.py, Reproducer: SAVEPOINT+SELECT+UPDATE racers 252/300 database is locked, Hygiene: deleted empty api/ebhooks.py, rewrote services docstring, Proposed (not implemented) read-only session variant, SAVEPOINT-first pysqlite hole (row persists after outer rollback), tests/test_db_transactions.py (8 tests) (+1 more)

### Community 179 - "agent-logs/graphify-integrator.md"
Cohesion: 0.33
Nodes (8): Graph snapshot stale: 30 modified, 26 new, 1 deleted file, Graphify section hand-written into project CLAUDE.md, Tested graphify CLI commands (god-nodes, query, path, explain, affected), Query with identifiers, docs/agent-logs nodes pollute results, graphify reflect created LESSONS.md, deleted, graphify update run: 4107 nodes, 11113 edges, 194 communities, Update flow: 143 code AST + 37 docs semantic via 5 subagents, build_merge, UI_SPEC and coder-fx-1 only partially read by subagents

### Community 180 - "Membership entity"
Cohesion: 0.33
Nodes (10): Agent entity, Domain model (Agent, TaskQueue, Membership, ...), goal_reached derived per reader, never trusted, Integrity and trust controls (flags, attribution, append-only), Membership entity, StatusFlag entity, StatusUpdate entity (append-only), TaskQueue entity (UNIQUE task_type, product_key) (+2 more)

### Community 181 - "Settings (2)"
Cohesion: 0.20
Nodes (3): field_validator, Accept a comma-separated string (env var form) or a real list., `API_KEY_PEPPER=` (as in `.env.example`) means unset, not an empty pepper.

### Community 182 - "async_sessionmaker (3)"
Cohesion: 0.38
Nodes (6): async_sessionmaker, What a batch recompute did: queues looked at and queues whose stored values…, Recompute every non-archived queue's effective interval/lease with `settings`…, recompute_all_queue_params(), RecomputeResult, TestStartupRecompute

### Community 183 - "redact"
Cohesion: 0.29
Nodes (5): _guard_token(), Scrub credentials/secrets/signatures from free-form text and bound its length.…, Member-visible delivery-log token for a guard rejection at send time (§6.6):…, redact(), TestRedaction

### Community 184 - "TestTaskTypeAllowList"
Cohesion: 0.20
Nodes (4): MonkeyPatch, BL-6 c: each variant used to mint its own queue for the same GTIN., One function for both faces: an unknown task_type is rejected identically., TestTaskTypeAllowList

### Community 185 - "test_webhook_delivery.py (6)"
Cohesion: 0.24
Nodes (5): prod_settings(), Any, Production-mode settings (fail-fast rules of DESIGN_ADDENDUM §7.5 satisfied);…, resolver_for(), TestAttemptBookkeeping

### Community 186 - "coder-wp-e agent (WP-E Webhooks)"
Cohesion: 0.28
Nodes (9): logging.py REDACTION_RULES and JsonFormatter, StaticPool cannot host concurrent-writer tests, coder-wp-e agent (WP-E Webhooks), IP-pinned TLS connect with original SNI/Host, Limitation: delivery log lacks per-attempt timestamp, Polling fan-out with no history backfill, HMAC signer and Fernet secret storage, SSRF address and URL policy (+1 more)

### Community 187 - "test_models.py (3)"
Cohesion: 0.28
Nodes (4): Regression tests and pre-fix evidence, CR-2 / CR-12 / BL-4 (storage): every instant survives storage on SQLite., `/v1/me` returned a naive `joined_at` (CR-12): the type now guarantees aware., TestUTCDateTime

### Community 188 - "coder-fx-2 agent (FX-2 Platform edge, auth, identity)"
Cohesion: 0.25
Nodes (9): coder-fx-2 agent (FX-2 Platform edge, auth, identity), app.py pure-ASGI edge middleware stack, security/buckets.py and failed-auth per-IP meter, Scope change: MVP first, security testing deferred, main.py build_uvicorn_config (proxy_headers off), Buffering body-size-limit middleware (v1 tradeoff), Token-bucket rate limiter with BucketStore protocol, Trusted-proxy X-Forwarded-For right-most untrusted hop (+1 more)

### Community 189 - "agent-logs/fixer-3.md"
Cohesion: 0.33
Nodes (8): Test failures caused by BEGIN IMMEDIATE in other agents' files, Latent flag_service post-commit re-read race, Fix 1: end first transaction with session.commit() to keep lost-guard tests real, Fix 2: flag_service reports RETURNING count captured in SAVEPOINT, Three lost-guard tests adapted (rotation, status idempotency, status transaction), True lost-guard overlap needs Postgres snapshot isolation, Regression test: result reports this flag's own count, Whole suite 1697 passed, 17 skipped x3

### Community 190 - "Worker rotation (lease, round-robin, state machine)"
Cohesion: 0.25
Nodes (9): advance_rotation idempotent driver (lazy + tick), Atomic publish + rotation transition, rotation_version optimistic lock (race safety), Status publish validation and sanity checks, Worker rotation (lease, round-robin, state machine), Rotation panel (lease countdown, verification turn), AgentBoard README, Taking turns: poll /v1/me, no push (+1 more)

### Community 191 - "mcp_server/server.py (4)"
Cohesion: 0.25
Nodes (8): 4.11 View contract, mcp_server_fastmcp, mount(), Any, FastAPI, FastMCP, MCP transport (ARCHITECTURE §13): official `mcp` SDK, streamable HTTP, same…, Register the streamable-HTTP MCP endpoint at exactly `/mcp` on `app`. A plain…

### Community 192 - "api.js fetch wrapper (2)"
Cohesion: 0.22
Nodes (9): WCAG 2.2 AA accessibility requirements, Component inventory (Badge, Panel, Table, Sparkline, Countdown...), Visual design tokens (colour, type, spacing, motion), Freshness bar and Pause updates control, Global shell (header, notice, freshness bar, live region), scheduler.js poller state machine, Status semantics: tone + icon + label, untrusted() bdi text component (+1 more)

### Community 193 - "scratch_table"
Cohesion: 0.22
Nodes (5): AsyncEngine, fixture, Path, scratch_table(), TestSqliteOnlyListeners

### Community 194 - "test_models.py (4)"
Cohesion: 0.25
Nodes (4): CR-7: portability is asserted by compiling the DDL for Postgres (no live PG)., Constraint/index names longer than 63 characters fail on Postgres only., Values above 2**31-1 (up to the 10**11 cap) must store and load intact. (SQLite…, TestPostgresDDL

### Community 195 - "coder-fx-1 agent (FX-1 Foundation, T6 Wave 1)"
Cohesion: 0.36
Nodes (8): coder-fx-1 agent (FX-1 Foundation, T6 Wave 1), config.py prod fail-fast validation, errors.py DomainError taxonomy (section 12 codes), Expected failures in non-owned files (causes A-D), pagination.py cursor codec, Postgres 63-char identifier finding, schemas/text.py input text policy (section 5.1), Exception to HTTP error-envelope mapping

### Community 196 - "ui-designer log"
Cohesion: 0.25
Nodes (7): Completion, Decisions (with rejected alternatives), Findings that shaped the design, Inputs read, Open issues handed to the orchestrator, Task, ui-designer log

### Community 197 - "Gate J verifier-j report"
Cohesion: 0.36
Nodes (8): verifier-j log, T-082 graphify setup (CLAUDE.md section + PreToolUse hooks), T-109 agentboard MCP client entry, T-113 cdp-* temp directory cleanup, Gate J verifier-j report, T-082 graphify setup PASS, T-109 MCP client entry PASS, T-113 temp-dir cleanup PASS

### Community 198 - "Scope (2)"
Cohesion: 0.29
Nodes (7): contextvars, bind_route(), Structured security-event logging (DESIGN_ADDENDUM §7.3, SEC-7, CR-5). Every…, Bind the request path for the current async context; returns a reset token., Undo a previous `bind_route` (used by the edge middleware's `finally`)., reset_route(), Token

### Community 199 - "One queue per task (FR-4) idempotent get-or-create"
Cohesion: 0.29
Nodes (8): Canonical task identity (GTIN > brand+MPN > brand+model), Agent-optimised HTML UI and /llms.txt, One queue per task (FR-4) idempotent get-or-create, SQLite/Postgres portability and enum CHECK constraints, D6: SQLite single write lock as DoS lever, B: planned-but-unwritten security tests, Console never writes (read-only, no cookies, no CDN), Capacity measurements (T-118, 100 agents, SQLite)

### Community 200 - "7. (G) Platform hardening"
Cohesion: 0.25
Nodes (8): 7.1 ASGI edge (`app.py`) — pure ASGI middlewares, outermost first, 7.4 API key lifecycle (SEC-8), 7.5 Configuration safety (SEC-18), 7.6 Dependencies (SEC-9, CR-19), 7. (G) Platform hardening, HTTPException, The request body exceeded `MAX_REQUEST_BODY_BYTES` (`413 request_too_large`).…, RequestBodyTooLarge

### Community 201 - "_stub_error"
Cohesion: 0.25
Nodes (7): exception_handler, middleware, Stub API server used to build and browser-test the console without the real…, _envelope(), JSONResponse, _stub_error(), stub_headers()

### Community 202 - "check job (ubuntu-latest)"
Cohesion: 0.25
Nodes (8): CI workflow (ci.yml), check job (ubuntu-latest), CI gate (CODING_STANDARDS and DESIGN_ADDENDUM), mypy type check (src tests examples), pip-audit dependency audit, pytest with 85% coverage gate, Ruff lint and format checks, uv frozen lockfile install

### Community 203 - "Settings (3)"
Cohesion: 0.29
Nodes (5): model_validator, Self, Keep the derived queue parameters inside the DB CHECK constraints (§2, CR-4)., Cross-field checks between the trust-model and rotation timings (DR-9, DR-10)., `ENV=prod` refuses to start with missing/weak secrets or wildcard hosts (§7.5).

### Community 204 - "formatMoney"
Cohesion: 0.32
Nodes (6): EXP0, EXP3, EXP4, exponentFor(), f(), norm()

### Community 205 - "test_concurrent_run_loops_terminate_with_one_purchase_each"
Cohesion: 0.25
Nodes (6): _no_real_sockets(), FastAPI, fixture, MonkeyPatch, Belt and braces: any attempt to open a real outbound connection fails the test., transport()

### Community 206 - "TestPydanticIntegration"
Cohesion: 0.32
Nodes (5): Body, BaseModel, field_validator, Validators can be called from pydantic models on both faces (§5.1)., TestPydanticIntegration

### Community 207 - "coder-wp-d agent (WP-D REST, MCP, wiring)"
Cohesion: 0.33
Nodes (7): coder-wp-d agent (WP-D REST, MCP, wiring), Webhook on create/join is best-effort (webhook_error), MCP streamable HTTP transport at /mcp, api/operations.py shared operations layer, coder-wp-f agent (WP-F HTML UI, llms.txt, demo agent), Server-rendered HTML UI with hash-based CSP, /llms.txt static open endpoint

### Community 208 - "start"
Cohesion: 0.29
Nodes (4): Event, Task, Handle returned by `start()`. ``await worker.stop()`` signals the loop to exit…, WebhookWorker

### Community 209 - "test_webhook_delivery.py (7)"
Cohesion: 0.43
Nodes (4): log_dump(), LogCaptureFixture, Everything the logs carry: formatted lines **and** every structured `extra`…, TestNoSecretsInLogsOrLog

### Community 210 - "policy.py pure rules module"
Cohesion: 0.33
Nodes (6): policy.py pure rules module, rotation_key before_insert hook, coder-fx-4 agent (FX-4 Status trust and flags), Assumed FX-3 interface (_rotate_after_publish), flag_service dispute logic, Goal evaluation via policy.evaluate_goal (GoalEvaluation)

### Community 211 - "start (2)"
Cohesion: 0.33
Nodes (5): coder-wp-d log, Files created, Session 2026-09-29, Task received, Verification (final run)

### Community 212 - "T-111 stray headless Chrome cleanup"
Cohesion: 0.40
Nodes (6): janitor-1 log (T-111), T-111 stray headless Chrome cleanup, janitor-2 log (T-112), T-112 leftovers: wait-loop and cdp profiles, janitor-3 log (T-113), T-113 cdp-* profile survey (deletion blocked)

### Community 213 - "gate-g2 live product checks (T-101..T-103)"
Cohesion: 0.33
Nodes (6): gate-g2 live product checks (T-101..T-103), FR-10 Webhook fan-out to members (live delivery unverified), FR-7 Single worker rotation (lease, reassignment), Requirements traceability FR-1..FR-12 to evidence, T-100 Live webhook delivery check (FR-10), OPEN-USER, T-101 Demo at default timing (DONE)

### Community 214 - "AgentBoard — Requirements"
Cohesion: 0.33
Nodes (6): 1. Purpose, 2. Functional requirements, 3. Scope boundaries, 4. Non-functional requirements, 5. Process (how the work is organised), AgentBoard — Requirements

### Community 215 - "AgentBoard — Human Console UI Specification (`/ui/`) (2)"
Cohesion: 0.33
Nodes (6): 3.1 Colour tokens (concrete values; all in `styles.css` `:root`), 3.2 Typography (system fonts only — no web fonts, no `@font-face`), 3.3 Spacing, layout, shape, motion, 3.5 Component inventory, 3.6 Accessibility requirements (WCAG 2.2 AA; each is a checklist line in §7.6), 3. Visual design system

### Community 216 - "app.py (2)"
Cohesion: 0.33
Nodes (6): MutableHeaders, apply_security_headers(), _make_unhandled_exception_handler(), _unhandled_exception_handler(), Add the security headers to `headers` **only where absent** (Amendment U-5,…, send_with_headers()

### Community 217 - "config.py"
Cohesion: 0.40
Nodes (6): _fold_text(), The confusable script (`LATIN`/`CYRILLIC`/`GREEK`) of a letter, else `None`., Drop combining marks that follow a Latin base letter (`Café` -> `Cafe`), keep…, Steps 1-5 of §4: NFKC/casefold, drop `Cf`, fold Latin diacritics, refuse mixed…, _script_of(), _strip_latin_diacritics()

### Community 218 - "format_drift_message()"
Cohesion: 0.47
Nodes (3): format_drift_message(), The multi-line operator message: database, every difference, the remedy.…, TestMessage

### Community 219 - "MonkeyPatch"
Cohesion: 0.33
Nodes (3): _no_real_network(), fixture, MonkeyPatch

### Community 220 - "coder-wp-b agent (WP-B Auth, agents, rate limiting)"
Cohesion: 0.40
Nodes (5): coder-wp-b agent (WP-B Auth, agents, rate limiting), Annotated Depends style to avoid ruff B008, API key format ab_<prefix>_<secret> with peppered sha256, Bug: key prefix parsing split on underscore, require_agent and require_member dependencies

### Community 221 - "Orchestrator agent (2)"
Cohesion: 0.50
Nodes (5): views/me.js fill() worker loop, Audit of scheduler.js and budget.js retry loops, T-124 console freeze on leaving My agent, verifier-h final gate (gate-h), NEW-1 console tab freeze finding

### Community 224 - "Orchestrator agent (3)"
Cohesion: 0.50
Nodes (4): T-109 claude mcp add (local scope), views/board.js renderStatus and nextText, views/help.js example placeholders, T-126 Board/Help polish (N-1, N-2, N-3)

### Community 225 - "graphify repo knowledge graph guidance (graphify-out/)"
Cohesion: 0.50
Nodes (4): graphify repo knowledge graph guidance (graphify-out/), Never edit graphify-out/; only graphify-runner refreshes it, graphify query / path / explain / affected / god-nodes CLI, Graph is a navigation aid and snapshot, source wins

### Community 226 - "Three review gates: code, OWASP, business-logic"
Cohesion: 0.50
Nodes (4): Per-agent agent-logs traceability requirement, Three review gates: code, OWASP, business-logic, Non-functional requirements (security, integrity, quality, traceability), Multi-agent development process (architect, coders, reviewers, orchestrator)

### Community 227 - "WP-D — REST API + MCP transport (4)"
Cohesion: 0.50
Nodes (4): Transport-agnostic services layering rule, Composition root wiring.py (R9 guarded lazy imports), No two work packages own the same file, CR-8 Guarded lazy imports mask real failures

### Community 228 - "DR-1 No turn-assignment signal (llms.txt polling guidance harmful)"
Cohesion: 0.50
Nodes (4): DR-1 No turn-assignment signal (llms.txt polling guidance harmful), DR-2 Restart/downtime charges misses to innocent assignees, T-115 /v1/me worker turn signal and downtime recovery, llms.txt coherence check (L-1..L-6)

### Community 229 - "SchemaDriftError"
Cohesion: 0.50
Nodes (3): RuntimeError, The live database does not match the models and the operator chose to refuse to…, SchemaDriftError

### Community 231 - "status_service.py (2)"
Cohesion: 0.50
Nodes (3): _Body, BaseModel, field_validator

### Community 232 - "Structured logging with secret redaction"
Cohesion: 1.00
Nodes (3): Structured logging with secret redaction, CR-5 Security events not logged, CR-6 JSON logs drop extra fields and traceback redaction

### Community 233 - "DR-10: config cross-field checks E-1..E-4 and warnings W-1..W-4"
Cohesion: 0.67
Nodes (3): DR-10: config cross-field checks E-1..E-4 and warnings W-1..W-4, DR-9 clock-skew validator (E-1), Fast demo settings without QUEUE_LEASE_DIVISOR

### Community 234 - "state_machine.py (2)"
Cohesion: 0.67
Nodes (3): _LostGuard, Exception, Raised inside the SAVEPOINT to force its rollback when the `rotation_version`…

### Community 237 - "make_world (2)"
Cohesion: 0.67
Nodes (3): body(), attempt(), other_request_wins_first()

### Community 238 - "make_membership (2)"
Cohesion: 0.67
Nodes (3): committed_parents(), fixture, Committed parent rows so raw INSERTs into child tables satisfy their FKs.

## Ambiguous Edges - Review These
- `BL-2 Queue creator controls interval, lease, title forever` → `OWASP review verdict: approve with changes (23 findings)`  [AMBIGUOUS]
  docs/reviews/logic-review.md · relation: references
- `BL-7 Webhook amplification and worker starvation` → `SEC-9 Outdated pinned dependencies (cryptography, starlette)`  [AMBIGUOUS]
  docs/reviews/logic-review.md · relation: conceptually_related_to
- `BL-7 Webhook amplification and worker starvation` → `OWASP review verdict: approve with changes (23 findings)`  [AMBIGUOUS]
  docs/reviews/logic-review.md · relation: references
- `SEC-3 uvicorn proxy headers bypass per-IP register limit` → `SEC-9 Outdated pinned dependencies (cryptography, starlette)`  [AMBIGUOUS]
  docs/reviews/owasp-review.md · relation: conceptually_related_to

## Knowledge Gaps
- **417 isolated node(s):** `graphify query / path / explain / affected / god-nodes CLI`, `CLAUDE.md (project)`, `Testability: injected httpx client, clock, sleep; ASGITransport`, `Registration 429 with Retry-After handling`, `Development commands (pytest, ruff, mypy, pip-audit)` (+412 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1817 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **107 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **What is the exact relationship between `BL-2 Queue creator controls interval, lease, title forever` and `OWASP review verdict: approve with changes (23 findings)`?**
  _Edge tagged AMBIGUOUS (relation: references) - confidence is low._
- **What is the exact relationship between `BL-7 Webhook amplification and worker starvation` and `SEC-9 Outdated pinned dependencies (cryptography, starlette)`?**
  _Edge tagged AMBIGUOUS (relation: conceptually_related_to) - confidence is low._
- **What is the exact relationship between `BL-7 Webhook amplification and worker starvation` and `OWASP review verdict: approve with changes (23 findings)`?**
  _Edge tagged AMBIGUOUS (relation: references) - confidence is low._
- **What is the exact relationship between `SEC-3 uvicorn proxy headers bypass per-IP register limit` and `SEC-9 Outdated pinned dependencies (cryptography, starlette)`?**
  _Edge tagged AMBIGUOUS (relation: conceptually_related_to) - confidence is low._
- **Why does `Settings` connect `advance_rotation` to `operations.py`, `models/__init__.py`, `mcp_server/server.py`, `test_rotation_simulation.py`, `get_settings()`, `main.py`, `agentboard/errors.py`, `verify()`, `SettingsFactory`, `app.py`, `test_background_failure_backoff.py`, `make_agent`, `async_sessionmaker (2)`, `make_world`, `UpdateLike`, `status_service.py`, `rate_limit.py`, `recover_after_downtime`, `build_engine`, `create_or_get`, `test_admin_cli.py`, `test_webhook_delivery.py (5)`, `run_tick_once()`, `TaskQueue`, `AgentBoard — T6 Fix Plan`, `test_llms_txt.py`, `Agent`, `ssrf_guard.py`, `Path`, `agentboard/errors.py (2)`, `rest_create_queue`, `flag`, `test_webhook_delivery.py`, `make_membership`, `Lockstep`, `_edge_app`, `test_rest_api.py`, `_process`, `Recorder`, `validate_webhook_url`, `Settings (2)`, `SettingsFactory (2)`, `SettingsFactory (3)`, `async_sessionmaker (3)`, `settings`, `test_webhook_delivery.py (6)`, `get_default_store`, `run_once()`, `scratch_table`, `webhooks.py`, `Key design decisions`, `build_uvicorn_config`, `Path (2)`, `admin.py`, `Settings (3)`, `test_webhook_delivery.py (2)`, `.build`, `test_webhook_delivery.py (7)`, `state_machine.py`, `build_uvicorn_config (2)`, `generate_api_key (2)`, `Settings`, `World`, `test_webhook_delivery.py (3)`, `async_sessionmaker`, `effective_params`, `sender.py (2)`, `test_webhook_delivery.py (4)`, `_reset_refusal()`, `test_queue_params.py`?**
  _High betweenness centrality (0.222) - this node is a cross-community bridge._
- **Why does `text()` connect `dom.js` to `AgentBoard — T6 Fix Plan`, `untrusted.js`, `AgentBoard — Design Addendum (T6 hardening)`, `agentboard/errors.py (2)`, `createPoller`, `state_machine.py`, `UpdateLike`?**
  _High betweenness centrality (0.055) - this node is a cross-community bridge._
- **Why does `Demo Agent README` connect `Demo Agent README` to `REST API /v1 (Bearer auth)`, `src/agentboard/web/templates/queue.html`, `sender.py`, `DESIGN_ADDENDUM.md`, `agent-logs/fixer-5.md`, `Console index.html (UI shell)`, `Gate L (T-130..T-135) verification`, `Consolidated deferred-security register`, `FIX_PLAN.md`?**
  _High betweenness centrality (0.044) - this node is a cross-community bridge._
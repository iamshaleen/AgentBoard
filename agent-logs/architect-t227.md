# architect-t227 — plan for T-227 (member skill) and T-228 (adversarial MCP tester)

## 2026-10-15 (Opus 5.5)

### Task received
Produce a PLAN (not code) for the two user-approved items from the google/agentmesh comparison:
T-227 (ship a compact, server-served AgentBoard member skill with a member-side installer and
zero-call drift detection) and T-228 (an adversarial LLM tester for the MCP surface, modelled on
agentmesh's chaos-agent, with an offline deterministic mode and a capped real-model trial).
Deliverable: `docs/PLAN_T227_T228_skill_and_chaos.md` + this log + tasks.md entries. Implementers
are Haiku 5.5, reviewers Sonnet 5.5, so the plan must be precise enough to implement without
guessing.

### gstack skill used
Ran gstack `/plan-eng-review` on the draft plan (SKILL loaded; preamble `gstack-skill-start`
executed — SESSION_KIND interactive, SKILL_START_PROTO 1, healthy install v1.91.101.0). As the
autonomous architect sub-agent there is no human to answer AskUserQuestion, so I applied the
review substance (Scope challenge + the four review axes) and auto-decided the recommended
options, recording them in the plan's `## GSTACK REVIEW REPORT`. The review surfaced six concrete
findings (F1-F6) that I folded back into the plan before finalising.

The `/plan-eng-review` preamble also loaded prior learnings that materially shaped the plan:
`killpg-fork-race-and-sig-ign` and `uv-run-not-group-leader` (WP-C subprocess teardown) and
`cso-64mib-source-cap` (the reviewer's `/cso` must run from a scratch checkout because AgentBoard
is ~95 MiB > the 64 MiB cap).

### graphify queries
graphify CLI on PATH (`/Users/shaleen/.local/bin/graphify`); graph built 2026-10-07 (stale for
T-226 files, as the brief warned).
* `graphify query "llms_txt route open paths no key auth allowlist" --budget 3000` — oriented me to
  `src/agentboard/web/llms_txt.py`, `routes.py`, `tests/test_llms_txt.py`, `test_platform.py`,
  `test_html_ui.py`. Helped (found the open-path enumeration surface).
* `graphify explain "llms_txt.py"` — gave the import edges (routes.py L49, test_llms_txt.py L23,
  test_t192_email_off.py). Helped.
* `graphify query "(removed in T-229) FakeLLM McpConnection Recorder AgentRunner pricing spend cap"` and
  `"wait_for_change result events since server_time your_turn"` — located the harness pieces
  (llm.py, mcp_client.py, agent.py, recorder.py, config.py Pricing). The second (wait service)
  did NOT surface `services/watch_service.py` (built after the 2026-10-07 graph; stale), so I fell
  back to Read on `watch_service.py` and `api/watch_schemas.py`. Logged as graphify miss.
Everything else was direct Read of the T-226 files (waiter, pilot skills) per the brief, and of
the read-only agentmesh reference clone (`skill.go`, `chaos-agent/agent.py`).

### Key decisions and why
* **Serve the skill, don't embed it** (D2). Agentmesh embeds SKILL.md in its compiled binary
  because it has no live server; AgentBoard does, so `GET /skill.md` keeps the skill and the
  running server version in lock-step and removes the stale-embedded-copy failure mode. The
  installer is a thin client that GETs the route.
* **Drift with zero model-facing tokens on the hot path** (D3). The version is `sha256(body)[:12]`
  exposed as the `/skill.md` `ETag`/`X-Skill-Version` headers (the installer reads them over a
  key-less GET, no model call). The MCP `initialize` instructions gain ONE static sentence that
  names WHERE the version lives (the header), not the value — so it stays a constant for the
  existing size/parity tests and adds no per-turn tokens. Rejected a `skill_version` field on
  `wait_for_change`/`get_latest_status`: it would bill tokens on every turn for a value that
  changes only on a server upgrade.
* **Disjoint file sets** (D4). WP-A owns everything server-side INCLUDING the open-path test
  enumeration edits and the llms.txt pointer, so WP-D stays docs-only (README, DESIGN_ADDENDUM
  §7.0, an app.py comment) and never collides with WP-A. WP-A does not touch app.py; WP-D touches
  only its comment. WP-C is all-new files under `examples/live_test/chaos/` + two new test files.
* **WP-C lives under the live-test project** because it needs the harness pieces (the harness LLM class, removed in T-229,
  FakeLLM, McpConnection, Recorder, CostTracker) and the model SDK, which only that project has.
  The live-test project must not import `agentboard`, so real mode starts the server as a
  subprocess; the deterministic offline end-to-end test lives in the ROOT project (where
  `agentboard` is importable and `build_app`/`running_mcp`/`make_actor` exist, and where
  `test_livetest_harness_app.py` already imports `examples.live_test.harness.*`).
* **Caps for the trial** (from the brief + review): global `CostTracker` cap default US$1 (refused
  above US$2 without `--allow-high-cap`), a `--max-tool-calls` default 200, model
  the harness model (`config.MODEL_ID`, removed in T-229). Each real-mode finding must be
  reproduced by a plain REST/MCP call before it is reported as a bug (the reproduction gate).

### Eng-review findings folded in (F1-F6)
F1 MCP payload cap 4,200 chars (`test_mcp_tools.py:289`, ~119 char headroom) — §3.2, R2.
F2 subprocess server: `start_new_session` + `killpg` sweep + `finally` DB cleanup — §5.2.
F3 `/cso` 64 MiB cap workaround — §7. F4 `force_due` for deterministic turn/lease tests — §5.4.
F5 installer drift = byte compare, ETag is only a caching convenience — §4. F6 `report.py` owns
its leak patterns (can't share recorder's private constant without breaking file disjointness) — §5.4.

### Graph staleness
I changed only docs + logs (no source). Per the repo rule I did NOT run `graphify update`. Graph
is STALE (does not index this plan, the T-226 waiter files, or any T-227/T-228 work). Only a
graphify-runner agent refreshes it.

### Status
DONE. Plan at `docs/PLAN_T227_T228_skill_and_chaos.md` ends with `## GSTACK REVIEW REPORT`
(VERDICT: APPROVE FOR IMPLEMENTATION, NO UNRESOLVED DECISIONS). No open question blocks
implementation; the only user confirmation worth getting is the US$1 cap + model for the T-228
trial, which the user already authorised ("lets try it").

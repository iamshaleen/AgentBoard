# runner-scaling (12v12 zero-spend dry run, 2026-10-16)
- gstack skill: /qa-only (adapted to a CLI/job dry run; report only, no code changed, no browser UI QA).
- graphify queries: none (known files; read README/run_pilot.sh directly). Graph stale: no code changed by this run.
- Ran: fake claude (README), server pilot30.env + store (realistic, 7min-goal schedule), then
  CLAUDE_BIN=fake AB_MODE=waiter-llm AB=12 SOLO=12 MINUTES=2 W=~/agentboard-dry/w run_pilot.sh.
- Run folder: ~/agentboard-dry/w/runs/20261016T045257Z
- Findings: browsers up 24; 12 waiters started and stayed up to END; every ab-N.jsonl has poll lines;
  hooks export ENABLE_TOOL_SEARCH=false and deny the 5 other mcp tools (12/12); solo ran 12 agents (47 sessions);
  call-totals.json/metrics.json/meta.json fields OK; all *.err empty; secret files removed; no leftover PIDs.
- Peak load: memory free 71% -> 57% min, load avg 2.0-2.4, no swapouts; processes matching chrom|browse peaked 173 (baseline 27).
- Stopped server/store by PID; DB and agents.json removed.

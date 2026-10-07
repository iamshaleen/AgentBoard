Model (actually ran): claude-sonnet-5-5

# fixer-lt-docs: T-207 group D (docs and tooling)

Spec: docs/live-test/DESIGN.md 4, 6.2 (LT-2), 6.3 group D, 8. No git state changes, no src/ edits,
no servers, no API calls. The session was cut off once by an API limit; resumed from the partial tree.

## Done
- F-12 `examples/live_test/analyze.py` + `tests/test_livetest_analyze.py` (34 tests). Reads one LT-2
  run folder, writes `analysis.md` + `analysis.json` (byte-identical on rerun; no clock/network/LLM).
  Tables: run, tokens by agent / arm / turn kind, per-turn percentiles, per user-hour (extrapolated,
  labelled), transitions, detection per transition x agent / per agent / per arm, per check and per
  detected change and per correct detection, change -> claim -> corroboration chain, status claims,
  queue samples (+ candidate lease misses), samples by agent, /v1/me at end, outcomes and violations,
  break-even N* (gated and ungated, raw/fresh/$), page-weight sensitivity (2k/10k/30k + measured),
  input files with sha256. Every row ends with a `source` cell (and a `source` list in the JSON).
  Fake/unknown mode refused (exit 2) unless `--allow-fake`; then `analysis-FAKE.*` / `-UNKNOWN.*`
  with a banner. No bars/verdict wording (a test greps the output). Prices: Sonnet 5.5 $2/$10,
  cache write $2.50, cache read $0.20 per MTok, source claude-api skill (`shared/models.md`,
  `shared/prompt-caching.md`), as of 2026-10-07; a test pins them to the harness `PRICING`.
- F-13 `docs/live-test/SMOKE.md`: procedure, 10 readings with where to find them, cap formula
  (global = min($5, 6 x smoke cost), sub-cap rule, worked example), decisions the smoke feeds.
- F-14 `examples/live_test/README.md` and `TIMING.md` rewritten to DESIGN 3.1-3.3 and the group-S
  facts (port 8794, 180/150, probe 15, wake 180, timeout 100, run 15 / smoke 5, skew/recheck 60,
  quarantine 180/360, bearer-only operator, `run/start`, `runs/` fully ignored, `mkdir -m 700`,
  seed-then-run < 30 s, verification-round correction, expected latency, fallbacks). Doc/profile
  consistency tests are in test_livetest_analyze.py.

## Checks
pytest tests/test_livetest_analyze.py (34 pass); ruff check + format and mypy clean on analyze.py
and the test file. Analysis compatibility with the in-flight harness checked by reading
harness/agent.py and evidence.py (wakes: arm/kind/wake/queue/fetched/tool_result_chars; tokens:
kind/wake_kind/queue/wake/mode; status-history files `{slug,queue_id,complete,items}`;
`whoami-<agent>-end.json` = `/v1/me`; mode values real/fake).

## Graphify
No graphify query used for orientation (read source directly: store/seed/profile/harness files and
status schemas); one `graphify query` at the start returned a broad subgraph, then read
`api/schemas.py` directly. Graph is stale: new files analyze.py, SMOKE.md, README/TIMING rewritten.

## Reconciliation with the finished harness / seed (second pass)
- analyze: loads `tool-calls.jsonl` (per-call `tool_result_chars`: cross-check note on the page-weight table, fallback page measure chars/4 when usage deltas are not measurable) and lists `preflight.json` among the inputs; token-row `wake_kind` names orphan turns; a status history with `complete: false` is warned. 38 tests pass; ruff/mypy clean.
- README: harness flags incl. `--agent-cap-usd`, new files (`tool-calls.jsonl`, `preflight.json`, `run.json.arms` keys), ab-4 status reads from t=180 s, seed behaviour on an existing `agents.json` (verify only; replaced DB -> unknown keys -> error asking for `--reset`; hence delete the file with the DB).
- The harness rehearsal folder was a scratch dir and its path is not in the harness log, so I could not re-run analyze on it; the fixture-based tests stand in.

## T-208 pass (docs/analyze)
- CR-LT-30: detection latency split by belief source (llm vs code) per transition, per agent, and per arm (rows any/llm/code; compare like with like). Tests added.
- CR-LT-37: SMOKE.md readings 4b (429/529/5xx vs fatal) and 4c (MCP inputSchema accepted on the first wake), explicit `--agent-cap-usd 1.00` in the smoke command.
- New "Harness events" table (transient vs fatal, timeouts, tool-call errors, blocked_tool_call, published_free_text, truncations) and `ARM DAMAGED` warnings from run.json/violations/wakes; tolerant of absence. Exact harness field names are guesses: matched on violation types `blocked_tool_call`/`published_free_text`, wake fields `transient_errors`/`fatal_errors`/`truncated_tool_calls`, tool-call flags `blocked`/`truncated`, any key/outcome containing "damaged".
- ab-4 status reads: 4 (first at t=180 s) in DESIGN.md line 101 (single permitted edit) and TIMING.md; README operator line updated for plain-text `GET /operator`.
- 40 tests pass; ruff/mypy clean. Graph stale.

## T-209 pass (Gemini; F-25, F-26, gate L1/L2/L4/L6)
- analyze: Gemini usage mapping (uncached input, cached input, output, thinking own column, prompt total, usage_mismatch recomputed per call + warning), Gemini prices ($0.30/$2.50 incl. thinking/$0.03, source URL + 2026-10-07), raw/fresh/cached columns, finish reasons and API attempts in Harness events, provider fields in the run table, page-weight growth now net of output+thinking. L2: analysis files written 0600. L6: `already_correct` outcome (own column, not missed). 52 tests, ruff/mypy clean.
- docs: README/SMOKE/TIMING Gemini rewrite (GEMINI_API_KEY, caps $2.00/$0.50 and smoke $0.50/$0.25, F-27 readings, no Anthropic text); L1 three DB file names; L4 violations.jsonl only when non-empty.
- Pin test vs harness PRICING skips until the harness lands Gemini (MODEL_ID starts with "gemini").

## T-212 / T-213 sync (stagger + 10-minute run)
- README/TIMING/SMOKE: 10-minute run with schedule-10min.json (arithmetic and table in TIMING), 4 independent wakes, ab-4 3 status reads, cap min($2.00, 4 x S), pacing flags and 429 policy, rate-limits.jsonl, run.json pacing, summary Pacing line; DESIGN.md section 8 D-6 and D-7 (single permitted addition).
- analyze: turn percentiles use wall_ms minus pacer_wait_ms (rows: turn s excl. pacer wait, pacer wait s, wall s incl., model call s from duration_ms); new "Pacing and rate limits" table reads rate-limits.jsonl and run.json pacing. No 900 s default existed (length comes from run.json; fixture now 10 min).
- `uv run --project examples/live_test pytest -q examples/live_test/tests`: 330 passed; ruff/mypy clean on analyze and its test.

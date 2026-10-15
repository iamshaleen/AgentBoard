# coder-readme-results (docs coder, Haiku 5.5)

Task: update README.md with architecture diagram, Claude Code smoke-test results, chaos-trial paragraph;
fix two loose ends (chaos runbook WEBHOOK_SECRET_ENC_KEY step; duplicate "removed in T-229" in orchestrator log);
run the T-229 removed-model grep. Nothing committed, no branch, no push. Attempted nothing outside those files.

gstack: no skill fits uncommitted docs. `/document-release` is for post-ship docs, so it was not run; the
edits were made directly. No `/ship` (no push or PR asked). graphify: one read-only `graphify query` for
orientation (the hook demanded it); its results pointed at the same run records. graphify-out/ not written.
The graph is stale after these doc edits; only a graphify-runner refreshes it.

## Sections added to README.md

| Section | Lines (after edit) | Sources |
|---|---|---|
| `## Architecture` (embeds `docs/diagrams/agentboard-architecture.png`, links test-tooling PNG and `docs/ARCHITECTURE.md`) | 29-39 (11) | `docs/diagrams/agentboard-architecture.mmd`, `agentboard-test-tooling.mmd` |
| `## Results: Claude Code smoke test (10 AgentBoard + 10 independent agents)` (setup, metrics table, headline, savings, latency, platform finding, caveats, run links) | 482-534 (53) | see number table below |
| `### Adversarial (chaos) trial` | 535-543 (9) | `docs/live-test/runs/20261015T053902Z-chaos-trial/summary.md`, `meta.md` |

Placement: Architecture sits before Quickstart as asked. Results and chaos sit after the Demo section (before
Operator CLI) so the Quickstart stays near the top. Nothing else in README was changed.

## Number sources

Session baseline and independent columns: `docs/live-test/runs/20261014T011656Z-claude-code-pilot/analysis.md`
(headline tables), `summary.md` (per-arm table).
waiter-llm and waiter-gate columns: `docs/live-test/runs/20261014-T226-validation/analysis.md` (headline table),
`summary-waiter-llm.md`, `summary-waiter-gate.md` (per-arm and published-status tables).

| Number in README | Value | Source |
|---|---|---|
| Cost per agent, session / waiter-llm / waiter-gate / independent | 0.664 / 0.245 / 0.094 / 1.465 | pilot analysis headline; T-226 analysis headline |
| Cost whole arm | 6.64 / 2.45 / 0.94 / 14.65 | T-226 analysis "Arm totals" (llm 2.45 = summary 2.448; gate 0.94 = summary 0.942); pilot analysis |
| Model calls per agent | 26.6 / 7.9 / 3.0 / 59.4 | pilot analysis; T-226 analysis |
| Store visits (whole arm) | 15 / 15 / 22 / 169 | pilot analysis; T-226 analysis; summary-waiter-gate.md |
| Wrong readings or statuses | 0 / 0 of 15 published / 0 of 18 published / 0 | T-226 analysis table; summary-waiter-llm.md, summary-waiter-gate.md |
| Median goal confirmation | 88 s / not in run / 117 s (9 of 10) / 16 s | pilot analysis; T-226 analysis (detection timeline and headline) |
| Ratio 15.6x cheaper, gate vs independent | 15.6x (0.064x) | T-226 analysis headline |
| Gate: 12 republishes of 18 wakes, model ran 6 times | 12, 18, 6 | T-226 analysis "What each change bought"; summary-waiter-gate.md |
| Verification turns 72% of gate delay; ~45 s parallel estimate | 72%, ~45 s | T-226 analysis "Detection timeline" (45 s is labeled an estimate there) |
| Platform finding `hearthside-verify`, 1 of 2 votes | as stated | T-226 analysis Finding 1 |
| Earlier rejected publishes, 2 of 17, `Hearthside Goods` | 2 of 17 | pilot analysis cause 6 |
| Second waiter-llm run: 0.240, 7.2 calls, 14 visits, 118 s (10 of 10), met at t+420 s | as stated | `20261014T101935Z-7min-goal/summary.md` (per-arm and header); its header says "10 minutes", folder says 7min (noted in README) |
| Pricing $3 / $3.75 / $0.30 / $15 per M | as stated | pilot analysis and summary.md |
| Scenario: $89.99, 12 in stock, decoy $59.99 at 4:00, back at 5:00, $64.99 at 8:00, goal <= $69.99 | as stated | pilot analysis; `20261014T011656Z-claude-code-pilot/meta.json` (schedule 240/300/480 s, target 6999, start 8999, stock 12) |
| ~22 KiB HTML, 15 decoy prices | as stated | pilot analysis |
| Chaos: 39 MCP calls, 18/18 tools, 0 findings, US$0.983 of US$1.00 | as stated | chaos `summary.md`, `meta.md` |
| Chaos: 8 set_webhook refused before address check | 8 | chaos `summary.md` tool table (8 calls, 8 errors); `meta.md` / CHANGES_vs_main section 4 for the cause (`webhook_encryption_not_configured`) |

## Loose end fixes

1. `examples/live_test/claude_code/README.md`, "Chaos mode" step 1: the server start command now exports
   `WEBHOOK_SECRET_ENC_KEY` (a fresh Fernet key from `Fernet.generate_key()`), with a paragraph saying why
   (otherwise `set_webhook` is refused with `webhook_encryption_not_configured` before the SSRF address check) and
   that it must differ from `API_KEY_ENC_KEY` (`src/agentboard/config.py` refuses a shared key).
   Sources: `src/agentboard/config.py` lines ~604 and ~634; `src/agentboard/webhooks/signer.py`.
2. `agent-logs/orchestrator.md` line 1531 (T-209 entry): "removed in T-229" now appears once
   ("...removed in T-229, together with the whole harness."). Verified by content, not line number.

## Checks

Link check (every relative link and image in README.md, `ls`-style test): all resolve, including
`docs/diagrams/agentboard-architecture.png`, `docs/diagrams/agentboard-test-tooling.png`, `docs/ARCHITECTURE.md`,
the four run folders, `examples/live_test/claude_code/README.md` and its anchor `#chaos-mode-adversarial-mcp-probe`
(heading present once).

Git status caveat (for the PR): `docs/diagrams/*`, `docs/CHANGES_vs_main.md` and the chaos run folder
`docs/live-test/runs/20261015T053902Z-chaos-trial/` are NOT tracked yet (`git ls-files` returns nothing). They must
be `git add`-ed for the README links to work on GitHub. The T-226 and pilot run folders are tracked.

Sensitive-content check on README.md: no keys, no real e-mail. Two pre-existing `example.com` /
`demo-...@example.invalid` placeholders were already in `HEAD` README; left as is.

Removed-model grep (T-229 plan section 6 item 8, run exactly): FAILED, it is NOT empty. Hits:
- `docs/CHANGES_vs_main.md`: 11 lines (describes the removed model code and the user's quote; the architect's file).
- `docs/diagrams/agentboard-architecture.mmd` and `.svg`, `docs/diagrams/agentboard-test-tooling.mmd` and `.svg`:
  an "Old live-test harness" box marked "removed in T-229". The PNGs embedded in README are rendered from the
  same diagrams, so the PNG very likely shows that label too (not checked visually; no re-render done).
- `agent-logs/verifier-final-gate.md`: 1 line.
Nothing in README.md matches. Not fixed here: out of scope, and the diagram PNG needs a re-render. Needs a decision:
either regenerate the diagrams without the removed-model box (and CHANGES_vs_main wording), or accept the allowlist.

## Not done

- No commit, branch, push, PR, or run of the live server. The AgentBoard server on 127.0.0.1:8781 was not touched.
- No new run or spend. Figures come only from the records listed above.

## Fixes after review

Source: `docs/reviews/readme-results-review.md` (fix 1, the diagram model label, stays as is per the orchestrator; diagrams not touched).

- Fix 2: README Architecture now says the original component design is in `docs/ARCHITECTURE.md` and what this branch adds or changes is in `docs/CHANGES_vs_main.md` (both linked). `docs/INDEX.md` gained a `CHANGES_vs_main.md` row in the "Current status of the build" table.
- Fix 3: `examples/live_test/claude_code/README.md` now reads "(`ENV=prod` refuses a shared key)". Checked in `src/agentboard/config.py`: the API_KEY_ENC_KEY/WEBHOOK_SECRET_ENC_KEY overlap refusal runs only under `ENV=prod` (`_prod_fail_fast` returns early otherwise).
- Fix 4: README Caveats gained "The independent arm is the cheapest independent design (a fresh session per check)."
- `agent-logs/fixer-docs-model-name.md`: quotes of the removed model name reworded to "the removed model name" / "removed-model terms". Plan section 6 item 8 grep now prints nothing.

Checks: every README and INDEX relative link resolves (`ls`-style test). Plan item 8 grep, run as written: no output.
Graph stale for: README.md, docs/INDEX.md, examples/live_test/claude_code/README.md, agent-logs/fixer-docs-model-name.md, agent-logs/coder-readme-results.md. No graphify command run. Server on 127.0.0.1:8781 not touched. No commit, branch or push.

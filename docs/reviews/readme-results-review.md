# Review: README results, architecture and chaos sections (2026-10-16)

Reviewer: Sonnet 5.5, gstack `/review` scoped to docs (no commit/push/PR steps). Evidence kind: static read of
the README against the run records; greps run in the worktree; both PNGs viewed.

## Verdict: APPROVE WITH FIXES (no wrong numbers; 1 blocking wording/diagram fix, 3 optional)

## Numbers and claims checked (all match their sources)

| README claim | Source | Result |
|---|---|---|
| Setup: aurora-kettle, ~22 KiB, 15 decoy prices, 30 s checks, 10 min, $89.99/12 stock, 4:00 $59.99 OOS, 5:00 back, 8:00 $64.99, goal <= $69.99 | pilot analysis.md L4-5, meta.json schedule | OK |
| Cost/agent 0.664 / 0.245 / 0.094 / 1.465; arms 6.64 / 2.45 / 0.94 / 14.65 | pilot summary.md per-arm; T226 analysis headline; gate 0.942 | OK |
| Model calls 26.6 / 7.9 / 3.0 / 59.4 | same | OK |
| Store visits 15 / 15 / 22 / 169 | same | OK |
| Wrong 0, 0 of 15, 0 of 18, 0 | T226 analysis, summaries | OK |
| Goal confirmation 88 s / not confirmed / 117 s (9 of 10) / 16 s | pilot summary, gate summary | OK |
| 15.6x, 3.0 vs 59.4 calls | 1.465/0.094 | OK |
| 18 wakes, 12 gate republishes, model ran 6 times (1 + 3 + 2) | T226 analysis | OK |
| 72% of delay, ~45 s if parallel (not built) | T226 analysis | OK |
| hearthside-verify, pending 1 of 2 votes; "Hearthside Goods" 2 of 17 rejected | T226 finding 1; pilot analysis item 6 | OK |
| 7-minute run: 0.240, 7.2 calls, 14 visits, 118 s (10 of 10), goal t+420 s, folder name vs header | 7min summary.md, meta.json | OK |
| Rates $3 / $3.75 / $0.30 / $15 per M | summary headers | OK |
| Chaos: 39 MCP calls, 18 of 18 tools, 0 findings, US$0.983 of 1.00, 8 set_webhook refused with webhook_encryption_not_configured, SSRF guard not exercised | chaos summary.md, meta.md, findings.md | OK |

## Overstatement and caveat check

- No claim that the skill saves tokens (not measured): none made. OK.
- Chaos SSRF non-coverage, n = 1, "0 findings is not proof": stated. OK.
- n = 1 per mode, one product, Haiku 5.5, list-price equivalents, site-specific gate extraction, independent arm
  reused from baseline: all present in **Caveats**.
- Not stated (optional): the independent arm is the cheapest independent design, a fresh session per check
  (T226 analysis Caveats); this makes "15.6x" specific to that design.

## Required and optional fixes

1. (BLOCKING, small) `docs/diagrams/agentboard-test-tooling.{mmd,svg,png,excalidraw}`: the Chaos node reads
   "1 attacker, Haiku 5.5". Task rule: no model name in the diagrams. Replace with `1 attacker session`, re-render the
   PNG and SVG. (The architecture diagram has no model name.)
2. (optional) README "Architecture" ends "the component detail is in docs/ARCHITECTURE.md". That file has no
   `/skill.md`, `/v1/me/wait`, waiter or `?tools=all` (grep = 0), so the green and orange nodes are not in it.
   Replace with: "the original component design is in `docs/ARCHITECTURE.md`; what this branch adds or changes is listed in
   `docs/CHANGES_vs_main.md`." (also add CHANGES_vs_main.md to docs/INDEX.md; neither README nor INDEX links it now).
3. (optional) `examples/live_test/claude_code/README.md` L211-212: "(the server refuses a shared key)" is true only
   with `ENV=prod` (src/agentboard/config.py L622-634; L98); `pilot30.env` sets `ENV=dev`. Replace with "(`ENV=prod`
   refuses a shared key)".
4. (optional) README Caveats: add "The independent arm is the cheapest independent design (a fresh session per check)."
5. (cosmetic) Diagram legends say "this worktree" and nodes cite internal ids (T-229); architecture PNG is very wide
   with overlapping edge labels ("REST, Bearer key" / "MCP tools, Bearer key"). Legible at full size.

## Checklist

1. Numbers and claims: PASS (zero wrong numbers).
2. Diagrams: PASS with fix 1 (model name in the test-tooling diagram); match README text; ARCHITECTURE.md gap = fix 2.
3. Links and images: every link and image in README.md, claude_code/README.md and CHANGES_vs_main.md resolves in the
   worktree. Chaos-mode anchor `#chaos-mode-adversarial-mcp-probe` matches the "## Chaos mode (adversarial MCP probe)" heading.
4. WEBHOOK_SECRET_ENC_KEY instruction: PASS. Key is generated inline (Fernet.generate_key), no real key, separate from
   API_KEY_ENC_KEY, `pilot30.env` sets neither. Wording nit = fix 3.
5. Secret scan: PASS. `ab_...`, `Bearer ...`: no hits. 44-char base64: only excalidraw payloads inside the two .svg files
   (false positive). Emails: `me@example.com` (README L216), `demo-...@example.invalid` (L456), placeholders only.
6. Removed-model grep (PLAN_T229 section 6 item 8): prints nothing outside the allowed T-229 records (the only hits are
   in agent-logs/fixer-docs-model-name.md, a T-229-class record that quotes the term; add it to the exclusions or
   ignore: it is not a README/docs/diagram hit).

## Untracked paths the PR must add

- docs/diagrams/ (png, svg, mmd, excalidraw: 8 files; README embeds both PNGs)
- docs/CHANGES_vs_main.md
- docs/live-test/runs/20261015T053902Z-chaos-trial/ (summary.md, meta.md, findings.md)
- examples/live_test/claude_code/run_chaos.sh, examples/live_test/claude_code/skills/chaos/ (chaos runbook targets)
- examples/skill_installer/ (README links its README)
- agent-logs/coder-readme-results.md, agent-logs/fixer-docs-model-name.md, agent-logs/reviewer-readme-results.md, this review
- Do NOT add graphify-out/cache/** (untracked graph cache).
Already tracked (no action): the three other run folders, docs/ARCHITECTURE.md.

# Scaling smoke test, 2026-10-16: summary of what was done, why, and the results

Sources: commits 678c15a and 7a92b4b; [analysis.md](analysis.md), [PREREG.md](PREREG.md),
[metrics.md](metrics.md), [the harness review](../../../reviews/scaling-harness-review.md) and the
`agent-logs/*-scaling*.md` logs.

## 1. What was done and why

- **Model roles and one task at a time** (commit 678c15a, CLAUDE.md). Opus 5.5 plans, designs, orchestrates
  and reviews; Sonnet 5.5 implements, builds and fixes; Haiku 5.5 handles quick answers, summaries and
  extraction. Sub-agents run one task at a time unless the tasks are independent and touch different files.
  *Why:* the user made this a binding rule for all future work.
- **Setup changes before any paid run**, each to make the comparison fair and measurable:
  - *MCP tool loaded up front* in AgentBoard turn sessions (`ENABLE_TOOL_SEARCH=false`, only
    `publish_status` allowed). The 2026-10-14 run spent 14 ToolSearch calls finding it.
  - *Waiter polls counted* (`--log-polls`) and reported apart from LLM and MCP calls, so the AgentBoard
    group does no uncounted work.
  - *metrics.json per run*, one machine-readable file for the charts.
  - *Time to detect the price drop charted next to cost*, because it is what AgentBoard trades for the saving.
  - *Predictions written down first* (PREREG.md): hypotheses H1–H7, stop rules and a spend cap.
  - *Zero-spend dry run at 12 agents in each group* with a fake `claude`: 24 browsers and 12 waiters started,
    polls were logged, every metrics file was written; free memory fell from 71% to 57% with no swapping.
- **Four paid runs**: 5, 8, 10 and 12 agents in each group, Claude Code (`claude -p`) on Haiku 5.5, 10 minutes
  each, one at a time. Each run puts a waiter-driven AgentBoard group (one short session per turn) and a
  group of independent agents (a fresh one-check session every 30 s) on the same product page at once.
- **Two recorded decisions** (PREREG "Amendments"): 10-minute runs, chosen before run 1 because AgentBoard's
  goal confirmation lands at about t+538 s; and stop rule 3 amended after the 8-agent run (user's decision),
  so a reading stamped within 5 s before a store change that matches the new page counts as a boundary
  reading, not a wrong one. Without it the series would have stopped after 8 agents.
- **Harness bug fixed**: the independent loop stopped on any reply containing `GOAL_MET`, so three agents
  that wrote "no GOAL_MET line is printed" stopped early. It now matches only a line starting `GOAL_MET `.
- **compare.py**: builds metrics.csv, metrics.md and six SVG charts across the runs, with boundary readings
  reported apart from wrong ones.
- **Cost correction**: Claude Code 2.1.165 prices `claude-haiku-5-5` about 25x too high ($3 / $15 per MTok)
  and charges every cache write at the 5-minute rate, although all writes were 1-hour. `report.py` now prices
  each session from its own tokens with a per-model table; Claude Code's figure stays as a reference column.
- **Plain column names** in every table and chart.

## 2. Actual results

Per 10-minute run, Haiku 5.5 list price:

| Agents in each group | AgentBoard total cost | Independent total cost | AgentBoard cost as a share of independent | Saving with AgentBoard | AgentBoard LLM calls | Independent LLM calls | AgentBoard MCP calls | AgentBoard median time to detect | Independent median time to detect |
|---|---|---|---|---|---|---|---|---|---|
| 5 | $0.083 | $0.238 | 34.9% | 65.1% | 60 | 228 | 14 | 98 s | 13 s |
| 8 | $0.076 | $0.417 | 18.2% | 81.8% | 64 | 410 | 15 | 86 s | 17 s |
| 10 | $0.074 | $0.480 | 15.4% | 84.6% | 62 | 478 | 14 | 89 s | 12 s |
| 12 | $0.076 | $0.599 | 12.7% | 87.3% | 65 | 588 | 14 | 98 s | 13 s |

Independent agents make no MCP calls.

- **AgentBoard cost is flat** at about $0.07–0.08 per run at every size, because only one member works per
  turn (14 turns per run). **Independent cost grows linearly**, about $0.05 per agent that ran until it saw the
  goal.
- **The trade-off is detection time**: AgentBoard confirms the drop 86–98 s after it happens (one regular turn
  plus two verification turns in a row); independent agents see it in 12–17 s.
- **ToolSearch calls: 0** in every run. Against the 2026-10-14 run at 10 agents (different day, so
  indicative), AgentBoard's cost fell from $0.107 to $0.074 (−31%) and its share of independent cost from
  21.6% to 15.4%.
- **Accuracy**: 0 wrong readings or statuses once boundary readings are separated; the 5 boundary
  observations were stamped 1.1–2.5 s before a store change.
- **Hypotheses**: five of seven hit (H1, H2, H3, H6, H7). H4 is partial (ToolSearch 0, but 4.29–4.64 LLM
  calls per turn against a 4.3 limit). H5 misses as written and passes only under the amended rule.
- **Spend**: $2.04 at Haiku 5.5 list price for the whole series ($50.43 in Claude Code's own estimate, which
  the $65 cap was applied to during the runs).

## 3. Open follow-ups

- Stamp `observed_at` after the page read (or let the server stamp receipt time): removes boundary readings.
- Run the two verification turns in parallel: saves about 40 s of detection time.
- Caveats: one run per size, one product page and schedule, no confidence intervals; both groups shared one
  subscription.

# Claude Code pilot 2026-10-14: analysis

Run: 10 AgentBoard + 10 independent agents, Claude Code `claude -p` on Haiku 5.5 (subscription
auth), gstack headless browser, one realistic product page (`aurora-kettle`, ~22 KiB HTML,
~12 KiB visible text, 15 decoy prices), 10 minutes, one check every 30 s. Store: $89.99; an
out-of-stock $59.99 decoy at 4:00-5:00; the real drop to $64.99 (goal: <= $69.99, in stock) at 8:00.
Raw numbers: `summary.md`. Costs are Claude Code's API list-price equivalents ($3/M input,
$3.75/M cache write, $0.30/M cache read, $15/M output, fitted from the run).

## Headline

| Per agent | AgentBoard | Independent | Ratio |
|---|---|---|---|
| Model (LLM) calls | 26.6 | 59.4 | 0.45x |
| AgentBoard API calls (MCP) | 16.0 | 0 | |
| Store page visits | 1.5 | 16.9 | 0.09x |
| Cost (USD, API-equivalent) | **0.664** | **1.465** | **0.45x** |
| Avg context per model call | 49k tokens | 35k tokens | |

| Whole arm | AgentBoard | Independent |
|---|---|---|
| Total cost | $6.64 | $14.65 |
| Store visits | 15 | 169 |
| Cost per store check | $0.44 | $0.087 |
| Goal detected after the drop (median) | 88 s (first sighting 7 s, corroborated at 87 s) | 16 s |
| Wrong readings / false GOAL_MET on the decoy | 0 / 0 | 0 / 0 |

## Where AgentBoard's cost goes (per agent, $0.664)

| Purpose | Calls | Cost | Share |
|---|---|---|---|
| Turn work (date, open page, read, publish, plus `date` for timeout arithmetic) | 11.4 | $0.246 | 44% |
| Waiting (`wait_for_change` returns) | 12.2 | $0.211 | 38% |
| Boot (`llms.txt`, ToolSearch, whoami) | 2.0 | $0.082 | 15% |
| Final message | 1.0 | $0.019 | 3% |

Causes found in the logs:

1. **The MCP client caps a wait at ~62 s.** 73 of 122 `wait_for_change` calls ended with
   Claude Code's "The operation timed out." (median 62.4 s), not AgentBoard's 300 s. An idle
   agent wakes the model about once a minute to start waiting again.
2. **`date` arithmetic.** 69 `date` calls for 17 publishes: agents re-read the clock to size
   each wait against their end time.
3. **Context grows.** Calls start at ~34k tokens (Claude Code's own system prompt and tools)
   and average 49k: `llms.txt` (~3.5k) and every page read (~3k) stay in the session.
4. **The cadence is interval + turn time.** The next 30 s interval starts at the publish, so
   checks ran every ~38 s (15 checks in 10 min).
5. **Corroboration cost 80 s of detection.** The goal-meeting claim at 8:07 needed two more
   verification turns (8:37, 9:17) before `goal_met`.
6. **`platform` charset.** 2 of 17 publishes were rejected for `platform: "Hearthside Goods"`
   (space); the error does not say what is allowed.

## Reducing AgentBoard's cost

Estimates use this run's per-call costs (wait ~$0.017, turn ~$0.022, check session ~$0.087).

| # | Change | Kind | Est. per agent | Notes |
|---|---|---|---|---|
| 1 | **LLM-free waiting:** a tiny waiter (shell/sidecar or SDK helper) long-polls `GET /v1/me/wait` and starts a fresh model session only on `your_turn` / `goal_met` | Architecture (client pattern AgentBoard ships) | ~$0.15-0.20 (3-4x lower; ~8x below independent) | Removes all idle calls; each turn becomes a short fresh session; no context growth |
| 2 | **Turn and goal events by push** (webhook/SSE "your_turn"), so hosted agents can sleep | Architecture (server) | as #1 | Today webhooks do not announce turns |
| 3 | In-session fallback: raise the client MCP tool timeout (Claude Code `MCP_TOOL_TIMEOUT`) and return `server_time` / `seconds_left` in wait results | Config + API | ~$0.38 (-43%) | Waits 12 -> ~2-4, no `date` arithmetic |
| 4 | **Ship a skill instead of `llms.txt`** (a compact SKILL.md / tool descriptions); preload MCP tool schemas | Product/docs | -$0.05-0.08 | Removes 2 boot calls and ~3.5k tokens from every later call |
| 5 | Make `observed_at` optional (server stamps receipt time, bounded by the 30 s lease) | API logic | -$0.02-0.04 | One fewer call per turn |
| 6 | **Normalise or document `platform`** (slugify, or list the charset in the error and tool description) | API usability | -$0.01-0.03 | Removes rejected publishes |
| 7 | **Parallel verification:** assign the needed validators at once instead of in successive turns | Server logic | cost-neutral | Detection 88 s -> ~45 s |
| 8 | Extract, don't read: a selector (`browse text '#offer'`) or a per-site extractor | Agent/tooling | -10-20% of turn cost | Benefits both arms |
| 9 | A lean agent runtime (Agent SDK or API with a ~2-3k-token system prompt) instead of Claude Code's ~30k | Client | up to ~10x on every call | Not AgentBoard-specific; largest lever for a reference agent |

Combining #1, #4 and #6 makes an AgentBoard member's cost scale with its share of checks
(about 1.5 checks per agent here) instead of with the length of the watch.

## Caveats

One run, one product, n = 10 per arm. The independent design (fresh session per check) is the
cheapest independent pattern; a long-running independent session would cost more. Costs are
API-equivalents; on a subscription they are quota.

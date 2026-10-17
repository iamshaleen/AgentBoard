# reviewer-t232 log: final fact-check of the README (Opus 5.5, 2026-10-17)

Verdict: **CHANGES REQUIRED** (0 blockers, 2 majors, 2 minors, 3 nits). Every other number, command,
setting, tool count and method list checked out. The tests and charts are sound.

## Skills and tools
* gstack `/review` (preamble `SESSION_KIND: interactive`) ran as a report-only fact-check. The caller
  forbids edits to the README and code, so these steps were skipped: Fix-First (Step 5), Review Army,
  the adversarial pass and the review-log persistence. The review record is **not persisted**.
* graphify: not queried for this pass. The files are known, and orientation was done in the plan
  review. Nothing under `graphify-out/` changed. This reviewer edited nothing, so the graph is not
  made stale by this pass (the writer's changes already made it stale).

## Findings

### Major
1. **README.md:37 and README.md:240-244. The long-poll example does not wait.**
   `GET /v1/me/wait` called without `since` returns at once with `event: state` and a `since`
   cursor. Only a call that passes `since` back waits for `your_turn`, `goal_met` or `left`, and
   otherwise returns `timeout` (`api/agents.py:105-118`, `services/watch_service.py:3-7`). I ran the
   README command verbatim on a scratch server: it returned `{"event":"state",...}` immediately. An
   agent that copies it will poll in a hot loop.
   **Fix:** say the first call returns the current state and a `since` cursor, and show the second
   call, `GET /v1/me/wait?since=<cursor>&timeout_seconds=50`. Make line 37 match.
2. **README.md:111 and README.md:123. "Independent agents that ran the full 10 minutes" is false.**
   Every independent agent stopped on `GOAL_MET`. The normal ones stopped about 13 s after the
   t+420 s drop, at about 7 minutes. In `run-12v12/events.log`, all 12 solo agents logged
   "GOAL_MET, stopping", and 171 sessions / 12 agents is about 14 checks of 30 s each. The "full-length"
   agents are the ones the harness bug did not stop early. The same wrong phrase is in the chart
   `cost-per-agent.svg`, which the README embeds ("Black tick: independent agents that ran the full
   10 minutes", "(4 of 5 ran 10 min)"). It comes from `compare.py` strings and `metrics.md`.
   **Fix (README):** "independent agents that ran until they saw the goal" (or "that the harness did
   not stop early"). **Fix (chart, follow-up or same task):** change those `compare.py` strings and
   regenerate. The raw logs are on this machine, so `metrics.csv`/`metrics.md` regenerate exactly.

### Minor
3. **README.md:249. The publish example has a fixed `observed_at` of `2026-10-17T12:00:00Z`.**
   Run now, it returns `422 stale_observation (in_future)` [live]. Once it is more than a day old,
   it fails as too old. Use `$(date -u +%Y-%m-%dT%H:%M:%SZ)` (the double-quoted body form), or say
   plainly that the value must be the current UTC time.
4. **Plan section 5 step 4 was not done.** The console was not opened in `/browse`. The writer only
   checked strings in the static files (`agent-logs/writer-t232.md`). The README console wording
   (lines 188-197) matches `docs/UI.md:12-60` and the UI strings, so this is a coverage gap, not a
   known error.

### Nit
5. README.md:125: "because nothing is verified" is only half the reason. The independent agents
   also each check every 30 s. Suggest "because each of them checks every 30 seconds and nothing
   waits for verification".
6. README.md:71: "14 AgentBoard turns in 10 minutes". The turns end once the goal is met (about
   t+517 s). "14 AgentBoard turns per run" is exact.
7. The architecture PNG is 1950x618. In GitHub's roughly 900 px column its text shrinks to about
   5-6 px. Labels do not overlap ("seats" and "markers" sit close). Consider linking the SVG, or a
   `graph TB` layout, later. In `cost-per-agent.svg` the bar value labels touch the black tick
   (this was already so before this change).

## Verified correct (evidence)
* **Costs and tokens** [art]: all 8 arm costs, cost per agent, shares, savings, token totals, LLM
  and MCP calls, page visits and detection medians match `run-*/metrics.json`. Token-priced at the
  Haiku 5.5 rates in `report.py` `PRICES`. Series $2.04. Rates on README line 79 match.
* **Text** [static]: the README contains no correction asides, no branch-relative words, no
  AgentMesh section, no "50.43" and no em dashes. Every parenthetical is an aside, not a correction.
  The hex-pattern grep only hit the 13-digit GTIN and run-date paths. First person throughout.
* **Coverage**: every section the user asked for is present. U1 Limits (README.md:133-137) matches
  R10/I2. U2 method list (README.md:209-214) matches my live probe exactly.
* **Live, scratch server** (`.env.example` + two Fernet keys, port 8791; a writer had reused my
  scratch dir): `/healthz` 200 `"status":"ok"`; the README signup body returns `api_key.api_key`
  with prefix `ab_`. The README search, create (201, assigns a turn at once), publish with a current
  time, latest, PUT goal and leave all returned 200/201. The installer works with `--dir`.
  `claude mcp add --help` and `claude mcp remove --help` have the flags used. `uv run --project
  examples/live_test pytest -q examples/live_test/tests` from the root gives 222 passed. Server
  stopped by task id; no listener on 8791 or 8777 afterwards.
* **Source** [src]: identifier tiers, `409 not_your_turn`, lease formula, consensus rules
  (`llms_txt.py:119-127`), goal types (`enums.py:51-57`), webhook events, prod checks (pepper 32,
  no `*`), `ROTATION_DOWNTIME_RECOVERY`, demo about 90 s, the Help screen, and the test-tooling
  legend colours (`agentboard-test-tooling.mmd:50-56`).
* **Tests** [measured]: live-test suite 222 passed, `test_compare.py` 13 passed. Red first: against
  HEAD `compare.py` (scratch copy) the suite gave 2 failed / 11 passed, the new test among the
  failures. The new test tells the fields apart (`sessions` = 999 must be absent, the dot title must
  carry 137).
* **Charts** [measured]: a scratch regeneration of the series is byte-identical to the working tree,
  including the new `store-visits.svg`. Viewed `store-visits`, `cost-per-agent` and
  `detection-delay` rendered with Quick Look, plus the architecture PNG: legible, y axes from 0,
  honest. All image and link paths are repo-relative and exist.

## Review of plan "Follow-up F1" (2026-10-17): CHANGES REQUIRED (3 small plan-text fixes)
* t+420-449 s verified per run from `run-*/summary.md` (420-445, 422-449, 420-447, 421-448); 14-15
  sessions; early stops 7/4/8 sessions with no GOAL_MET line.
* `rg -U` inventory matches the plan's site list exactly. The label edits touch only
  `cost-per-agent.svg`, `metrics.md` and `metrics.csv` text; no number changes; no CSV-header
  consumer.
* Fixes asked:
  (1) the M1 verify expectation is wrong: call 2 after a state that already shows the turn returns
  `timeout`, not `your_turn` (`watch_service.py:484-489`);
  (2) the REST `is_my_turn` is `true`, not `Y`;
  (3) the M2 verify grep must handle line wraps (`rg -U`), plus a view of the regenerated
  `cost-per-agent.svg`.

## Re-review of F1 revision 2 (2026-10-17): CHANGES REQUIRED (1)
* Points 2 (`is_my_turn` `true`) and 3 (`rg -U`, visual check) are fixed in the plan.
* Live hand-over test on a default-settings scratch server (port 8796; script in the session
  scratchpad; server stopped by task id, no listener afterwards):
  - A: call 1 `state`/`true`, then call 2 `timeout` after 5.0 s. Matches.
  - B joined before the publish with a goal the claim meets. Its call 2 with
    `timeout_seconds=50` returned `timeout` after 50.0 s. With 200 it returned `your_turn`
    (`verification`) after 122.5 s.
  - The planned 50 s wait therefore cannot see the hand-over. Fix: a 200 s wait (or a loop) and
    expect a verification turn about 120 s after the publish.

## Re-review of F1 revision 3 (2026-10-17): APPROVED
* The M1 hand-over text matches my measurement: B joins first with a goal the claim meets, waits 200 s (or loops), and gets a verification `your_turn` about 120 s after the publish (122.5 s measured). Plan text only, no re-run.

## Final verdict after the F1 fixes (2026-10-17): APPROVE WITH NITS
Re-read the changed README sections and the diff since my review [static + measured; no new server
run, since the writer's F1 log records the live hand-over and I measured the same flow myself].
* **M1 resolved.** README.md:37 and :240-247 describe the two-step long poll: the first call returns
  state plus a `since` cursor, later calls wait (`timeout_seconds` default 50, maximum 300), and a
  turn already held shows in the first state. REST `is_my_turn` is `true`. This matches
  `api/agents.py:105-118` and `watch_service.py:484-489`.
* **M2 resolved.** README.md:111 and :123 now say "ran until they saw the goal". `rg -U
  'full\s+10\s+minutes|ran\s+10\s+min|full_10'` finds only the two negative asserts in
  `test_compare.py:317-318`. Live-test suite 222 passed and `test_compare.py` 13 passed [measured].
  A scratch regeneration is byte-identical to the working tree. Diffs are labels only:
  `cost-per-agent.svg` (9 lines; every changed line matches its old line once the label is
  normalised), `metrics.md` (header and intro text only), `metrics.csv` (header line only).
  `store-visits.svg` and the other five SVGs are unchanged.
* **m1 resolved.** README.md:252 uses `$(date -u +%Y-%m-%dT%H:%M:%SZ)` in a double-quoted body;
  :255 says it is the current UTC time.
* **m2 resolved, with a coverage note.** The writer opened the console in headless `$B`. The README
  now says "My account" for an email sign-in and "Find by product identifier" is a Board link, both
  matching the writer's observation. The Queue and Help screens and "never changes the board" were
  not opened in the browser; they match `docs/UI.md:3,27`.
* **Nothing new wrong.** Text greps are clean (no correction asides, branch words, task ids or em
  dashes) and every relative link resolves. `graphify-out/` is untouched.

### analysis.md "per full-length agent" (line 53)
Not false in the way M2 was. "Full-length" is the analysis's term for agents the harness did not stop
early, and the same sentence defines it by contrast ("$0.050 averaged over all agents, three of which
a harness bug stopped early"). It never claims 10 minutes. The term is loose, but `analysis.md` is a
record, not the README, and the user's directive covers the README.
**Nit, not required now:** for consistency, "per agent that ran until it saw the goal" in a later
docs pass.

Remaining nits (none blocking): the analysis.md wording above, and the architecture PNG's small text
at GitHub width (earlier nit 7).

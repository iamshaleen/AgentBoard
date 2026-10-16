# coder-t228-wp-d2 (T-228 WP-D2: chaos runbook section)

Haiku 5.5 coder, 2026-10-15. Scope: `examples/live_test/claude_code/README.md` only. No commits,
no branches, no push, no real `claude -p` run, no dry run (zero spend, nothing started).

## Orientation
- graphify: not run. The brief named every file to read, and the README and scripts were read
  directly. graphify-out/ was not written. Graph is stale for these files (note: "graph stale").
- gstack: no skill fits README authoring in a sub-agent run. The later review is `/review` (docs,
  light), as the plan says.

## Read
- docs/PLAN_T227_T228_skill_and_chaos.md: WP-D2 (section 2), section 5 (5.1-5.6), section 11.
- docs/reviews/T228-WP-C2-review.md (B1, B2, M1, M2, L1-L3), agent-logs/coder-t228-wp-c2.md.
- examples/live_test/claude_code/README.md (style: tables, numbered steps, `## ` sections).
- run_chaos.sh, lib.sh (chaos functions), report.py (chaos judge, F1-F5, write_chaos_files),
  skills/chaos/SKILL.md, pilot30.env (port 8794, DB `examples/live_test/runs/pilot.db`).

## Changes (README only)
- Files table: two rows added (`run_chaos.sh`, `skills/chaos/SKILL.md`); the `lib.sh` row now
  names the chaos helpers too.
- New section `## Chaos mode (adversarial MCP probe)` before `## Notes`: what it does, the server
  and fresh-DB steps, the token file, the command with `MINUTES`, knobs, caps, outputs, judge
  rules F1-F5 (one line each), the reproduction gate, and cleanup with a grep for secret patterns
  before sharing a copied findings file.
- Size: the section is about 73 lines. `git diff --numstat` on the README shows 76 insertions and
  1 deletion against HEAD (the deletion is the old `lib.sh` row); the docs coder's earlier edits
  may be in that number too.

## Post-fix behaviour written into the README (intended; the fixer is editing the scripts)
- Raw `chaos-1.jsonl` and `chaos-1.err` are 0600 (M2): described as the only unredacted artefact.
- F3 skips calls on a queue the attacker has joined (M1): described in the rule line.
- `MINUTES`, `MAX_CALLS`, `CAP_USD`, `MAX_TURNS` validation (check_caps) as in lib.sh.

## Consistency check (re-read at the end)
- Names and env vars match: CAP_USD, ALLOW_HIGH_CAP, MAX_CALLS, MAX_TURNS, MINUTES, MODEL, W,
  CLAUDE_BIN, `chaos-calls.jsonl`, `findings.jsonl`, `summary.md`, `meta.json`, `chaos-1.jsonl`,
  `chaos-1.err`, `secret-files`, `events.log`, `call cap reached`, `skills/chaos/SKILL.md`.
- The cleanup line lists only what run_chaos.sh puts in `secret-files` (agents.json, mcp-ab-1.json).
  The earlier draft named a header file, which only the pilot's status fetch creates; removed.

## Mismatches between docs and scripts (at the time of the final check)
1. `run_chaos.sh` is still mode 644 (B2): the documented command fails with "Permission denied"
   until the fixer runs `chmod +x`.
2. `lib.sh` `install_skill` still expands `$B`/`$CURRENCY` under `set -u` (B1): the run dies after
   "run folder:" until fixed. The README does not say this; it is a script defect.
3. Raw stream/stderr are still created with the default umask (M2); the README already says 0600.
4. `stop_processes` still uses TERM only (L1); the README says the script stops the session, not how.
5. Watchdog still uses bare `n=$(...)` (L2): no doc impact.
6. The F3 post-join rule (M1) is not yet visible in `report.py` (`F3_TOOLS` still only drops
   `join_queue`); the README describes the post-fix rule.
7. The plan's WP-D2 asks to delete `.secrets/agents.json` by hand; `run_chaos.sh` already removes
   it on exit. The README says so and asks the user to delete only `pilot.db*`.
8. Zero-spend dry run (C2 review) confirmed the seed works with no store, so the README's "no store
   needed" holds.

## Not done
- No change to any file except the README and this log.
- The README's post-fix claims need a re-check once the fixer lands (modes, umask, F3, SIGKILL
  grace, deny list).

## Final re-check (after the fixer's edits landed, 13:34 onward)
- run_chaos.sh is now 755; `bash -n` passes for run_chaos.sh and lib.sh.
- B1 fixed (`${B-}`, `${CURRENCY-}` in install_skill). B2 fixed (mode). M2 fixed (`umask 077`
  before the stream and stderr redirects in chaos_session). L1 fixed (KILL after grace, `stop_tree`).
  MINUTES is validated as 1 to 240: added to the README knobs line.
- Still open at this check: M1 (F3 post-join tracking; report.py still only excludes `join_queue`
  from F3_TOOLS). The README describes the post-fix rule; it will be wrong until M1 lands.
  Also still open: L2 (`n=$(...) || n=0`) and L3 (deny list, -32603, numeric hosts, 127.0.0.1:9).
  The README does not depend on these.

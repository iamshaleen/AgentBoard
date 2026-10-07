- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5
# security-reviewer-logic (T5b) — business-logic / abuse-case review

Agent: Sonnet 5.5 review sub-agent. Scope: work packages A-F, read-only on the repo. Wrote only this log and
`docs/reviews/logic-review.md`. All scripts/DBs lived in `<scratchpad>/logic/` (never in the repo). Only ever
talked to a local uvicorn I started myself (port 8773, own SQLite file, `ENV=dev`); stopped it at the end by PID.
Webhook logic was exercised **in-process** with a fake DNS resolver and `httpx.MockTransport` (the SSRF guard blocks
loopback in every mode, and I did not want the delivery worker to reach any real address).

## Approach
1. Read ARCHITECTURE §5-§9, §11, §14, §18, §20 and all core code (`canonical.py`, `services/*`, `rotation/*`,
   `webhooks/sender.py`, `delivery_worker.py`, `api/operations.py`, `api/schemas.py`, `api/queues.py`, `api/status.py`,
   `api/webhooks.py`, `mcp_server/server.py`, `web/*`, `security/*`), plus the existing `docs/reviews/code-review.md`
   (to avoid duplicating its findings and to build on CR-2 / CR-17 / CR-22).
2. Formed hypotheses per abuse case from the code, then proved/disproved each with a script.
3. Time-dependent behaviour: a small deterministic harness (`simlib.py`) drives the real services with an injected `now`
   on a temp-file SQLite DB (independent sessions, so races are real). Live server used only where wall-clock is cheap
   (lease 10 s / interval 30 s minimums).

## Reasoning highlights (why the big findings exist)
- Rotation cursor is `(joined_at, id)` of `last_assigned_membership_id`; rejoin rewrites `joined_at` (S11 design) and
  resets `consecutive_misses`; leave-while-assigned is a "vacate" that costs no miss and hands the next member a *fresh
  full lease*. Two cooperating accounts therefore never accrue misses and the cursor never wraps back to honest members
  (each rejoiner is appended after the cursor). Confirmed live and in simulation (honest members: 0 turns in 130 s live;
  3 turns in 48 h simulated, with 2 or 10 Sybils).
- Queue parameters (interval/lease/title) are creator-chosen and immutable; duplicate create silently ignores the
  caller's values. Combined with lease >= 10 s and decay-on-publish (miss decay lets honest slow members stay "eligible"
  forever) a fast scripted attacker becomes the only publisher.
- `_validate_observed_at` compares the correct instant, but the column round trip drops the offset (CR-2), so a stale
  observation expressed at +23:30 reads back as "now".
- `\D+` in `normalize_gtin` is Unicode-aware: Arabic-Indic/fullwidth/Devanagari digits survive, `int()` accepts them, the
  check digit validates, and the product key contains non-ASCII digits -> a different key for the same GTIN.
- `norm()` collapses whitespace *before* deleting punctuation, so "Bang & Olufsen" -> `bang  olufsen` (two spaces).
- Webhook worker is a single loop, batch 50 / concurrency 8, no per-destination limit -> tarpit destinations starve others.

## What I ran (all against my own local instance / in-process)
- `canon.py`: 40 identifier / task_type variants through `canonical_key`.
- `dup_live.py`: live duplicate-queue attempts (Arabic-Indic, fullwidth, task_type suffix, brand punctuation).
- `sim_rotation.py`, `sim2.py`: Sybil silent / leave-before-expiry / hostile params, 48 h simulated, event-driven.
- `live_starve.py`: live ping-pong with 3 honest bots + 2 Sybil bots (interval 30 s, lease 10 s), 230 s.
- `sim_misc.py`: lease boundary, reassigned-away publish, 8 concurrent publishes, 20 concurrent advances,
  publish-vs-advance at expiry, rejoin resets, tiny-lease monopoly, payload sanity (price 0 / 1e11, JPY, observed_at
  bounds, source_url schemes, injection strings).
- `live_status.py`: goal_reached matrix (8 goal types x 7 publications), flag abuse (self-flag, Sybil flags, late joiner,
  ex-member, non-member), exposure checks (me/browse/detail/HTML, 405 on delete/patch/put queue).
- `live_limits.py`: register / create quotas, membership rate limit, cursor tampering, hostile-param squat, wrong
  cross-tier mapping.
- `live_obs.py`: stale-observation laundering through a +23:30 offset.
- `live_inject.py`: stored prompt-injection strings, XSS attempt, marker check.
- `sim_webhook.py` (in-process): same victim URL on N memberships, tarpit head-of-line blocking, leave/rejoin/secret
  rotation, replay window.
- `sim_scale.py`, `sim_tick.py`: O(n) costs (publish decay loop, inline fan-out, polling fan-out, abandoned-queue ticks).
- `sim_disabled.py`: disabled agent still in rotation / still fan-out target.

## Things that did not work / mistakes on my side
- First server start aborted because `rm -f <glob>` failed under zsh with `&&`; the scratchpad turned out to be shared with
  another reviewer (their `owasp*.db`, port 8772), so I moved to a private `logic/` subdirectory and never touched their
  files or server.
- Some scripts imported a module that runs scenarios at import time (re-ran them); harmless.
- My first "observed_at" boundary probes were computed against the wrong `now`; re-run with offsets relative to the
  publish instant (results in report).
- The classifier intermittently refused Bash calls; retried as-is.
- My uvicorn was stopped once by something outside my scripts (log shows a clean shutdown at 21:43:53, possibly another
  agent's pkill); restarted on the same DB.

## Result
See `docs/reviews/logic-review.md` (verdict REJECT pending BL-1..BL-4, counts in the report).

## Session T-219 (2026-10-07) - agreeing-run trust review
Skills: gstack `/cso` (helper `start` refused: source > 64 MiB snapshot limit, so helper run not assessed; manual static pass with the /cso rubric). Graphify: `explain evaluate_goal` (ambiguous, 2 nodes), `affected policy.py` (consumer list helped); then Read of source. Graph stale note: changed no code.
Ran: `.venv/bin/python -m pytest tests/test_policy.py tests/test_consensus.py tests/test_consensus_api.py tests/test_webhook_delivery.py` = 486 passed. Probe: /tmp/claude-sec-t219/probe.py (pure policy, outside repo).
Findings in `docs/reviews/security-t219.md`: SEC-T219-1 Medium (intermediate not-met row skipped in the run: an uncorroborated newest row + older corroborated row flips an honest `not_met` to `met`, bounded by tolerance), SEC-T219-2 Low (rejected / disputed-root rows do not end the run), SEC-T219-3 Info (read cost). Verdict CHANGES REQUIRED. No source/tests modified; no server started.

## Re-check T-221 (2026-10-07)
Read `_ends_run`/`_agreeing_run`/`_platform_outcome`; pytest (4 files) 497 passed; probe.py and probe2.py (/tmp/claude-sec-t219) re-run: SEC-T219-1/-2 closed, own-claim disputed-root deviation judged safe. Appended "Re-check" to docs/reviews/security-t219.md. Verdict CLOSED. No source edits; graph stale note: none changed.

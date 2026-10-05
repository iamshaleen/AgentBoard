# Plan Reviewer Log

- **Agent:** plan-reviewer
- **Model (assigned):** Opus 5.5, fallback Sonnet 5.5
- **Model (actually ran):** `claude-opus-4-8` (T2, pre-directive; session was on Opus 4.8)
- **Role:** Critically review `docs/ARCHITECTURE.md` + `docs/PLAN.md` (against
  `docs/REQUIREMENTS.md`, `docs/CODING_STANDARDS.md` and the orchestrator's fixed
  decisions). Produce findings + concrete fixes. Does NOT rewrite the docs — the
  architect revises in T2b.

## Session 2026-09-29 — T2 review

### Task received
- Review correctness of: FR-4 concurrency story, worker rotation state machine,
  canonical identity, status integrity/trust, webhook safety, plan quality (WP sizing/
  ownership/sequencing, wiring single-owner, acceptance/tests), OWASP coverage, and any
  uncovered requirement.
- Check docs are consistent with 6 fixed orchestrator decisions (idempotent create;
  in-process rate limit; Alembic optional; **auth required for ALL ops incl HTML**; HTML
  read-only; assignee-only publish, no member-advisory posts).
- Output: verdict + numbered required (blocking) and suggested (non-blocking) changes,
  each pinned to a doc + section with a concrete fix.

### Thought process (key findings + reasoning)
- **Decision #4 not yet applied** (orchestrator log confirms architect must apply in
  T2b): ARCHITECTURE §10.3, §11, §12.1 (auth "optional" on all GET reads) and PLAN WP-B
  ("optional-auth variant") still ship the anonymous read path. Multiple sections need
  the edit; HTML routes must require Bearer and there must be a test.
- **Rotation state machine has a real correctness hole**: §7.2 `advance_rotation`
  ASSIGNED branch only reassigns on lease *expiry*. "On leave, immediately advance" then
  cannot reassign a still-valid lease held by a now-inactive assignee → queue is stuck
  ASSIGNED to an absent member until the lease expires. Needs an explicit
  "assignee-no-longer-active → reassign now" path.
- **Membership writes not covered by the `rotation_version` guard**: the version-guarded
  UPDATE (§7.4) protects only the queue row; `consecutive_misses += 1` and
  `last_worked_at` are membership-row writes. Under a tick-vs-request race the loser can
  still have incremented misses → double-penalty / false skip. Miss increment + reset
  must be atomic with (and rolled back alongside) the guarded queue UPDATE.
- **Publish not atomic with rotation**: assignee-check (§9) then insert (§8) then
  transition-to-IDLE (§7.2) is a read-check-act across three steps; a concurrent tick can
  reassign/expire between check and insert. Publish must verify assignee + transition
  under the same `rotation_version` guard, else a stale assignee's publish is accepted
  while the tick also reassigns.
- **All-members-skipped / recovery deadlock**: §9 skips members past
  MAX_CONSECUTIVE_MISSES "until they publish again or re-join," but a skipped member is
  never assigned so can never publish → only re-join recovers; and if every active member
  is skipped the queue silently stops checking. Undefined fallback.
- **Canonical identity is per-identifier-tier, not per-product**: two agents supplying
  different tiers (GTIN vs brand+model) for the same physical product get different
  `product_key` → duplicate queues, defeating "same product across platforms → one
  queue." Design limitation; must be documented + mitigated (prefer-GTIN guidance).
- **MPN/text normalisation splits on separators**: `norm()` drops punctuation but keeps
  spaces, so "ABC-123" → "abc123" but "ABC 123" → "abc 123" → different keys for the same
  MPN. MPN needs separator-insensitive normalisation.
- **SSRF guard gaps**: enumerated CIDR list omits IPv4-mapped IPv6 (`::ffff:a.b.c.d`),
  NAT64 `64:ff9b::/96`, and CGNAT `100.64.0.0/10`. Prefer `ipaddress.is_global` gate.
- **Plan/wiring conflict**: `wiring.py` is single-owner (WP-D, Wave 3) but must also mount
  WP-F's HTML router (Wave 4, built after D) — F cannot edit wiring and D cannot import a
  module that does not yet exist. Also WP-B (Wave 2) exposes REST routes but the mounting
  file is owned by D (Wave 3) → B cannot integration-test its routes without a mechanism.
- **create membership semantics ambiguous**: create payload carries goal+webhook (implies
  auto-join) but demo flow treats create/join as alternatives, and duplicate-create's
  effect on the caller's membership/goal/webhook is undefined.
- FR/NFR coverage otherwise complete; MCP tool set missing remove_webhook + delivery-log
  parity (minor).

### Actions
- Read REQUIREMENTS.md, ARCHITECTURE.md, PLAN.md, CODING_STANDARDS.md, architect.md,
  orchestrator.md.
- Wrote this log; delivered verdict + numbered required/suggested changes to the
  orchestrator via handback.

### Verdict: REVISE
Blocking correctness + consistency issues (decision-#4 drift, rotation reassign-on-leave
hole, publish/rotation atomicity, membership writes outside the version guard, MPN split,
SSRF mapped-v6, wiring/Wave-F conflict). All fixes specified concretely for T2b; no
architectural redesign required.

## Session 2026-10-01 — T-153 review of DESIGN_ADDENDUM §18 + UI_SPEC §10

- **Model (actually ran):** `claude-opus-5-5` (Opus 5.5, as assigned)
- **Task:** plan review of §18 (A money — built by WP-MONEY, design-level only; B display fields; C quorum
  consensus; D B2C accounts) and UI_SPEC §10 against `src/agentboard/` (working tree incl. WP-MONEY's
  uncommitted changes). User decisions Q1/Q2/Q4/Q6 treated as final. Output `docs/reviews/design-review-18.md`.
- **Read:** addendum header, §0, §1.1-§1.11, §3.1-§3.10, §7.0-§7.5, §8-§13, §16, §18 in full; UI_SPEC §10;
  `rotation/state_machine.py` (full), `services/status_service.py` (publish, corroborate, rotate-after-publish,
  goal eval, prune), `policy.py` (corroborates, goal rules), `security/auth.py`, `security/api_keys.py`,
  `schemas/money.py`, `schema_check.py`, `models/membership.py`, `api/operations.py` (worker fields),
  `mcp_server/server.py` (auth path), `examples/demo_agent/agent.py` (price model), tests
  `test_rotation_simulation.py` (`_sim_publish`), `test_schema_check.py`, `test_llms_txt.py`,
  `test_ui_stub_contract.py`, `agent-logs/coder-money.md`, `agent-logs/tasks.md`.
- **Ran (read-only):** `hashlib.scrypt(n=2**15, r=8, p=1)` in the project venv (Python 3.13.14): default
  `maxmem` -> `ValueError: memory limit exceeded`; `maxmem=64 MiB` -> OK in ~0.11 s. No server, no tests, no
  git commands that change the tree.
- **Key reasoning:** round continuation is checked only after a publish, so the miss/IDLE-due assignment
  paths overrun `min(F, W)` and disputes (B1); `consensus_round` disappears at decision and `active` is
  undefined, so UI §10.6's decided-state copy is dead (B2); scrypt params fail as written (B3); per-account
  failure bucket = targeted lockout incl. key rotation, plus enumeration (B4); `can_inherit` ignores a
  disputed root (B5); WP-CONSENSUS test/demo ownership gaps and backend DTO changes breaking WP-UI's
  stub-contract test (already observed after WP-MONEY) (B6); the rotation simulation re-implements the old
  publish rule so S0-S7/S9/INV-9 would not test §18.3 (B7). `GoalStatus.rejected` is unreachable via
  services (the deciding reject vote is always the newer latest-by-platform) — suggestion 1.
- **Verdict: REVISE** — 7 blocking (B1-B7), 16 suggested. Report delivered to the orchestrator.
- **Files written:** `docs/reviews/design-review-18.md` (new), this log. Nothing else touched.
- **Graph:** not used (Read/Grep only); no `graphify-out/` writes. A new review doc was added under `docs/`,
  so the graph is stale for it (refresh is T-151's job).

## Session 2026-10-01 (later) — T-153 re-check of the T-160 revision

- **Model (actually ran):** `claude-opus-5-5`
- **Task:** re-check closure of B1..B7 against the revised §18 (record in §18.9) and UI_SPEC §10; spot-check adopted
  suggestions for new contradictions / guesswork. Read-only except the review doc and this log.
- **Read:** DESIGN_ADDENDUM §18.0-§18.9 (revised), UI_SPEC §10.4/§10.6/§10.8/§10.9.
- **Result:** B1-B7 all CLOSED. Two one-line text corrections required (R1: §18.1.10 still says a wrong reveal
  password counts as a login failure, contradicting B4; R2: the new "round ended during the lease is not a miss"
  rule also exempts vacates, contradicting the unchanged INV-6). Non-blocking: R3 (`active`+`expired` window), R4 (S6
  auto-leave test should be "pointer NULL at expiry"), S-a..S-d (B4 wording, re-entry bucket drainable by a stolen
  session, UI 429 copy ambiguity, sign-in time for the rotate-too emphasis).
- **Verdict: APPROVE** conditional on R1 + R2 (no re-review needed). Appended "Re-check 2026-10-01" to
  `docs/reviews/design-review-18.md`.
- **Graph:** not used; no `graphify-out/` writes; review doc changed, so the graph is stale for it (T-151).

# Independent P2B1 checkpoint documentation review

2026-10-30, Asia/Singapore. Verdict: REQUIRED CHANGE, one bounded product-name correction below. No other required factual corrections found. Product checkpoint commit must wait for correction and bounded re-review; this receipt is not APPROVE.

Requested parent/reviewer model: `gpt-6.1-sol`; actual runtime independently UNVERIFIED. Direct independent documentation review under explicit user instruction; no extra model CLI, subagents, paid calls or concurrent workers launched.

## Authority and method

Read AGENTS.md; never read CLAUDE.md or PROJECTCLAUDE.md. Applied installed gstack `/review` and `/document-release` to facts, evidence attribution, changed-section consistency and local links only. Read skill workflow/shared-preamble instructions. User's single-log write boundary overrides stateful startup/lease/cache/telemetry/learning helpers, outside reviews, autofixes, publication and broader QA. No fresh toolkit health, remote freshness or formal helper-clearance claim. No global toolkit/runtime inspection beyond installed skill instructions; tooling facts below are checked against the supplied diagnosis report.

Bound to approved checkpoint plan SHA256 `ee61f76463fb66c35e79788aaca62725eefb6ab940f2c8f101fa2af8e58ec02f`, freshly verified, and its separate R2 APPROVE in `agent-logs/plan-reviewer-p2b1-checkpoint-mvp.md`. This is step4 only, not a new plan or review of later implementation. Read current changed PROGRESS/WORKING_MEMORY sections and complete tracked diffs; read the new MVP document and writer receipt fully. Supplied known-path source checks required no discovery, so graphify queries/copies/stamps were unnecessary. Graph stale; no graph writes.

Only this reviewer log is written. No source/test/config/docs autofixes, tests, full suites, browser replays, private DB/env/session access, runtime/process actions, index/commit/branch/push or graph changes.

## Required correction R1

Priority P2, confidence 10/10. `docs/collective/MVP_STATUS.md:27`, Dependency order and acceptance, currently says: "AgentBoard does not build a browser for this flow."

This paragraph defines the Agents Collective MVP. AgentBoard is the separate frozen product; using its name here attributes the browser scope boundary to the wrong product. The user's follow-up explicitly identified this accuracy issue.

Writer correction prompt: In the existing authorized MVP documentation, replace that sentence with "Agents Collective does not build a browser for this flow." Alternatively delete only the extraneous browser clause. Preserve the adjacent ownership, execution-evidence, two-human/two-agent/one-native-host and roadmap prerequisites. Record the corrected MVP hash in the existing writer receipt, preserving review history as needed. No source change, new scope, new feature or additional gate. Return the corrected doc/receipt for a bounded factual re-review; no product retest needed.

## Verified facts and limits

- Fresh read-only Git evidence: HEAD `127d2f794c8630d421e428bd3584292e8a91f441`, branch `claude/project-pivot-plan-2afb77`, index empty. P2B1 remains uncommitted. Existing product/graph/Figma dirt was neither changed nor staged by this review.
- Fresh SHA256 comparison: all 66 entries in `/private/tmp/p2b1-tn_eaevz/final-source-tests.json` match current source/test/lock bytes; manifest digest `41cfadf9c386c2efd6041c44e504a0d88c9a503163fe05afd8ae25238fdb13e3`. No source drift justifies product retesting. The 53-candidate pre-writer match is attributed to the writer preflight, not a claim that those documentation hashes remain unchanged after writing.
- Retained actual acceptance tails and coder/reviewer receipts support PostgreSQL554/zero skips/95.36%, SQLite497/57 PG-only skips/95.29%, AgentBoard3755/17 skips; reviewer339/46 PG-only skips and actual synthetic bad-DB probes are separately attributed. None was executed by this documentation reviewer.
- Static known-file checks: `api/account.py::me` returns owner/credential identity; `auth/principal.py::ApiPrincipal` fixes permissions to `identity:read`; app mounts account/console-key/login routers; model registry registers identity/auth/API-key/Audit models. Audit and schema helper existence do not establish a collaboration event stream or mounted MCP. Native OAuth/MCP, workspaces, agents, shared tasks and A2A remain unimplemented, consistently stated in the current docs.
- Synthetic owner-form/CLI credential management is distinct from human Google login/logout confirmation. Real human new-key mint is not claimed. HTTP204 logout redirect remains DEFERRED. No native consumer-client compatibility is inferred from CLI/native HTML form evidence.
- Verifier handoff receipt supports prior local schema0003, WAL-consistent retained backup, listener48117/uv48116/session15767 and cookie-free smoke. These are attributed prior observations, not a new private-DB/runtime probe. Backup/additive DDL/synthetic preservation evidence is not full live table-value proof.
- MVP scope remains two humans/two agents/one verified native host with explicit ownership. A2A, contract/event stream and Python bridge prerequisites remain; full-roadmap host/bridge/security/P7 gates are explicitly retained. No quiet acceptance relaxation found.
- Forecast table endpoints sum to60 and120 focused assisted engineering/review hours. Assumed20 focused hours/week gives3–6 elapsed weeks; calendar calculation from2026-10-30 gives2026-11-20 and2026-12-11. Review included once; judgment/conditional qualifications, setup/testers/quota/security delays and reforecast gates remain. No full-time contradiction, measured human speedup, booked deadline or background-work promise found.
- Tooling diagnosis report identifies the global `~/.codex/skills/gstack` runtime, not a project-relative path; bin/lib/VERSION share source `~/.agents/skills/gstack`, both observed1.91.293.0. WORKING_MEMORY states this correctly and MVP/PROGRESS link to it. Healthy protocol1, denied cache-write reproduction, unknown historical errno, possible lease permission misreport, cache identity mismatch and no observed UPGRADE_AVAILABLE are accurately qualified. No upgrade/fresh remote-version check or repair is claimed. Historical repair receipt is explicitly historical.
- P2A graph receipt corroborates retained13518nodes/36087edges/74hyperedges/981communities and45 baseline loops. Current graph is explicitly stale; P1 counts, prior runtime observations, former P2B gating and old verification examples are identified as history. Historical Markdown notes remain intact.

## File fingerprints and lightweight checks

Reviewed writer outputs:

| File | SHA256 |
|---|---|
| docs/collective/PROGRESS.md | d1719b3dcb44125bad94fc7b739c4da02d3c78f407770fe4991295d80a31508f |
| docs/collective/WORKING_MEMORY.md | 99164e42e9c3a9c6004c1852e24c57484644c977aaa2f04299f7087e14632fd0 |
| docs/collective/MVP_STATUS.md | 9dca7f90c8361d2fc14fee04529321c74638a0b9524687fa5b3f947e2e886683 |
| agent-logs/writer-p2b1-checkpoint-mvp.md | 5a5c4e156ca95f22752af91abe09a1f3157573ddf48dba2b62b3d77f2a39d3f8 |

All30 local Markdown destinations resolve (10 PROGRESS,10 WORKING_MEMORY,6 MVP,4 writer); tooling heading anchor resolves. Scoped `git --no-optional-locks diff --check -- docs/collective/PROGRESS.md docs/collective/WORKING_MEMORY.md docs/collective/MVP_STATUS.md agent-logs/writer-p2b1-checkpoint-mvp.md` passed, exit0. Direct whitespace scan of all four files also passed, covering untracked files omitted by ordinary diff. Forecast arithmetic/date checks passed. These are documentation checks, not fresh product acceptance.

Documentation coverage: current foundations, rationale, pending capabilities, evidence limits, dependencies, forecast and tooling diagnosis are represented. The sole required correction is R1. No optional style edits or new requirements requested. No durable learning-store writes; graph stale.


## R2 bounded re-review: APPROVE

2026-10-30, Asia/Singapore. Final verdict: **APPROVE**. R1 is resolved; zero remaining required corrections. This final verdict supersedes the initial required-change disposition while preserving all R1 history above.

Freshly read the corrected dependency paragraph: "Agents Collective does not build a browser for this flow." Fresh MVP SHA256 `1f4a5b11b8f1ca50d7f0a4cc7d2a40a5522ee89c183ac76f0fe07ba10697b1cf` matches the updated writer receipt. Current writer receipt SHA256 `49f19c806be8d750d2620321275d2bbeaaf0791f5cb26063ce63384271e29b05`. Re-review scope is this phrase and updated hash only, applying the existing gstack /review and /document-release factual scope; prior documentation checks remain attributed to the review above. The user's unchanged66-input attestation is retained; no new source checks, research or tests performed.

Requested parent/reviewer model gpt-6.1-sol; actual runtime independently UNVERIFIED. Only this reviewer log appended. No other files/index/commit/branch/push/runtime/toolkit/graph changes. Graph stale. Documentation step4 is approved for the subsequent authorized product checkpoint; no commit or graph refresh is claimed here.

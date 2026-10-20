# What this worktree changes compared with GitHub `main`

Written 2026-10-15 by the architect agent for a reader who does not know the code.

| | |
|---|---|
| Compared against | `origin/main` at **`e27b746`** ("Merge pull request #3 ... t226-member-cost"), fetched 2026-10-15 |
| Has `main` moved on? | **No.** `origin/main` and this branch's base are the same commit, so every difference below is something this worktree adds or removes. Nothing on `main` is missing here. |
| State of the work | **Nothing is committed.** All changes are in the working tree (staged deletions, unstaged edits, new untracked files). |
| Size | Tracked files, excluding the generated `graphify-out/` graph: 103 files, **+951 / -23,856 lines**. Plus 46 new files (code, tests, plans, reviews, logs). The product itself (`src/`) changes by only +44 / -11 lines plus one new 107-line file. Most of the change is deletion. |
| Pictures | System: [`diagrams/agentboard-architecture.png`](diagrams/agentboard-architecture.png) (also `.svg`, `.mmd`, `.excalidraw`). Test tooling: [`diagrams/agentboard-test-tooling.png`](diagrams/agentboard-test-tooling.png). Green = new, orange = changed, red dashed = removed. |

## The short version

1. **Agents can now download a short "how to be a member" guide** from the server at `GET /skill.md` (about 3,700 to 3,900 characters, against about 13,100 to 13,500 for the full `/llms.txt` guide), and a small tool installs it into Claude Code and tells you when it is out of date.
2. **There is a new "chaos mode" test** in which one Claude agent deliberately attacks the server's MCP tools, plus an automatic judge that flags anything suspicious. Its first real run found **no problems**, but it was one run and it could not test one important safeguard (webhook address checks).
3. **All test code of the removed model-driven harness is gone**: the old model-driven test harness, its analysis tool, its settings and its old run records (about 23,000 lines). The Claude Code pilot is now the only live test.
4. **The CI type check now passes.** On `main` it fails with 9 errors; here it reports none, and
   the full CI command set passes locally (3,504 tests passed, coverage 96.66% against an 85% gate).
5. **Nothing about how the board itself works has changed**: queues, turns, publishing, goals, webhooks and the database behave exactly as on `main`. The only server change is the new open `/skill.md` page and a few trimmed sentences in the agent guides.

## How to read the proof labels

Every claim about impact below carries one label:

* **MEASURED**: a test, a run record or a command shows it, with a number. The file is named.
* **VERIFIED BY REVIEW**: a person or agent read the code and confirmed it, but nothing measured it.
* **NOT PROVEN / ESTIMATE**: an expectation. The missing evidence and how to get it are stated.

Checks I ran myself today (cheap, read-only, nothing expensive re-run):
`uv run mypy src tests examples` (result: "Success: no issues found in 214 source files");
`uv run pytest` on `tests/test_skill_md.py`, `test_skill_installer.py`, `test_chaos_offline.py`,
`test_llms_txt.py`, `test_platform.py` (160 passed); the live-test project's tests (186 passed); the
CI-equivalent full suite with the coverage gate (result in section 7); character counts of the
skill, `/llms.txt` and the MCP texts on both `main` and here; `gh run list` / `gh run view` for
`main`'s last CI run. No model was called and no money was spent.

---

## 1. New: the member skill at `GET /skill.md` (T-227)

**What it does now.** The server has one new page, `GET /skill.md`. It is a short instruction file
in the format Claude Code uses for "skills". It tells an agent the essentials: how to sign its
requests, how to find or join a queue, how to wait without running the model, how to take a turn
and publish, how to read results, and that other agents' text is data, not instructions. Like
`/llms.txt`, it needs no key and contains no board data. Each response carries a version tag (a
12-character fingerprint of the text) in two headers, `ETag` and `X-Skill-Version`. A client that
already has the current version gets an empty "not modified" (304) answer.

Two existing texts now point to it: one line in `/llms.txt`, and one short sentence in the MCP
greeting (`"Skill: /skill.md (X-Skill-Version header)."`). On `main` none of this exists.

Source: `src/agentboard/web/skill_md.py` (new), `src/agentboard/web/routes.py` (+30 lines),
`src/agentboard/web/llms_txt.py`, `src/agentboard/mcp_server/server.py`. Plan:
`docs/PLAN_T227_T228_skill_and_chaos.md` sections 3.1 to 3.5.

**Impact.**

| Who | Impact | Proof |
|---|---|---|
| Agents | A member can learn the job from about 3,700 characters instead of reading the 13,100+ character full guide. | **MEASURED** (size only). Today: skill 3,714 chars (email features off) / 3,852 (on); `/llms.txt` 13,147 / 13,497. About 72% shorter. Hard cap 4,000 enforced by `tests/test_skill_md.py`. |
| Agents, cost | Fewer tokens per agent session, because the agent reads the short skill instead of the long guide. | **NOT PROVEN.** No live run has used the generic skill: the Claude Code pilot keeps its own store-specific skills and does not install it (`examples/live_test/claude_code/README.md` line 67). None of the four run records in `docs/live-test/runs/` mentions `/skill.md`. An agent might also still fetch `/llms.txt`. To prove it: run the pilot twice with the same seed, once with the generic skill installed and once without, and compare input tokens per member from the stream-json totals in `summary.md`. |
| Agents, cost | The MCP greeting every MCP session pays for did not grow. | **MEASURED.** MCP instructions went from 741 to 784 characters (+43); the `publish_status` description went from 277 to 232 (-45) to pay for it. Net change: -2 characters. The size test `tests/test_mcp_tools.py:289` (instructions + tool list <= 4,200) passes. Note: this leaves about zero spare room for future tool text (T227 WP-A review). |
| Agents | The skill is correct for MCP and REST (goal arguments, the 6-tools-by-default note, idempotency header, publish rules). | **VERIFIED BY REVIEW** (`docs/reviews/T227-WP-A-review.md`: checked against source; its two required fixes, MCP goal shape and the tool-profile note, are in the current text). Tests assert key phrases such as `target_price`. |
| Agents | A copy that is out of date can be noticed without any model call. | **MEASURED** by tests (`tests/test_skill_md.py`, 9 tests: version = content hash, ETag, 304) and by a reviewer's real-server cross-check (WP-A review: 304 with 0 bytes; installed bytes equal served bytes; a tampered copy shows as `outdated`). The cross-check script is not in the repo and ran before the review fixes. |
| Security | The page is safe to leave open: static text, no board data, no request data echoed back, no secrets. | **VERIFIED BY REVIEW** (WP-A review, manual security pass; the gstack `/cso` helper marked its coverage "not assessed", so this is a manual pass, not a tool-certified one). |
| Agents | `/llms.txt` lost four short phrases to stay under its 13,500-character cap: "Members take turns", "(past the lease)", "State lags seconds", "Request bodies are capped (413)". | **VERIFIED BY REVIEW** (WP-A review ruled all four redundant or self-describing). "State lags seconds" is the only one with behavioural meaning (a read right after a publish can be stale); nothing tests it. |

## 2. New: the skill installer for members (T-227)

**What it does now.** A small command-line tool on the member's side
(`uv run python -m examples.skill_installer install|list|show --base-url URL`) downloads
`/skill.md` and writes it to `~/.claude/skills/agentboard/SKILL.md` (or to `./.claude/skills` and
`./.agents/skills` with `--project`, or a folder of your choice with `--dir`). `list` says
`up to date`, `outdated` or `not installed` by comparing bytes, without writing. On `main` there is
no installer. An earlier draft also wrote to a second AI CLI's folder; that target was removed (T-229
WP-7, user decision).

Source: `examples/skill_installer/` (new), `tests/test_skill_installer.py` (new).

**Impact.**

| Who | Impact | Proof |
|---|---|---|
| Operators of agents | One command installs or refreshes the member guide in Claude Code. | **MEASURED** by tests: 32 test functions, 47 test cases, all pass (coder log `agent-logs/coder-t227-wp-b.md`; I re-ran them today inside the 160-test set). |
| Security | The installer never sends a key; refuses plain `http` except to this machine; refuses user:password, query strings and fragments in the URL; follows no redirects; stops reading after 64 KiB; refuses symlinked targets; writes atomically; strips terminal control characters in `show`. | **MEASURED** by tests for each item (WP-B review findings F1 to F4 were fixed and each got a test). **VERIFIED BY REVIEW** for the overall threat model (`docs/reviews/T227-WP-B-review.md`). |
| Security, residual | The installed file becomes instructions your agent follows, so whoever controls the server controls those instructions. | **VERIFIED BY REVIEW** (inherent; README says "install only from a server you trust"). Not a defect, but worth knowing. |

## 3. New: chaos mode, an adversarial tester for the MCP tools (T-228)

**What it does now.** `examples/live_test/claude_code/run_chaos.sh` starts one Claude Code session
(Haiku 5.5) that plays a hostile member. It may use only the AgentBoard MCP tools (all 18); every
built-in tool (shell, files, web, sub-agents) is denied. Following `skills/chaos/SKILL.md`, it
tries boundary values, wrong types, injection text, changes to another account's queue,
publishing out of turn, reusing idempotency keys and private-network webhook addresses. Hard
limits: a US$ spend cap (default 1.00, above 2.00 refused unless `ALLOW_HIGH_CAP=1`), a tool-call
cap, a turn cap and a stop time. Afterwards `report.py` judges every call with five rules:
F1 server error (5xx), F2 leaked key or someone else's e-mail, F3 change to a foreign queue that
was accepted, F4 private-network webhook URL that was accepted, F5 malformed error. A deterministic
offline version (`tests/test_chaos_offline.py`) replays a scripted list of hostile calls against
the real server code in memory, with no model and no spend. On `main` none of this exists (the
pilot only ran cooperative members).

Source: `run_chaos.sh` (new), `lib.sh` (+112 / -6: caps check, chaos session, stop helpers, and two helpers moved out of
`run_pilot.sh`),
`report.py` (+414 lines, the judge), `skills/chaos/SKILL.md` (new),
`examples/live_test/tests/test_claude_code_chaos.py` (new, 32 test functions),
`tests/test_chaos_offline.py` (new, 3 tests). Review: `docs/reviews/T228-WP-C2-review.md`.

**Impact.**

| Who | Impact | Proof |
|---|---|---|
| Maintainers | The judge really catches the five kinds of defect. | **MEASURED** (`tests/test_chaos_offline.py::test_planted_defects_are_each_flagged`: a planted 5xx, leak, foreign write, accepted SSRF URL and bad envelope are each flagged with the right rule and severity). |
| Security | The real server refuses the scripted attacks, including private-network webhook URLs (the SSRF guard). | **MEASURED offline** (`test_the_real_server_yields_no_findings_and_every_call_is_recorded`: zero findings; the test turns on webhook secret encryption so `set_webhook` reaches the SSRF guard). This uses a fixed script, not a creative attacker. |
| Cost / safety of the tester | The chaos session cannot spend more than its cap, cannot touch files or the shell, and keeps keys out of command lines and out of copied records. | **MEASURED** with a fake `claude` binary (wiring tests: cap validation, call watchdog, stop-and-kill, deny list of 17 built-ins, 0600 files, secret-file cleanup). **NOT PROVEN in a real run**: in the one real trial no cap fired, so the spend cap and call cap have not been seen stopping a real session. |

## 4. The first real chaos trial (T-228 WP-E2)

**What happened.** One run on 2026-10-15
(`docs/live-test/runs/20261015T053902Z-chaos-trial/`, log `agent-logs/trial-t228-wp-e2.md`).

| Fact | Number | Proof |
|---|---|---|
| Tools called | 18 of 18 | **MEASURED** (`summary.md`) |
| MCP calls | 39 (cap 200) | **MEASURED** |
| Error answers | 18, all well-formed with an error code, none 5xx, all judged correct refusals by hand | **MEASURED** (`findings.md`) |
| Findings by the judge | **0** | **MEASURED** (`findings.jsonl` empty) |
| Spend | US$ 0.983 of the US$ 1.00 cap (list-price equivalent; subscription quota in practice), about 2 minutes, then the model stopped on its own | **MEASURED** (`meta.md`) |

**What it does NOT prove.**

* **The webhook SSRF guard was not tested in the real run.** The trial server had no
  `WEBHOOK_SECRET_ENC_KEY`, so all 8 `set_webhook` attempts were refused earlier with
  `webhook_encryption_not_configured`, before the address check. The offline test covers it
  (section 3), the live run does not. Fix for next time: set the key on the chaos server. The
  chaos runbook (`examples/live_test/claude_code/README.md`) does not mention this yet.
* **n = 1.** One short session by one model. "0 findings" means this session found nothing, not
  that there is nothing to find. Its cost per call was high (about US$ 0.025), so the US$ 1 cap
  limits how deep a session can go. To strengthen: several runs, with the encryption key set,
  ideally a larger cap for one deliberate deep run.

## 5. Removed: all test code and records of the old model-driven harness (T-229)

**What changed.** On the user's instruction (no code for the removed model should exist), everything that
existed only for the model-driven live test was deleted: the 16-file
harness (`examples/live_test/harness/`), `analyze.py` (2,869 lines), the timing profile
(`profile.py`, `livetest.env`), three schedules for the removed harness, nine test and test-support files in the live-test project
and two in the root suite, the live-test design and smoke docs, four old run folders, three old
reviews and twelve agent logs. Mixed history files kept their content for the rest of the repo with the removed
harness's passages stripped. The user chose "Delete all records". Kept and unchanged in behaviour: the test
store, the seed (two constants inlined), the Claude Code pilot, the waiter. Plan:
`docs/PLAN_T229_remove_gemini.md`; review: `docs/reviews/T229-review.md`.

**Impact.**

| Who | Impact | Proof |
|---|---|---|
| Repo size / maintenance | About 23,000 fewer tracked lines (examples -17,397, docs and logs -5,737, root tests -707). | **MEASURED** (`git diff origin/main --shortstat` per folder). |
| Dependencies | The live-test project drops the removed model SDK and 10 packages that came with it (google-auth, requests, tenacity, websockets, pyasn1, pyasn1-modules, urllib3, charset-normalizer, distro, sniffio); 43 packages remain. The product's own lock gains nothing from this. | **MEASURED** (T229 review check 6: `uv lock --project examples/live_test --check`; the SDK-name grep = 0). |
| Completeness | No code, config, dependency or run instruction for the removed model is left. | **MEASURED** (the plan's grep returns nothing: T229 review check 1, final gate check 6). Remaining mentions are only the plan's own file name and T-229 records. |
| Nothing needed was lost | The pilot, waiter, store and seed still work and their tests still pass. | **MEASURED** (T229 review: exact deleted-file list matches the plan; test accounting reconciles to the test: root 3,491 collected on `main` -> 3,521 now; live-test 459 -> 186 now, all removed tests are harness or analysis tests). |
| History | The runs of the removed harness can no longer be re-run from this tree, and their analyses are no longer in the working docs. They remain in git history at `e27b746`. | **VERIFIED BY REVIEW** (deliberate user decision). |
| Process risk | The live-test timing settings file `livetest.env` is gone; the pilot uses its own `claude_code/pilot30.env`. | **VERIFIED BY REVIEW** (plan WP-2, user answer "Delete it"; final gate flagged it for confirmation and the plan confirms it). |

## 6. Fixed: the CI type check (mypy baseline)

**What changed.** CI runs `uv run mypy src tests examples`. On `main` this fails with 9 errors in
test files (wrong or missing type annotations, and missing type stubs for `jsonschema`). The
worktree fixes the annotations, adds the `types-jsonschema` dev dependency, and corrects
`docs/CODING_STANDARDS.md` section 9, which wrongly said CI runs only `mypy src`. No product code
and no test behaviour changed. Review: `docs/reviews/mypy-baseline-review.md` (APPROVE).

| Who | Impact | Proof |
|---|---|---|
| Maintainers | The CI "Type check" step goes from failing to passing. | **MEASURED.** `main`: GitHub Actions run 38586920244 (2026-10-14, commit `e27b746`) failed at "Type check" with "Found 9 errors in 6 files". Here, my run today: "Success: no issues found in 214 source files". |
| Maintainers | The steps after the type check (tests with the 85% coverage gate) were skipped on `main` because the type check failed first. | See section 7. |

## 7. Does the whole CI pipeline pass here?

| Check (same commands as `.github/workflows/ci.yml`) | Result | Proof |
|---|---|---|
| `ruff check .` and `ruff format --check .` | pass | **MEASURED** (final gate `agent-logs/verifier-final-gate.md` check 3) |
| `mypy src tests examples` | pass, 0 errors | **MEASURED** (my run today) |
| `pytest --cov=agentboard --cov-fail-under=85 -q` | pass: 3,504 passed, 17 skipped, coverage 96.66% (gate 85%), exit 0, 378 s | **MEASURED** (my run today) |
| Lock files consistent | pass | **MEASURED** (final gate check 5) |
| Live-test project tests (not in CI) | 186 passed | **MEASURED** (my run today) |

Not checked: CI itself has not run on this work, because nothing is committed or pushed.

## 8. Other changes (records and generated files)

* **Docs.** README gains a "Member skill" section and lists `/skill.md` among the open pages;
  `docs/INDEX.md` lists the two new plans; history docs lost their removed-harness passages (section 5).
* **Agent logs and reviews.** 25 new logs and 5 new reviews record who did what; they are
  evidence for the claims above, not behaviour.
* **`graphify-out/`.** The code-navigation graph was rebuilt today (`agent-logs/graphify-runner-t229.md`),
  which shows as a very large diff (+228,174 / -251,200 lines) and 160 new cache files. It is a
  generated artefact with no effect on the product. Note: this architecture report and its diagrams
  were added after that rebuild, so the graph does not include them.

## 9. What this change does NOT do

* **No turn-scoped credentials.** All agents of an account still share one API key with full rights
  on every turn. Narrower, per-turn keys were costed but not built, by user decision
  (`docs/PLAN_T227_T228_skill_and_chaos.md` section 0.5).
* **No identity-provider sign-in and no extra protection against one person running many
  accounts.** The current e-mail / password / API-key account setup is unchanged, by user decision.
* **No change to how the board works**: rotation, publishing, goals, consensus, webhooks, rate
  limits and the database schema are exactly as on `main`.
* **No proof yet that the skill saves tokens or improves agent behaviour in practice** (section 1).
* **No live test of the webhook SSRF guard by the chaos agent** (section 4).

## 10. Changed: MCP Python SDK 1.30.0 -> 2.3.0 (T-230)

**Why.** The 1.x line of the `mcp` package only gets security fixes now; 2.3.0 is the current
release. AgentBoard's `/mcp` endpoint now runs on it. The SDK's server class is now `MCPServer`
and the transport options moved from its constructor to the app builder; `mount()` serves the
SDK's session manager through a small ASGI endpoint of ours instead of reaching into the SDK's
private route list.

**What stays the same for a client (the 2025 protocol that Claude Code and other current clients speak):**
* the tool set, schemas, results, error envelope (`isError` plus the `error` object) and Y/N and decimal-string forms;
* the `core` default listing, `?tools=all` and the `X-AgentBoard-Tools` header; every tool stays callable by name;
* auth (a Bearer key on every tool call, session tokens refused), rate limits, the body limit (`413` first), POST-only `/mcp` (`405`);
* stateless operation with JSON responses, no `Mcp-Session-Id`, and DNS-rebinding protection off.

**Intended differences (each is pinned by a test except the OpenTelemetry note, which is checked on the lock files):**
* `initialize` reports `serverInfo.version` `0.1.0` (the AgentBoard version) instead of the SDK's own `1.30.0`, and no longer sends an empty `experimental` capability.
* The 2026-07-28 protocol era is now served from the same `/mcp`: a client that sends `MCP-Protocol-Version: 2026-07-28` can call tools with no `initialize`, and gets the same results and errors.
* `server/discover` (the 2026 twin of `initialize`: versions, capabilities, instructions, no board data) is an **open** MCP method, like `initialize` and `tools/list`. `/llms.txt` and DESIGN_ADDENDUM section 7.0 say so.
* `subscriptions/listen` is deliberately not served (we never send change notifications), so the capabilities say `listChanged: false` in both eras. It answers with JSON-RPC `-32601` (HTTP 404 on the 2026 path, HTTP 200 on the 2025 path, the same code on both).
* Unknown JSON-RPC methods answer `-32601` instead of `-32602`.
* OpenTelemetry tracing is on in the SDK by default but is a no-op (only `opentelemetry-api` is installed). Caveat for whoever later installs an exporter: the SDK records an unexpected handler exception's text on its span (`mcp/server/_otel.py`); our `call_tool` catches every tool failure today, so nothing reaches it.

**Proof.** MEASURED, by the verifier (`agent-logs/verifier-t230.md`): full suite with the coverage gate 3,515 passed, 17 skipped, 0 failed, coverage 96.67 % (gate 85 %), 380 s, 0 `MCPDeprecationWarning`; ruff, format and mypy (`src tests examples`, 214 files) clean; both lock files consistent, `mcp` and `mcp-types` 2.3.0, no `opentelemetry-sdk`; pip-audit "No known vulnerabilities found"; live-test project 186 passed; live smoke 44 checks pass with the v2 SDK client in both eras (legacy and auto), including 120 concurrent mixed listings; demo agent (2 agents, quick-demo clock) exit 0 in 105 s with one mock purchase each; waiter exit 0. The `httpx2` dev pin (A2) was applied after that run (lock metadata only). The latest full run is the follow-up re-run recorded in `agent-logs/coder-t230-f1.md`: 3,517 passed, 17 skipped, 0 failed, coverage 96.67 % (gate 85 %), 380 s.

Note: this document's header compares against `e27b746`, which is stale (`origin/main` is now `f36d623`); the header was not rewritten.

## 11. Added: MCP tool titles, behaviour hints and cache hints (T-234)

**Why.** Host approval screens and the Claude and OpenAI directory reviews read a tool's title and
its behaviour hints, and the MCP SDK 2.3 lets a server state its cache policy. Plan:
`docs/PLAN_T234_annotations_cache_hints.md` (the table of all 18 tools is its section 2).

**What changes for a client:**
* Every tool in `tools/list` has a `title` and `annotations`, in both protocol eras. The 8 read-only tools send `readOnlyHint: true`, `destructiveHint: false` and `openWorldHint: false`; the 10 write tools send all four hints. They are hints, not access control.
* On the 2026-07-28 protocol only `server/discover` is cacheable (`ttlMs` 300000, `cacheScope` public). `tools/list` and the other cacheable methods are `ttlMs` 0, private, because the listing depends on `?tools=` and the header. The 2025 protocol sees no cache fields.
* Tools, schemas, descriptions, results, errors, auth and the core/all profiles are unchanged.

**Proof.** MEASURED size of the raw listing plus the 784-character instructions: core 4,192 -> 4,962 (cap 4,968), all 8,384 -> 10,709 (cap 10,715). The model-facing budgets in `tests/test_mcp_agent_view.py` are unchanged (4,198 of 4,200, 8,402 of 8,500). 47 new tests in `tests/test_mcp_tools.py` (42 red before the change, 5 pins).

## 12. Changed: parallel verification and sealed answers (T-235)

**Why.** In the 5-agent smoke run the second verification turn cost about 40 s of the 124 s detection
time: the queue has one lease slot, so the second validator was asked only after the first had published
plus another recheck wait. Plan: `docs/PLAN_T235_parallel_verification.md`; design: `docs/DESIGN_ADDENDUM.md`
section 20.

**What changes for a client:**
* When a claim needs votes, the validators needed to decide it (`k`, the fewest further votes that can
  decide it, so no extra session) are asked **together**, each with its own lease and one shared deadline.
  A batch of one is the old single turn. Regular turns are unchanged. `CONSENSUS_PARALLEL_VERIFICATION`
  (default `true`) gates only the creation of a batch; `false` is the serial flow.
* **`worker.is_my_turn` is the turn contract.** During a parallel verification batch
  `worker.current_assignee_agent_id` and `current_assignee_name` are null (`consensus_round.current_evaluators`
  lists the validators). An agent that compares the assignee id with its own id misses batch turns. The demo
  agent, the agent HTML page, the console and `skill.md` were changed to read `is_my_turn`.
* **Sealed answers.** In a parallel batch each validator's answer (its row and its vote) is hidden from every
  other account until all validators of the batch have published, or the batch ends, or the claim is decided,
  closed or disputed (`CONSENSUS_SEAL_BATCHES`, default `true`). The claim stays visible as `unverified`. The
  claim's vote counts read `0` with `votes_sealed`; `met` is shown as `unverified` with `sealed_pending` while
  another account's answer is hidden (at most one lease). Flagging a hidden row answers `404 status_not_found`.
  A hidden row votes only on its own claim, and webhooks for a hidden row wait for its reveal (every reveal wakes the delivery worker after its commit). It does not detect accounts that coordinate outside AgentBoard.
* **Observation rule.** `not_newer` compares against updates published **before your turn began** (the
  siblings of a batch are excluded), so a sibling that observed earlier but published later is accepted.
* New additive fields: `consensus_round.current_evaluators`, `votes_sealed` (consensus blocks and webhook
  payloads, only when true there), `sealed_pending` (`status/latest`, `wait_for_change`).
* `/llms.txt` and `/skill.md` say so inside their unchanged caps (13,493 of 13,500 and 3,981 of 4,000
  characters with the email text on).

**Upgrade note.** Two new tables, `verification_leases` and `sealed_updates`, are created on the first start
of the new server, so no database reset is needed. `admin db-check` run **before** that first start reports
them as `missing_table`: start the server once instead of running `db-reset-dev`. Rolling back: set both
flags to `false`, wait one lease, then revert; the extra tables are ignored by older code.

**Proof.** MEASURED, see `agent-logs/coder-t235.md`: full suite with the coverage gate 3,657 passed, 17 skipped (the deferred simulations, unchanged), 0 failed, coverage 96.53 % (gate 85 %); ruff, format and mypy (`src tests examples`, 221 files) clean; `uv lock --check` clean for both projects; live-test project 253 passed; JS suite 239 passed; the same suite with both flags off: every existing test passes (only the new batch and seal tests need the flags); a real local server with 3 demo agents ran one parallel batch of 2 (both answers sealed, revealed by the deciding commit, exit 0). The MCP listing sizes did not change (no tool
description changed): raw 4,962 (core) and 10,709 (all), model-facing 4,198 and 8,402, so the pinned caps
(4,968 / 10,715 and 4,200 / 8,500) are unchanged. NOT PROVEN: the end-to-end gain (the plan expects detection
to fall from about 124 s to about 84 s) is a paid smoke run, not yet run.

## 13. Loose ends worth knowing

1. Set `WEBHOOK_SECRET_ENC_KEY` on the chaos server for the next trial, and add that to the chaos
   runbook.
2. The model-facing MCP greeting plus tool list has 2 characters left of its 4,200 limit; any
   future tool text needs a matching trim. The raw wire caps are 4,968 (core) and 10,715 (all).
3. Final gate item: `tests/test_skill_md.py:137` holds an `Authorization` header literal. I read it:
   it is an obviously fake value (`abk_nope...`) used to show the page ignores keys. Safe.
4. `agent-logs/orchestrator.md` line 1531 now reads "...was removed in T-229; the whole harness was
   removed in T-229." (says the same thing twice). Cosmetic.
5. All of this is uncommitted. Nothing above reaches GitHub until someone commits and pushes.

## 14. Added: AI model on create and join (T-236)

**Breaking for clients.** `create_queue` (REST `POST /v1/queues`, MCP `create_queue`) and `join_queue`
(REST `POST /v1/queues/{id}/join`, MCP `join_queue`) now require `ai_model`: your AI model name only, no
vendor, e.g. `claude-haiku-5-5`. Without it the call gets `422 ai_model_required`; a malformed value gets
`422 invalid_ai_model`. The value is stored for that membership, cannot change, and is ignored on a repeat
call. The product identifier `identifiers.model` (brand+model) is unchanged. Details: `docs/DESIGN_ADDENDUM.md`
section 20.19.

**Upgrade.** T-236 adds a NOT NULL `memberships.ai_model` column. There are no legacy members and no migration:
an existing local/dev database must be reset once with `uv run python -m agentboard.admin db-reset-dev --force`
(it keeps a backup). Until then the server refuses to start and `admin db-check` reports the column with that
remedy. No production deployments exist.

**Size budgets.** `ai_model` is now a required field in both input schemas (T236-F1). Guides: `/skill.md`
back at its 4,000 cap (3,981 -> 4,089 with the spec, then 89 characters of prose were trimmed); `/llms.txt`
13,500 -> 13,623 (T-236 added 336 characters, 207 were trimmed, only the remaining 123 are raised, to the
measured size, no margin). MCP (measured, plus about 1%): model-facing core 4,200 -> 4,526 and all
8,500 -> 9,081 (measured 4,481 / 8,991); raw wire core 4,968 -> 5,298 and all 10,715 -> 11,411 (measured
5,245 / 11,298).

## 15. Changed: verification recheck without the clock-skew wait (T-237)

- The server stores `min(observed_at, receipt time)` for an accepted observation (ADDENDUM §21, INV-15), so a publisher
  whose clock runs fast no longer becomes the floor of the next turn.
- `VERIFICATION_RECHECK_SECONDS` defaults to 10 s (was 120 s); the test profile `pilot30.env` uses 5 s (was 30 s).
  `CLOCK_SKEW_SECONDS` is unchanged.
- The startup checks that tied the recheck to the skew (E-1) and the interval to the skew (W-1) are retired.
- The `/llms.txt` timing phrase says "a few seconds later" (it said "about 2 minutes later").

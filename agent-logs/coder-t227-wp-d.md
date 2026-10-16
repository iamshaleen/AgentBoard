# Coder log: T-227 WP-D (docs and pointers)

Model: Haiku 5.5 (coder). Plan: `docs/PLAN_T227_T228_skill_and_chaos.md` section 2 (WP-D), 3.1, 3.3, 8, 10.
Scope: only the five files WP-D owns. No commit, branch or push. No `pkill`.

## Graph state
GRAPH STALE: this WP changes docs and two comments in `src/agentboard/app.py`. `graphify-out/` was not
written. Only a graphify-runner may run `graphify . --update`.

## graphify
- `graphify query "skill.md route skill installer README" --budget 3000`: returned the `readMe()`
  and `Route` nodes plus graphify-directive nodes from `agent-logs/orchestrator.md`. It did not surface
  `skill_md.py`, the `/skill.md` route or the installer (the graph predates them). Not useful for this
  task, so I read the named files directly (the plan gives the exact paths).
- No other graphify queries were needed: every target location was named in the plan.

## gstack
- `/document-release` is listed as the post-ship docs audit ("after shipping" in the process table), and
  this WP writes uncommitted docs with no release. It does not fit, so I did not run it.
- Review of these docs is the reviewer's `/review` step (docs only, light), not run here.
- Not run: `/ship` (no push or PR was asked).

## Files changed
1. `README.md`
   - "What agents see" table: new row for `/skill.md` (none, compact member skill, under 4,000 characters).
   - Open-paths sentence: `/skill.md` added beside `/llms.txt`.
   - New `### Member skill` subsection after that paragraph: the open route, the `X-Skill-Version`/`ETag`
     headers, the MCP instructions naming the header, `install`/`list`/`show` commands with
     `uv run python -m examples.skill_installer`, the default target (`~/.claude/skills/agentboard/`), `--project`/`--dir`, the `up to date`/`outdated`/`not installed`
     states, the trust note and the link to `examples/skill_installer/README.md`.
2. `examples/live_test/claude_code/README.md`: one row in the Files table saying the generic member skill
   now exists and is served at `/skill.md`, and that the pilot's store-specific skills stay as they are.
   Verified in `run_pilot.sh` (installs only `ab`, `ab_turn`, `solo`).
3. `docs/DESIGN_ADDENDUM.md` §7.0: `GET /skill.md` added to the unauthenticated-paths list (static, public
   cache header like `/llms.txt`, no board data).
4. `src/agentboard/app.py`: comment/docstring text only. The two mentions of `/llms.txt`'s public cache header
   now also name `/skill.md`. No code change. The first edit made a docstring line 103 chars, so I rewrapped it.
5. `docs/INDEX.md`: one row in "Current status of the build" for `PLAN_T227_T228_skill_and_chaos.md`.
   The index lists plan documents, so the plan row was added there.

## Code vs plan differences (documented, code wins)
- Skill size: the README says "under 4,000 characters". Measured by WP-A: email on 3,573, email off 3,435.
- The installer targets and exit codes are written as the code has them (`installer.py` `target_roots`,
  `EXIT_*`): default `~/.claude/skills`; `--project` `./.claude/skills` and
  `./.agents/skills`; exit 64 for usage errors. `show` needs `--base-url`.
- The plan §3.2 claimed ~119 chars of MCP-budget headroom. WP-A's log records that it was only 6 chars.
  That is WP-A's change and is already in the code. I did not repeat the claim in the docs.
- Not changed, flagged for the orchestrator: DESIGN_ADDENDUM §7.1 item 2 still says "except `/llms.txt`" for the
  public `Cache-Control`. `/skill.md` has the same public header. §7.1 is outside WP-D's owned section (§7.0
  only), so I left it. It is a one-word follow-up for whoever owns the addendum.
- `docs/INDEX.md` had no "current plan" row before. The plan row went into the existing status table.

## Verification (real output)
- `git diff --stat` before: 8 files (WP-A/WP-B/other sessions' files). After: the same 8 plus my 5 files:
  ```
  README.md                                |  22 +++++++++++++++++++++-
  docs/DESIGN_ADDENDUM.md                  |   2 +-
  docs/INDEX.md                            |   1 +
  examples/live_test/claude_code/README.md |   1 +
  src/agentboard/app.py                    |   4 ++--
  5 files changed, 26 insertions(+), 4 deletions(-)
  ```
  `git status --short` diff against the start snapshot shows only these five new `M` lines.
- `uv run ruff check src/agentboard/app.py`: first run failed (E501, 103 > 100, my docstring edit); after the
  rewrap: `All checks passed!`
- `uv run pytest tests/test_platform.py tests/test_llms_txt.py -q`: `101 passed in 4.07s`
- README/docs tests: none read the five files I touched. `tests/test_main.py` only checks the `agentboard.main`
  usage string, and the `examples/live_test/tests/test_livetest_analyze.py` tests read
  `examples/live_test/README.md`, which I did not touch. Run anyway: `uv run pytest tests/test_main.py -q`:
  `16 passed in 3.78s`. Also `uv run pytest tests/test_skill_md.py -q`: `9 passed in 0.89s`.
- Installer help matches the README (`uv run python -m examples.skill_installer --help`: install/list/show).

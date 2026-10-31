# P3a1b real browser verification — step 8

2026-10-31. Sole sequential verifier, original explicit parent Sol route;
independent runtime attestation unavailable/nonblocking. No children.
Applied installed gstack `/browse` and `/qa-only` browser selected sections,
current AGENTS.md and Ponytail full. No global preamble/state/telemetry/install,
cookie import, existing browser inventory/profile lookup or alternate browser tool.
Known step8 target and approved plan are already supplied; no new codebase
orientation/search or graph write. Prior graph snapshot remains stale.

## Charter, before browser probes

Target only `http://127.0.0.1:8000/console/workspaces` and its ordinary local login.
Parent reports actual0008 backup/clone0009/restore independently approved, then
actual0009 preservation/migration/start PASS under unchanged helperd6f8ccffc1ffab7a416d66f84d541397e4d203e067b4d47b29ec8db32907fbe9.
Parent-owned exec84404 holds app19752/parent19351 and must remain untouched.
Those runtime observations are parent evidence, not new verifier observations.

Fresh owned root `/private/tmp/collective-p3a1b-browser-zp6q_t6f`,0700, holds
new home/tmp/state/profile/evidence only. Cached driver:
`/Users/shaleen/.codex/skills/gstack/browse/dist/browse`.
Cached Chromium1234 exact executable exists at
`/Users/shaleen/Library/Caches/ms-playwright/chromium-1234/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing`.
Aside is unavailable as supplied by parent; use the requested cached B fallback.
No setup/upgrade/download. Explicit child environment isolates browser state,
profile, HOME and temporary files; no inherited private application environment.

Expected first observation: local workspace page redirects to ordinary login in
the empty profile. On login requirement, documented `B handoff` opens the visible
owned window and verifier returns HUMAN_LOGIN_NEEDED promptly. Human performs
account/login/consent; no expiring callback or human-wait deadline is started.
Individual driver commands are bounded. After human reply only, `B resume`, native
form fill/readback/one submit, owner/name/brief/detail/list/reload verification.
One unique benign workspace maximum; uncertain submission is checked before any
retry. No logout/delete, fake provider/session, real keys or synthetic users.

Sensitive cookies/storage/hidden CSRF/auth URLs/identity are never read/output.
Screenshots, if later needed, cover only privacy-safe workspace content. No DB
probe runs now; a required minimal read-only probe must first be parent inspected.
Exit now on human login need or bounded startup blocker; neither is browser
acceptance. Only this verifier log plus owned browser resources may be written.

## Bounded startup result — BROWSER_START_BLOCKED

Cached B `--help` exited0; source command reference confirms documented handoff /
resume and isolated state/profile resolution. Exact cached Chromium path exists.
No codebase source was read during browser discovery. Only installed driver
documentation/known implementation files were inspected for state/profile/handoff
isolation; no app source/helper was changed.

First `B goto http://127.0.0.1:8000/console/workspaces` exited1 because the clean
child PATH omitted already-installed `/Users/shaleen/.bun/bin/bun` (ENOENT).
Verified that exact executable exists and added only its directory to the private
child PATH; no install/global repair. Original evidence001 retained.
Checkpoint `evidence/exploration-001.json` precedes the second probe.

Second identical goto with corrected private PATH, bounded45 seconds, exited1:
gstack daemon reports `EPERM: Failed to listen at 127.0.0.1`, after its internal
five port-bind attempts. Observed once with corrected PATH, not independently
replay-confirmed. This is a driver setup permission blocker, not an application
defect or evidence that the app's8000 port failed. Driver stdout empty; stderr1078
bytes retained privately. No navigation/snapshot/form/login/handoff/console/
screenshot/workspace operation completed. HUMAN_LOGIN_NEEDED is not yet observed:
there is no visible user window to sign in to. No auth/CSRF/cookie/storage content
was read or exposed. No human timeout/callback/deadline was started.

Resources retained under `/private/tmp/collective-p3a1b-browser-zp6q_t6f`:
`driver-env.json` contains only explicitly chosen nonsecret driver environment;
`state` holds this attempted daemon's diagnostic logs and local ignore marker;
`evidence/001.{stdout,stderr}.txt`, `002.{stdout,stderr}.txt` and checkpoint hold
startup results. No broad profile inventory or process cleanup. No browser is
claimed running. App exec84404 was not queried, signaled, sent stdin or restarted.

Parent: inspect driver-env.json and this concrete command, then execute with the
ordinary loopback-binding permission. No extra user migration permission is needed.
From the exact worktree:

```sh
.venv/bin/python -I -B - <<'PY'
import json, subprocess, sys
from pathlib import Path
root = Path('/private/tmp/collective-p3a1b-browser-zp6q_t6f')
try:
    result = subprocess.run(
        ['/Users/shaleen/.codex/skills/gstack/browse/dist/browse',
         'goto', 'http://127.0.0.1:8000/console/workspaces'],
        cwd=root, env=json.loads((root/'driver-env.json').read_text()),
        capture_output=True, timeout=45)
    out = result.stdout.decode(errors='replace')
    safe = not any(word in out.lower() for word in ('token', 'authorization', 'cookie'))
    print(json.dumps({'exit_code': result.returncode,
                      'stdout': out if safe else 'WITHHELD',
                      'stderr_bytes': len(result.stderr)}))
    sys.exit(result.returncode)
except Exception as error:
    print(json.dumps({'driver_failed': True, 'exception_class': type(error).__name__}))
    sys.exit(1)
PY
```

On successful local login-wall observation, run the same isolated driver environment
with B argv `handoff "Sign in to Agents Collective locally; then tell us you are done"`.
Its documented command opens the new owned Chromium window on the current local
page. User manually clicks the app's ordinary sign-in, chooses their account and
completes provider login/consent. Agent must not follow/read provider auth URLs or
credentials. Leave that owned window waiting, return HUMAN_LOGIN_NEEDED promptly,
and let parent ask the human. Only AFTER human reply, same environment and B argv
`resume`; then navigate the native local workspace flow. No cookie import or
synthetic provider/session. The requested read-only row/audit/event probe remains
unprepared/unrun until the browser test marker exists and parent can inspect it.

Browser acceptance NOT RUN; no health score, screenshot, owner/create/list/detail/
reload/persistence or atomic DB result is claimed. Retained synthetic P3a1 denials
remain historical evidence only. Probe command limit45 seconds; total session
elapsed unmeasured. Global toolkit timing/materialization/state/learning writes
were omitted under caller restriction; source suites were not rerun.
No helper/product/config/coder/status/progress edit, DB read/migration, commit or
P3a2 work. Graph stale. Parent migration/start acceptance remains parent-attributed
and unaffected by this browser-driver setup failure.

## Parent startup recovery; HUMAN_LOGIN_PENDING; probe prepared only

Parent now reports scope-escalated cached-browser startup recovered, no installer:
local console-workspaces goto exit0, safe local-origin/login boolean true, then
documented B handoff exit0/HANDOFF opened `http://127.0.0.1:8000/login`, waiting for
user. Parent has already asked the human asynchronously. This supersedes the
startup blocker as current status; earlier permission failure remains historical.
These are parent observations, not repeated browser actions by this verifier.

**HUMAN_LOGIN_PENDING.** Owned root/profile/window unchanged. No resume, navigation,
snapshot, Google/provider read, browser command or app exec84404 action during
this preparation. No duplicate login question or imposed human TTL/callback window.
Original explicit parent Sol role, sequential; already-loaded `/browse` and
`/qa-only` functional boundaries/Ponytail full retained. Known source paths supplied;
read workspace_service.create, workspace/event model fields, commit_with_events,
and reviewed handoff context guards directly; no new graph query or broad source
search. Graph stale, no graph writes. No source/static/security suites rerun.

Saved one deterministic benign marker, regular0600:
`/private/tmp/collective-p3a1b-browser-zp6q_t6f/workspace-marker.json`.

- Marker: `p3a1b-zp6q-t6f`
- Name: `P3a1b local handoff zp6q-t6f`
- Brief: `Local workspace create, list, and detail persistence check for p3a1b-zp6q-t6f. Keep this workspace.`
- Initial SHA256: `411b97132df99fe52fc0f70946ba0e1fe7d5d9f995317d668d0927559641223e`

`create_attempted=false`, `browser_flow_verified=false`. Later, persist
create_attempted=true BEFORE the one native Create click. Never blindly repeat
once true; inspect list/detail for this exact marker after uncertainty. Only set
browser_flow_verified=true after native owner/name/brief/list/detail/reload checks
pass. Identity fields stay fixed; these two booleans are the persisted flow guard.
No workspace was created in this preparation.

New sole probe source, regular0600, NOT EXECUTED/imported/tested:
`/private/tmp/collective-p3a1b-browser-zp6q_t6f/verify_workspace.py`
SHA256 `f19bb2e7d3047ae951722f83e897e100b7132f18543890d17148459294314475`.
Parent must inspect these exact bytes before execution after the human/browser
flow. No config load, actual DB access, helper invocation or new probe approval
was performed here. Approved handoff.py remains unchanged.

Probe self-hash argument, private-file guards and exact marker/both completed-flow
booleans are required before importing the approved helper. Helper digest pins
d6f8ccffc1ffab7a416d66f84d541397e4d203e067b4d47b29ec8db32907fbe9;
load_context invokes reviewed() with exact review SHA256
19eac762ceb74b3afcf4cdf4e75bc9963477b8b89a6a30448bf8e6059d64e93a,
thus retaining original e189 runtime/source guards. Actual config/DB identities
must match that helper's unique OWNED_READY receipt. It reuses connect()'s
mode=ro/query_only/FK reader, verifies these pragmas and0009, opens one read
transaction with a10-second SQLite progress deadline, and uses parameterized
SELECTs scoped to the exact marker and its related rows, LIMIT2 duplicate guards.

Assertions: exactly one active workspace with exact name/brief/version1; exactly
one active member, roleowner/user equal workspace.owner_user_id; exactly one
workspace.created Audit targeting that workspace, actor_user=owner, no agent,
detail exactly workspace_id/member_id; exactly one workspace.created Event with
actor_member=that member, no agent, refs exactly workspace_id and audienceall.
Workspace/member/audit/event creation timestamps must match, in the same read
snapshot. Source commit_with_events flushes these effects before one db.commit;
read-only evidence establishes consistent durable effects, not an independent
trace of transaction atomicity. No other users/identities are queried or dumped.
After closing reader, context_unchanged repeats source/config/file guards.
Output is marker plus boolean checks; failure is fixed event and exception class,
never IDs, rows, secrets, cookies, hidden CSRF or raw error text. Probe writes no
DB/marker/receipt state and contains no browser/process mutation command.

Exact future command from this worktree, ONLY after parent inspection and completed
real browser flow with both persisted marker flags true:

```sh
.venv/bin/python -I -B /private/tmp/collective-p3a1b-browser-zp6q_t6f/verify_workspace.py --probe-reviewed f19bb2e7d3047ae951722f83e897e100b7132f18543890d17148459294314475
```

Expected marker: WORKSPACE_READONLY_PASS, or WORKSPACE_READONLY_NOT_VERIFIED/exit1.
Both real browser acceptance and read-only row verification remain NOT RUN here.
Next action is parent-confirmed human reply before B resume, then the one native
workspace flow; no further browser action while pending. Only this verifier log,
the marker JSON and new private probe were written. No coder/status/progress,
helper/source/config/credential mutation, migration, tests, Git stage/commit or
global toolkit/state/telemetry writes.

## Runner preparation checkpoint — not executed

Requested explicit model: `gpt-6-luna`; this interface did not expose a delegation/model-selection control, so execution model attestation is unavailable. No subagents were spawned. Ponytail full was read and applied. Installed gstack `/browse` command reference and `/qa-only` functional workflow were consulted; their startup/telemetry/evidence tools were not invoked under caller restrictions. The companion `scope.md` and `system-functional.md` were not available beside this host's qa-only installation. `graphify query "run_workspace_browser.py browser QA workspace verification runner" --budget 1500` ran against the caller-designated external snapshot; it did not help because the exact runner/input paths were already supplied. No repository orientation sweep or graph write. Graph stale.

Reused `/private/tmp/collective-p3a1b-browser-zp6q_t6f/run_workspace_browser.py`; no browser, DB, app, credential, or probe command was executed. Small reviewed adjustments: 45-second driver command timeout, capture an owned `main`-only list screenshot, include it in the safe receipt, and wait for the documented `pre` selector after the sole native Create click before reading canonical detail path. Syntax-only `compile()` with `python3 -B` passed; no pycache. Current SHA256: `db2c811050d483b630d5da2dc37841ad600ce0200bcc66ae8c3a01a0944081d9`. Parent must inspect these final bytes before execution. No durable learnings this session.

## Failure diagnosis and model-attribution correction

Parent-provided safe booleans show the local origin and login page were present, while the expected workspace form was absent. The runner's immediate failing assertion is therefore its authenticated-workspace guard after `goto`; no Create attempt, marker transition, or DB probe occurred. Cached B source review: `BrowserManager.promoteToHeaded()` (server-node.mjs:4985+) snapshots cookies/per-tab storage and restores them into a headed context using `resolveChromiumProfile()` (server-node.mjs:1048+); `BrowserManager.resume()` (server-node.mjs:5133+) only clears active-tab refs/frame and resets failures. This supports same-profile/context continuity through resume, but cannot establish whether the human completed auth in the same active tab/window. No cookies, storage values, identity, or auth URLs were inspected. No driver/app source was changed. Safest next action is parent-side inspection of the already-owned visible window using boolean-only local origin/path/form state; do not repeat sign-in or invoke handoff absent evidence that the owned tab is still awaiting it.

Correction to the earlier model wording: the parent explicitly routed this work as `gpt-6-luna`; my prior statement that model routing was unavailable was inaccurate. Independent runtime model attestation is unavailable in this transcript, but explicit parent routing was provided.

## Checkpoint — HUMAN_CHROME_VALIDATION_PENDING

User prefers their own Chrome over Chrome Testing and can open the supplied local workspace URL manually. Parent supplied the marker name/brief and owner, detail, reload, and list checks; the asynchronous user result is pending. Attribute any future flow evidence to the human-reported real-Chrome checks plus the separately parent-inspected read-only DB probe. Do not claim automated B browser acceptance. Current B run failed before Create; `create_attempted=false`; no workspace was created by that run. Keep `browser_flow_verified=false` and do not set any verification marker until the parent receives a positive user result. No browser/profile/DB/config/probe execution or source edit in this checkpoint.

Model route clarification: parent explicitly routed `gpt-6-luna`; independent actual-runtime model attestation remains unavailable. This does not mean explicit routing was unavailable.

## HUMAN_CHROME_ACCEPTANCE_REPORTED

Human reports successful creation in their own Chrome for the exact marker name/brief, with owner, reload, and list checks passed. Attribution is human-reported Chrome evidence; this profile was not controlled or inspected by the tools. The private workspace marker records `create_attempted=true`, `browser_flow_verified=true`, `browser_verification_method=human_report_own_chrome`, and the reported checks. `native_submit_303_verified` remains unset because the HTTP status was not captured. The earlier B failure remains historical and no further browser commands were run. Read-only source probe SHA256 `f19bb2e7d3047ae951722f83e897e100b7132f18543890d17148459294314475` is unchanged and not run here; parent next runs the already-inspected probe. No DB/config/probe/source/helper/status/Git changes in this update.

## Parent read-only probe PASS; human Chrome evidence retained

Parent reports that the already-inspected `verify_workspace.py` probe ran once and exited0 with `WORKSPACE_READONLY_PASS`, marker `p3a1b-zp6q-t6f`, all five supplied checks true, and `read_only=true`. This is parent-attributed execution, not a probe run by this verifier. Exact safe JSON plus separate evidence attribution is saved in `/private/tmp/collective-p3a1b-browser-zp6q_t6f/human-flow-result.json` (0600).

Human separately reports own-Chrome creation succeeded and owner, reload, and list checks passed. Own Chrome/profile was unmanaged and not inspected by tools; no screenshot was observed and no HTTP303 was captured. The earlier gstack B run failed before Create and remains historical; it is not automated browser acceptance. No source/helper/DB/probe rerun/Git change was made. Parent will stop only its owned Testing gstack daemon; this verifier did not clean up anything.

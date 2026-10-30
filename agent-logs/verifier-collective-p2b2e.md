# P2B2e independent local verifier

2026-10-30. Requested role/model: finished-work `gpt-6.1-sol`; this interface cannot independently attest the runtime model or select it. Nonblocking limitation as explicitly authorized. Sole active reviewer; no child agents. This is the same reviewer as the security/code report, not an additional independent vote.

Read AGENTS.md. No CLAUDE.md or private environment file reads. Installed gstack `/qa-only` functional method and `/review` used; bounded direct source/local-ASGI security assessment informed by `/cso`. User scope overrides global startup/helpers, telemetry, external profiles, default artifact directories, checkpoint sidecars and child-agent steps. Qualified `/cso` external/helper profile NOT RUN; no such assurance claimed. Graph query ran first from `/private/tmp/collective-continue-query-p1bhzgud` with `/Users/shaleen/.local/share/uv/tools/graphifyy/bin/python -m graphify query oauth --budget 1000`; historical topic orientation only, graph stale, source wins, no graph writes.

Scope: approved R2 full plan SHA256 `4d82c835f35d50879f89008648c2f14770a67df87440e2480a4865c5b5ea485a`, exact-hash Astra APPROVE, coder receipt and review-ready manifest. HEAD `aafbf2d2662f68c4e7e444db9fa54e6132c6ee64`, branch `claude/project-pivot-plan-2afb77`. Only this log and `agent-logs/reviewer-collective-p2b2e.md` may be written. All Figma files remain unread and untouched. Five final status documents deliberately excluded pending code approval.

## Charters recorded before probes

1. Revalidate existing acceptance identity, without rerunning PG/full suites: compare every manifest entry to current bytes, read saved native results, distinguish saved evidence from fresh execution, verify exact coverage metric and controls. Exit on any mismatch. Initial read completed: all 13 source/test, 1 receipt, 93 preserved inputs and 22 evidence hashes match. Review-ready manifest SHA256 `656e318ba361519833a5f1d0588ce772e85c5ae39b5d4eaace3baf472160a9d4` matches its sidecar.
2. Fresh bounded local ASGI regressions: reuse existing real D consent/login/PKCE fixture and actual installed SDK handlers, but only on an owned in-memory SQLite engine. Hermetic empty child environment, `-B`, no test/cache/coverage output files, deny sockets and non-memory SQLite. Mock upstream identity only; local OAuth handlers, store, crypto and DB remain real. Inspect stored consumption/activation, refresh exact-pair retry, revocation and next-request bearer rejection. Probe raw-input ambiguity and hostile exceptions at actual exchange/revoke callbacks. Finite wall timeout <=55 seconds per command and bounded JSON-only observations retained in this file. Expected failures must preserve authority or commit sanctions according to R2; no tokens/ciphertext/keys in output. No independent-connection race claim from memory SQLite; saved file-SQLite/PG evidence supplies that coverage.
3. Check frozen controls without full legacy rerun: compare the exact canonical U2 body with current main-plan/CI, use its unchanged read-only check with U2_BASE absent, and inspect the historical 3755/17 accepted receipt only after confirming protected inputs. Exit on drift. No threshold/pin/skip weakening, install, server, live DB, environment mutation, paid provider, branch, staging, commit, push or deploy.

Initial pre-probe status: outcomes and final disposition pending; final results follow below. Source is frozen; any change requires freshness revalidation. Physical grace-ciphertext retention assumes an active successful sweeper; public HTTPS/native OAuth/MCP tests remain unchecked DEFERRED. Production AS/MCP composition remains unmounted; migration0007 source/local proof only.

## Bounded probe program (recorded before execution)

Replay: empty child environment with `PATH=/usr/bin:/bin`, `PYTHONDONTWRITEBYTECODE=1`; `.venv/bin/python -B -` executes this block. This is a report-only observation program, not a product test file. Signal alarm50s, coroutine deadline45s; no child processes, file fixtures, pytest runner, coverage or caches. Python audit hook rejects every file write, all socket connections, non-memory SQLite, CLAUDE.md and environment-file opens. Output contains contract labels and booleans only. Synthetic upstream identity is provided by the existing D fixture's httpx.MockTransport; real local authorization/consent, token handlers, store and cryptography are used.

```python
# BEGIN BOUNDED_LOCAL_PROBE
import asyncio, io, json, logging, os, signal, sys
from pathlib import Path

def audit(event, args):
    if event == "open":
        name, mode, flags = args
        if isinstance(name, (str, bytes, os.PathLike)):
            leaf = Path(os.fsdecode(name)).name
            if leaf == "CLAUDE.md" or leaf.startswith(".env"):
                raise AssertionError("forbidden source read")
        if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        ):
            raise AssertionError("probe attempted file write")
    if event == "socket.connect":
        raise AssertionError("probe attempted network connection")
    if event == "sqlite3.connect" and str(args[0]) != ":memory:":
        raise AssertionError("probe attempted non-memory database")

sys.addaudithook(audit)
signal.alarm(50)
from cryptography.fernet import Fernet
import pytest
from sqlalchemy import func, select
from agents_collective.config import CollectiveSettings
from agents_collective.db import build_engine_from_url
from agents_collective.logging import configure_logging, JsonFormatter
from agents_collective.models import OAuthAuthorizationCode, OAuthConsent, OAuthTokenFamily, OAuthTokenPair
from agents_collective.auth import oauth_tokens
from agents_collective.auth.client_registry import OAuthClientRegistry
from agents_collective.auth.oauth_token_provider import LocalOAuthTokenProvider
from tests_collective.test_oauth_consent import http_flow
from tests_collective.test_oauth_token_http import client, mint, refresh

class Hostile(Exception):
    def __str__(self):
        raise AssertionError("opaque exception was rendered")
    __repr__ = __str__

async def main():
    CollectiveSettings.model_config["env_file"] = None
    settings = CollectiveSettings(
        _env_file=None, database_url="sqlite+aiosqlite:///:memory:",
        supabase_url="https://aaaaaaaaaaaaaaaaaaaa.supabase.co",
        supabase_publishable_key="sb_publishable_synthetic",
        token_pepper="synthetic-review-pepper-" * 3,
        secret_enc_key=[Fernet.generate_key().decode()],
    )
    engine = build_engine_from_url(settings.database_url)
    fixture = http_flow.__wrapped__(engine, settings)
    h = await anext(fixture)
    configure_logging()
    stream = io.StringIO()
    logging.getLogger().handlers[0].setStream(stream)
    observations = []
    async def count(model):
        async with h.factory() as db:
            return await db.scalar(select(func.count()).select_from(model))
    async def revoked():
        async with h.factory() as db:
            return (await db.scalars(select(OAuthTokenFamily.revoked_at))).one() is not None
    try:
        async with client(h) as b:
            first = await mint(h, b)
            assert await count(OAuthTokenFamily) == await count(OAuthTokenPair) == 1
            async with h.factory() as db:
                assert (await db.scalars(select(OAuthAuthorizationCode.consumed_at))).one() is not None
                assert (await db.scalars(select(OAuthConsent.lifecycle))).one() == "active"
            second = (await refresh(h, b, first["refresh_token"])).json()
            retry = (await refresh(h, b, first["refresh_token"])).json()
            assert (second["access_token"], second["refresh_token"]) == (retry["access_token"], retry["refresh_token"])
            assert await count(OAuthTokenPair) == 2
            assert (await b.get("/protected", headers={"Authorization": "Bearer " + first["access_token"]})).status_code == 401
            assert (await b.get("/protected", headers={"Authorization": "Bearer " + second["access_token"]})).status_code == 200
            observations.append("real_D_PKCE_SDK_exchange_rotation_exact_grace_and_bearer:PASS")
            entered = []
            async def forbidden(*args, **kwargs):
                entered.append(True)
                raise Hostile()
            from urllib.parse import urlencode
            raw = urlencode(dict(client_id=h.client.client_id, grant_type="refresh_token", refresh_token=second["refresh_token"], resource=h.settings.public_base_url + "/mcp")).encode()
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(LocalOAuthTokenProvider, "get_client", forbidden)
                for suffix in (b"&%72efresh_token=opaque-duplicate", b"&scope=collective+extra", b"&client_secret=opaque-secret", b"&bad=%00", b"&bad=%ff"):
                    r = await b.post("/token", content=raw + suffix, headers={"content-type": "application/x-www-form-urlencoded"})
                    assert r.status_code == 400 and "opaque" not in r.text
                    assert r.headers["cache-control"] == "no-store"
            assert not entered and not await revoked() and await count(OAuthTokenPair) == 2
            observations.append("five_raw_rejections_before_SDK_no_mutation:PASS")
            for callback, route, body in (
                ("exchange_refresh_token", "/token", dict(client_id=h.client.client_id, grant_type="refresh_token", refresh_token=second["refresh_token"], resource=h.settings.public_base_url + "/mcp")),
                ("revoke_token", "/revoke", dict(client_id=h.client.client_id, token=second["access_token"])),
            ):
                with pytest.MonkeyPatch.context() as patch:
                    patch.setattr(LocalOAuthTokenProvider, callback, forbidden)
                    r = await b.post(route, data=body)
                    assert r.status_code == 503 and r.json()["error"] == "server_error"
                    assert "opaque" not in r.text and not await revoked()
            assert len(entered) == 2 and await count(OAuthTokenPair) == 2
            observations.append("hostile_refresh_and_revoke_callbacks_sanitized_no_mutation:PASS")
            def crypto_fail(*args, **kwargs):
                raise Hostile()
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(oauth_tokens, "_fernet", crypto_fail)
                for raw_token in (first["refresh_token"], second["refresh_token"]):
                    r = await refresh(h, b, raw_token)
                    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
                    assert not await revoked() and await count(OAuthTokenPair) == 2
            assert (await b.get("/protected", headers={"Authorization": "Bearer " + second["access_token"]})).status_code == 200
            observations.append("opaque_encrypt_and_decrypt_failure_no_family_revocation:PASS")
            other = h.client.model_copy(update={"client_id": "review-foreign-client"})
            await OAuthClientRegistry(h.factory).register_client(other)
            r = await b.post("/revoke", data=dict(client_id=other.client_id, token=first["access_token"], token_type_hint="refresh_token"))
            assert r.status_code == 200 and not await revoked()
            r = await b.post("/revoke", data=dict(client_id=h.client.client_id, token=first["access_token"], token_type_hint="refresh_token"))
            assert r.status_code == 200 and await revoked()
            assert (await b.get("/protected", headers={"Authorization": "Bearer " + second["access_token"]})).status_code == 401
            assert (await refresh(h, b, second["refresh_token"])).status_code == 400
            observations.append("foreign_noop_then_misleading_hint_predecessor_revoke_durable:PASS")
            for route in ("/token", "/revoke", "/%74oken", "/%72evoke"):
                record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, route + "?unexpected=opaque-query-canary", (), None)
                assert "opaque-query-canary" not in JsonFormatter().format(record)
            assert "opaque" not in stream.getvalue()
            assert all(value not in stream.getvalue() for value in (first["access_token"], first["refresh_token"], second["access_token"], second["refresh_token"]))
            observations.append("direct_formatter_and_managed_logs_no_credential_canaries:PASS")
        print(json.dumps({"observations": observations, "failed": 0, "fixture": "owned-memory-SQLite", "new_provider_or_live_network": False}, sort_keys=True))
    finally:
        await fixture.aclose()
        await engine.dispose()

asyncio.run(asyncio.wait_for(main(), 45))
signal.alarm(0)
# END BOUNDED_LOCAL_PROBE
```

## Final functional verification results

**PASS for bounded local verification; APPROVE LOCAL CODE. Required corrections:0.** Same-reviewer code/security analysis is in [reviewer-collective-p2b2e.md](reviewer-collective-p2b2e.md); this is not another independent vote. No product defects reproduced or repairs/tests proposed. No test files created.

| Field | Actual value |
|---|---|
| Surface | Functional only: synthetic local ASGI OAuth/SDK and in-memory SQLite |
| Tools | Existing worktree Python3.13 environment, installed MCP2.3.0 handlers, httpx, SQLAlchemy, cryptography, existing D fixture |
| Fresh probe bound | Signal50s / coroutine45s; process completed exit0 in tool-reported0.848970834s |
| Total session elapsed | Unmeasured |
| Stop reason | All recorded bounded probe contracts passed; no cause for a full-suite repeat |
| File/network isolation | Python audit hook denied every file write, all socket connects, non-memory SQLite, private environment files and CLAUDE.md; no denied operation occurred |
| Persistent output | Only this log and the authorized reviewer log; no deadline/capture/materialize sidecars or global helper state under user override |

Exact fresh probe command, from the worktree:

```sh
/usr/bin/env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B - <<'PY'
from pathlib import Path
p=Path('agent-logs/verifier-collective-p2b2e.md')
s=p.read_text().split('# BEGIN BOUNDED_LOCAL_PROBE\n',1)[1].split('# END BOUNDED_LOCAL_PROBE',1)[0]
exec(compile(s, '<bounded-local-probe>', 'exec'))
PY
```

Exact stdout (exit0, no stderr):

```json
{"failed": 0, "fixture": "owned-memory-SQLite", "new_provider_or_live_network": false, "observations": ["real_D_PKCE_SDK_exchange_rotation_exact_grace_and_bearer:PASS", "five_raw_rejections_before_SDK_no_mutation:PASS", "hostile_refresh_and_revoke_callbacks_sanitized_no_mutation:PASS", "opaque_encrypt_and_decrypt_failure_no_family_revocation:PASS", "foreign_noop_then_misleading_hint_predecessor_revoke_durable:PASS", "direct_formatter_and_managed_logs_no_credential_canaries:PASS"]}
```

| Contract / R2 source | Probe and expected → observed | Outcome |
|---|---|---|
| Atomic mint/consent/SDK/PKCE, items5/11/17 | Actual D browser consent and code, real TokenHandler mint: consumed code, active consent, one family/pair; refresh and grace return identical pair; predecessor bearer401/current bearer200; two rows | PASS fresh |
| Raw authority/privacy, items13/19/28 | Percent-decoded duplicate refresh_token, excessive scope, caller secret, percent-encoded control, malformed UTF8:400/no-store, zero SDK callbacks, no token rows added/family sanction | PASS fresh;5 distinct cases |
| Opaque SDK callback exception containment, items14/16/19 | Hostile str/repr exceptions at actual exchange_refresh_token and revoke_token callbacks: fixed503/server_error, no rendering, no mutation, no secret in responses/logs | PASS fresh |
| Crypto failure without replay sanction, items7/8/18/28 | Real grace decrypt and current rotate encrypt fail via opaque keyring exception: fixed invalid_grant, family remains unrevoked, pair count2 and current bearer200 | PASS fresh |
| Retained identity and removal of authority, items12/27/28 | Foreign RevocationHandler request200/no-op; own retained predecessor access with misleading refresh hint200/durable family revocation; next successor bearer401 and refresh400 | PASS fresh |
| Direct formatter and managed-log privacy, items16/19 | Both route names and percent-encoded names hide unknown query canary; all minted token strings absent from captured managed logs | PASS fresh |
| Migration/independent sessions/races/full backend suite, items20/21/25 | Existing exact-input saved PG smoke3/focused1224/full1656, exits0, zero skips/deselections; file-SQLite1136/520 expected PG-only skips | PASS saved evidence; NOT fresh execution |
| Combined branch-enabled coverage, item21 | Read actual saved `.coverage`, arcs true, coverage.report94.29113124078366%; original data SHA unchanged. Branch-only87.44680851063829%, not >=90 | PASS read-only recomputation |
| Static lint/format/types, item21 | Saved exact-input Ruff and format86; canonical strict mypy309 pass; all input hashes matched | PASS saved evidence; not rerun |
| Frozen control/U2, item29 | Exact canonical U2 bytes match plan/CI, fresh empty-environment U2 exits0 with U2_BASE absent. Actual historical3755/17 stdout/evidence hashes match; protected paths unchanged against65c420ed | PASS fresh control/hash checks; legacy suite reused |

Saved acceptance evidence paths: `/private/tmp/p2b2e-pg-handoff-a1rpjvvt/{evidence.json,source-sha256.json,local-evidence.json,controls.json,.coverage,migration-smoke.stdout.txt,focused.stdout.txt,full.stdout.txt,full-sqlite.stdout.txt,focused-sqlite.stdout.txt,ruff.stdout.txt,format.stdout.txt,mypy.stdout.txt,u2.stdout.txt}`. All22 evidence digests in review-ready manifest matched. Read saved PG stderr files, all empty. Actual evidence cleanup is `exact-CID-and-owned-anonymous-volumes-absent`, owned volumes list empty; this reviewer did not repeat Docker cleanup or inspect live resources. No fresh PostgreSQL claim.

Fresh U2 emitted only Git's Darwin temp-directory fallback warnings under the empty environment, with empty stdout and exit0. These warnings do not replace a U2 failure. Initial raw index-string comparison differed by one terminal newline:313984 current vs313983 saved characters; stripping only terminal newlines gives exact equality. No index/staging change occurred.

Final freshness before reporting:13/13 source/test,1/1 coder receipt,93/93 preserved inputs and22/22 evidence hashes unchanged; exact plan approval/manifest binding valid, branch/HEAD unchanged, index checkpoint matches. No later source/test/fixture update was received. Two report writes do not invalidate source-bound acceptance. No broad history scans or Figma inspection.

Coverage limits: fresh probes use one memory-SQLite connection and do not establish concurrent isolation; independent connection/PG proof is the saved accepted evidence. No full-suite repeat, browser, real upstream identity/provider, public HTTPS/native OAuth/MCP, production AS/MCP mount, live DB/server/environment operation, external scanner or qualified `/cso` profile. The latter is NOT RUN, not a passing security profile. Production app still unmounted; public HTTPS/native checks remain unchecked DEFERRED. Five status documents deliberately not yet edited/reviewed; their future delta needs separate independent review. Model runtime unattestable, explicitly nonblocking. No deployment/compliance/performance guarantee.

Cleanup: fixture async generator closed, synthetic upstream HTTP client closed, unused and actual in-memory engines disposed, no running probe tasks/services or filesystem fixture leftovers. No product code/config/docs/status fixes, children, global helpers/scans/telemetry/upgrades/paid provider, branches, staging, commits, push or deploy. All10 old/new Figma artifacts preserved, unread and unstaged. Graph stale; no graph writes. Final reviewer and verifier logs are the only writes.


## Final status-only review — APPROVE (2026-10-30)

Separately reviewed ONLY the five authorized current status-document deltas and the coder receipt append against the already approved13 source/test hashes and saved evidence. Final-status manifest `/private/tmp/p2b2e-final-status-rnqdm6c4/manifest.json` SHA256 `40e42d8640cc3d09025fcaaff0fd5913f6dd3e61b0ad18792bab6d99ff63a2e9` matches actual bytes. Five document hashes and coder hash match that manifest. Prior coder receipt is an exact byte prefix; suffixes/historical sections in every document and both verbatim unchecked DEFERRED checkbox lines are preserved. All13 approved source/test hashes and22 saved evidence hashes match;92/93 old acceptance inputs match, with only the expressly authorized main-plan status section changed. Prior code review/QA/security conclusions remain valid. No tests, source reread, global helpers or U2 execution needed for this status-only review.

**APPROVE final status delta;0 required status corrections.** Current paragraphs correctly distinguish committed D (`aafbf2d2662f68c4e7e444db9fa54e6132c6ee64`) from reviewed E pending local commit; P2 remains IN PROGRESS. They accurately attribute saved PG1656/zero-skips/94.29113124078366% combined statement/branch coverage, SQLite1136/520 expected PG skips/94.25%, static86/309 and historical3755/17 reuse. Fresh reviewer proof stays six bounded ASGI groups rather than a full-suite rerun; one reviewer is not multiple votes. Qualified CSO profile remains NOT RUN. Local/unmounted migration0007 is not live AS/MCP/native acceptance; public HTTPS/native and logout redirect remain DEFERRED. Canonical U2 body, dependency pins, CI and AGENTS hashes are unchanged. No claim that future commit state was already achieved. This appendix supersedes the earlier pending-status-review gate for precisely these six path deltas.

Commit-only handoff preparation is separately authorized; applied the installed gstack `/ship` commit/frozen-input principles under the user's narrower no-execution/no-global-helper/no-push scope. Read the five new Figma planning/review/coder artifacts solely for commit binding: exact plan SHA256 `d34618b8b068e3e567866f1501996b5c3aa60e6d8af971bedf94fd13e3413a74`, Astra R2 APPROVE and superseding finished-work R2 APPROVE for eight frames in file `gdCjBvchDkEBWwbAZiHdoM` after bounded repairs. Reused that independent visual approval; no live Figma access or new visual approval claimed, and no auth authority follows from it. Old five Figma files were hashed only against `/private/tmp/p2b2d-commit-only-7uj8cm7r/handoff.json`; all match. All10 remain untracked and unchanged.

Read-only preparation found an unexpected untracked `.claude/settings.local.json`; its contents were NOT opened. It is outside both commit allowlists and will block before staging until the parent resolves it under separate authority. Do not silently ignore, delete, read or commit it. Also, new `agent-logs/coder-figma-wireframes-2026-10-30.md:101` has `new blank line at EOF.` (whole-file `git diff --no-index --check` exits3). This optional second-phase whitespace blocker is preserved, not fixed or waived. The E phase must remain independently runnable once the unexpected-path blocker is resolved, regardless of Figma whitespace. Existing ARCHITECTURE EOF blank is a distinct exact-baseline exception: old897→current910 solely reflects the13-line authorized status expansion; both retain the same trailing blank bytes. No general whitespace ignore; runner accepts diagnostic exit3 for inspection then compares its exact frozen diagnostic, allowing ONLY that preexisting ARCHITECTURE EOF diagnostic. Every new Figma whitespace diagnostic is fatal to its phase.

External readable handoff directory: `/private/tmp/p2b2e-commit-only-y1mmm_0s`. It will contain `commit_only.py`, `handoff.json`, parent instructions and an integrity manifest. E allowlist derives13 source/tests +5 status docs +E plan/planner/R1-R2 plan reviewers/coder/these2 reports =25; optional Figma allowlist is exactly the5 user-named new artifacts. Old5 are never staged; final expected residual is exactly old5. Runner/config freeze all candidate hashes/modes/blob IDs, all10 Figma hashes, evidence/approval guards, initial HEAD/branch/index, normal hook configuration and exact U2 body. Preflight rejects unexpected paths before any mutation. Each phase guards staged and committed paths/modes/blobs, direct parent/subject, no hook bypass, U2_BASE absent and canonical U2 pre/post, unchanged worktree bytes and empty index after commit. Receipts go only outside the repo; no file edits or automatic rollback follow commit. The runner is prepared for parent full inspection and execution, NOT run here. Preparation does not claim commit readiness while the named blockers remain.

Only these2 reports appended in the repository; external handoff files are the additional explicit authorization. No other source/docs/config/Figma fix, stage, commit, branch, push/PR/deploy or live operation. Runtime model attestation remains unavailable/nonblocking; no children. Graph stale.


## Final preservation/EOF refresh and local commit method — 2026-10-30

**APPROVE the frozen25-path E phase and separate optional5-path Figma artifact phase**, subject to the unchanged execution-time hash/index/U2/hook/pathset guards in the external handoff. E source/status approval remains valid. The parent-designated Figma coder removed exactly one extra terminal newline from only `agent-logs/coder-figma-wireframes-2026-10-30.md`: old SHA256 `045d428a41b75565d6cf41cb1ba30e18ca9a87a06b90e6b646afbb57e43af24c`, new SHA256 `34515cb7d93925b73d606d4c821cc35ad6a0008eecff1af45049e1146ad600fd`. Independently verified the current new hash, exactly one final newline, and that adding back one newline reproduces the exact old hash. No other Figma semantic/visual change is inferred; the existing independent finished R2 visual APPROVE remains the evidence. Strict whole-file whitespace is refreshed for all30 commit candidate paths, with only the exact preexisting ARCHITECTURE EOF diagnostic excepted (exit3 is inspected then matched exactly). No general whitespace waiver.

The parent explicitly designated `.claude/settings.local.json` **UNRELATED KEEP UNTRACKED**. Leaving it untouched needs no further authorization; the earlier unexpected-path blocker is superseded by this preservation correction. Only opaque SHA256 is recorded/checked, never JSON parsed or semantic contents output. It is never a commit candidate, never staged, deleted, ignored or modified. Preservation is exactly old5 Figma plus this local settings file; after E the residual is new5+old5 Figma+settings (11 paths), after optional Figma it is old5+settings (6 paths). Runner checks all six remain untracked before/through/after both phases and their digests remain frozen; any other unexpected path still fails closed. Both former preparation blockers are resolved by authorized preservation and the exact EOF-only fix, not by new approval gates or changes to source/config behavior.

Local commit method is **approved Git execution plus `caveman-commit` message selection only**. Read the installed caveman-commit skill; user-prescribed Conventional Commit subjects are retained exactly: `feat(collective): add rotating OAuth token grants` and `docs(collective): record reviewed collaboration wireframes`. The repo forbids running `/ship` workflow unless push/PR was requested. Earlier consultation of generic ship safeguard text did NOT run `/ship`, its helpers/startup/ledger, a full ship workflow or any ship gate; no such claim or authority is made. No push/PR/branch/deploy is authorized or prepared. This clarification supersedes any broader method reading of the prior preparation appendix.

The external runner/config at `/private/tmp/p2b2e-commit-only-y1mmm_0s` is refreshed only for preservation/residual schema and EOF/final-report hash binding. Normal hooks, initial HEAD `aafbf2d2662f68c4e7e444db9fa54e6132c6ee64`, branch, empty initial index, exact staged/committed paths/blobs/modes, frozen source/evidence/pins and canonical U2 with U2_BASE absent pre/post remain enforced. E and Figma remain separate explicit invocations; second requires verified first receipt. Error/success receipts are external; no repo edits, automatic cleanup/reset or report appends after commit. Runner has NOT been imported or executed, staged or committed here; static syntax/guard inspection and read-only preparation checks only. No tests/source/docs changes, CLAUDE.md/environment reads, global helpers or live/Figma operations.

This is the final append to both authorized reports BEFORE configuration freeze. Freeze records the actual final two report hashes and all other30 candidate blob/mode/hash entries. No repository writes follow that freeze. Parent-readable runner/config diff and exact invocation instructions are external. Requested Sol runtime remains unattestable/nonblocking; no children. Graph stale.


## Commit-only retry: optional untracked visibility — 2026-10-30

Parent's inspected first E invocation stopped safely BEFORE staging/commit. Actual unchanged external `/private/tmp/p2b2e-commit-only-y1mmm_0s/e-receipt.json` SHA256 `d537389acf2fa9f11b34cd4aac9efcf205f474dc520cdcda36a3c8db68bd95f7` records BLOCKED_OR_FAILED, reason `unexpected/missing worktree paths: ['.claude/settings.local.json']`, stage_attempted=false, commit_attempted=false and HEAD still `aafbf2d2662f68c4e7e444db9fa54e6132c6ee64`. No actual E commit occurred. Only Git untracked-status visibility differed from preparation; physical disappearance/deletion is NOT proven. Parent reports Path.exists=true in its default context. Visibility/ignore/context differences are possible; cause UNKNOWN, not investigated. Earlier wording implying disappearance is superseded. Failed receipt is preserved unchanged.

**APPROVE unchanged25 E +5 Figma candidate scope with the corrected retry guard.** Fresh external directory `/private/tmp/p2b2e-commit-retry-mg96ig3k` removes ONLY `.claude/settings.local.json` from the required opaque-digest/presence set. That exact OPTIONAL UNTRACKED path may be visible or not without blocking. It is NEVER opened, hashed, parsed, staged, modified, created, deleted or ignored. No blanket `.claude` exclusion: tracked/staged entries for that exact path fail explicitly via Git index metadata; all other tracked changes/untracked paths remain exact. Old5 Figma retain strict frozen hash/untracked preservation. Strict post-E residual is10 Figma files, post-second residual old5; external receipts append the optional path only when actually observed as Git-untracked at that observation, recording visibility metadata and no physical-presence claim.

Read-only preparation checks/static guard inspection confirm the normalization leaves the strict pathset equal whether the optional untracked path is visible or not; tracked optional paths remain outside authority and rejected. Current13 source hashes, other approved docs/evidence, EOF-corrected Figma coder hash and old5 preservation remain unchanged. Only these2 final report append hashes refresh among E candidates. Normal hooks, frozen25/5 blob/mode/path allowlists, HEAD/branch/empty-index and canonical U2 absent-override pre/post guards remain intact. No tests/source/docs amendments, CLAUDE.md/environment reads, broad research, global helpers or live operations. Approved local Git/caveman-commit messages only; /ship workflow/gates never run. Continuous local commit authority already exists; no approval question or invented cleanliness gate.

Both reports are appended BEFORE the fresh retry configuration freeze; no later repo writes. Retry runner is statically inspected/parsed only, NOT executed/imported; no staging/commit by this reviewer. New one-shot receipts will be external, never overwrite the failed prior receipt. Parent must inspect the new exact runner diff/config before execution. Requested Sol runtime unattestable/nonblocking; no children; graph stale.

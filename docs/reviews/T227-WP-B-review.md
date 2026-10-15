# Review: T-227 WP-B (member-side skill installer)

Reviewer: Sonnet 5.5. Scope: examples/skill_installer/*, tests/test_skill_installer.py (uncommitted).

## Verdict: APPROVE WITH FIXES

One real correctness/safety defect (F1, base-URL query/fragment) and one hardening gap (F2, unbounded download before the size cap). Neither blocks the contract in plan sections 4 and 6; both are small fixes. Everything on the section 10 installer checklist line holds.

Checks run (real output): `uv run pytest tests/test_skill_installer.py -q` 39 passed; ruff check clean; ruff format --check clean; mypy clean on the 4 files.

## Findings

### F1 (MEDIUM, required) base-url with query or fragment fetches the wrong URL and installs it
installer.py:117-127 and :154. `check_base_url` rejects userinfo and non-http(s) but accepts a query/fragment, and returns `str(url).rstrip("/")`. The fetch URL is `f"{base_url}/skill.md"`.
Scenario (reproduced in a scratch run): `--base-url "https://x.test/?a=b#f"` yields `https://x.test/?a=b#f/skill.md`; httpx sends `GET /?a=b` (the fragment swallows `/skill.md`). Any 200 UTF-8 body under 64 KiB, e.g. a landing page, is written to disk as `SKILL.md` and reported `installed`. A typo or pasted link silently installs the wrong document as an agent instruction file.
Fix: in `check_base_url` also reject `url.query` or `url.fragment` (UsageError, exit 64); add parametrized cases `https://h/?a=b`, `https://h/#f` to `test_unsafe_base_url_is_a_usage_error`.

### F2 (LOW, required: cheap) size cap applied after the whole body is downloaded
installer.py:154,159-160. `client.get` buffers the entire response; `len(body) > MAX_SKILL_BYTES` only fires afterwards. A hostile or misconfigured server can stream gigabytes (the timeout is per-read, not total) and exhaust memory; the 64 KiB "bound" gives no protection.
Fix: use `client.stream("GET", ...)`, check `Content-Length` if present, iterate `iter_bytes()` and abort with InstallError once the running total exceeds MAX_SKILL_BYTES. MockTransport supports stream. Add a test with an oversized chunked body asserting exit 1.

### F3 (LOW, optional) symlinked parent directory is followed
installer.py:169-172, 187-191. Only `SKILL.md` is checked. If `<root>/<name>` (e.g. `~/.claude/skills/agentboard`) is a symlink, mkstemp and replace write into the link target (reproduced: file landed in the linked directory). The plan only demands the SKILL.md rule, and the directory is user-owned, so this is hardening. Fix if wanted: also refuse when `path.parent.is_symlink()` and add a test. (A symlinked SKILL.md itself is safe on two counts: refused, and `os.replace` replaces the link, never writes through it.)

### F4 (INFO, optional) `show` writes untrusted bytes to the terminal
installer.py:292. A hostile server can embed ANSI/OSC escapes in the body. Optional: strip C0 controls other than `\n\t` from `show` output, or document it. Not a disk issue.

### F5 (INFO) trust statement
The installed body is an agent instruction file controlled by whoever runs the base URL (inherent; same as the plan). Suggest one README sentence: "install only from a server you trust".

## Coder deviations
1. Body non-empty / <=64 KiB / UTF-8: sound (the skill is <=4,000 ASCII chars). Becomes a real bound only with F2.
2. `--timeout-seconds` 1-300: sound, fails closed with 64.
3. `show` validates `--dir/--project/--name`: sound, consistent exit codes.

## Security pass (gstack /cso on scratch copy, WP-B files + plan only)
The helper run finished with completeness "not assessed" because I did not drive its read/coverage path (I had already read the source directly and challenged it myself: sequential challenge, independent agent unavailable). The findings above are my own, each reproduced with a script on the scratch copy; treat the CSO report as not a coverage claim.
- Path traversal: `--name` regex plus `.`/`..` rejection holds; `--dir` is user supplied by design. OK.
- Symlink writes: see F3; SKILL.md symlink refused in install and list, validated for all targets before any write. OK.
- Permissions: mkstemp 0600, fsync, chmod 0644, os.replace; temp removed on any BaseException (tests cover). OK. New dirs mode 0755 apply to the leaf only and are umask-filtered (cosmetic).
- Atomicity: same-dir temp + replace; verified by test. OK.
- TLS / plain http: plain http only for `localhost`, `127.0.0.1`, `::1` (httpx normalizes case; `127.0.0.1.evil.com`, `0.0.0.0`, `127.1`, `localhost.` are refused, fail closed); no userinfo; no redirects; trust_env off for plain http. OK, apart from F1.
- Untrusted content: written verbatim, never executed or shelled; F2, F4, F5.
- No key: no Authorization header, no env read, test asserts no auth header and empty request body. OK.

## Checklist (plan section 10, installer line and CODING_STANDARDS)
- [x] sends no key  - [x] validates --name  - [x] refuses SKILL.md symlinks  - [x] atomic 0644  - [x] byte-compare drift, no model call  - [x] targets match Agent Mesh (~/.claude, ./.claude, ./.agents, --dir)
- [x] exit codes 0/1/64  - [x] Py3.13, future annotations, typed, ruff/mypy clean, stdlib+httpx only
- [x] tests: all section 6 WP-B bullets covered. Gaps: query/fragment base URL (F1), oversized streaming body (F2), `http://[::1]` acceptance not tested (minor).
- Minor: `_UsageParser.error` writes to `sys.stderr`, not the injected `err` (installer.py:66-68); harmless.

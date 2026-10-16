# Coder log: T-227 WP-B (member-side skill installer)

Model: Haiku 5.5 (coder). Plan: `docs/PLAN_T227_T228_skill_and_chaos.md` sections 2 (WP-B), 3.1, 4, 6, 8, 10.

## Files

Created (only these; no other file touched):
- `examples/skill_installer/__init__.py`
- `examples/skill_installer/__main__.py`
- `examples/skill_installer/installer.py`
- `examples/skill_installer/README.md`
- `tests/test_skill_installer.py`
- `agent-logs/coder-t227-wp-b.md` (this file)

## Graphify

- `graphify query "waiter member CLI httpx client exit codes" --budget 3000`: returned 6 unrelated nodes (test helpers, a `Member` class in a webhook test). Not useful. As the task brief warned, the graph predates `examples/waiter/`. Fell back to reading `examples/waiter/waiter.py` and `__main__.py` directly for the house style (exit codes, `_UsageParser`, `check_base_url` loopback rule, `build_client` trust_env rule).
- No graphify write commands run. `graphify-out/` not touched.
- Graph stale: this WP changes code, so the graph is stale for `examples/skill_installer/` and `tests/test_skill_installer.py`. Only a graphify-runner refreshes it.

## gstack

No gstack skill fits pure implementation (per the plan, WP-B). Not run: `/ship`, any commit, branch or push. Reviewer steps (`/review`, `/cso`) are for the orchestrator's review pass.

## Implementation notes

- Stdlib + `httpx` only. One injected `httpx.Client` through `main(..., transport=, home=, cwd=, out=, err=)`.
- `list` and `install` each make one unauthenticated `GET {base}/skill.md`; the body is compared byte for byte with the local `SKILL.md`. No `Authorization` header, no `Accept` beyond `text/plain`, no redirects followed.
- Exit codes: 0 ok, 1 HTTP/network/IO, 64 usage (argparse errors are routed to 64 by `_UsageParser`).
- `install` validates every target (symlink check, reads) before writing any, so a refused symlink leaves no partial set.
- Atomic write: `mkstemp` in the target dir, `fsync`, `chmod 0644`, `os.replace`; temp file removed on failure. Parent dirs created `0755`.
- `--name` regex `[a-z0-9._-]{1,64}`, plus explicit rejection of `.` and any `..`.
- Plain http only for loopback (`localhost`, `127.0.0.1`, `::1`); no userinfo; trust_env off for plain http, like the waiter.

## Deviations from the plan (and why)

- Added a body sanity check: the body must be non-empty, at most 64 KiB, and valid UTF-8. The plan did not state it. It is a defensive bound around a 4,000-char skill, and does not change the byte-for-byte contract.
- Added `--timeout-seconds` bounds 1-300. The plan gave only the default.
- `show` also validates `--dir`/`--project` mutual exclusion and `--name`, so bad arguments always exit 64 regardless of command.
- No deviation in command names, flags, default paths, env vars, or exit codes.

## Verification (real output)

`uv run pytest tests/test_skill_installer.py -q`:
```
.......................................                                  [100%]
39 passed in 0.19s
```

`uv run ruff check examples/skill_installer tests/test_skill_installer.py`:
```
All checks passed!
```

`uv run ruff format --check examples/skill_installer tests/test_skill_installer.py`:
```
4 files already formatted
```

`uv run mypy examples/skill_installer tests/test_skill_installer.py`:
```
Success: no issues found in 4 source files
```

Smoke run of the real entry point with `HOME` set to a scratch directory:
- `install --base-url http://127.0.0.1:9` (nothing listening): `skill-installer: could not fetch http://127.0.0.1:9/skill.md: ConnectError`, exit 1.
- `install --base-url http://example.com`: plain http refused, exit 64.
- `install ... --name ..`: exit 64, nothing created.

## Test coverage map (plan section 6, WP-B)

- install into a tmp tree writes the exact bytes, mode 0644, reports `installed`; rerun reports `up to date` and does not rewrite; changed body reports `updated` and rewrites.
- `list`: `not installed` / `up to date` / `outdated`; one GET and no write.
- `show`: prints the body, exit 0, writes nothing.
- `--project` and `--dir` place files in the right trees; `--dir` + `--project` exits 64.
- Bad `--name` (`../evil`, `a/b`, `..`, `.`, uppercase, empty, 65 chars) exits 64 and writes nothing.
- Symlinked `SKILL.md` refused by `install` and `list`; the link target is untouched and no other target is created.
- No `Authorization` header in any request; 5xx, 302 (not followed) and network errors exit 1 with a message.
- A failed `os.replace` leaves the previous file intact and no temp file behind; a failed write to a new target creates no skill file.
- Unsafe base URLs (plain http to a remote host, userinfo, ftp, non-URL) exit 64 with no request; https remote accepted and requests `/skill.md` only.

## Notes for the orchestrator

- The `tests/test_skill_installer.py` file was reformatted by ruff during the run. Its content is as checked above.
- Test file has `# ruff: noqa: PLR2004` for literal counts, as `tests/test_waiter.py` does.
- The `--project` and default-target tests write only under `tmp_path`, and `HOME` is overridden in every test that uses `home`.

## Fixes after review (fixer, Haiku 5.5)

Source: `docs/reviews/T227-WP-B-review.md` (verdict APPROVE WITH FIXES). Scope kept to `examples/skill_installer/**` and `tests/test_skill_installer.py` (plus this log). No commit, branch or push. No gstack skill fits implementing review fixes, so none was run. Graph is stale for the changed files; only a graphify-runner refreshes it. No `graphify update` run.

- F1 (blocking) fixed: `check_base_url` rejects a query or fragment (UsageError, exit 64). Tests `https://…/?a=b` and `https://…/#f` added to `test_unsafe_base_url_is_a_usage_error`.
- F2 (blocking) fixed: `fetch_skill` streams with `client.stream` and `iter_bytes`. A Content-Length above `MAX_SKILL_BYTES` is refused; the running total aborts with exit 1. Tests: oversized Content-Length; oversized chunked body (endless generator, asserts it stops early).
- F3 fixed: `read_local` refuses when `<root>/<name>` is a symlink, before any write. Test: symlinked skill directory refused, link target untouched.
- F4 fixed: `show` strips C0 controls except `\t` and `\n`, plus DEL (`\r` included). Test: escape, BEL, CR, NUL and DEL removed; newlines and tabs kept.
- F5 fixed: README Safety section has the "install only from a server you trust" sentence.
- `[::1]` fixed: test `test_ipv6_loopback_base_url_is_accepted` added.
- F7 fixed: `build_parser(err)` builds the usage parser with the injected `err` stream; argparse errors no longer touch `sys.stderr`. Test uses capsys to confirm nothing reaches the real streams.

Verification (real output):
- `uv run pytest tests/test_skill_installer.py -q`: `47 passed in 0.20s` (39 before, 8 new).
- `uv run ruff check examples/skill_installer tests/test_skill_installer.py`: `All checks passed!`
- `uv run ruff format --check …`: first run reported `Would reformat: tests/test_skill_installer.py`; ran `ruff format` on that file; re-check: `4 files already formatted`.
- `uv run mypy examples/skill_installer tests/test_skill_installer.py`: `Success: no issues found in 4 source files`.

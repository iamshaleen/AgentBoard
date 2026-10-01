- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# fixer-1: tests/test_auth.py (F-1, F-2)

## Found
- F-1: `secret = full_key.rsplit("_", 1)[-1]` is wrong because both `key_prefix` and `secret` are url-safe base64 (may contain `_`), so the derived value can shrink to 1-3 chars and match the JSON log line by chance.
- F-2: `test_register_rejects_empty_display_name` used the bare-app `client` (no DomainError/validation handlers).
- Only `TestRegisterAndMe` had 422-expecting tests on the bare app (also `test_register_rejects_unknown_fields`); the other classes only hit `/protected`, `/v1/queues/.../member-only`, `/v1/me`, or the happy-path register, which are handler-independent.
- No source defect found; no source touched.

## Changes (tests/test_auth.py only)
- F-1: secret is now `full_key.removeprefix(f"ab_{key_prefix}_")` (asserts the head is present and secret >= 32 chars); per log record additionally asserts the full key, the full secret, and the first and last 16 chars of the secret never appear (existing key_hash assertion kept).
- F-2: new `edge_client` fixture builds the local app then calls `configure_edge(app, Settings(_env_file=None))`. `test_register_rejects_empty_display_name` (now parametrized over `""` and `"   "`) and `test_register_rejects_unknown_fields` use it and assert 422 plus `error.code in {"invalid_text", "invalid_request"}`.
- Added constants `_INVALID_INPUT_CODES`, `_MIN_SECRET_LENGTH`, `_SECRET_FRAGMENT_LENGTH`.

## Verification
- ruff check: All checks passed; ruff format --check: already formatted; mypy: Success, no issues in 1 source file.
- Full file x3: 37 passed (0.68s), 37 passed (0.90s), 37 passed (0.64s).
- Single test (-k test_auth_failed_event_logged_without_secret) x40 loop: pass=40 fail=0.

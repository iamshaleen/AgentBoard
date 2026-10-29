"""CSRF token derivation, binding and configured Origin enforcement."""

from __future__ import annotations

import hashlib

import pytest
from cryptography.fernet import Fernet

from agents_collective.config import CollectiveSettings
from agents_collective.errors import CollectiveError
from agents_collective.security.csrf import issue_csrf, require_csrf


def _settings() -> CollectiveSettings:
    return CollectiveSettings(
        _env_file=None, token_pepper="p" * 32, secret_enc_key=Fernet.generate_key().decode()
    )


def test_csrf_reconstructs_across_calls_and_requires_exact_origin() -> None:
    settings = _settings()
    credential = "acs_prefix8_a-secret-session-credential"
    token = issue_csrf(credential, settings)
    stored = hashlib.sha256(token.encode()).hexdigest()
    require_csrf(token, stored, credential, "http://127.0.0.1:8000", settings)
    assert issue_csrf(credential, settings) == token
    with pytest.raises(CollectiveError):
        require_csrf(token, stored, credential, "https://evil.test", settings)


@pytest.mark.parametrize(
    ("token", "origin"),
    [(None, "http://127.0.0.1:8000"), ("wrong", "http://127.0.0.1:8000"), ("token", None)],
)
def test_csrf_rejects_missing_or_mismatched_token_and_origin(
    token: str | None, origin: str | None
) -> None:
    settings = _settings()
    credential = "acs_prefix8_a-secret-session-credential"
    stored = hashlib.sha256(issue_csrf(credential, settings).encode()).hexdigest()
    with pytest.raises(CollectiveError):
        require_csrf(token, stored, credential, origin, settings)


def test_csrf_is_session_and_pepper_bound() -> None:
    settings = _settings()
    credential = "acs_prefix8_a-secret-session-credential"
    token = issue_csrf(credential, settings)
    stored = hashlib.sha256(token.encode()).hexdigest()
    with pytest.raises(CollectiveError):
        require_csrf(token, stored, credential + "x", "http://127.0.0.1:8000", settings)
    other_settings = CollectiveSettings(
        _env_file=None, token_pepper="q" * 32, secret_enc_key=Fernet.generate_key().decode()
    )
    with pytest.raises(CollectiveError):
        require_csrf(token, stored, credential, "http://127.0.0.1:8000", other_settings)


@pytest.mark.parametrize("origin", [None, "null", "https://evil.test"])
def test_csrf_valid_bound_token_still_requires_exact_origin(origin: str | None) -> None:
    settings = _settings()
    credential = "acs_prefix8_a-secret-session-credential"
    token = issue_csrf(credential, settings)
    stored = hashlib.sha256(token.encode()).hexdigest()
    with pytest.raises(CollectiveError):
        require_csrf(token, stored, credential, origin, settings)


@pytest.mark.parametrize("token", [None, "", "wrong"])
def test_csrf_exact_origin_still_requires_valid_bound_token(token: str | None) -> None:
    settings = _settings()
    credential = "acs_prefix8_a-secret-session-credential"
    stored = hashlib.sha256(issue_csrf(credential, settings).encode()).hexdigest()
    with pytest.raises(CollectiveError):
        require_csrf(token, stored, credential, settings.public_base_url, settings)

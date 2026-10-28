"""Settings defaults and production refusals (plan P1.5, table in P1-T03)."""

# ruff: noqa: S106  (fake secret values for the refusal tests; not credentials)

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr, ValidationError

from agents_collective.config import CollectiveSettings

_SECRET_FIELDS = {
    "token_pepper",
    "github_client_secret",
    "google_client_secret",
    "oidc_client_secret",
}

_DEV_DEFAULTS: dict[str, Any] = {
    "env": "dev",
    "database_url": "sqlite+aiosqlite:///./agents_collective.db",
    "public_base_url": "http://127.0.0.1:8000",
    "host": "127.0.0.1",
    "port": 8000,
    "allowed_hosts": ["*"],
    "trusted_proxy_cidrs": [],
    "token_pepper": "",
    "secret_enc_key": [],
    "max_request_body_bytes": 65536,
    "log_level": "INFO",
    "mcp_wait_default_seconds": 20,
    "mcp_wait_max_seconds": 25,
    "rest_wait_max_seconds": 120,
    "claim_ttl_default_seconds": 14400,
    "claim_ttl_min_seconds": 60,
    "claim_ttl_max_seconds": 86400,
    "reclaim_window_seconds": 86400,
    "invite_default_expiry_days": 7,
    "invite_max_expiry_days": 30,
    "invite_max_uses_cap": 50,
    "inbox_item_ttl_days": 14,
    "inbox_turn_cap": 30,
    "inbox_open_per_pair": 20,
    "event_retention_days": 90,
    "access_token_ttl_seconds": 3600,
    "refresh_token_ttl_days": 30,
    "refresh_grace_seconds": 30,
    "max_members_per_workspace": 50,
    "max_open_tasks_per_workspace": 500,
    "max_owned_workspaces": 20,
    "max_agents_per_user": 20,
    "github_client_id": "",
    "google_client_id": "",
    "oidc_issuer": "",
    "github_client_secret": "",
    "google_client_secret": "",
    "oidc_client_secret": "",
    "oidc_client_id": "",
    "login_codes_enabled": False,
    "dev_login": False,
    "allowed_principals": [],
    "allow_insecure_outbound": False,
    "a2a_enabled": False,
}


def _prod_kwargs(**overrides: Any) -> dict[str, Any]:
    """A production configuration that passes every prod rule, with `overrides` applied."""
    base: dict[str, Any] = {
        "env": "prod",
        "database_url": "postgresql+asyncpg://user:pw@db.example.com/collective",
        "public_base_url": "https://collective.example.com",
        "allowed_hosts": "collective.example.com",
        "token_pepper": "p" * 32,
        "secret_enc_key": Fernet.generate_key().decode(),
        "github_client_id": "gh-client-id",
        "dev_login": False,
    }
    base.update(overrides)
    return base


def test_defaults(collective_settings: Callable[..., CollectiveSettings]) -> None:
    settings = collective_settings()
    for name, expected in _DEV_DEFAULTS.items():
        actual = getattr(settings, name)
        if name in _SECRET_FIELDS:
            assert isinstance(actual, SecretStr)
            actual = actual.get_secret_value()
        assert actual == expected, name


def test_prod_requires_postgres_url(collective_settings: Callable[..., CollectiveSettings]) -> None:
    with pytest.raises(ValidationError, match="COLLECTIVE_DATABASE_URL"):
        collective_settings(**_prod_kwargs(database_url="sqlite+aiosqlite:///./x.db"))


def test_prod_requires_https_base_url(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    with pytest.raises(ValidationError, match="COLLECTIVE_PUBLIC_BASE_URL"):
        collective_settings(**_prod_kwargs(public_base_url="http://collective.example.com"))


def test_prod_requires_long_pepper(collective_settings: Callable[..., CollectiveSettings]) -> None:
    with pytest.raises(ValidationError, match="COLLECTIVE_TOKEN_PEPPER"):
        collective_settings(**_prod_kwargs(token_pepper="short"))


def test_prod_rejects_bad_fernet_key(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    with pytest.raises(ValidationError, match="COLLECTIVE_SECRET_ENC_KEY"):
        collective_settings(**_prod_kwargs(secret_enc_key="not-a-fernet-key"))


def test_prod_rejects_wildcard_host(collective_settings: Callable[..., CollectiveSettings]) -> None:
    with pytest.raises(ValidationError, match="COLLECTIVE_ALLOWED_HOSTS"):
        collective_settings(**_prod_kwargs(allowed_hosts="*"))


def test_prod_requires_a_sign_in_method(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    with pytest.raises(ValidationError, match="sign-in method"):
        collective_settings(**_prod_kwargs(github_client_id="", login_codes_enabled=False))
    # Login codes alone are a valid sign-in method.
    settings = collective_settings(
        **_prod_kwargs(github_client_id="", login_codes_enabled=True),
    )
    assert settings.login_codes_enabled is True


def test_prod_rejects_dev_login(collective_settings: Callable[..., CollectiveSettings]) -> None:
    with pytest.raises(ValidationError, match="COLLECTIVE_DEV_LOGIN"):
        collective_settings(**_prod_kwargs(dev_login=True))


def test_unprefixed_env_is_ignored(
    collective_settings: Callable[..., CollectiveSettings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://elsewhere/db")
    monkeypatch.setenv("ENV", "prod")
    settings = collective_settings()
    assert settings.env == "dev"
    assert settings.database_url == _DEV_DEFAULTS["database_url"]


# --- Coverage follow-up (P1-T08/T11 gate): see the tests below.


def test_trusted_proxy_cidrs_must_all_be_valid(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    with pytest.raises(ValidationError, match="not a valid CIDR"):
        collective_settings(trusted_proxy_cidrs="10.0.0.0/8,not-a-cidr")


def test_trusted_proxy_cidrs_are_split_and_stripped(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    settings = collective_settings(trusted_proxy_cidrs="10.0.0.0/8, 192.168.0.0/16")
    assert settings.trusted_proxy_cidrs == ["10.0.0.0/8", "192.168.0.0/16"]


def test_mcp_wait_default_cannot_exceed_max(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    with pytest.raises(ValidationError, match="MCP_WAIT_DEFAULT_SECONDS"):
        collective_settings(mcp_wait_default_seconds=30, mcp_wait_max_seconds=25)


def test_prod_rejects_empty_allowed_hosts(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    with pytest.raises(ValidationError, match="ALLOWED_HOSTS must not be empty"):
        collective_settings(**_prod_kwargs(allowed_hosts=""))


def test_prod_rejects_insecure_outbound(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    with pytest.raises(ValidationError, match="ALLOW_INSECURE_OUTBOUND"):
        collective_settings(**_prod_kwargs(allow_insecure_outbound=True))


def test_prod_rejects_a_bad_key_among_good_ones(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    good = Fernet.generate_key().decode()
    with pytest.raises(ValidationError, match="SECRET_ENC_KEY"):
        collective_settings(**_prod_kwargs(secret_enc_key=f"{good},not-a-key"))


def test_repr_hides_secrets(collective_settings: Callable[..., CollectiveSettings]) -> None:
    fernet_key = Fernet.generate_key().decode()
    settings = collective_settings(
        database_url="postgresql+asyncpg://u:S3cretPw@db/x", secret_enc_key=[fernet_key]
    )
    for text in (repr(settings), str(settings)):
        assert "S3cretPw" not in text
        assert fernet_key not in text

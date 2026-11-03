"""Settings defaults and production refusals (plan P1.5, table in P1-T03)."""

# ruff: noqa: S106  (fake secret values for the refusal tests; not credentials)

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr, ValidationError

from agents_collective.config import CollectiveSettings, get_settings

_SECRET_FIELDS = {
    "token_pepper",
    "github_client_secret",
    "google_client_secret",
    "oidc_client_secret",
    "supabase_publishable_key",
}

_DEV_DEFAULTS: dict[str, Any] = {
    "env": "dev",
    "database_url": "sqlite+aiosqlite:///./agents_collective.db",
    "public_base_url": "http://127.0.0.1:8000",
    "supabase_url": "",
    "supabase_publishable_key": "",
    "console_session_ttl_seconds": 28800,
    "login_pending_ttl_seconds": 300,
    "rl_login_per_minute": 10,
    "rl_callback_per_minute": 20,
    "login_pending_max": 1000,
    "console_sessions_per_user_max": 10,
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
        "supabase_url": "https://hrergvrsimjmcehxdmon.supabase.co",
        "supabase_publishable_key": "sb_publishable_fake_test_value",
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
    with pytest.raises(ValidationError, match="HTTP public origin"):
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


def test_prod_requires_hosted_supabase_configuration(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    with pytest.raises(ValidationError, match="COLLECTIVE_SUPABASE_URL"):
        collective_settings(**_prod_kwargs(supabase_url="", supabase_publishable_key=""))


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


@pytest.mark.parametrize(
    "url",
    [
        "https://user@hrergvrsimjmcehxdmon.supabase.co",
        "https://hrergvrsimjmcehxdmon.supabase.co/path",
        "https://hrergvrsimjmcehxdmon.supabase.co:8443",
        "http://hrergvrsimjmcehxdmon.supabase.co",
    ],
)
def test_supabase_url_must_be_fixed_host_origin(
    collective_settings: Callable[..., CollectiveSettings],
    url: str,
) -> None:
    with pytest.raises(ValidationError, match="hosted Supabase project origin"):
        collective_settings(supabase_url=url, supabase_publishable_key="test")


@pytest.mark.parametrize(
    "url",
    [
        "https://user@example.test",
        "https://example.test/path",
        "https://example.test?x=1",
        "http://example.test",
        "https://example.test:",
        "https://bad_host.example",
    ],
)
def test_public_base_url_must_be_origin(
    collective_settings: Callable[..., CollectiveSettings], url: str
) -> None:
    with pytest.raises(ValidationError):
        collective_settings(public_base_url=url)


def test_loopback_origin_normalizes_default_port_and_trailing_slash(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    assert (
        collective_settings(public_base_url="http://LOCALHOST:80/").public_base_url
        == "http://localhost"
    )


def test_hosted_login_requires_pepper_and_fernet_even_in_dev(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    base = {
        "supabase_url": "https://hrergvrsimjmcehxdmon.supabase.co",
        "supabase_publishable_key": "test-key",
    }
    with pytest.raises(ValidationError, match="TOKEN_PEPPER"):
        collective_settings(**base)
    with pytest.raises(ValidationError, match="SECRET_ENC_KEY"):
        collective_settings(**base, token_pepper="p" * 32)


def test_hosted_login_secrets_are_hidden(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    settings = collective_settings(
        supabase_url="https://hrergvrsimjmcehxdmon.supabase.co",
        supabase_publishable_key="fake-publishable-key",
        token_pepper="p" * 32,
        secret_enc_key=Fernet.generate_key().decode(),
    )
    assert "fake-publishable-key" not in repr(settings)


def test_settings_factory_ignores_hostile_environment_and_env_file(
    collective_settings: Callable[..., CollectiveSettings],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    env_file = tmp_path / ".env.collective"
    env_file.write_text("COLLECTIVE_SUPABASE_URL=https://bad.supabase.co\nCOLLECTIVE_ENV=prod\n")
    monkeypatch.chdir(tmp_path)
    settings = CollectiveSettings()
    assert settings.supabase_url == ""
    assert settings.env == "dev"
    assert get_settings().env == "dev"
    # Negative control: the file really is discoverable if default-file isolation is removed.
    with monkeypatch.context() as control:
        control.setitem(CollectiveSettings.model_config, "env_file", ".env.collective")
        with pytest.raises(ValidationError):
            CollectiveSettings()
    monkeypatch.setenv("COLLECTIVE_TEST_DATABASE_URL", "postgresql+asyncpg://test/db")
    collective_settings()
    assert __import__("os").environ["COLLECTIVE_TEST_DATABASE_URL"].endswith("/db")


def test_autouse_isolation_starts_before_hostile_ambient_and_file_config(tmp_path: Path) -> None:
    repo = Path(__file__).resolve().parent.parent
    (tmp_path / ".env.collective").write_text(
        "COLLECTIVE_ENV=prod\nCOLLECTIVE_HOST=hostile.invalid\n"
    )
    (tmp_path / "conftest.py").write_text(
        "from tests_collective.conftest import _isolate_collective_configuration\n"
    )
    (tmp_path / "test_isolation.py").write_text(
        "from agents_collective.config import CollectiveSettings, get_settings\n"
        "def test_default_settings():\n"
        "    assert CollectiveSettings().env == 'dev'\n"
        "    assert get_settings().host == '127.0.0.1'\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("COLLECTIVE_")}
    env.update(
        COLLECTIVE_ENV="prod",
        COLLECTIVE_SUPABASE_URL="https://hostile.invalid",
        PYTHONPATH=str(repo),
    )
    result = subprocess.run(  # noqa: S603 (fixed Python/pytest argv and owned synthetic test file)
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            str(tmp_path / "test_isolation.py"),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("ttl", [60, 300])
def test_pending_ttl_valid_env_and_file(
    ttl: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / "ttl.env"
    env_file.write_text(f"COLLECTIVE_LOGIN_PENDING_TTL_SECONDS={ttl}\n")
    assert CollectiveSettings(_env_file=env_file).login_pending_ttl_seconds == ttl
    monkeypatch.setenv("COLLECTIVE_LOGIN_PENDING_TTL_SECONDS", str(ttl))
    assert CollectiveSettings().login_pending_ttl_seconds == ttl
    monkeypatch.setenv("COLLECTIVE_LOGIN_PENDING_TTL_SECONDS", "301")
    with pytest.raises(ValidationError):
        CollectiveSettings()
    monkeypatch.delenv("COLLECTIVE_LOGIN_PENDING_TTL_SECONDS")
    env_file.write_text("COLLECTIVE_LOGIN_PENDING_TTL_SECONDS=900\n")
    with pytest.raises(ValidationError):
        CollectiveSettings(_env_file=env_file)
    with pytest.raises(ValidationError):
        CollectiveSettings(_env_file=None, login_pending_ttl_seconds=59)


@pytest.mark.parametrize(
    "pair",
    [
        {"supabase_url": "https://hrergvrsimjmcehxdmon.supabase.co"},
        {"supabase_publishable_key": "fixture-key"},
    ],
)
def test_partial_supabase_pair_refused(pair: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CollectiveSettings(_env_file=None, **pair)


def test_legacy_provider_settings_cannot_enable_prod_login(
    collective_settings: Callable[..., CollectiveSettings],
) -> None:
    with pytest.raises(ValidationError):
        collective_settings(
            **_prod_kwargs(
                supabase_url="",
                supabase_publishable_key="",
                github_client_id="old",
                login_codes_enabled=True,
            )
        )


@pytest.fixture
def settings_factory_before_pg(collective_settings: Callable[..., CollectiveSettings]) -> str:
    # Dependency order: this synchronous fixture executes before pg_engine's setup.
    url = os.environ.get("COLLECTIVE_TEST_DATABASE_URL", "")
    collective_settings()
    assert os.environ.get("COLLECTIVE_TEST_DATABASE_URL", "") == url
    return url


@pytest.mark.postgres
async def test_factory_then_actual_pg_engine(
    settings_factory_before_pg: str, pg_engine: Any
) -> None:
    from sqlalchemy import text

    assert pg_engine.url.render_as_string(hide_password=False) == settings_factory_before_pg
    async with pg_engine.connect() as conn:
        assert (await conn.execute(text("SELECT 1"))).scalar_one() == 1


def test_explicit_env_file_remains_supported(
    collective_settings: Callable[..., CollectiveSettings],
    tmp_path: Any,
) -> None:
    env_file = tmp_path / "explicit.env"
    env_file.write_text("COLLECTIVE_HOST=127.0.0.2\n")
    assert CollectiveSettings(_env_file=env_file).host == "127.0.0.2"


@pytest.mark.parametrize("ttl", [301, 900])
def test_pending_ttl_rejects_more_than_five_minutes(ttl: int) -> None:
    with pytest.raises(ValidationError):
        CollectiveSettings(_env_file=None, login_pending_ttl_seconds=ttl)


@pytest.mark.parametrize(
    "field,value",
    [
        ("api_keys_per_user_max", 0),
        ("api_keys_per_user_max", 101),
        ("api_key_default_ttl_days", 0),
        ("api_key_default_ttl_days", 91),
        ("api_key_max_ttl_days", 0),
        ("api_key_max_ttl_days", 91),
        ("api_key_retention_days", 0),
        ("api_key_retention_days", 91),
        ("rl_api_auth_per_minute", 0),
        ("rl_api_auth_per_minute", 10001),
        ("rl_api_read_per_minute", 0),
        ("rl_api_read_per_minute", 10001),
        ("rl_console_keys_per_minute", 0),
        ("rl_console_keys_per_minute", 10001),
    ],
)
def test_api_limits_are_bounded(collective_settings: Any, field: str, value: int) -> None:
    with pytest.raises(ValidationError):
        collective_settings(**{field: value})


def test_api_ttl_default_cannot_exceed_max(collective_settings: Any) -> None:
    with pytest.raises(ValidationError, match="default TTL"):
        collective_settings(api_key_default_ttl_days=31, api_key_max_ttl_days=30)


@pytest.mark.parametrize(
    "field,value",
    [
        ("invite_default_expiry_days", 0),
        ("invite_max_expiry_days", 31),
        ("invite_max_uses_cap", 51),
        ("max_members_per_workspace", 51),
        ("rl_invite_failures_per_user", 6),
        ("rl_invite_preview_per_net", 0),
        ("login_pending_max", 1001),
    ],
)
def test_invite_hard_caps(collective_settings: Any, field: str, value: int) -> None:
    with pytest.raises(ValueError):
        collective_settings(**{field: value})


@pytest.mark.parametrize("ttl", [59, 86401])
def test_task_default_lease_is_bounded(ttl: int) -> None:
    with pytest.raises(ValidationError):
        CollectiveSettings(_env_file=None, claim_ttl_default_seconds=ttl)

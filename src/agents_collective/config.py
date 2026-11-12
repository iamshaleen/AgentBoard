"""Agents Collective configuration, loaded from the environment with the `COLLECTIVE_` prefix.

Every field is a `pydantic-settings` field; the env var is `COLLECTIVE_` plus the upper-case field
name. Dev defaults are safe for local runs. `env=prod` enforces the production rules in
`_check_prod`. Unprefixed variables such as `DATABASE_URL` or `ENV` are ignored.

Plan P1.5 (Revision 8 table). Rate-limit fields (`rl_*`) are added in P2.3.
"""

from __future__ import annotations

import ipaddress
import re
from functools import lru_cache
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit, urlunsplit

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Same as src/agentboard/config.py:36 (copied, maintained independently). `NoDecode` stops
# pydantic-settings from JSON-decoding a comma-separated env var before validators run.
type CsvList = Annotated[list[str], NoDecode]

_MIN_PEPPER_LENGTH = 32
_CSV_FIELDS = ("allowed_hosts", "trusted_proxy_cidrs", "secret_enc_key", "allowed_principals")
_PROJECT_REF = re.compile(r"^[a-z0-9]{20}$")
_MIN_ASCII_HOST_CHAR = 33
_DNS_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _origin(value: str) -> str:
    """Validate and normalize a configured browser origin, never a request Host value."""
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise ValueError("COLLECTIVE_PUBLIC_BASE_URL must be a valid origin") from exc
    if (
        parsed.scheme not in {"http", "https"}
        or not host
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("COLLECTIVE_PUBLIC_BASE_URL must be an origin without credentials or path")
    host = host.lower()
    if any(ord(char) < _MIN_ASCII_HOST_CHAR for char in host):
        raise ValueError("COLLECTIVE_PUBLIC_BASE_URL has an invalid host")
    if parsed.netloc.endswith(":") or port == 0:
        raise ValueError("COLLECTIVE_PUBLIC_BASE_URL has an invalid port")
    if ":" not in host and any(not _DNS_LABEL.fullmatch(label) for label in host.split(".")):
        raise ValueError("COLLECTIVE_PUBLIC_BASE_URL has an invalid host")
    if parsed.scheme == "http" and host not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("HTTP public origin is permitted only for loopback development")
    if port == (443 if parsed.scheme == "https" else 80):
        port = None
    rendered_host = f"[{host}]" if ":" in host else host
    netloc = rendered_host if port is None else f"{rendered_host}:{port}"
    return urlunsplit((parsed.scheme.lower(), netloc, "", "", ""))


def _is_fernet_key(key: str) -> bool:
    try:
        Fernet(key)
    except (ValueError, TypeError):
        return False
    return True


class CollectiveSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="COLLECTIVE_",
        env_file=".env.collective",
        extra="ignore",
    )

    env: Literal["dev", "prod"] = "dev"
    database_url: str = Field(default="sqlite+aiosqlite:///./agents_collective.db", repr=False)
    enforce_db_roles: bool = False
    personal_export_enabled: bool = False
    erasure_acceptance_enabled: bool = False
    erasure_suppression_key_id: str = ""
    erasure_suppression_keys: dict[str, SecretStr] = Field(default_factory=dict, repr=False)
    restore_gate_enabled: bool = False
    restore_checkpoint_key_id: str = ""
    restore_checkpoint_public_key_file: str = ""
    restore_checkpoint_pin_file: str = ""
    restore_checkpoint_test_dir: str = ""
    restore_suppression_journal_file: str = ""
    restore_suppression_journal_sha256: str = ""
    public_base_url: str = "http://127.0.0.1:8000"
    supabase_url: str = ""
    supabase_publishable_key: SecretStr = SecretStr("")
    console_session_ttl_seconds: int = Field(default=28800, ge=60, le=604800)
    login_pending_ttl_seconds: int = Field(default=300, ge=60, le=300)
    rl_oauth_register_per_hour: int = Field(default=10, ge=1, le=1000)
    rl_oauth_authorize_per_minute: int = Field(default=60, ge=1, le=10000)
    rl_oauth_token_per_minute: int = Field(default=60, ge=1, le=10000)
    rl_oauth_revoke_per_minute: int = Field(default=60, ge=1, le=10000)
    rl_login_per_minute: int = Field(default=10, ge=1, le=1000)
    rl_callback_per_minute: int = Field(default=20, ge=1, le=1000)
    login_pending_max: int = Field(default=1000, ge=1, le=1000)
    console_sessions_per_user_max: int = Field(default=10, ge=1, le=100)
    api_keys_per_user_max: int = Field(default=10, ge=1, le=100)
    api_key_default_ttl_days: int = Field(default=30, ge=1, le=90)
    api_key_max_ttl_days: int = Field(default=90, ge=1, le=90)
    api_key_retention_days: int = Field(default=30, ge=1, le=90)
    rl_api_auth_per_minute: int = Field(default=60, ge=1, le=10000)
    rl_api_read_per_minute: int = Field(default=120, ge=1, le=10000)
    rl_console_keys_per_minute: int = Field(default=30, ge=1, le=10000)
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    allowed_hosts: CsvList = ["*"]
    trusted_proxy_cidrs: CsvList = []
    token_pepper: SecretStr = SecretStr("")
    secret_enc_key: CsvList = Field(default_factory=list, repr=False)
    max_request_body_bytes: int = Field(default=65536, gt=0)
    log_level: str = "INFO"
    mcp_wait_default_seconds: int = 20
    mcp_wait_max_seconds: int = Field(default=25, ge=5, le=50)
    rest_wait_max_seconds: int = 120
    claim_ttl_default_seconds: int = Field(default=14400, ge=60, le=86400)
    claim_ttl_min_seconds: int = 60
    claim_ttl_max_seconds: int = 86400
    reclaim_window_seconds: int = 86400
    rl_invite_create_per_hour: int = Field(default=30, ge=1, le=30)
    rl_invite_preview_per_user: int = Field(default=30, ge=1, le=30)
    rl_invite_preview_per_net: int = Field(default=60, ge=1, le=60)
    rl_invite_failures_per_user: int = Field(default=5, ge=1, le=5)
    rl_invite_failures_per_net: int = Field(default=20, ge=1, le=20)
    invite_default_expiry_days: int = Field(default=7, ge=1, le=30)
    invite_max_expiry_days: int = Field(default=30, ge=1, le=30)
    invite_max_uses_cap: int = Field(default=50, ge=1, le=50)
    inbox_item_ttl_days: int = 14
    inbox_turn_cap: int = 30
    inbox_open_per_pair: int = 20
    event_retention_days: int = 90
    access_token_ttl_seconds: int = 3600
    refresh_token_ttl_days: int = 30
    refresh_grace_seconds: int = 30
    max_members_per_workspace: int = Field(default=50, ge=1, le=50)
    max_open_tasks_per_workspace: int = 500
    max_owned_workspaces: int = 20
    max_agents_per_user: int = 20
    github_client_id: str = ""
    google_client_id: str = ""
    oidc_issuer: str = ""
    github_client_secret: SecretStr = SecretStr("")
    google_client_secret: SecretStr = SecretStr("")
    oidc_client_secret: SecretStr = SecretStr("")
    oidc_client_id: str = ""
    login_codes_enabled: bool = False
    dev_login: bool = False
    allowed_principals: CsvList = []
    allow_insecure_outbound: bool = False
    a2a_enabled: bool = False

    @field_validator("public_base_url")
    @classmethod
    def _normalize_public_origin(cls, value: str) -> str:
        return _origin(value)

    @field_validator("supabase_url")
    @classmethod
    def _validate_supabase_origin(cls, value: str) -> str:
        if not value:
            return value
        try:
            parsed = urlsplit(value)
            port = parsed.port
        except ValueError as exc:
            raise ValueError("COLLECTIVE_SUPABASE_URL must be a hosted Supabase origin") from exc
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.netloc.endswith(":")
            or parsed.username
            or parsed.password
            or port is not None
            or parsed.query
            or parsed.fragment
            or parsed.path not in {"", "/"}
            or not parsed.hostname.endswith(".supabase.co")
            or not _PROJECT_REF.fullmatch(parsed.hostname.removesuffix(".supabase.co"))
        ):
            raise ValueError("COLLECTIVE_SUPABASE_URL must be a hosted Supabase project origin")
        return f"https://{parsed.hostname.lower()}"

    @field_validator(*_CSV_FIELDS, mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("allowed_hosts")
    @classmethod
    def _lower_hosts(cls, value: list[str]) -> list[str]:
        # Pattern from src/agentboard/config.py:371-377 (copied, maintained independently).
        return [item.lower() for item in value]

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def _check_cidrs(cls, value: list[str]) -> list[str]:
        for entry in value:
            try:
                ipaddress.ip_network(entry)
            except ValueError as exc:
                msg = f"COLLECTIVE_TRUSTED_PROXY_CIDRS entry {entry!r} is not a valid CIDR"
                raise ValueError(msg) from exc
        return value

    @model_validator(mode="after")
    def _check_waits(self) -> Self:
        if self.mcp_wait_default_seconds > self.mcp_wait_max_seconds:
            msg = (
                "COLLECTIVE_MCP_WAIT_DEFAULT_SECONDS must not exceed "
                "COLLECTIVE_MCP_WAIT_MAX_SECONDS"
            )
            raise ValueError(msg)
        if bool(self.supabase_url) != bool(self.supabase_publishable_key.get_secret_value()):
            raise ValueError(
                "COLLECTIVE_SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY must be set together"
            )
        if self.supabase_url:
            if len(self.token_pepper.get_secret_value()) < _MIN_PEPPER_LENGTH:
                raise ValueError(
                    "COLLECTIVE_TOKEN_PEPPER must be at least 32 characters for hosted login"
                )
            if not self.secret_enc_key or not all(
                _is_fernet_key(key) for key in self.secret_enc_key
            ):
                raise ValueError(
                    "COLLECTIVE_SECRET_ENC_KEY must list valid Fernet keys for hosted login"
                )
        return self

    @model_validator(mode="after")
    def _check_api_key_limits(self) -> Self:
        if self.invite_default_expiry_days > self.invite_max_expiry_days:
            raise ValueError("Invite default expiry must not exceed maximum expiry")
        if self.api_key_default_ttl_days > self.api_key_max_ttl_days:
            raise ValueError("API key default TTL must not exceed maximum TTL")
        return self

    @model_validator(mode="after")
    def _check_prod(self) -> Self:
        if self.env != "prod":
            return self
        problems: list[str] = []
        if not self.database_url.startswith("postgresql+asyncpg://"):
            problems.append("COLLECTIVE_DATABASE_URL must start with postgresql+asyncpg://")
        if not self.public_base_url.startswith("https://"):
            problems.append("COLLECTIVE_PUBLIC_BASE_URL must start with https://")
        if len(self.token_pepper.get_secret_value()) < _MIN_PEPPER_LENGTH:
            problems.append(
                f"COLLECTIVE_TOKEN_PEPPER must be at least {_MIN_PEPPER_LENGTH} characters"
            )
        if not self.secret_enc_key or not all(_is_fernet_key(key) for key in self.secret_enc_key):
            problems.append("COLLECTIVE_SECRET_ENC_KEY must list one or more valid Fernet keys")
        if not self.allowed_hosts:
            problems.append("COLLECTIVE_ALLOWED_HOSTS must not be empty")
        if "*" in self.allowed_hosts:
            problems.append("COLLECTIVE_ALLOWED_HOSTS must not contain *")
        if not self.supabase_url or not self.supabase_publishable_key.get_secret_value():
            problems.append(
                "COLLECTIVE_SUPABASE_URL and COLLECTIVE_SUPABASE_PUBLISHABLE_KEY are required"
            )
        if self.dev_login:
            problems.append("COLLECTIVE_DEV_LOGIN must be false in prod")
        if self.allow_insecure_outbound:
            problems.append("COLLECTIVE_ALLOW_INSECURE_OUTBOUND must be false in prod")
        if problems:
            raise ValueError("; ".join(problems))
        return self


@lru_cache
def get_settings() -> CollectiveSettings:
    return CollectiveSettings()

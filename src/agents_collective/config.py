"""Agents Collective configuration, loaded from the environment with the `COLLECTIVE_` prefix.

Every field is a `pydantic-settings` field; the env var is `COLLECTIVE_` plus the upper-case field
name. Dev defaults are safe for local runs. `env=prod` enforces the production rules in
`_check_prod`. Unprefixed variables such as `DATABASE_URL` or `ENV` are ignored.

Plan P1.5 (Revision 8 table). Rate-limit fields (`rl_*`) are added in P2.3.
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from typing import Annotated, Literal, Self

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Same as src/agentboard/config.py:36 (copied, maintained independently). `NoDecode` stops
# pydantic-settings from JSON-decoding a comma-separated env var before validators run.
type CsvList = Annotated[list[str], NoDecode]

_MIN_PEPPER_LENGTH = 32
_CSV_FIELDS = ("allowed_hosts", "trusted_proxy_cidrs", "secret_enc_key", "allowed_principals")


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
    public_base_url: str = "http://127.0.0.1:8000"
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
    claim_ttl_default_seconds: int = 14400
    claim_ttl_min_seconds: int = 60
    claim_ttl_max_seconds: int = 86400
    reclaim_window_seconds: int = 86400
    invite_default_expiry_days: int = 7
    invite_max_expiry_days: int = 30
    invite_max_uses_cap: int = 50
    inbox_item_ttl_days: int = 14
    inbox_turn_cap: int = 30
    inbox_open_per_pair: int = 20
    event_retention_days: int = 90
    access_token_ttl_seconds: int = 3600
    refresh_token_ttl_days: int = 30
    refresh_grace_seconds: int = 30
    max_members_per_workspace: int = 50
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
        if not (
            self.github_client_id
            or self.google_client_id
            or self.oidc_issuer
            or self.login_codes_enabled
        ):
            problems.append(
                "a sign-in method is required: set a provider client id or issuer, "
                "or COLLECTIVE_LOGIN_CODES_ENABLED=true"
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

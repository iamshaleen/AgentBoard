"""Application configuration, loaded from the environment (ARCHITECTURE §17.1, amended
by DESIGN_ADDENDUM §1.10, §2, §3.10, §6.7, §7.5, §11, §18.5).

All runtime configuration is defined here as a single `pydantic-settings` model. No
secrets are hard-coded; values come from the process environment (optionally via a
`.env` file for local development). `get_settings()` is the single cached accessor
other modules should use.

Cross-field validators guarantee that the database CHECK constraints (`30 <= interval
<= 86400`, `10 <= lease <= interval`) always hold for any derived queue parameter, and
`ENV=prod` fails fast on missing/weak secrets and a wildcard `ALLOWED_HOSTS`.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from typing import Annotated, Literal, Self

from cryptography.fernet import Fernet
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

logger = logging.getLogger("agentboard.config")

_TASK_TYPE_RE = re.compile(r"[a-z0-9_]{1,64}")
_MIN_PEPPER_LENGTH = 32

#: Comma-separated env vars. `NoDecode`: pydantic-settings would otherwise try to
#: JSON-decode a `list[str]` env var before validators run, which rejects the plain
#: comma-separated form (`10.0.0.0/8,192.168.1.0/24`) we actually want to accept.
type CsvList = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    """Process-wide configuration. See DESIGN_ADDENDUM §11 and `.env.example`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Core -----------------------------------------------------------------------
    env: Literal["dev", "prod"] = "dev"
    database_url: str = "sqlite+aiosqlite:///./agentboard.db"
    #: Startup comparison of the live database with the models (T-130). `strict` (default)
    #: refuses to start on drift; `warn` logs ERROR and starts (`/healthz` then reports 503);
    #: `off` skips the check (emergency escape hatch only).
    schema_check: Literal["strict", "warn", "off"] = "strict"

    # --- Secrets (prod requires them, §7.5) -----------------------------------------
    api_key_pepper: str | None = None
    #: Comma-separated Fernet keys -> `MultiFernet` (first encrypts, all decrypt).
    webhook_secret_enc_key: CsvList = Field(default_factory=list)
    #: Fernet keys for the reversible copy of each account's API key (§18.1.11, user decision
    #: Q6). A dedicated setting: never shared with `WEBHOOK_SECRET_ENC_KEY` (prod refuses an
    #: overlap, S11), never derived from the pepper. Unset in dev: keys are not viewable.
    api_key_enc_key: CsvList = Field(default_factory=list)

    # --- HTTP edge / process (§7.1, §7.2) -------------------------------------------
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    allowed_hosts: CsvList = Field(default_factory=lambda: ["*"])
    #: Unset -> docs on in dev, off in prod (see `api_docs_enabled`).
    enable_api_docs: bool | None = None
    uvicorn_workers: int = Field(default=1, ge=1, le=1)
    uvicorn_limit_concurrency: int = Field(default=200, gt=0)
    uvicorn_timeout_keep_alive: int = Field(default=5, gt=0)
    max_request_body_bytes: int = Field(default=65536, gt=0)
    trusted_proxy_cidrs: CsvList = Field(default_factory=list)

    # --- Rotation (§1) --------------------------------------------------------------
    rotation_tick_seconds: int = Field(default=5, gt=0)
    rotation_tick_max_queues: int = Field(default=500, gt=0)
    #: Cap (seconds) of the exponential retry back-off the rotation tick and the webhook worker
    #: apply while every pass fails (T-132); back to the normal interval on the first success.
    background_backoff_max_seconds: int = Field(default=60, gt=0)
    max_consecutive_misses: int = Field(default=3, ge=1)
    newcomer_max_misses: int = Field(default=1, ge=1)
    quarantine_base_seconds: int = Field(default=3600, gt=0)
    quarantine_max_seconds: int = Field(default=604800, gt=0)
    rejoin_cooldown_seconds: int = Field(default=900, ge=0)
    #: A membership is removed when it reaches this consecutive quarantine level (DESIGN_ADDENDUM
    #: §3.5 DR-8); the agent may rejoin after the cooldown. 0 disables auto-leave.
    auto_leave_quarantine_level: int = Field(default=4, ge=0)
    #: Per USER (§18.1.6): naming more agents must not multiply it.
    max_active_memberships_per_user: int = Field(default=100, gt=0)
    #: Pause running leases while the server is down (DESIGN_ADDENDUM §1.11).
    rotation_downtime_recovery: bool = True

    # --- Queue parameter governance (§2) --------------------------------------------
    default_check_interval_seconds: int = Field(default=900, ge=30, le=86400)
    queue_min_interval_seconds: int = Field(default=300, ge=30, le=86400)
    queue_max_interval_seconds: int = Field(default=3600, ge=30, le=86400)
    queue_lease_divisor: int = Field(default=3, ge=1)
    queue_min_lease_seconds: int = Field(default=60, ge=10)
    queue_max_lease_seconds: int = Field(default=600, ge=10)
    max_open_queues_per_user: int = Field(default=100, gt=0)

    # --- Identity / input policy (§4, §5) -------------------------------------------
    task_types_allowed: CsvList = Field(default_factory=lambda: ["price_watch"])
    reserved_name_prefixes: CsvList = Field(
        default_factory=lambda: [
            "system",
            "agentboard",
            "admin",
            "operator",
            "moderator",
            "official",
            "verified",
        ]
    )

    # --- Status trust model (§3) ----------------------------------------------------
    clock_skew_seconds: int = Field(default=120, ge=0)
    max_observation_age_seconds: int = Field(default=86400, ge=0)
    corroboration_window_seconds: int = Field(default=7200, ge=0)
    corroboration_tolerance_pct: int = Field(default=2, ge=0, le=100)
    corroboration_scan_limit: int = Field(default=10, gt=0)
    verification_recheck_seconds: int = Field(default=120, gt=0)
    #: Consensus (§18.3.3): the share of seated validators that must agree (integer ceiling, a tie
    #: agrees at 50) and the cap `K` on seats per claim.
    consensus_quorum_pct: int = Field(default=50, ge=1, le=100)
    consensus_max_validators: int = Field(default=10, ge=1, le=50)
    status_freshness_intervals: int = Field(default=2, ge=1)
    latest_by_platform_max: int = Field(default=20, gt=0)
    flag_dispute_min_flags: int = Field(default=2, ge=1)
    flag_dispute_fraction_pct: int = Field(default=25, ge=0, le=100)
    flag_window_seconds: int = Field(default=86400, gt=0)

    # --- Webhooks (§6) --------------------------------------------------------------
    webhook_max_attempts: int = Field(default=6, ge=1)
    webhook_timeout_seconds: int = Field(default=5, gt=0)
    webhook_max_response_bytes: int = Field(default=65536, gt=0)
    allow_insecure_webhooks: bool = False
    max_webhooks_per_user: int = Field(default=20, gt=0)
    max_webhooks_per_host: int = Field(default=50, gt=0)
    webhook_worker_concurrency: int = Field(default=16, gt=0)
    webhook_host_max_inflight: int = Field(default=2, gt=0)
    webhook_host_rate_per_minute: int = Field(default=60, gt=0)
    webhook_circuit_breaker_failures: int = Field(default=30, gt=0)

    # --- Retention / maintenance (§6.5) ---------------------------------------------
    webhook_delivery_retention_days: int = Field(default=7, gt=0)
    #: 0 = keep status history forever.
    status_retention_days: int = Field(default=180, ge=0)
    queue_archive_after_days: int = Field(default=30, gt=0)
    maintenance_interval_seconds: int = Field(default=3600, gt=0)

    # --- Accounts (§18.1) -----------------------------------------------------------
    #: Operators can close sign-up and create accounts with `admin create-user`.
    signup_enabled: bool = True
    #: A console session ends after this long without use / after this long in total.
    session_idle_seconds: int = Field(default=43200, gt=0)
    session_max_seconds: int = Field(default=604800, gt=0)
    max_sessions_per_user: int = Field(default=10, gt=0)
    max_agents_per_user: int = Field(default=20, gt=0)
    #: Concurrent scrypt computations (each needs 32 MiB), B3.
    password_hash_concurrency: int = Field(default=4, ge=1, le=32)

    # --- Rate limiting (§7.3, §18.1.6) ----------------------------------------------
    rate_limit_signup_per_hour: int = Field(default=10, gt=0)
    rate_limit_login_per_hour: int = Field(default=30, gt=0)
    rate_limit_login_failures_per_hour: int = Field(default=10, gt=0)
    rate_limit_login_failures_per_email_per_hour: int = Field(default=100, gt=0)
    rate_limit_password_reentry_per_hour: int = Field(default=10, gt=0)
    rate_limit_password_reentry_per_user_per_hour: int = Field(default=30, gt=0)
    rate_limit_key_reveal_per_hour: int = Field(default=10, gt=0)
    rate_limit_general_read_per_user_per_minute: int = Field(default=600, gt=0)
    rate_limit_create_queue_per_hour: int = Field(default=20, gt=0)
    rate_limit_publish_per_minute: int = Field(default=30, gt=0)
    rate_limit_flag_per_minute: int = Field(default=20, gt=0)
    rate_limit_membership_per_minute: int = Field(default=20, gt=0)
    rate_limit_general_read_per_minute: int = Field(default=120, gt=0)
    rate_limit_auth_failures_per_minute: int = Field(default=30, gt=0)
    rate_limit_key_rotation_per_hour: int = Field(default=5, gt=0)
    rate_limit_max_buckets: int = Field(default=100_000, gt=0)

    # --- Logging --------------------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # --- Field normalisers ----------------------------------------------------------
    @field_validator(
        "trusted_proxy_cidrs",
        "webhook_secret_enc_key",
        "api_key_enc_key",
        "allowed_hosts",
        "task_types_allowed",
        "reserved_name_prefixes",
        mode="before",
    )
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Accept a comma-separated string (env var form) or a real list."""
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("api_key_pepper", mode="before")
    @classmethod
    def _blank_pepper_is_unset(cls, value: object) -> object:
        """`API_KEY_PEPPER=` (as in `.env.example`) means unset, not an empty pepper."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("schema_check", mode="before")
    @classmethod
    def _lower_schema_check(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("task_types_allowed")
    @classmethod
    def _valid_task_types(cls, value: list[str]) -> list[str]:
        if not value:
            msg = "TASK_TYPES_ALLOWED must contain at least one task type"
            raise ValueError(msg)
        for entry in value:
            if _TASK_TYPE_RE.fullmatch(entry) is None:
                msg = f"TASK_TYPES_ALLOWED entry {entry!r} must match ^[a-z0-9_]{{1,64}}$"
                raise ValueError(msg)
        return value

    @field_validator("reserved_name_prefixes")
    @classmethod
    def _casefold_prefixes(cls, value: list[str]) -> list[str]:
        return [item.casefold() for item in value]

    @field_validator("allowed_hosts")
    @classmethod
    def _lower_hosts(cls, value: list[str]) -> list[str]:
        if not value:
            msg = "ALLOWED_HOSTS must contain at least one entry (use * to allow any)"
            raise ValueError(msg)
        return [item.lower() for item in value]

    # --- Cross-field validation -----------------------------------------------------
    @model_validator(mode="after")
    def _validate_relationships(self) -> Self:
        """Keep the derived queue parameters inside the DB CHECK constraints (§2, CR-4)."""
        problems: list[str] = []
        if not (
            self.queue_min_interval_seconds
            <= self.default_check_interval_seconds
            <= self.queue_max_interval_seconds
        ):
            problems.append(
                "need QUEUE_MIN_INTERVAL_SECONDS <= DEFAULT_CHECK_INTERVAL_SECONDS "
                "<= QUEUE_MAX_INTERVAL_SECONDS"
            )
        if self.queue_min_lease_seconds > self.queue_max_lease_seconds:
            problems.append("need QUEUE_MIN_LEASE_SECONDS <= QUEUE_MAX_LEASE_SECONDS")
        if self.newcomer_max_misses > self.max_consecutive_misses:
            problems.append("need NEWCOMER_MAX_MISSES <= MAX_CONSECUTIVE_MISSES")
        if self.quarantine_base_seconds > self.quarantine_max_seconds:
            problems.append("need QUARANTINE_BASE_SECONDS <= QUARANTINE_MAX_SECONDS")
        if self.session_idle_seconds > self.session_max_seconds:
            problems.append("need SESSION_IDLE_SECONDS <= SESSION_MAX_SECONDS")
        problems.extend(self._trust_model_problems())
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @property
    def min_possible_lease_seconds(self) -> int:
        """The shortest lease any queue can get (`policy.effective_params` at the interval floor).

        Inline formula (not imported from `policy`, which imports this module); a unit test
        asserts the two agree. A lease is never longer than its interval.
        """
        interval = self.queue_min_interval_seconds
        clamped = max(
            self.queue_min_lease_seconds,
            min(self.queue_max_lease_seconds, interval // self.queue_lease_divisor),
        )
        return min(interval, clamped)

    def _trust_model_problems(self) -> list[str]:
        """Cross-field checks between the trust-model and rotation timings (DR-9, DR-10)."""
        problems: list[str] = []
        if self.verification_recheck_seconds < self.clock_skew_seconds:
            problems.append(
                "need VERIFICATION_RECHECK_SECONDS >= CLOCK_SKEW_SECONDS (a verification turn "
                "must start after any accepted future-dated observation, or the verifier's "
                "honest observation is rejected as not_newer)"
            )
        needed_window = (
            self.verification_recheck_seconds
            + self.rotation_tick_seconds
            + 2 * self.queue_max_lease_seconds
            + 2 * self.clock_skew_seconds
        )
        if self.corroboration_window_seconds < needed_window:
            problems.append(
                "need CORROBORATION_WINDOW_SECONDS >= VERIFICATION_RECHECK_SECONDS + "
                "ROTATION_TICK_SECONDS + 2*QUEUE_MAX_LEASE_SECONDS + 2*CLOCK_SKEW_SECONDS "
                f"(= {needed_window}); otherwise a verification turn can never corroborate "
                "the update it checks"
            )
        min_lease = self.min_possible_lease_seconds
        if self.rotation_tick_seconds >= min_lease:
            problems.append(
                f"need ROTATION_TICK_SECONDS < the shortest possible lease ({min_lease} s at "
                f"QUEUE_MIN_INTERVAL_SECONDS={self.queue_min_interval_seconds})"
            )
        if (
            self.max_observation_age_seconds
            < self.queue_max_lease_seconds + self.clock_skew_seconds
        ):
            problems.append(
                "need MAX_OBSERVATION_AGE_SECONDS >= QUEUE_MAX_LEASE_SECONDS + "
                "CLOCK_SKEW_SECONDS (an observation made at the start of a turn must still be "
                "accepted at its end)"
            )
        return problems

    def config_warnings(self) -> list[str]:
        """Non-fatal configuration smells (DR-10); empty for the defaults."""
        warnings: list[str] = []
        if self.queue_min_interval_seconds < self.clock_skew_seconds:
            warnings.append(
                "QUEUE_MIN_INTERVAL_SECONDS < CLOCK_SKEW_SECONDS: a regular turn can start "
                "before a fast-clocked publisher's observation time, so the next member's "
                "honest observation may be rejected as not_newer; keep clocks synced or lower "
                "CLOCK_SKEW_SECONDS"
            )
        if (
            self.corroboration_window_seconds
            < self.queue_max_interval_seconds + self.queue_max_lease_seconds
        ):
            warnings.append(
                "CORROBORATION_WINDOW_SECONDS is shorter than one check cycle: an unchanged "
                "value seen on consecutive regular turns cannot corroborate, so every publish "
                "triggers a verification turn (twice the retailer checks)"
            )
        min_lease = self.min_possible_lease_seconds
        if 4 * self.rotation_tick_seconds > min_lease:
            warnings.append(
                f"ROTATION_TICK_SECONDS is more than a quarter of the shortest lease "
                f"({min_lease} s): agents polling GET /v1/me learn of their turn up to one tick "
                "late and may miss short leases"
            )
        if not self.api_key_enc_key:
            warnings.append(
                "API_KEY_ENC_KEY is not set: API keys cannot be shown again on the Account page "
                "(keys are created without a reversible copy); set one or more Fernet keys to "
                "enable it"
            )
        if {"webhook_host_max_inflight", "webhook_host_rate_per_minute"} & self.model_fields_set:
            warnings.append(
                "WEBHOOK_HOST_MAX_INFLIGHT / WEBHOOK_HOST_RATE_PER_MINUTE are set but per-host "
                "webhook fairness is not implemented: they have no effect"
            )
        return warnings

    @model_validator(mode="after")
    def _prod_fail_fast(self) -> Self:
        """`ENV=prod` refuses to start with missing/weak secrets or wildcard hosts (§7.5)."""
        if self.env != "prod":
            return self
        problems: list[str] = []
        if self.api_key_pepper is None or len(self.api_key_pepper) < _MIN_PEPPER_LENGTH:
            problems.append(
                f"API_KEY_PEPPER must be set to at least {_MIN_PEPPER_LENGTH} characters"
            )
        if not self.webhook_secret_enc_key:
            problems.append("WEBHOOK_SECRET_ENC_KEY must be set (comma-separated Fernet keys)")
        else:
            for index, key in enumerate(self.webhook_secret_enc_key, start=1):
                try:
                    Fernet(key)
                except (ValueError, TypeError):
                    problems.append(
                        f"WEBHOOK_SECRET_ENC_KEY entry {index} is not a valid Fernet key"
                    )
        problems.extend(self._api_key_enc_key_problems())
        if "*" in self.allowed_hosts:
            problems.append("ALLOWED_HOSTS must not contain '*'")
        if problems:
            raise ValueError("ENV=prod configuration is unsafe: " + "; ".join(problems))
        return self

    def _api_key_enc_key_problems(self) -> list[str]:
        """`API_KEY_ENC_KEY` rules of `ENV=prod` (§18.1.11, S11): set, every entry a valid Fernet
        key, and no key shared with `WEBHOOK_SECRET_ENC_KEY` (the separation is the point)."""
        if not self.api_key_enc_key:
            return ["API_KEY_ENC_KEY must be set (comma-separated Fernet keys)"]
        problems: list[str] = []
        for index, key in enumerate(self.api_key_enc_key, start=1):
            try:
                Fernet(key)
            except (ValueError, TypeError):
                problems.append(f"API_KEY_ENC_KEY entry {index} is not a valid Fernet key")
        if set(self.api_key_enc_key) & set(self.webhook_secret_enc_key):
            problems.append(
                "API_KEY_ENC_KEY must not share a key with WEBHOOK_SECRET_ENC_KEY "
                "(an API key is a full account credential; use a separate Fernet key)"
            )
        return problems

    @property
    def api_docs_enabled(self) -> bool:
        """Whether `/docs` and `/redoc` are served (default: on in dev, off in prod)."""
        if self.enable_api_docs is not None:
            return self.enable_api_docs
        return self.env != "prod"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide `Settings` singleton (cached).

    Logs a single `config.dev_mode` WARNING when running with `ENV=dev` (§7.5) and one
    `config.warning` per entry of `Settings.config_warnings()` (DR-10).
    """
    settings = Settings()
    if settings.env == "dev":
        logger.warning(
            "config.dev_mode",
            extra={"detail": "ENV=dev: secrets and host checks are relaxed; set ENV=prod"},
        )
    for warning in settings.config_warnings():
        logger.warning("config.warning", extra={"detail": warning})
    return settings

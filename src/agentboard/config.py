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

import ipaddress
import logging
import re
from email.utils import parseaddr
from functools import lru_cache
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

logger = logging.getLogger("agentboard.config")

_TASK_TYPE_RE = re.compile(r"[a-z0-9_]{1,64}")
_MIN_PEPPER_LENGTH = 32

#: Comma-separated env vars. `NoDecode`: pydantic-settings would otherwise try to
#: JSON-decode a `list[str]` env var before validators run, which rejects the plain
#: comma-separated form (`10.0.0.0/8,192.168.1.0/24`) we actually want to accept.
type CsvList = Annotated[list[str], NoDecode]


def _is_origin(value: str) -> bool:
    """`scheme://host[:port]` with an http(s) scheme and no path, query or fragment."""
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return False
    del port
    return (
        parts.scheme in {"http", "https"}
        and bool(parts.hostname)
        and parts.path in {"", "/"}
        and not parts.query
        and not parts.fragment
        and "@" not in parts.netloc
    )


def _host_allowed(host: str, allowed: list[str]) -> bool:
    """`host` equals an `ALLOWED_HOSTS` entry (port ignored) or matches a `*.example.com` one."""
    for entry in allowed:
        name = entry.split(":")[0]
        if host == name or (name.startswith("*.") and host.endswith(name[1:])):
            return True
    return False


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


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
    #: Goal-met exit (DESIGN_ADDENDUM §19): a member whose goal a **corroborated** update meets
    #: leaves the queue inside the publish. `false` keeps every member in the queue.
    goal_met_auto_leave: bool = True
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
    #: Consensus (§18.3.3, §18.11.1): the share of seated validators that must agree (integer
    #: ceiling; any value <= 50 means "strict majority"), the cap `K` on seats per claim, the
    #: floor of agreeing validators (a lone validator never corroborates at 2) and how many
    #: re-verification attempts a `debated` (exactly half) claim gets.
    consensus_quorum_pct: int = Field(default=50, ge=1, le=100)
    consensus_max_validators: int = Field(default=10, ge=1, le=50)
    consensus_min_agree: int = Field(default=2, ge=1, le=10)
    consensus_max_reverifications: int = Field(default=1, ge=0, le=2)
    #: T-235 (DESIGN_ADDENDUM §20): ask the `k` validators that can decide a claim together, each
    #: with its own verification lease, instead of one per recheck. Gates only the creation of a
    #: batch; an open batch always finishes. `false` is the rollback to the serial flow.
    consensus_parallel_verification: bool = True
    #: T-235 WP-B (§20): seal each parallel validator's answer from every other account until its
    #: batch ends (or the round is decided, closed or disputed). `false` shows every row at once.
    consensus_seal_batches: bool = True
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

    # --- Email verification and reset (§18.10) -------------------------------------
    #: Master switch (T-192): off (the MVP default) leaves the whole email module dormant: no
    #: email routes, no verification gate (`email_verification_required` is forced false), no
    #: tokens or mail at sign-up, no mail worker, no mail / PUBLIC_BASE_URL prod refusals.
    email_features_enabled: bool = False
    #: E-2 gate: a key of an unverified account cannot add or change participation.
    email_verification_required: bool = True
    mail_backend: Literal["outbox", "smtp", "disabled"] = "outbox"
    mail_outbox_dir: str = "./mail-outbox"
    mail_from: str | None = None
    #: Origin only (`scheme://host[:port]`); links are built from it, never from request headers.
    public_base_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_ssl: bool = False
    #: Unset means `not SMTP_SSL`.
    smtp_starttls: bool | None = None
    smtp_timeout_seconds: int = Field(default=10, ge=1, le=60)
    email_verify_token_ttl_seconds: int = Field(default=172800, ge=600, le=1209600)
    password_reset_token_ttl_seconds: int = Field(default=3600, ge=300, le=86400)
    mail_queue_max: int = Field(default=1000, gt=0)
    #: Send attempts per message (bounded, T-184 SO-6); retries are re-queued, never slept on.
    mail_max_attempts: int = Field(default=3, ge=1, le=5)
    #: Global outbound cap per hour (S-4).
    mail_max_per_hour: int = Field(default=300, gt=0)
    #: Percent of `mail_max_per_hour` kept for reset and notice mail: verify mails (sign-up spam)
    #: can use the rest only (T-184 SL-5/SO-4).
    mail_recovery_reserve_percent: int = Field(default=25, ge=0, le=90)
    #: Outbox backend: oldest files beyond this count are deleted after each write (T-184 SO-5).
    mail_outbox_max_files: int = Field(default=1000, gt=0)

    # --- Long-poll wait (T-219 F1, `GET /v1/me/wait`, MCP `wait_for_change`) ----------
    #: Seconds between two snapshots of a waiting request (each snapshot uses a fresh session;
    #: no connection is held while sleeping).
    wait_poll_seconds: float = Field(default=2.0, gt=0)
    #: Upper bound of a wait's `timeout_seconds` (the default for a call is 50 s, decision D12).
    wait_max_seconds: int = Field(default=300, gt=0)
    #: Concurrent waits per USER; a wait beyond this answers `429 rate_limited`.
    wait_max_concurrent_per_user: int = Field(default=20, gt=0)
    #: Concurrent waits of ALL users in this process (T219-4: each poll costs queries per queue).
    wait_max_concurrent_total: int = Field(default=500, gt=0)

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
    rate_limit_verify_email_per_hour: int = Field(default=3, gt=0)
    rate_limit_password_reset_per_hour: int = Field(default=10, gt=0)
    rate_limit_password_reset_per_email_per_hour: int = Field(default=3, gt=0)
    rate_limit_email_token_per_hour: int = Field(default=30, gt=0)
    #: Per-/48 network bucket of the four open routes = this x the per-IP limit (§18.11.7).
    rate_limit_ipv6_net_factor: int = Field(default=8, ge=1, le=256)
    #: Per-/32 tier of the same routes = this x the /48 limit (§18.11.12).
    rate_limit_ipv6_net32_factor: int = Field(default=4, ge=1, le=256)
    #: Reset mails per account per day (worker side, §18.11.12 item 4).
    rate_limit_reset_mail_per_user_per_day: int = Field(default=6, ge=1, le=48)
    #: Global (all-IP) caps on the unauthenticated creators of rate-limit keys (T-184 CR-5/SL-6).
    rate_limit_login_global_per_hour: int = Field(default=10_000, gt=0)
    rate_limit_password_reset_global_per_hour: int = Field(default=2_000, gt=0)
    rate_limit_signup_global_per_hour: int = Field(default=2_000, gt=0)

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

    @field_validator(
        "mail_from",
        "public_base_url",
        "smtp_host",
        "smtp_username",
        "smtp_password",
        "smtp_starttls",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        """`SMTP_HOST=` (as in `.env.example`) means unset."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("mail_backend", mode="before")
    @classmethod
    def _lower_mail_backend(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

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
    def _email_features_off(self) -> Self:
        """With the email module off nothing can ever confirm an address, so the gate must not
        refuse anyone, whatever EMAIL_VERIFICATION_REQUIRED says."""
        if not self.email_features_enabled:
            self.email_verification_required = False
        return self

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
        problems.extend(self._mail_problems())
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

    @property
    def mail_reset_cap_per_hour(self) -> int:
        """Reset mails to verified accounts per hour: the reserve itself (never below 1)."""
        return max(1, self.mail_max_per_hour * self.mail_recovery_reserve_percent // 100)

    @property
    def mail_verify_cap_per_hour(self) -> int:
        """Verify mails per hour: the global cap minus the share kept for reset / notice mail
        (never below 1)."""
        reserved = self.mail_max_per_hour * self.mail_recovery_reserve_percent // 100
        return max(1, self.mail_max_per_hour - reserved)

    @property
    def effective_mail_from(self) -> str:
        """`MAIL_FROM`, or the dev fallback."""
        return self.mail_from or "AgentBoard <agentboard@localhost>"

    @property
    def effective_public_base_url(self) -> str:
        """`PUBLIC_BASE_URL` or the dev fallback `http://{HOST}:{PORT}` (wildcard hosts map to
        loopback). No trailing slash."""
        if self.public_base_url:
            return self.public_base_url.rstrip("/")
        host = {"0.0.0.0": "127.0.0.1", "::": "[::1]"}.get(self.host, self.host)  # noqa: S104
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        return f"http://{host}:{self.port}"

    @property
    def smtp_use_starttls(self) -> bool:
        """STARTTLS unless implicit TLS is on (S-9: `SMTP_SSL=true` alone works)."""
        if self.smtp_starttls is not None:
            return self.smtp_starttls
        return not self.smtp_ssl

    def _mail_problems(self) -> list[str]:
        """Mail settings checks that hold in every environment (§18.10.8)."""
        problems: list[str] = []
        if not self.email_features_enabled:
            return problems
        if self.mail_backend == "smtp" and not self.smtp_host:
            problems.append("MAIL_BACKEND=smtp requires SMTP_HOST")
        if (self.smtp_username is None) != (self.smtp_password is None):
            problems.append("SMTP_USERNAME and SMTP_PASSWORD must be set together")
        if self.smtp_ssl and self.smtp_starttls is True:
            problems.append("SMTP_SSL and SMTP_STARTTLS cannot both be true")
        if self.public_base_url is not None and not _is_origin(self.public_base_url):
            problems.append(
                "PUBLIC_BASE_URL must be an origin only (scheme://host[:port], no path)"
            )
        return problems

    def _mail_prod_problems(self) -> list[str]:
        """The `ENV=prod` mail refusals (§18.10.8)."""
        problems: list[str] = []
        if not self.email_features_enabled:
            return problems
        if self.mail_backend == "outbox":
            problems.append("MAIL_BACKEND=outbox is not allowed (use smtp)")
        if self.mail_backend == "disabled" and self.signup_enabled:
            problems.append("MAIL_BACKEND=disabled needs SIGNUP_ENABLED=false")
        if self.mail_backend != "disabled":
            address = parseaddr(self.mail_from or "")[1]
            if "@" not in address:
                problems.append("MAIL_FROM must be set to an email address")
        base = self.public_base_url
        if base is None:
            problems.append("PUBLIC_BASE_URL must be set (an https:// origin)")
        elif _is_origin(base):
            parts = urlsplit(base)
            if parts.scheme != "https":
                problems.append("PUBLIC_BASE_URL must be an https:// origin")
            if not _host_allowed((parts.hostname or "").lower(), self.allowed_hosts):
                problems.append("PUBLIC_BASE_URL's host must match an ALLOWED_HOSTS entry")
        if not self.email_verification_required and self.signup_enabled:
            problems.append("EMAIL_VERIFICATION_REQUIRED=false needs SIGNUP_ENABLED=false")
        if self.mail_backend == "smtp" and self.smtp_host:
            plain = not self.smtp_ssl and not self.smtp_use_starttls
            if plain and not _is_loopback(self.smtp_host):
                problems.append("SMTP without TLS is only allowed to a loopback SMTP_HOST")
        return problems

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
        if self.email_features_enabled and self.mail_backend == "outbox":
            warnings.append("Mail is written to MAIL_OUTBOX_DIR, not sent")
        if (
            self.email_features_enabled
            and self.mail_backend == "disabled"
            and self.signup_enabled
            and self.email_verification_required
        ):
            warnings.append(
                "MAIL_BACKEND=disabled with open sign-up and EMAIL_VERIFICATION_REQUIRED=true: "
                "new accounts cannot confirm their email; confirm them with `admin verify-user` "
                "or set EMAIL_VERIFICATION_REQUIRED=false"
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
        problems.extend(self._mail_prod_problems())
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

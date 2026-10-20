# ruff: noqa: PLR2004  # asserting literal default values is the point of these tests
"""Tests for `agentboard.config.Settings` (DESIGN_ADDENDUM §2, §7.5, §11; CR-4, CR-25, SEC-18).

`settings_factory` (conftest) builds `Settings` with production defaults, ignoring the
ambient environment and `.env`.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from agentboard.config import Settings, get_settings
from agentboard.policy import effective_params
from tests.mail_helpers import PROD_MAIL_SETTINGS

SettingsFactory = Callable[..., Settings]

PEPPER = "p" * 32


def _fernet_key() -> str:
    return Fernet.generate_key().decode()


class TestDefaults:
    def test_defaults_match_the_design_tables(self, settings_factory: SettingsFactory) -> None:
        s = settings_factory()
        assert s.env == "dev"
        assert (s.host, s.port) == ("127.0.0.1", 8000)
        # §1.10 rotation
        assert s.max_consecutive_misses == 3
        assert s.newcomer_max_misses == 1
        assert s.quarantine_base_seconds == 3600
        assert s.quarantine_max_seconds == 604800
        assert s.rejoin_cooldown_seconds == 900
        assert s.auto_leave_quarantine_level == 4  # DR-8 (T-117)
        assert s.max_active_memberships_per_user == 100
        assert s.rotation_tick_max_queues == 500
        assert s.background_backoff_max_seconds == 60  # T-132
        # §2 queue parameters
        assert s.default_check_interval_seconds == 900
        assert (s.queue_min_interval_seconds, s.queue_max_interval_seconds) == (300, 3600)
        assert s.queue_lease_divisor == 3
        assert (s.queue_min_lease_seconds, s.queue_max_lease_seconds) == (60, 600)
        assert s.max_open_queues_per_user == 100
        # §3.10 status trust
        assert s.clock_skew_seconds == 120
        assert s.max_observation_age_seconds == 86400
        assert s.corroboration_window_seconds == 7200
        assert s.corroboration_tolerance_pct == 2
        assert s.corroboration_scan_limit == 10
        assert s.verification_recheck_seconds == 10  # T-237: no longer tied to the skew
        assert s.status_freshness_intervals == 2
        assert s.latest_by_platform_max == 20
        assert (s.flag_dispute_min_flags, s.flag_dispute_fraction_pct) == (2, 25)
        assert s.flag_window_seconds == 86400
        # §6.7 webhooks / retention
        assert (s.max_webhooks_per_user, s.max_webhooks_per_host) == (20, 50)
        assert s.webhook_worker_concurrency == 16
        assert (s.webhook_host_max_inflight, s.webhook_host_rate_per_minute) == (2, 60)
        assert s.webhook_circuit_breaker_failures == 30
        assert s.webhook_delivery_retention_days == 7
        assert s.status_retention_days == 180
        assert s.queue_archive_after_days == 30
        assert s.maintenance_interval_seconds == 3600
        # §7 / §11
        assert s.task_types_allowed == ["price_watch"]
        assert s.reserved_name_prefixes == [
            "system",
            "agentboard",
            "admin",
            "operator",
            "moderator",
            "official",
            "verified",
        ]
        assert s.allowed_hosts == ["*"]
        assert (s.uvicorn_limit_concurrency, s.uvicorn_timeout_keep_alive) == (200, 5)
        assert s.rate_limit_auth_failures_per_minute == 30
        assert s.rate_limit_key_rotation_per_hour == 5
        assert s.rate_limit_max_buckets == 100_000
        assert s.log_level == "INFO"

    def test_auto_leave_level_is_configurable_and_zero_disables(
        self, settings_factory: SettingsFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert settings_factory(auto_leave_quarantine_level=0).auto_leave_quarantine_level == 0
        assert settings_factory(auto_leave_quarantine_level=2).auto_leave_quarantine_level == 2
        with pytest.raises(ValidationError):
            settings_factory(auto_leave_quarantine_level=-1)
        monkeypatch.setenv("AUTO_LEAVE_QUARANTINE_LEVEL", "6")
        assert Settings(_env_file=None).auto_leave_quarantine_level == 6

    def test_removed_knobs_are_gone(self, settings_factory: SettingsFactory) -> None:
        s = settings_factory()
        for removed in (
            "default_lease_seconds",
            "miss_decay_per_check",
            "webhook_tolerance_seconds",
        ):
            assert not hasattr(s, removed)

    def test_uvicorn_workers_fixed_at_one(self, settings_factory: SettingsFactory) -> None:
        with pytest.raises(ValidationError):
            settings_factory(uvicorn_workers=2)

    def test_api_docs_default_follows_env(self, settings_factory: SettingsFactory) -> None:
        assert settings_factory().api_docs_enabled is True
        prod = settings_factory(
            env="prod",
            api_key_pepper=PEPPER,
            webhook_secret_enc_key=_fernet_key(),
            api_key_enc_key=_fernet_key(),
            allowed_hosts="board.example.com",
            **PROD_MAIL_SETTINGS,
        )
        assert prod.api_docs_enabled is False
        assert prod.model_copy(update={"enable_api_docs": True}).api_docs_enabled is True
        assert settings_factory(enable_api_docs=False).api_docs_enabled is False


class TestLogLevel:
    def test_invalid_log_level_rejected(self, settings_factory: SettingsFactory) -> None:
        """CR-25: `LOG_LEVEL=bogus` is a config error, not a startup crash in `setLevel`."""
        with pytest.raises(ValidationError, match="log_level"):
            settings_factory(log_level="bogus")

    def test_log_level_is_case_insensitive(self, settings_factory: SettingsFactory) -> None:
        assert settings_factory(log_level="debug").log_level == "DEBUG"


class TestQueueParameterBounds:
    """CR-4: the DB CHECKs (`30..86400`, `10 <= lease <= interval`) always hold."""

    @pytest.mark.parametrize(
        "overrides",
        [
            {"queue_min_interval_seconds": 1000},  # min > default (900)
            {"queue_max_interval_seconds": 600},  # max < default
            {"default_check_interval_seconds": 100},  # default < min (300)
            {"queue_min_interval_seconds": 20},  # below the 30 s DB floor
            {"queue_max_interval_seconds": 90000},  # above the 86400 s DB ceiling
            {"queue_min_lease_seconds": 700},  # min lease > max lease (600)
            {"queue_min_lease_seconds": 5},  # below the 10 s DB floor
            {"queue_lease_divisor": 0},
            {"newcomer_max_misses": 4},  # > max_consecutive_misses (3)
            {"quarantine_base_seconds": 700000},  # > max (604800)
        ],
        ids=lambda o: ",".join(f"{k}={v}" for k, v in o.items()),
    )
    def test_interval_and_lease_bounds_validated(
        self, settings_factory: SettingsFactory, overrides: dict[str, int]
    ) -> None:
        with pytest.raises(ValidationError):
            settings_factory(**overrides)

    def test_consistent_custom_bounds_accepted(self, settings_factory: SettingsFactory) -> None:
        s = settings_factory(
            queue_min_interval_seconds=30,
            default_check_interval_seconds=60,
            queue_max_interval_seconds=86400,
            queue_min_lease_seconds=10,
            queue_max_lease_seconds=10,
        )
        assert s.queue_min_interval_seconds == 30

    def test_min_lease_above_min_interval_is_valid_and_capped_by_the_interval(
        self, settings_factory: SettingsFactory
    ) -> None:
        """DR-10: the old `MIN_LEASE <= QUEUE_MIN_INTERVAL` rule is gone; a lease never exceeds
        its interval (`effective_params` caps it), so the 400/600 case is fine."""
        s = settings_factory(queue_min_lease_seconds=400, queue_max_lease_seconds=600)
        assert effective_params([300], s) == (300, 300)
        assert effective_params([1200], s) == (1200, 400)

    def test_default_interval_must_lie_within_bounds_error_names_the_rule(
        self, settings_factory: SettingsFactory
    ) -> None:
        with pytest.raises(ValidationError, match="QUEUE_MIN_INTERVAL_SECONDS"):
            settings_factory(default_check_interval_seconds=100)


class TestTrustModelValidators:
    """DR-10 / DR-9: cross-field checks between rotation and trust-model timings."""

    # (overrides violating exactly one rule, exact message fragment)
    ERROR_CASES: ClassVar[list[tuple[dict[str, int], str]]] = [
        (
            {"corroboration_window_seconds": 1444},
            "need CORROBORATION_WINDOW_SECONDS >= VERIFICATION_RECHECK_SECONDS + "
            "ROTATION_TICK_SECONDS + 2*QUEUE_MAX_LEASE_SECONDS + 2*CLOCK_SKEW_SECONDS (= 1455); "
            "otherwise a verification turn can never corroborate the update it checks",
        ),
        (
            {"rotation_tick_seconds": 100},
            "need ROTATION_TICK_SECONDS < the shortest possible lease (100 s at "
            "QUEUE_MIN_INTERVAL_SECONDS=300)",
        ),
        (
            {"max_observation_age_seconds": 719},
            "need MAX_OBSERVATION_AGE_SECONDS >= QUEUE_MAX_LEASE_SECONDS + CLOCK_SKEW_SECONDS "
            "(an observation made at the start of a turn must still be accepted at its end)",
        ),
    ]

    @pytest.mark.parametrize(
        ("overrides", "message"), ERROR_CASES, ids=lambda v: v if isinstance(v, str) else ""
    )
    def test_each_rule_rejects_with_the_exact_message(
        self, settings_factory: SettingsFactory, overrides: dict[str, int], message: str
    ) -> None:
        with pytest.raises(ValidationError) as excinfo:
            settings_factory(**overrides)
        assert message in str(excinfo.value)

    def test_recheck_below_clock_skew_is_accepted(self, settings_factory: SettingsFactory) -> None:
        """T-237: E-1 is retired (the clamp makes R >= CLOCK_SKEW_SECONDS unnecessary)."""
        s = settings_factory(verification_recheck_seconds=1)
        assert s.verification_recheck_seconds == 1

    @pytest.mark.parametrize(
        "overrides",
        [
            {"verification_recheck_seconds": 1},  # T-237: below the skew, E-1 retired
            {"corroboration_window_seconds": 1455},  # exact bound at the defaults
            {"rotation_tick_seconds": 99},  # min lease 100
            {"max_observation_age_seconds": 720},  # 600 + 120
            {"max_observation_age_seconds": 720, "corroboration_window_seconds": 1455},
        ],
        ids=lambda o: ",".join(f"{k}={v}" for k, v in o.items()),
    )
    def test_boundary_values_pass(
        self, settings_factory: SettingsFactory, overrides: dict[str, int]
    ) -> None:
        settings_factory(**overrides)

    def test_several_violations_are_listed_in_one_error(
        self, settings_factory: SettingsFactory
    ) -> None:
        with pytest.raises(ValidationError) as excinfo:
            settings_factory(
                corroboration_window_seconds=1,
                rotation_tick_seconds=500,
                max_observation_age_seconds=1,
                quarantine_base_seconds=700000,
            )
        text = str(excinfo.value)
        assert text.count("; ") >= 3  # four problems, joined with "; "
        for fragment in (
            "CORROBORATION_WINDOW_SECONDS >=",
            "ROTATION_TICK_SECONDS < the shortest possible lease",
            "MAX_OBSERVATION_AGE_SECONDS >= QUEUE_MAX_LEASE_SECONDS",
            "QUARANTINE_BASE_SECONDS <= QUARANTINE_MAX_SECONDS",
        ):
            assert fragment in text

    @pytest.mark.parametrize("q_min", [30, 60, 300, 900, 3600])
    @pytest.mark.parametrize("divisor", [1, 3, 7])
    @pytest.mark.parametrize(
        ("min_lease", "max_lease"), [(10, 10), (10, 600), (60, 600), (400, 900)]
    )
    def test_min_possible_lease_matches_policy(
        self,
        settings_factory: SettingsFactory,
        q_min: int,
        divisor: int,
        min_lease: int,
        max_lease: int,
    ) -> None:
        s = settings_factory(
            queue_min_interval_seconds=q_min,
            default_check_interval_seconds=q_min,
            queue_max_interval_seconds=max(q_min, 3600),
            queue_lease_divisor=divisor,
            queue_min_lease_seconds=min_lease,
            queue_max_lease_seconds=max_lease,
            clock_skew_seconds=0,
            verification_recheck_seconds=30,
            corroboration_window_seconds=100000,
        )
        assert s.min_possible_lease_seconds == effective_params([q_min], s)[1]


class TestConfigWarnings:
    """DR-10: non-fatal warnings; silent with the defaults and the fast-demo settings."""

    FAST_DEMO: ClassVar[dict[str, int]] = {
        "queue_min_interval_seconds": 30,
        "default_check_interval_seconds": 30,
        "clock_skew_seconds": 30,
    }

    def test_no_warnings_with_the_defaults(self, settings_factory: SettingsFactory) -> None:
        assert (
            settings_factory(
                api_key_enc_key=_fernet_key(),
                mail_backend="disabled",
                email_verification_required=False,
            ).config_warnings()
            == []
        )

    def test_dev_without_api_key_enc_key_warns_once_that_keys_cannot_be_shown_again(
        self, settings_factory: SettingsFactory
    ) -> None:
        """§18.1.11: dev starts without `API_KEY_ENC_KEY` and says so (one warning)."""
        (warning,) = settings_factory(
            mail_backend="disabled", email_verification_required=False
        ).config_warnings()
        assert warning.startswith("API_KEY_ENC_KEY is not set")
        assert "cannot be shown again" in warning

    def test_fast_demo_settings_validate_silently_and_give_a_30s_lease(
        self, settings_factory: SettingsFactory
    ) -> None:
        s = settings_factory(
            api_key_enc_key=_fernet_key(),
            mail_backend="disabled",
            email_verification_required=False,
            **self.FAST_DEMO,
        )
        assert s.config_warnings() == []
        assert effective_params([30], s) == (30, 30)

    def test_interval_below_clock_skew_no_longer_warns(
        self, settings_factory: SettingsFactory
    ) -> None:
        """T-237: W-1 is retired. The server stores min(observed_at, receipt time), so a fast
        publisher no longer blocks the next turn and the warning would be false."""
        s = settings_factory(
            api_key_enc_key=_fernet_key(),
            mail_backend="disabled",
            email_verification_required=False,
            queue_min_interval_seconds=30,
            default_check_interval_seconds=30,
        )
        assert s.config_warnings() == []

    def test_w2_corroboration_window_shorter_than_a_check_cycle(
        self, settings_factory: SettingsFactory
    ) -> None:
        s = settings_factory(
            api_key_enc_key=_fernet_key(),
            mail_backend="disabled",
            email_verification_required=False,
            corroboration_window_seconds=3000,
        )
        (warning,) = s.config_warnings()
        assert warning.startswith("CORROBORATION_WINDOW_SECONDS is shorter than one check cycle")
        assert warning.endswith("(twice the retailer checks)")

    def test_w3_tick_more_than_a_quarter_of_the_shortest_lease(
        self, settings_factory: SettingsFactory
    ) -> None:
        s = settings_factory(
            api_key_enc_key=_fernet_key(),
            mail_backend="disabled",
            email_verification_required=False,
            rotation_tick_seconds=30,
        )
        (warning,) = s.config_warnings()
        assert warning.startswith(
            "ROTATION_TICK_SECONDS is more than a quarter of the shortest lease (100 s): "
        )

    @pytest.mark.parametrize(
        "overrides",
        [
            {"webhook_host_max_inflight": 2},  # explicitly set, even at the default value
            {"webhook_host_rate_per_minute": 60},
        ],
    )
    def test_w4_unused_webhook_host_knobs_when_set(
        self, settings_factory: SettingsFactory, overrides: dict[str, int]
    ) -> None:
        (warning,) = settings_factory(
            api_key_enc_key=_fernet_key(),
            mail_backend="disabled",
            email_verification_required=False,
            **overrides,
        ).config_warnings()
        assert warning == (
            "WEBHOOK_HOST_MAX_INFLIGHT / WEBHOOK_HOST_RATE_PER_MINUTE are set but per-host "
            "webhook fairness is not implemented: they have no effect"
        )

    def test_w4_triggers_via_the_environment(
        self, settings_factory: SettingsFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("WEBHOOK_HOST_MAX_INFLIGHT", "2")
        monkeypatch.setenv("API_KEY_ENC_KEY", _fernet_key())
        monkeypatch.setenv("MAIL_BACKEND", "disabled")
        monkeypatch.setenv("EMAIL_VERIFICATION_REQUIRED", "false")
        s = Settings(_env_file=None)
        assert len(s.config_warnings()) == 1

    def test_get_settings_logs_one_config_warning_per_warning(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        for name in Settings.model_fields:
            monkeypatch.delenv(name.upper(), raising=False)
        monkeypatch.setenv("ENV", "dev")
        monkeypatch.setenv("QUEUE_MIN_INTERVAL_SECONDS", "30")
        monkeypatch.setenv("DEFAULT_CHECK_INTERVAL_SECONDS", "30")
        monkeypatch.setenv("WEBHOOK_HOST_RATE_PER_MINUTE", "60")
        monkeypatch.setenv("API_KEY_ENC_KEY", _fernet_key())
        monkeypatch.setenv("MAIL_BACKEND", "disabled")
        monkeypatch.setenv("EMAIL_VERIFICATION_REQUIRED", "false")
        get_settings.cache_clear()
        try:
            with caplog.at_level(logging.WARNING, logger="agentboard.config"):
                get_settings()
            events = [r for r in caplog.records if r.getMessage() == "config.warning"]
            assert len(events) == 1  # W-4 only (API_KEY_ENC_KEY is set here; W-1 retired, T-237)
            assert all(r.levelno == logging.WARNING for r in events)
        finally:
            get_settings.cache_clear()


class TestProdFailFast:
    """SEC-18: `ENV=prod` refuses unsafe configuration."""

    def _prod(self, settings_factory: SettingsFactory, **overrides: object) -> Settings:
        base: dict[str, object] = {
            "env": "prod",
            "api_key_pepper": PEPPER,
            "webhook_secret_enc_key": _fernet_key(),
            "api_key_enc_key": _fernet_key(),
            "allowed_hosts": "board.example.com",
            **PROD_MAIL_SETTINGS,
        }
        base.update(overrides)
        return settings_factory(**base)

    def test_valid_prod_config_accepted(self, settings_factory: SettingsFactory) -> None:
        assert self._prod(settings_factory).env == "prod"

    def test_prod_requires_pepper_enc_key_and_allowed_hosts(
        self, settings_factory: SettingsFactory
    ) -> None:
        with pytest.raises(ValidationError, match="API_KEY_PEPPER"):
            self._prod(settings_factory, api_key_pepper=None)
        with pytest.raises(ValidationError, match="API_KEY_PEPPER"):
            self._prod(settings_factory, api_key_pepper="p" * 31)
        with pytest.raises(ValidationError, match="API_KEY_PEPPER"):
            self._prod(settings_factory, api_key_pepper="")
        with pytest.raises(ValidationError, match="WEBHOOK_SECRET_ENC_KEY must be set"):
            self._prod(settings_factory, webhook_secret_enc_key="")
        with pytest.raises(ValidationError, match="not a valid Fernet key"):
            self._prod(settings_factory, webhook_secret_enc_key="not-a-fernet-key")  # noqa: S106  # deliberately bad test value
        with pytest.raises(ValidationError, match="not a valid Fernet key"):
            self._prod(settings_factory, webhook_secret_enc_key=f"{_fernet_key()},garbage")
        with pytest.raises(ValidationError, match="ALLOWED_HOSTS"):
            self._prod(settings_factory, allowed_hosts="*")
        with pytest.raises(ValidationError, match="ALLOWED_HOSTS"):
            self._prod(settings_factory, allowed_hosts="board.example.com,*")

    def test_prod_requires_a_valid_api_key_enc_key(self, settings_factory: SettingsFactory) -> None:
        """§18.1.11: the viewable-key cipher is mandatory in prod, every entry must be a Fernet
        key, and the value never reaches the message."""
        with pytest.raises(ValidationError, match="API_KEY_ENC_KEY must be set"):
            self._prod(settings_factory, api_key_enc_key="")
        with pytest.raises(ValidationError, match="API_KEY_ENC_KEY entry 1 is not a valid Fernet"):
            self._prod(
                settings_factory, api_key_enc_key="TOPSECRET-not-a-fernet-key"
            )  # deliberately bad
        with pytest.raises(ValidationError) as excinfo:
            self._prod(settings_factory, api_key_enc_key=f"{_fernet_key()},TOPSECRET-garbage")
        assert "entry 2 is not a valid Fernet key" in str(excinfo.value)
        assert "TOPSECRET" not in str(excinfo.value)

    def test_prod_refuses_a_key_shared_with_the_webhook_secret_key(
        self, settings_factory: SettingsFactory
    ) -> None:
        """S11: an API key is a full account credential, a webhook secret only signs deliveries;
        the separation is enforced, not just documented."""
        shared = _fernet_key()
        with pytest.raises(ValidationError, match="must not share a key with WEBHOOK_SECRET"):
            self._prod(
                settings_factory,
                api_key_enc_key=f"{_fernet_key()},{shared}",
                webhook_secret_enc_key=f"{shared},{_fernet_key()}",
            )
        # distinct keys in both lists are fine, in any order
        assert self._prod(
            settings_factory,
            api_key_enc_key=f"{_fernet_key()},{_fernet_key()}",
        ).api_key_enc_key

    def test_prod_reports_every_problem_at_once(self, settings_factory: SettingsFactory) -> None:
        with pytest.raises(ValidationError) as excinfo:
            settings_factory(env="prod")
        message = str(excinfo.value)
        assert "API_KEY_PEPPER" in message
        assert "WEBHOOK_SECRET_ENC_KEY" in message
        assert "API_KEY_ENC_KEY" in message
        assert "ALLOWED_HOSTS" in message

    def test_dev_accepts_unset_secrets_and_wildcard_hosts(
        self, settings_factory: SettingsFactory
    ) -> None:
        s = settings_factory(env="dev")
        assert s.api_key_pepper is None
        assert s.webhook_secret_enc_key == []
        assert s.allowed_hosts == ["*"]

    def test_pepper_and_key_are_never_in_the_error_text(
        self, settings_factory: SettingsFactory
    ) -> None:
        with pytest.raises(ValidationError) as excinfo:
            self._prod(settings_factory, api_key_pepper="short-secret-pepper")
        assert "short-secret-pepper" not in str(excinfo.value).replace("input_value", "")


class TestMailConfig:
    """DESIGN_ADDENDUM §18.10.8: mail settings and the `ENV=prod` refusals."""

    def _prod(self, settings_factory: SettingsFactory, **overrides: object) -> Settings:
        base: dict[str, object] = {
            "env": "prod",
            "api_key_pepper": PEPPER,
            "webhook_secret_enc_key": _fernet_key(),
            "api_key_enc_key": _fernet_key(),
            "allowed_hosts": "board.example.com",
            **PROD_MAIL_SETTINGS,
        }
        base.update(overrides)
        return settings_factory(**base)

    @pytest.mark.parametrize(
        ("overrides", "needle"),
        [
            ({"mail_backend": "outbox"}, "MAIL_BACKEND=outbox is not allowed"),
            ({"mail_backend": "disabled"}, "MAIL_BACKEND=disabled needs SIGNUP_ENABLED=false"),
            ({"mail_from": None}, "MAIL_FROM must be set"),
            ({"mail_from": "no-at-sign"}, "MAIL_FROM must be set"),
            ({"public_base_url": None}, "PUBLIC_BASE_URL must be set"),
            ({"public_base_url": "http://board.example.com"}, "must be an https:// origin"),
            ({"public_base_url": "https://board.example.com/ui"}, "origin only"),
            ({"public_base_url": "https://other.example.com"}, "must match an ALLOWED_HOSTS"),
            ({"email_verification_required": False}, "EMAIL_VERIFICATION_REQUIRED=false"),
            ({"smtp_ssl": False, "smtp_starttls": False, "smtp_host": "smtp.example.com"}, "TLS"),
        ],
    )
    def test_prod_refuses(
        self,
        settings_factory: SettingsFactory,
        overrides: dict[str, object],
        needle: str,
    ) -> None:
        with pytest.raises(ValidationError, match=needle):
            self._prod(settings_factory, **overrides)

    def test_prod_accepts_the_valid_mail_config_and_a_local_plaintext_relay(
        self, settings_factory: SettingsFactory
    ) -> None:
        assert self._prod(settings_factory).mail_backend == "smtp"
        local = self._prod(
            settings_factory, smtp_host="127.0.0.1", smtp_ssl=False, smtp_starttls=False
        )
        assert local.smtp_use_starttls is False

    def test_prod_accepts_disabled_with_closed_signup(
        self, settings_factory: SettingsFactory
    ) -> None:
        s = self._prod(
            settings_factory,
            mail_backend="disabled",
            signup_enabled=False,
            mail_from=None,
            email_verification_required=False,
        )
        assert s.mail_backend == "disabled"

    def test_smtp_needs_a_host_username_needs_password_and_tls_modes_exclude_each_other(
        self, settings_factory: SettingsFactory
    ) -> None:
        on = {"email_features_enabled": True}
        with pytest.raises(ValidationError, match="requires SMTP_HOST"):
            settings_factory(mail_backend="smtp", **on)
        with pytest.raises(ValidationError, match="SMTP_USERNAME and SMTP_PASSWORD"):
            settings_factory(smtp_username="u", **on)
        with pytest.raises(ValidationError, match="SMTP_USERNAME and SMTP_PASSWORD"):
            settings_factory(smtp_password="p", **on)  # noqa: S106
        with pytest.raises(ValidationError, match="cannot both be true"):
            settings_factory(smtp_ssl=True, smtp_starttls=True, **on)

    def test_dev_fallback_base_url_maps_wildcard_hosts_to_loopback(
        self, settings_factory: SettingsFactory
    ) -> None:
        assert settings_factory(host="0.0.0.0", port=9000).effective_public_base_url == (  # noqa: S104
            "http://127.0.0.1:9000"
        )
        assert settings_factory(host="::").effective_public_base_url == "http://[::1]:8000"
        assert (
            settings_factory(host="127.0.0.1").effective_public_base_url == "http://127.0.0.1:8000"
        )
        explicit = settings_factory(public_base_url="https://board.example.com/")
        assert explicit.effective_public_base_url == "https://board.example.com"

    def test_blank_values_are_unset_and_starttls_defaults_from_ssl(
        self, settings_factory: SettingsFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for name in ("MAIL_FROM", "PUBLIC_BASE_URL", "SMTP_HOST", "SMTP_PASSWORD", "SMTP_STARTTLS"):
            monkeypatch.setenv(name, "")
        s = Settings(_env_file=None)
        assert (s.mail_from, s.public_base_url, s.smtp_host, s.smtp_starttls) == (
            None,
            None,
            None,
            None,
        )
        assert s.smtp_use_starttls is True
        assert settings_factory(smtp_ssl=True).smtp_use_starttls is False

    def test_dev_outbox_warns_that_mail_is_not_sent(
        self, settings_factory: SettingsFactory
    ) -> None:
        warnings = settings_factory(
            api_key_enc_key=_fernet_key(), email_features_enabled=True
        ).config_warnings()
        assert warnings == ["Mail is written to MAIL_OUTBOX_DIR, not sent"]
        assert settings_factory(api_key_enc_key=_fernet_key()).config_warnings() == []  # off

    def test_defaults_match_the_design(self, settings_factory: SettingsFactory) -> None:
        assert settings_factory().email_features_enabled is False  # the MVP default (T-192)
        assert settings_factory().email_verification_required is False  # forced off with it
        s = settings_factory(email_features_enabled=True)
        assert (s.email_verification_required, s.mail_backend) == (True, "outbox")
        assert (s.email_verify_token_ttl_seconds, s.password_reset_token_ttl_seconds) == (
            172800,
            3600,
        )
        assert (s.mail_queue_max, s.mail_max_attempts, s.mail_max_per_hour) == (1000, 3, 300)
        assert (
            s.rate_limit_verify_email_per_hour,
            s.rate_limit_password_reset_per_hour,
            s.rate_limit_password_reset_per_email_per_hour,
            s.rate_limit_email_token_per_hour,
        ) == (3, 10, 3, 30)
        assert (s.smtp_port, s.smtp_timeout_seconds) == (587, 10)


class TestListParsing:
    def test_enc_key_list_parsed(self, settings_factory: SettingsFactory) -> None:
        first, second = _fernet_key(), _fernet_key()
        s = settings_factory(webhook_secret_enc_key=f" {first} , {second} ,")
        assert s.webhook_secret_enc_key == [first, second]
        assert settings_factory(webhook_secret_enc_key=first).webhook_secret_enc_key == [first]
        assert settings_factory(webhook_secret_enc_key="").webhook_secret_enc_key == []

    def test_lists_parse_from_environment_variables(
        self, settings_factory: SettingsFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The plain comma-separated env form works (no JSON needed)."""
        first, second = _fernet_key(), _fernet_key()
        monkeypatch.setenv("WEBHOOK_SECRET_ENC_KEY", f"{first},{second}")
        monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "10.0.0.0/8, 192.168.1.0/24")
        monkeypatch.setenv("TASK_TYPES_ALLOWED", "price_watch,restock_watch")
        monkeypatch.setenv("ALLOWED_HOSTS", "A.example.com,b.example.com")
        monkeypatch.setenv("LOG_LEVEL", "warning")
        s = Settings(_env_file=None)
        assert s.webhook_secret_enc_key == [first, second]
        assert s.trusted_proxy_cidrs == ["10.0.0.0/8", "192.168.1.0/24"]
        assert s.task_types_allowed == ["price_watch", "restock_watch"]
        assert s.allowed_hosts == ["a.example.com", "b.example.com"]
        assert s.log_level == "WARNING"

    def test_blank_pepper_from_env_example_means_unset(
        self, settings_factory: SettingsFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("API_KEY_PEPPER", "")
        monkeypatch.setenv("WEBHOOK_SECRET_ENC_KEY", "")
        s = Settings(_env_file=None)
        assert s.api_key_pepper is None
        assert s.webhook_secret_enc_key == []

    @pytest.mark.parametrize("bad", ["Price_Watch", "price-watch", "", "a" * 65, "price watch"])
    def test_task_types_allowed_entries_validated(
        self, settings_factory: SettingsFactory, bad: str
    ) -> None:
        with pytest.raises(ValidationError):
            settings_factory(task_types_allowed=["price_watch", bad] if bad else [])

    def test_reserved_prefixes_are_casefolded(self, settings_factory: SettingsFactory) -> None:
        assert settings_factory(reserved_name_prefixes="System, ADMIN").reserved_name_prefixes == [
            "system",
            "admin",
        ]


class TestGetSettings:
    def test_dev_mode_warning_logged_once(
        self, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for name in Settings.model_fields:
            monkeypatch.delenv(name.upper(), raising=False)
        monkeypatch.setenv("ENV", "dev")
        get_settings.cache_clear()
        try:
            with caplog.at_level(logging.WARNING, logger="agentboard.config"):
                first = get_settings()
                second = get_settings()
            assert first is second
            events = [r for r in caplog.records if r.getMessage() == "config.dev_mode"]
            assert len(events) == 1
            assert events[0].levelno == logging.WARNING
        finally:
            get_settings.cache_clear()


class TestSchemaCheckSetting:
    """`SCHEMA_CHECK` (T-130): strict by default, warn/off are the documented escape hatches."""

    def test_default_is_strict(self, settings_factory: SettingsFactory) -> None:
        assert settings_factory().schema_check == "strict"

    @pytest.mark.parametrize("value", ["strict", "warn", "off"])
    def test_accepts_the_three_modes_case_insensitively(
        self, settings_factory: SettingsFactory, value: str
    ) -> None:
        assert settings_factory(schema_check=value).schema_check == value
        assert settings_factory(schema_check=f"  {value.upper()} ").schema_check == value

    def test_read_from_the_environment(
        self, settings_factory: SettingsFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SCHEMA_CHECK", "warn")
        assert Settings(_env_file=None).schema_check == "warn"

    @pytest.mark.parametrize("value", ["", "true", "lenient", "0"])
    def test_rejects_anything_else(self, settings_factory: SettingsFactory, value: str) -> None:
        with pytest.raises(ValueError, match="schema_check"):
            settings_factory(schema_check=value)

    def test_env_example_documents_it_and_the_remedy(self) -> None:
        text = (Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
        assert re.search(r"^SCHEMA_CHECK=strict$", text, re.M)
        assert "db-reset-dev" in text
        assert "warn" in text
        assert "off" in text


class TestEnvExample:
    """`.env.example` documents every variable (DESIGN_ADDENDUM §11) with the real defaults."""

    ENV_EXAMPLE = Path(__file__).resolve().parent.parent / ".env.example"

    def test_documents_every_setting_and_nothing_unknown(self) -> None:
        text = self.ENV_EXAMPLE.read_text(encoding="utf-8")
        documented = {
            match.group(1).lower() for match in re.finditer(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, re.M)
        }
        assert documented == set(Settings.model_fields)

    def test_example_values_equal_the_defaults(self, settings_factory: SettingsFactory) -> None:
        from_file = Settings(_env_file=self.ENV_EXAMPLE)
        assert from_file.model_dump() == settings_factory().model_dump()


class TestPilotProfile:
    """T-237: the 30 s test profile builds valid settings with its own 5 s verification recheck."""

    PILOT = Path(__file__).resolve().parent.parent / "examples/live_test/claude_code/pilot30.env"

    def _values(self) -> dict[str, str]:
        values: dict[str, str] = {}
        for raw in self.PILOT.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key.lower()] = value
        return values

    def test_pilot30_env_builds_valid_settings_without_warnings(
        self, settings_factory: SettingsFactory
    ) -> None:
        values = self._values()
        assert values["verification_recheck_seconds"] == "5"
        assert values["clock_skew_seconds"] == "30"
        s = settings_factory(**values)
        assert s.verification_recheck_seconds == 5
        assert all(
            "QUEUE_MIN_INTERVAL_SECONDS < CLOCK_SKEW_SECONDS" not in w for w in s.config_warnings()
        )

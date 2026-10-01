"""Webhook signing, verification and secret-at-rest tests (ARCHITECTURE §14.1/§14.2, S10).

Covers: a fixed known-answer vector (computed independently with
`openssl dgst -sha256 -hmac`), sign/verify roundtrip, replay-window enforcement,
malformed-header rejection, constant-time comparison, Fernet encrypt/decrypt roundtrip of
the stored secret, and redaction of secrets/credentials.
"""

from __future__ import annotations

import hmac
import re
from typing import Any

import pytest
from cryptography.fernet import Fernet

from agentboard.config import Settings
from agentboard.webhooks import signer
from agentboard.webhooks.sender import redact
from agentboard.webhooks.signer import (
    SIGNATURE_HEADER,
    SecretDecryptionError,
    SecretEncryptionNotConfigured,
    SignatureVerificationError,
    compute_signature,
    decrypt_secret,
    encrypt_secret,
    generate_secret,
    parse_signature_header,
    sign,
    verify,
    verify_or_raise,
)

# Known-answer vector. The digest below was produced independently of this code base:
#   printf '1700000000.{"event":"status.published","queue_id":"q1"}' \
#     | openssl dgst -sha256 -hmac 'whsec_known_answer_secret'
KAT_SECRET = "whsec_known_answer_secret"  # noqa: S105 - published test vector, not a secret
KAT_TIMESTAMP = 1700000000
KAT_BODY = b'{"event":"status.published","queue_id":"q1"}'
TOLERANCE = 300
MAX_ERROR_LENGTH = 200
KAT_DIGEST = "11a6e3fda8d3b081b5bfaabd2f7f4454ecd6b9a307945ed38f6adfea360b5a82"


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)


class TestKnownAnswer:
    def test_compute_signature_matches_openssl_vector(self) -> None:
        assert compute_signature(KAT_SECRET, KAT_TIMESTAMP, KAT_BODY) == KAT_DIGEST

    def test_header_format_is_t_comma_v1(self) -> None:
        header = sign(KAT_SECRET, KAT_BODY, timestamp=KAT_TIMESTAMP)
        assert header == f"t={KAT_TIMESTAMP},v1={KAT_DIGEST}"
        assert SIGNATURE_HEADER == "X-AgentBoard-Signature"

    def test_secret_may_be_bytes(self) -> None:
        assert compute_signature(KAT_SECRET.encode(), KAT_TIMESTAMP, KAT_BODY) == KAT_DIGEST

    def test_signed_message_is_timestamp_dot_body(self) -> None:
        # Changing either the timestamp or one body byte changes the MAC.
        assert compute_signature(KAT_SECRET, KAT_TIMESTAMP + 1, KAT_BODY) != KAT_DIGEST
        assert compute_signature(KAT_SECRET, KAT_TIMESTAMP, KAT_BODY + b" ") != KAT_DIGEST

    def test_default_timestamp_is_current_time(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("agentboard.webhooks.signer.time.time", lambda: 1234567890.9)
        assert sign(KAT_SECRET, KAT_BODY).startswith("t=1234567890,")


class TestVerify:
    def test_roundtrip(self) -> None:
        header = sign(KAT_SECRET, KAT_BODY, timestamp=KAT_TIMESTAMP)
        assert verify(KAT_SECRET, KAT_BODY, header, now=KAT_TIMESTAMP + 5)
        assert verify_or_raise(KAT_SECRET, KAT_BODY, header, now=KAT_TIMESTAMP) == KAT_TIMESTAMP

    def test_wrong_secret_rejected(self) -> None:
        header = sign(KAT_SECRET, KAT_BODY, timestamp=KAT_TIMESTAMP)
        assert not verify("whsec_other", KAT_BODY, header, now=KAT_TIMESTAMP)

    def test_tampered_body_rejected(self) -> None:
        header = sign(KAT_SECRET, KAT_BODY, timestamp=KAT_TIMESTAMP)
        assert not verify(KAT_SECRET, KAT_BODY + b"x", header, now=KAT_TIMESTAMP)

    def test_tampered_timestamp_rejected(self) -> None:
        _, _, tail = sign(KAT_SECRET, KAT_BODY, timestamp=KAT_TIMESTAMP).partition(",")
        assert not verify(KAT_SECRET, KAT_BODY, f"t={KAT_TIMESTAMP + 1},{tail}", now=KAT_TIMESTAMP)

    def test_replay_outside_tolerance_rejected_past_and_future(self) -> None:
        header = sign(KAT_SECRET, KAT_BODY, timestamp=KAT_TIMESTAMP)
        tolerance = 300
        # Boundary is inclusive...
        assert verify(
            KAT_SECRET, KAT_BODY, header, tolerance_seconds=tolerance, now=KAT_TIMESTAMP + 300
        )
        assert verify(
            KAT_SECRET, KAT_BODY, header, tolerance_seconds=tolerance, now=KAT_TIMESTAMP - 300
        )
        # ...one second past it is a replay (old) / clock-skew abuse (future).
        assert not verify(
            KAT_SECRET, KAT_BODY, header, tolerance_seconds=tolerance, now=KAT_TIMESTAMP + 301
        )
        assert not verify(
            KAT_SECRET, KAT_BODY, header, tolerance_seconds=tolerance, now=KAT_TIMESTAMP - 301
        )
        with pytest.raises(SignatureVerificationError) as info:
            verify_or_raise(KAT_SECRET, KAT_BODY, header, now=KAT_TIMESTAMP + 10_000)
        assert info.value.reason == "timestamp_outside_tolerance"

    def test_default_tolerance_is_300_seconds(self) -> None:
        assert signer.DEFAULT_TOLERANCE_SECONDS == TOLERANCE

    @pytest.mark.parametrize(
        "header",
        [
            "",
            "garbage",
            "t=1700000000",  # no v1
            f"v1={KAT_DIGEST}",  # no t
            f"t=abc,v1={KAT_DIGEST}",
            f"t=-5,v1={KAT_DIGEST}",
            f"t=1700000000,t=1700000001,v1={KAT_DIGEST}",  # duplicate t
            f"t=1700000000,v1{KAT_DIGEST}",  # missing '='
            "t=1700000000,v1=",
            f"t=1700000000,v1={KAT_DIGEST[:-1]}0",  # wrong digit
            f"t=1700000000,v0={KAT_DIGEST}",  # unknown scheme only
        ],
    )
    def test_malformed_or_wrong_headers_rejected(self, header: str) -> None:
        assert not verify(KAT_SECRET, KAT_BODY, header, now=KAT_TIMESTAMP)

    def test_multiple_v1_entries_allowed_for_secret_rotation(self) -> None:
        good = f"t={KAT_TIMESTAMP},v1={'0' * 64},v1={KAT_DIGEST}"
        assert verify(KAT_SECRET, KAT_BODY, good, now=KAT_TIMESTAMP)

    def test_non_ascii_signature_does_not_crash(self) -> None:
        assert not verify(KAT_SECRET, KAT_BODY, f"t={KAT_TIMESTAMP},v1=éé", now=KAT_TIMESTAMP)

    def test_parse_signature_header(self) -> None:
        assert parse_signature_header("t=5, v1=aa, v1=bb") == (5, ["aa", "bb"])

    def test_constant_time_compare_is_used(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[tuple[bytes, bytes]] = []
        real = hmac.compare_digest

        def spy(a: bytes, b: bytes) -> bool:
            calls.append((a, b))
            return bool(real(a, b))

        monkeypatch.setattr("agentboard.webhooks.signer.hmac.compare_digest", spy)
        header = sign(KAT_SECRET, KAT_BODY, timestamp=KAT_TIMESTAMP)
        assert verify(KAT_SECRET, KAT_BODY, header, now=KAT_TIMESTAMP)
        assert calls, "verify must use hmac.compare_digest"
        assert calls[0][1] == KAT_DIGEST.encode()

    def test_signature_checked_even_when_timestamp_stale(self) -> None:
        # A bad MAC is reported as a mismatch, not as "stale" (no timing/oracle split).
        header = f"t={KAT_TIMESTAMP},v1={'0' * 64}"
        with pytest.raises(SignatureVerificationError) as info:
            verify_or_raise(KAT_SECRET, KAT_BODY, header, now=KAT_TIMESTAMP + 10_000)
        assert info.value.reason == "signature_mismatch"


class TestSecrets:
    def test_generate_secret_is_high_entropy_and_unique(self) -> None:
        first, second = generate_secret(), generate_secret()
        assert first != second
        assert first.startswith("whsec_")
        # token_urlsafe(32) is 43 url-safe chars = 256 bits.
        assert len(first) >= len("whsec_") + 43
        assert re.fullmatch(r"whsec_[A-Za-z0-9_-]+", first)

    def test_fernet_roundtrip_and_ciphertext_hides_plaintext(self) -> None:
        settings = _settings(webhook_secret_enc_key=Fernet.generate_key().decode())
        secret = generate_secret()
        token = encrypt_secret(secret, settings)
        assert token != secret
        assert secret not in token
        assert decrypt_secret(token, settings) == secret
        # Fernet is randomised: same plaintext, different ciphertext each time.
        assert encrypt_secret(secret, settings) != token

    def test_decrypt_with_wrong_key_fails_typed(self) -> None:
        token = encrypt_secret(
            "whsec_x", _settings(webhook_secret_enc_key=Fernet.generate_key().decode())
        )
        other = _settings(webhook_secret_enc_key=Fernet.generate_key().decode())
        with pytest.raises(SecretDecryptionError):
            decrypt_secret(token, other)

    def test_decrypt_garbage_fails_typed(self) -> None:
        settings = _settings(webhook_secret_enc_key=Fernet.generate_key().decode())
        with pytest.raises(SecretDecryptionError):
            decrypt_secret("not-a-fernet-token", settings)
        with pytest.raises(SecretDecryptionError):
            decrypt_secret("é", settings)

    def test_missing_or_invalid_key_raises_not_configured(self) -> None:
        with pytest.raises(SecretEncryptionNotConfigured):
            encrypt_secret("x", _settings(webhook_secret_enc_key=[]))
        with pytest.raises(SecretEncryptionNotConfigured):
            encrypt_secret("x", _settings(webhook_secret_enc_key="too-short"))  # noqa: S106 - test value
        with pytest.raises(SecretEncryptionNotConfigured):
            decrypt_secret("x", _settings(webhook_secret_enc_key=""))

    def test_key_list_encrypts_with_first_and_decrypts_with_any(self) -> None:
        """MultiFernet (§7.5): new secrets use the first key; old secrets stay readable
        while their key remains in the list, and stop being readable once it is removed."""
        old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        old_only = _settings(webhook_secret_enc_key=[old_key])
        rotated = _settings(webhook_secret_enc_key=[new_key, old_key])
        new_only = _settings(webhook_secret_enc_key=[new_key])

        legacy_token = encrypt_secret("whsec_legacy", old_only)
        assert decrypt_secret(legacy_token, rotated) == "whsec_legacy"

        fresh_token = encrypt_secret("whsec_fresh", rotated)
        assert decrypt_secret(fresh_token, new_only) == "whsec_fresh"  # first key encrypted it
        with pytest.raises(SecretDecryptionError):
            decrypt_secret(fresh_token, old_only)
        with pytest.raises(SecretDecryptionError):
            decrypt_secret(legacy_token, new_only)  # old key dropped from the list

    def test_key_list_parses_from_a_comma_separated_string(self) -> None:
        first, second = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        settings = _settings(webhook_secret_enc_key=f"{first}, {second}")
        assert settings.webhook_secret_enc_key == [first, second]
        token = encrypt_secret("whsec_x", _settings(webhook_secret_enc_key=[second]))
        assert decrypt_secret(token, settings) == "whsec_x"

    def test_one_bad_key_in_the_list_is_not_configured(self) -> None:
        with pytest.raises(SecretEncryptionNotConfigured):
            encrypt_secret(
                "x", _settings(webhook_secret_enc_key=[Fernet.generate_key().decode(), "bad"])
            )

    def test_invalid_key_error_does_not_echo_key_material(self) -> None:
        bad_key = "definitely-not-a-fernet-key"
        with pytest.raises(SecretEncryptionNotConfigured) as info:
            encrypt_secret("x", _settings(webhook_secret_enc_key=bad_key))
        assert bad_key not in str(info.value)
        assert info.value.__cause__ is None

    def test_exceptions_expose_code_and_status_code(self) -> None:
        for exc_type in (
            SecretEncryptionNotConfigured,
            SecretDecryptionError,
            SignatureVerificationError,
        ):
            assert isinstance(exc_type.code, str)
            assert isinstance(exc_type.status_code, int)

    def test_signature_error_carries_its_reason(self) -> None:
        with pytest.raises(SignatureVerificationError) as info:
            parse_signature_header("garbage")
        assert info.value.reason == "malformed_header"
        assert info.value.details == {"reason": "malformed_header"}


class TestRedaction:
    def test_url_credentials_redacted(self) -> None:
        text = redact("connect to https://alice:hunter2@example.com/hook failed")
        assert "hunter2" not in text
        assert "alice" not in text
        assert "example.com/hook" in text

    def test_secret_signature_and_tokens_redacted(self) -> None:
        secret = generate_secret()
        header = sign(secret, b"{}", timestamp=KAT_TIMESTAMP)
        text = redact(f"secret={secret} sig={header} Authorization: Bearer abc.def-123")
        assert secret not in text
        assert header.split("v1=")[1] not in text
        assert "abc.def-123" not in text

    def test_query_string_tokens_redacted(self) -> None:
        text = redact("GET https://h.example/hook?token=s3cr3t&x=1&api_key=k3y")
        assert "s3cr3t" not in text
        assert "k3y" not in text
        assert "x=1" in text

    def test_api_key_redacted(self) -> None:
        text = redact("key ab_ABCDEFGH_" + "x" * 43)
        assert "x" * 43 not in text

    def test_output_is_length_bounded(self) -> None:
        assert len(redact("a" * 5000)) <= MAX_ERROR_LENGTH

"""Token generation round trip (plan P1.11, P1-T08 coverage follow-up). No mocks."""

from __future__ import annotations

import pytest

from agents_collective.security.tokens import SCHEMES, extract_prefix, generate_token, verify_token

_PEPPER = "p" * 32
_PREFIX_LENGTH = 8
_UNIQUENESS_SAMPLE = 1000


@pytest.mark.parametrize("scheme", sorted(SCHEMES))
def test_generated_token_round_trips_for_every_scheme(scheme: str) -> None:
    token = generate_token(scheme, pepper=_PEPPER)
    assert token.full_key.startswith(f"{scheme}_")
    assert len(token.key_prefix) == _PREFIX_LENGTH
    assert extract_prefix(token.full_key, scheme=scheme) == token.key_prefix
    assert verify_token(token.full_key, stored_hash=token.key_hash, pepper=_PEPPER) is True


def test_wrong_pepper_does_not_verify() -> None:
    token = generate_token("ac", pepper=_PEPPER)
    assert verify_token(token.full_key, stored_hash=token.key_hash, pepper="x" * 32) is False


def test_generated_tokens_are_unique() -> None:
    first = generate_token("ac")
    second = generate_token("ac")
    assert first.full_key != second.full_key
    assert first.key_hash != second.key_hash
    prefixes = {generate_token("ac").key_prefix for _ in range(_UNIQUENESS_SAMPLE)}
    assert len(prefixes) == _UNIQUENESS_SAMPLE


def test_unknown_scheme_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown token scheme"):
        generate_token("zz")

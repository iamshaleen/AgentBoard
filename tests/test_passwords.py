"""Password hashing (DESIGN_ADDENDUM §18.1.4, B3): the exact scrypt parameters (incl. the mandatory
`maxmem`), the concurrency bound, and the rule that **no database transaction is open while a
password is hashed** (SQLite's `BEGIN IMMEDIATE` would otherwise hold the write lock for the whole
computation). Also the email / password policy and the keyed email hash (S10)."""

from __future__ import annotations

import asyncio
import hashlib
import re
import sqlite3
import threading
import time
import unicodedata
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.config import get_settings
from agentboard.errors import InvalidEmail, WeakPassword
from agentboard.models import User
from agentboard.security import passwords
from agentboard.services import account_service
from tests.api_harness import build_app, make_client

PASSWORD = "correct horse battery staple"  # noqa: S105  # a test fixture value
_MIB = 1024 * 1024


@pytest.fixture(autouse=True)
def _fresh_semaphores() -> Any:
    passwords.reset_semaphores()
    yield
    passwords.reset_semaphores()
    get_settings.cache_clear()


# --------------------------------------------------------------------------------------
# parameters
# --------------------------------------------------------------------------------------


class TestScryptParameters:
    async def test_the_exact_parameters_hash_and_verify_succeed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """B3: n=2**15, r=8, p=1, dklen=32, maxmem=64 MiB, 16-byte random salt."""
        calls: list[dict[str, Any]] = []
        real = hashlib.scrypt

        def spy(password: bytes, **kwargs: Any) -> bytes:
            calls.append(kwargs)
            return real(password, **kwargs)

        monkeypatch.setattr(hashlib, "scrypt", spy)
        encoded = await passwords.hash_password(PASSWORD)
        assert await passwords.verify_password(PASSWORD, encoded) is True
        assert await passwords.verify_password(PASSWORD + "x", encoded) is False
        assert len(calls) == 3  # noqa: PLR2004  # one hash + two verifies
        for kwargs in calls:
            assert (kwargs["n"], kwargs["r"], kwargs["p"], kwargs["dklen"]) == (2**15, 8, 1, 32)
            assert kwargs["maxmem"] == 64 * _MIB  # mandatory: without it OpenSSL refuses n=2**15
            assert len(kwargs["salt"]) == 16  # noqa: PLR2004
        assert re.fullmatch(r"scrypt\$15\$8\$1\$[A-Za-z0-9+/=]{24}\$[A-Za-z0-9+/=]{44}", encoded)

    def test_without_maxmem_these_parameters_fail_so_it_is_not_optional(self) -> None:
        """The control that explains B3: never 'fix' the failure by lowering `n`."""
        with pytest.raises(ValueError, match="memory limit"):
            hashlib.scrypt(b"pw", salt=b"s" * 16, n=2**15, r=8, p=1, dklen=32)
        assert passwords.MAXMEM == 64 * _MIB
        assert (passwords.SCRYPT_N, passwords.SCRYPT_R, passwords.SCRYPT_P) == (2**15, 8, 1)

    async def test_two_hashes_of_one_password_differ_by_salt(self) -> None:
        first = await passwords.hash_password(PASSWORD)
        second = await passwords.hash_password(PASSWORD)
        assert first != second
        assert await passwords.verify_password(PASSWORD, first)
        assert await passwords.verify_password(PASSWORD, second)

    async def test_the_password_is_nfc_normalised_before_verifying(self) -> None:
        composed = "pässword-with-umlaut-12"
        decomposed = unicodedata.normalize("NFD", composed)
        assert composed != decomposed
        encoded = await passwords.hash_password(passwords.normalise_password(composed))
        assert await passwords.verify_password(decomposed, encoded) is True

    async def test_a_malformed_or_oversized_encoding_never_verifies(self) -> None:
        for encoded in (
            "",
            "plain-text",
            "scrypt$15$8$1$only-four",
            "bcrypt$15$8$1$AAAA$AAAA",
            "scrypt$x$8$1$AAAA$AAAA",
            "scrypt$15$8$1$***$AAAA",
            "scrypt$40$8$1$AAAA$AAAA",  # N = 2**40: refused before any allocation
            "scrypt$15$99$1$AAAA$AAAA",
        ):
            assert await passwords.verify_password(PASSWORD, encoded) is False, encoded

    async def test_higher_parameters_in_a_stored_hash_still_verify(self) -> None:
        """The encoding carries its parameters so they can be raised later without breaking old
        hashes: a hash made with n=2**14 (cheaper) verifies through the same function."""
        salt = b"0123456789abcdef"
        digest = hashlib.scrypt(PASSWORD.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
        import base64

        encoded = (
            f"scrypt$14$8$1${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"
        )
        assert await passwords.verify_password(PASSWORD, encoded) is True

    async def test_the_dummy_hash_is_a_real_hash_that_never_matches(self) -> None:
        assert passwords._parse(passwords.DUMMY_HASH) is not None
        parsed = passwords._parse(passwords.DUMMY_HASH)
        assert parsed is not None
        assert parsed[0] == passwords.SCRYPT_N  # same cost as a real verification
        assert await passwords.verify_password(PASSWORD, passwords.DUMMY_HASH) is False


# --------------------------------------------------------------------------------------
# the semaphore
# --------------------------------------------------------------------------------------


class TestConcurrencyBound:
    async def test_at_most_n_scrypt_computations_run_at_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PASSWORD_HASH_CONCURRENCY", "2")
        get_settings.cache_clear()
        passwords.reset_semaphores()
        lock = threading.Lock()
        running = 0
        peak = 0

        def slow(_password: bytes, _salt: bytes, **_kwargs: Any) -> bytes:
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(0.05)
            with lock:
                running -= 1
            return b"\x00" * 32

        monkeypatch.setattr(passwords, "_scrypt", slow)
        await asyncio.gather(*(passwords.hash_password(PASSWORD) for _ in range(10)))
        assert peak == 2  # noqa: PLR2004  # bounded by PASSWORD_HASH_CONCURRENCY, and reached

    async def test_the_default_bound_is_four(self) -> None:
        assert get_settings().password_hash_concurrency == 4  # noqa: PLR2004

    async def test_a_burst_does_not_starve_other_to_thread_users(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Hashing never takes more than N worker threads, so unrelated `to_thread` work still
        runs while a burst of hashes is queued behind the semaphore."""
        monkeypatch.setenv("PASSWORD_HASH_CONCURRENCY", "1")
        get_settings.cache_clear()
        passwords.reset_semaphores()

        def slow(_password: bytes, _salt: bytes, **_kwargs: Any) -> bytes:
            time.sleep(0.05)
            return b"\x00" * 32

        monkeypatch.setattr(passwords, "_scrypt", slow)
        burst = [asyncio.create_task(passwords.hash_password(PASSWORD)) for _ in range(6)]
        await asyncio.sleep(0)
        started = time.monotonic()
        assert await asyncio.to_thread(lambda: "other") == "other"
        assert time.monotonic() - started < 0.2  # noqa: PLR2004  # not queued behind 6 x 50 ms
        await asyncio.gather(*burst)


# --------------------------------------------------------------------------------------
# no transaction while hashing
# --------------------------------------------------------------------------------------


class TestNoTransactionWhileHashing:
    """B3: every service entry point ends its transaction before the scrypt computation."""

    async def _watch(self, monkeypatch: pytest.MonkeyPatch, session: AsyncSession) -> list[bool]:
        in_transaction: list[bool] = []
        real = passwords._scrypt

        def probe(password: bytes, salt: bytes, **kwargs: Any) -> bytes:
            in_transaction.append(session.in_transaction())
            return real(password, salt, **kwargs)

        monkeypatch.setattr(passwords, "_scrypt", probe)
        return in_transaction

    async def test_signup_login_key_reveal_and_password_change(
        self, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(get_settings(), "api_key_enc_key", [Fernet.generate_key().decode()])
        seen = await self._watch(monkeypatch, db_session)
        signup = await account_service.signup(
            db_session, email="b3@example.test", password=PASSWORD, create_api_key=False
        )
        login = await account_service.login(db_session, email="b3@example.test", password=PASSWORD)
        user_id = signup.user_id
        await account_service.create_or_rotate_key(db_session, user_id=user_id, password=PASSWORD)
        await account_service.reveal_key(db_session, user_id=user_id, password=PASSWORD)
        await account_service.change_password(
            db_session,
            user_id=user_id,
            session_id=None,
            current_password=PASSWORD,
            new_password=PASSWORD + "-new",
        )
        await account_service.set_password(db_session, user_id=user_id, password=PASSWORD + "-3")
        assert login.user_id == user_id
        assert len(seen) == 7  # noqa: PLR2004  # signup, login, key, reveal, change (2), set_password
        assert seen and not any(seen), "a scrypt computation ran inside an open transaction"

    async def test_unknown_email_login_costs_a_verification_without_a_transaction(
        self, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = await self._watch(monkeypatch, db_session)
        with pytest.raises(account_service.LoginFailed) as caught:
            await account_service.login(db_session, email="nobody@example.test", password=PASSWORD)
        assert caught.value.failure_reason == "unknown_email"
        assert seen == [False]  # the dummy hash was verified, outside any transaction

    async def test_the_session_routes_do_not_hold_the_sqlite_write_lock(
        self,
        tmp_path: Path,
        file_sessionmaker: async_sessionmaker[AsyncSession],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Through the real request path on a file database: while scrypt runs, another
        connection can take SQLite's write lock (so the request holds none)."""
        db_file = next(tmp_path.glob("*.db"))
        locked: list[bool] = []
        real = passwords._scrypt

        def probe(password: bytes, salt: bytes, **kwargs: Any) -> bytes:
            connection = sqlite3.connect(db_file, timeout=0, isolation_level=None)
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("ROLLBACK")
                locked.append(False)
            except sqlite3.OperationalError:
                locked.append(True)
            finally:
                connection.close()
            return real(password, salt, **kwargs)

        monkeypatch.setattr(passwords, "_scrypt", probe)
        app = build_app(file_sessionmaker)
        async with make_client(app) as client:
            signup = await client.post(
                "/v1/auth/signup", json={"email": "lock@example.test", "password": PASSWORD}
            )
            assert signup.status_code == 201  # noqa: PLR2004
            token = signup.json()["session"]["token"]
            bearer = {"Authorization": f"Bearer {token}"}
            login = await client.post(
                "/v1/auth/login", json={"email": "lock@example.test", "password": PASSWORD}
            )
            assert login.status_code == 200  # noqa: PLR2004
            created = await client.post(
                "/v1/account/key", json={"password": PASSWORD}, headers=bearer
            )
            assert created.status_code == 200  # noqa: PLR2004
            revealed = await client.post(
                "/v1/account/key/reveal", json={"password": PASSWORD}, headers=bearer
            )
            assert revealed.status_code in {200, 409}  # 409 when API_KEY_ENC_KEY is not set
            changed = await client.post(
                "/v1/account/password",
                json={"current_password": PASSWORD, "new_password": PASSWORD + "-2"},
                headers=bearer,
            )
            assert changed.status_code == 200  # noqa: PLR2004
        assert len(locked) >= 6  # noqa: PLR2004
        assert not any(locked), "the write lock was held while a password was being hashed"


# --------------------------------------------------------------------------------------
# policy helpers
# --------------------------------------------------------------------------------------


class TestEmailAndPasswordPolicy:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("  Alice@Example.COM ", "alice@example.com"),
            ("a.b+tag@sub.example.org", "a.b+tag@sub.example.org"),
            ("x@a-b.co", "x@a-b.co"),
        ],
    )
    def test_valid_addresses_are_trimmed_and_lowercased(self, raw: str, expected: str) -> None:
        assert passwords.normalise_email(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "plain",
            "a@b",
            "a@@b.co",
            "a b@example.com",
            "<a>@example.com",
            'a"b@example.com',
            "a@exa mple.com",
            "a@example.c",
            "a@example.123",
            "ünïcode@example.com".replace("ünïcode", "x") + "é",
            "a@" + "b" * 250 + ".com",
            "x" * 65 + "@example.com",
        ],
    )
    def test_invalid_addresses_are_refused(self, raw: str) -> None:
        with pytest.raises(InvalidEmail):
            passwords.normalise_email(raw)

    def test_password_length_bounds_count_code_points(self) -> None:
        assert passwords.validate_password("a" * 12) == "a" * 12
        assert passwords.validate_password("a" * 128) == "a" * 128
        with pytest.raises(WeakPassword) as short:
            passwords.validate_password("a" * 11)
        assert short.value.reason == "too_short"
        with pytest.raises(WeakPassword) as long:
            passwords.validate_password("a" * 129)
        assert long.value.reason == "too_long"
        # 12 emoji are 12 code points (more bytes): accepted
        assert passwords.validate_password("\U0001f600" * 12)

    def test_a_password_equal_to_the_email_is_refused_case_insensitively(self) -> None:
        with pytest.raises(WeakPassword) as caught:
            passwords.validate_password("Alice@Example.com", email="alice@example.COM")
        assert caught.value.reason == "equals_email"

    def test_the_password_is_nfc_normalised_by_the_policy(self) -> None:
        decomposed = unicodedata.normalize("NFD", "ääääääääääää")
        assert passwords.validate_password(decomposed) == unicodedata.normalize("NFC", decomposed)


class TestEmailHash:
    def test_it_is_a_16_hex_hmac_keyed_by_the_pepper(self) -> None:
        one = passwords.email_hash("a@example.test", pepper="p" * 40)
        assert re.fullmatch(r"[0-9a-f]{16}", one)
        assert one == passwords.email_hash("a@example.test", pepper="p" * 40)
        assert one != passwords.email_hash("a@example.test", pepper="q" * 40)  # keyed (S10)
        assert one != passwords.email_hash("b@example.test", pepper="p" * 40)
        assert one != hashlib.sha256(b"a@example.test").hexdigest()[:16]  # not a bare digest

    def test_the_hash_does_not_contain_the_address(self) -> None:
        assert "example" not in passwords.email_hash("a@example.test", pepper="p")


@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncGenerator[FastAPI, None]:
    yield build_app(db_sessionmaker)


async def test_the_users_table_stores_only_the_encoded_hash(
    app: FastAPI, db_session: AsyncSession
) -> None:
    async with make_client(app) as client:
        response = await client.post(
            "/v1/auth/signup", json={"email": "stored@example.test", "password": PASSWORD}
        )
    assert response.status_code == 201  # noqa: PLR2004
    user = await db_session.get(User, response.json()["user_id"])
    assert user is not None
    assert user.password_hash is not None
    assert user.password_hash.startswith("scrypt$15$8$1$")
    assert PASSWORD not in user.password_hash
    assert user.email == "stored@example.test"

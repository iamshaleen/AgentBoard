"""Reversible encryption of the account API key (DESIGN_ADDENDUM §18.1.11, user decision Q6).

The full key is stored twice: `users.key_hash` (peppered sha256 — the **only** thing
authentication reads) and `users.key_enc` = `MultiFernet(API_KEY_ENC_KEY).encrypt(full_key)`.
Decryption happens only in the reveal route (and the operator's `reencrypt-api-keys`);
authentication never decrypts. `API_KEY_ENC_KEY` is a dedicated comma-separated list of Fernet keys
(first encrypts, all decrypt — the same mechanics as `WEBHOOK_SECRET_ENC_KEY`), deliberately
separate from the webhook key (S11) and from the pepper.

Without a configured key (dev only; prod refuses to start) `KeyCipher.encrypt` returns `None`
and keys are created without a ciphertext: they work, but cannot be shown again.
"""

from __future__ import annotations

from collections.abc import Sequence

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from agentboard.config import Settings, get_settings

__all__ = ["KeyCipher", "Undecryptable", "get_key_cipher"]


class Undecryptable(Exception):
    """No configured Fernet key can decrypt this ciphertext (a key was removed, or the data is
    damaged). Carries no ciphertext or key material."""


class KeyCipher:
    """`MultiFernet` over the configured keys; `enabled` is `False` when none is configured."""

    def __init__(self, keys: Sequence[str]) -> None:
        self._multi: MultiFernet | None = (
            MultiFernet([Fernet(key) for key in keys]) if keys else None
        )

    @property
    def enabled(self) -> bool:
        return self._multi is not None

    def encrypt(self, full_key: str) -> str | None:
        """Ciphertext of `full_key` under the first key, or `None` when no key is configured."""
        if self._multi is None:
            return None
        return self._multi.encrypt(full_key.encode()).decode()

    def decrypt(self, token: str) -> str:
        """The plaintext key; raises `Undecryptable` when no configured key matches."""
        if self._multi is None:
            raise Undecryptable
        try:
            return self._multi.decrypt(token.encode()).decode()
        except (InvalidToken, ValueError) as exc:
            raise Undecryptable from exc

    def reencrypt(self, token: str) -> str:
        """`token` re-encrypted under the first key (`MultiFernet.rotate`); `Undecryptable` when
        no configured key can read it."""
        if self._multi is None:
            raise Undecryptable
        try:
            return self._multi.rotate(token.encode()).decode()
        except (InvalidToken, ValueError) as exc:
            raise Undecryptable from exc


def get_key_cipher(settings: Settings | None = None) -> KeyCipher:
    """The cipher for `settings` (default: the process settings). Cheap: built per call so a test
    or the CLI that changes the settings never sees a stale key list."""
    return KeyCipher((settings or get_settings()).api_key_enc_key)

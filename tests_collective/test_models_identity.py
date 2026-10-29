"""Identity table constraints and no-email-merge behavior."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from agents_collective.models import Identity, User


async def test_same_email_is_not_a_unique_identity(memory_engine: AsyncEngine) -> None:
    factory = async_sessionmaker(memory_engine)
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    async with factory.begin() as db:
        db.add_all(
            [
                User(id=first, email="same@example.test", display_name="One"),
                User(id=second, email="same@example.test", display_name="Two"),
            ]
        )
    async with factory() as db:
        assert await db.get(User, first) is not None
        assert await db.get(User, second) is not None


async def test_identity_issuer_subject_is_unique(memory_engine: AsyncEngine) -> None:
    factory = async_sessionmaker(memory_engine)
    subject, issuer = str(uuid.uuid4()), "https://project.supabase.co/auth/v1"
    async with factory.begin() as db:
        db.add_all(
            [
                User(id=str(uuid.uuid4())),
                User(id=str(uuid.uuid4())),
            ]
        )
    async with factory() as db:
        users = (await db.scalars(__import__("sqlalchemy").select(User))).all()
        left, right = users
    async with factory.begin() as db:
        db.add_all(
            [
                Identity(
                    id=str(uuid.uuid4()),
                    user_id=left.id,
                    issuer=issuer,
                    subject=subject,
                    provider="google",
                ),
                Identity(
                    id=str(uuid.uuid4()),
                    user_id=right.id,
                    issuer=issuer,
                    subject=subject,
                    provider="google",
                ),
            ]
        )
        with pytest.raises(IntegrityError):
            await db.flush()


async def test_identity_foreign_key_rejects_missing_user(memory_engine: AsyncEngine) -> None:
    factory = async_sessionmaker(memory_engine)
    async with factory.begin() as db:
        db.add(
            Identity(
                id=str(uuid.uuid4()),
                user_id=str(uuid.uuid4()),
                issuer="https://project.supabase.co/auth/v1",
                subject=str(uuid.uuid4()),
                provider="google",
            )
        )
        with pytest.raises(IntegrityError):
            await db.flush()

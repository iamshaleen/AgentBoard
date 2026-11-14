"""Recipient-scoped replay of committed delivery references."""

from __future__ import annotations

import hmac
import json
from base64 import urlsafe_b64encode
from dataclasses import dataclass

from a2a.utils.errors import InvalidParamsError, TaskNotFoundError
from cryptography.fernet import Fernet, InvalidToken
from google.protobuf.json_format import MessageToDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from agents_collective.auth.oauth_tokens import OAuthTokenStore
from agents_collective.db import utcnow
from agents_collective.models import A2ADeliveryEvent, A2ADeliveryHead, A2ATask
from agents_collective.services.authz import AgentActor
from agents_collective.services.messaging_service import _task_out, _visible_task
from agents_collective.services.workspace_service import _b64, _unb64

MAX_SEQUENCE = 2**63 - 1
CURSOR_LENGTH = 512
_REFERENCE_LENGTH = 100
_SEQUENCE_BYTES = 8
_CURSOR_SECONDS = 14 * 24 * 60 * 60


@dataclass(frozen=True)
class DeliveryScope:
    workspace: str
    recipient: str
    generation: str

    def sign(self, store: OAuthTokenStore, raw: bytes) -> bytes:
        binding = json.dumps([self.workspace, self.recipient], separators=(",", ":")).encode()
        secret = store.settings.token_pepper.get_secret_value().encode()
        return hmac.digest(secret, b"a2a-delivery-v1\0" + binding + b"\0" + raw, "sha256")

    def cursor(self, store: OAuthTokenStore, after: int) -> str:
        expiry = int(utcnow().timestamp()) + _CURSOR_SECONDS
        raw = json.dumps([self.generation, after, expiry], separators=(",", ":")).encode()
        return _b64(raw) + "." + _b64(self.sign(store, raw))

    def position(self, store: OAuthTokenStore, cursor: str) -> int | None:
        try:
            if len(cursor) > CURSOR_LENGTH:
                raise ValueError
            part, signature = cursor.split(".")
            raw = _unb64(part)
            if not hmac.compare_digest(_b64(self.sign(store, raw)), signature):
                raise ValueError
            generation, after, expiry = json.loads(raw)
            if type(after) is not int or not 0 <= after <= MAX_SEQUENCE or type(expiry) is not int:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            raise InvalidParamsError() from None
        if generation != self.generation or expiry <= int(utcnow().timestamp()):
            return None
        return after

    def _reference_cipher(self, store: OAuthTokenStore) -> Fernet:
        secret = store.settings.token_pepper.get_secret_value().encode()
        binding = json.dumps([self.workspace, self.recipient, self.generation]).encode()
        return Fernet(urlsafe_b64encode(hmac.digest(secret, b"a2a-ref-v1\0" + binding, "sha256")))

    def reference(self, store: OAuthTokenStore, sequence: int) -> str:
        return (
            self._reference_cipher(store)
            .encrypt(sequence.to_bytes(_SEQUENCE_BYTES, "big"))
            .decode()
        )

    def reference_sequence(self, store: OAuthTokenStore, reference: str) -> int:
        try:
            if len(reference) != _REFERENCE_LENGTH:
                raise ValueError
            raw = self._reference_cipher(store).decrypt(reference.encode("ascii"), ttl=300)
            sequence = int.from_bytes(raw, "big")
            if len(raw) != _SEQUENCE_BYTES or not 0 < sequence <= MAX_SEQUENCE:
                raise ValueError
        except (InvalidToken, ValueError):
            raise InvalidParamsError() from None
        return sequence


@dataclass(frozen=True)
class ReplayPage:
    cursor: str
    events: list[dict[str, object]]
    reset_required: bool = False
    progressed: bool = False

    def result(self) -> dict[str, object]:
        return {"cursor": self.cursor, "events": self.events, "resetRequired": self.reset_required}


async def read_page(
    db: AsyncSession,
    store: OAuthTokenStore,
    scope: DeliveryScope,
    cursor: str | None,
    limit: int,
) -> ReplayPage:
    key = (scope.workspace, scope.recipient)
    head = await db.get(A2ADeliveryHead, key)
    latest = head.sequence if head else 0
    if cursor is None:
        return ReplayPage(scope.cursor(store, latest), [])
    after = scope.position(store, cursor)
    if after is None or after > latest:
        return ReplayPage(scope.cursor(store, latest), [], reset_required=True)
    rows = (
        await db.scalars(
            select(A2ADeliveryEvent)
            .where(
                A2ADeliveryEvent.workspace_id == scope.workspace,
                A2ADeliveryEvent.recipient_agent_id == scope.recipient,
                A2ADeliveryEvent.sequence > after,
                A2ADeliveryEvent.sequence <= latest,
            )
            .order_by(A2ADeliveryEvent.sequence)
            .limit(limit)
        )
    ).all()
    expected = min(limit, latest - after)
    if len(rows) != expected or any(row.sequence != after + i for i, row in enumerate(rows, 1)):
        return ReplayPage(scope.cursor(store, latest), [], reset_required=True)
    events = [
        {"sequence": str(row.sequence), "kind": row.kind, "version": row.version}
        for row in rows
        if row.recipient_generation == scope.generation
    ]
    return ReplayPage(scope.cursor(store, after + len(rows)), events, progressed=bool(rows))


async def fetch_delivery(
    db: AsyncSession,
    store: OAuthTokenStore,
    scope: DeliveryScope,
    actor: AgentActor,
    sequence: int,
    *,
    listener_transport: bool = False,
) -> dict[str, object]:
    event = await db.get(A2ADeliveryEvent, (scope.workspace, scope.recipient, sequence))
    if (
        event is None
        or event.recipient_generation != scope.generation
        or event.kind not in {"submitted", "completed"}
    ):
        return {"available": False}
    recipient = await db.scalar(
        select(A2ATask.recipient_agent_id).where(A2ATask.id == event.task_id)
    )
    if recipient is None:
        return {"available": False}
    try:
        row = await _visible_task(
            db,
            store,
            actor,
            scope.workspace + "/" + recipient,
            event.task_id,
            listener_transport=listener_transport,
        )
    except TaskNotFoundError:
        return {"available": False}
    target = row.sender_agent_id if event.kind == "completed" else row.recipient_agent_id
    if row.state != event.kind or target != scope.recipient:
        return {"available": False}
    return {
        "available": True,
        "task": MessageToDict(_task_out(row, history_length=1, include_artifacts=False)),
    }

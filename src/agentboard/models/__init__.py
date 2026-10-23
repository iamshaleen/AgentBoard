"""SQLAlchemy 2.0 ORM models (ARCHITECTURE §4, amended by DESIGN_ADDENDUM §9).

Importing this package registers every model class on `Base.metadata`, which is what
`db.init_models()` / `Base.metadata.create_all` needs to see all tables. Import
`agentboard.models` (not just `agentboard.db`) before calling `create_all`.
"""

from __future__ import annotations

from agentboard.db import Base
from agentboard.models.agent import Agent
from agentboard.models.console_session import ConsoleSession
from agentboard.models.email_token import EmailToken
from agentboard.models.enums import (
    ConsensusDecidedBy,
    ConsensusState,
    ConsensusVote,
    FlagReason,
    GoalStatus,
    GoalType,
    IdentitySource,
    LeaseEndReason,
    LeftReason,
    RevealReason,
    Verification,
    WebhookDeliveryState,
    WebhookEventType,
    WorkerState,
    enum_type,
)
from agentboard.models.membership import Membership
from agentboard.models.queue import TaskQueue
from agentboard.models.queue_param_refresh import QueueParamRefresh
from agentboard.models.sealed_update import SealedUpdate
from agentboard.models.server_heartbeat import ROTATION_HEARTBEAT, ServerHeartbeat
from agentboard.models.status_flag import StatusFlag
from agentboard.models.status_update import StatusUpdate
from agentboard.models.status_validator import StatusValidator
from agentboard.models.user import User
from agentboard.models.verification_lease import VerificationLease
from agentboard.models.webhook_delivery import WebhookDelivery
from agentboard.models.webhook_subscription import WebhookSubscription

__all__ = [
    "LeftReason",
    "ROTATION_HEARTBEAT",
    "Agent",
    "Base",
    "ConsensusDecidedBy",
    "ConsensusState",
    "ConsensusVote",
    "ConsoleSession",
    "EmailToken",
    "FlagReason",
    "GoalStatus",
    "GoalType",
    "IdentitySource",
    "LeaseEndReason",
    "Membership",
    "QueueParamRefresh",
    "RevealReason",
    "SealedUpdate",
    "ServerHeartbeat",
    "StatusFlag",
    "StatusUpdate",
    "StatusValidator",
    "TaskQueue",
    "User",
    "Verification",
    "VerificationLease",
    "WebhookDelivery",
    "WebhookDeliveryState",
    "WebhookEventType",
    "WebhookSubscription",
    "WorkerState",
    "enum_type",
]

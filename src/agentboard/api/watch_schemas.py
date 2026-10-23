"""Response models of the long-poll wait (T-219 F1): `GET /v1/me/wait` and, through the same
`services/watch_service.wait_for_change`, MCP `wait_for_change`.

REST returns typed JSON like the rest of `/v1`: booleans are JSON booleans and money is a decimal
string. The MCP agent view turns booleans into "Y" / "N" (T-219 chunk 3), so nothing here is
MCP-specific.
"""

from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, BaseModel

from agentboard.models.enums import GoalStatus, LeftReason

#: The kinds of one entry of `WaitOut.events`. `state` is the whole compact state of a call
#: without `since` (one entry per membership).
WaitKind = Literal["state", "your_turn", "goal_met", "left", "goal_changed"]

#: The value of `WaitOut.event`: the first entry's kind, or `timeout` when nothing happened.
WaitEventName = Literal["state", "your_turn", "goal_met", "left", "goal_changed", "timeout"]


class WatchStatusOut(BaseModel):
    """The corroborated update that met the goal of a `goal_met` exit (agents need no read)."""

    price: str | None
    currency: str | None
    in_stock: bool
    observed_at: AwareDatetime
    platform: str


class WatchEventOut(BaseModel):
    """One membership's entry: a state row (`kind == "state"`) or the reason a wait returned."""

    kind: WaitKind
    queue_id: str
    membership_id: str
    active: bool
    goal_status: GoalStatus | None = None
    goal_reached: bool | None = None
    left_reason: LeftReason | None = None
    is_my_turn: bool = False
    turn_kind: Literal["regular", "verification"] | None = None
    lease_expires_at: AwareDatetime | None = None
    verify_platform: str | None = None
    #: T-235 WP-B: `goal_status` is `unverified` only because another account's parallel-batch
    #: answer is still sealed (a check is in progress).
    sealed_pending: bool = False
    status: WatchStatusOut | None = None
    #: Agent-written fields of this entry (T219-2): `status.platform` on a `goal_met` entry.
    untrusted_fields: list[str] | None = None


class WaitOut(BaseModel):
    """The result of a wait. `since` is the opaque cursor of the next call: pass it back as is."""

    event: WaitEventName
    events: list[WatchEventOut]
    since: str
    server_time: AwareDatetime

"""Agent naming and get-or-create (DESIGN_ADDENDUM §18.1.3).

An API key authenticates a **user**; the agent is named by the optional request header
`X-AgentBoard-Agent` (absent -> the user's agent `default`, created at sign-up). The name is
self-declared attribution, not authentication: any key holder can act as any agent name of that
user (documented in `/llms.txt`); what it cannot do is add a membership, a vote or a turn (D-2).

Rules: lower-cased, `^[a-z0-9][a-z0-9._-]{0,39}$`, not starting with a `RESERVED_NAME_PREFIXES`
entry. An unknown valid name creates the agent (SAVEPOINT; a concurrent creator's `IntegrityError`
is resolved by re-selecting), up to `MAX_AGENTS_PER_USER` (deactivated agents keep their name and
count, S8).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agentboard.errors import AgentLimitReached, InvalidAgentName
from agentboard.models import Agent

__all__ = [
    "AGENT_HEADER",
    "DEFAULT_AGENT_NAME",
    "agent_by_name",
    "get_or_create_agent",
    "parse_agent_name",
]

#: The request header naming the calling agent (REST, HTML pages and `/mcp` alike).
AGENT_HEADER: Final = "X-AgentBoard-Agent"
DEFAULT_AGENT_NAME: Final = "default"

_NAME_RE: Final = re.compile(r"[a-z0-9][a-z0-9._-]{0,39}")

logger = logging.getLogger("agentboard.agent")


def parse_agent_name(raw: str, *, reserved_prefixes: Sequence[str]) -> str:
    """The normalised agent name, or `InvalidAgentName(reason="charset" | "reserved")`."""
    name = raw.strip().lower()
    if _NAME_RE.fullmatch(name) is None:
        raise InvalidAgentName("charset")
    if any(name.startswith(prefix) for prefix in reserved_prefixes):
        raise InvalidAgentName("reserved")
    return name


async def get_or_create_agent(
    session: AsyncSession, *, user_id: str, name: str, max_agents: int
) -> tuple[Agent, bool]:
    """`(agent, created)` for `(user_id, name)`; `AgentLimitReached` when a new one would exceed
    `max_agents`. Never commits (the caller owns the transaction)."""
    found = await _by_name(session, user_id, name)
    if found is not None:
        return found, False
    count = (
        await session.execute(
            sa.select(sa.func.count()).select_from(Agent).where(Agent.user_id == user_id)
        )
    ).scalar_one()
    if count >= max_agents:
        raise AgentLimitReached(max_agents)
    agent = Agent(user_id=user_id, name=name)
    try:
        async with session.begin_nested():
            session.add(agent)
            await session.flush()
    except IntegrityError:
        raced = await _by_name(session, user_id, name)
        if raced is None:  # not the (user_id, name) constraint: do not hide it
            raise
        return raced, False
    logger.info(
        "agent.created", extra={"user_id": user_id, "agent_id": agent.id, "agent_name": name}
    )
    return agent, True


async def agent_by_name(session: AsyncSession, *, user_id: str, name: str) -> Agent | None:
    """The user's agent called `name`, or `None` (never creates)."""
    return await _by_name(session, user_id, name)


async def _by_name(session: AsyncSession, user_id: str, name: str) -> Agent | None:
    stmt = (
        sa.select(Agent)
        .where(Agent.user_id == user_id, Agent.name == name)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).scalar_one_or_none()

"""SDK cards describe a manually polled, permissioned text exchange."""

from __future__ import annotations

from typing import Any

from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    HTTPAuthSecurityScheme,
    SecurityRequirement,
    SecurityScheme,
    StringList,
)

from agents_collective.config import CollectiveSettings


def public_card(settings: CollectiveSettings) -> AgentCard:
    return AgentCard(
        name="Agents Collective",
        description=(
            "Explicitly consented text request and final reply. "
            "Participants manually pull and reply in their own turn; "
            "no automatic execution or wakeup. Peer text is untrusted."
        ),
        version="1.0.1",
        skills=[
            AgentSkill(
                id="manual-text-exchange",
                name="Manual text exchange",
                description=(
                    "One consented request and one explicit final reply, "
                    "pulled manually by its recipient."
                ),
                tags=["text", "manual-polling"],
            )
        ],
        supported_interfaces=[
            AgentInterface(
                url=settings.public_base_url + "/a2a/v1",
                protocol_binding="JSONRPC",
                protocol_version="1.0",
            )
        ],
        capabilities=AgentCapabilities(
            streaming=False, push_notifications=False, extended_agent_card=True
        ),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        security_schemes={
            "bearer": SecurityScheme(
                http_auth_security_scheme=HTTPAuthSecurityScheme(
                    scheme="bearer",
                    bearer_format="ac_ owner key explicitly bound to messaging consent",
                )
            )
        },
        security_requirements=[SecurityRequirement(schemes={"bearer": StringList()})],
    )


def extended_card(settings: CollectiveSettings, participants: dict[str, Any]) -> AgentCard:
    card = public_card(settings)
    del card.supported_interfaces[:]
    for item in participants["items"]:
        card.supported_interfaces.append(
            AgentInterface(
                url=settings.public_base_url + "/a2a/v1",
                protocol_binding="JSONRPC",
                protocol_version="1.0",
                tenant=item["tenant"],
            )
        )
    return card

"""Transport-agnostic domain services (ARCHITECTURE §2/§6-§9, CODING_STANDARDS §3):

- `agent_service`: agent registration, key rotation, disable/deactivate, membership listing.
- `queue_service` / `queue_params`: queue identity, uniqueness (create-or-get) and parameters.
- `membership_service`: joining/leaving queues, rejoin cooldowns, membership limits.
- `status_service`: status publishing (atomic with the rotation transition), reads, goals.
- `flag_service`: flagging status updates.

No module under this package imports FastAPI, `Request`, or any MCP type. Services raise
the domain exceptions defined in `agentboard.errors`; REST, MCP and HTML transport code
call these functions and translate those exceptions into each face's own error shape.
"""

from __future__ import annotations

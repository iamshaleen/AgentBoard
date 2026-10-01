"""Agent-optimised, read-only HTML UI + `/llms.txt` (ARCHITECTURE §15, FR-12).

`wiring.py` (WP-D) registers `agentboard.web:router` by this fixed import path.
"""

from __future__ import annotations

from agentboard.web.routes import router

__all__ = ["router"]

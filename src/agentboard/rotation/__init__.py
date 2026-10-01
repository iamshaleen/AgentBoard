"""Worker rotation: the state machine (DESIGN_ADDENDUM §1) and its background driver.

`state_machine.advance_rotation()` is the single idempotent driver (§1.5); it is safe to call
from a request handler (lazy) or from `tick.py`'s background loop, concurrently, on the same
queue — the `rotation_version` guard makes concurrent callers converge without double
assignment or double-counted misses (R3). Pure domain logic: no FastAPI/HTTP imports
(CODING_STANDARDS §3).
"""

from __future__ import annotations

from agentboard.rotation.state_machine import (
    advance_rotation,
    count_other_eligible,
    guarded_queue_update,
)

__all__ = ["advance_rotation", "count_other_eligible", "guarded_queue_update"]

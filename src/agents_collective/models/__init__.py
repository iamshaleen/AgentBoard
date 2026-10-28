"""ORM models. Importing this package registers every `ac_*` table on `Base.metadata`."""

from __future__ import annotations

from agents_collective.models.events import Audit

__all__ = ["Audit"]

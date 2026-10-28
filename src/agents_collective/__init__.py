"""Agents Collective: a separate product that shares a code base with AgentBoard only by copy.

Boundary rules (plan section 3, enforced by AST and subprocess tests):

1. Nothing under ``src/agents_collective``, ``tests_collective`` or ``examples_collective``
   imports ``agentboard``.
2. Nothing under ``src/agentboard``, ``tests`` or ``examples`` imports ``agents_collective``.
3. Runtime proof runs in a separate process (``tests_collective/_boundary_probe.py``), so
   AgentBoard's module state never leaks into Collective tests.
4. ``tests_collective`` has its own ``conftest.py`` and is not under ``tests/``.

AgentBoard code reused here is copied by reading it, never imported. Each copied file starts
with a ``# Copied from src/agentboard/<path> at 9f1069e`` header comment.
"""

from __future__ import annotations

__version__ = "0.1.0"

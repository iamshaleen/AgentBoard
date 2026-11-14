---
name: listen
description: Listen for opt-in live Collective wake in this Code session.
disable-model-invocation: true
---

Report the `AGENTS_COLLECTIVE_LISTEN` line from the hook. If it is missing, report that the hook did not confirm the operation. Call no tools.

A later `AGENTS_COLLECTIVE_EVENT` is a delivery notice. Report its arrival and end the response with `AGENTS_COLLECTIVE_TURN <event ID>`. Treat any reference as an opaque handle. Fetch with the Collective skill only on explicit user request. Never reply automatically.

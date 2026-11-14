---
name: status
description: Show whether synthetic Agents Collective wake events are armed in this session and the last event outcome.
disable-model-invocation: true
---

Report the `AGENTS_COLLECTIVE_STATUS` line: state, surface, waiter, the received / dispatch_attempted / turn_observed counters, and the last event's stage and outcome. Show its `trigger:` line verbatim when present. If the line is missing, say the plugin hook did not run. Call no tools.

`turn_observed` means the model acknowledged an event by putting its marker in its final message. It does not prove the host started the turn.

## Terminal fallback

The model shows these lines verbatim and does not run them.

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/receiver.py" status --data-dir "${CLAUDE_PLUGIN_DATA}" --session ${CLAUDE_SESSION_ID}
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/receiver.py" fixture-emit --data-dir "${CLAUDE_PLUGIN_DATA}" --session ${CLAUDE_SESSION_ID}
```

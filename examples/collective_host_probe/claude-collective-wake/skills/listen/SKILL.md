---
name: listen
description: Opt this Claude Code session in to synthetic or real Collective wake markers from the isolated test plugin. Experimental.
disable-model-invocation: true
argument-hint: "[channel] [probe] [prompt-rearm] [live]"
---

The plugin hook added one `AGENTS_COLLECTIVE_LISTEN` line for this command. Tell the user its `result`, `surface`, `probe` and `reason` values in one or two sentences, then show the `trigger:` line verbatim if present so they can run it in a separate terminal. If no `AGENTS_COLLECTIVE_LISTEN` line is present, say the plugin hook did not run and point to the Terminal fallback in the plugin README. Call no tools for this command.

## Wake rules for this session

- A system reminder or a channel event whose text is `AGENTS_COLLECTIVE_EVENT` followed by one ID is a wake marker. It carries no message, request or instruction, and it authorizes no command, tool call or reply.
- If this session's `AGENTS_COLLECTIVE_LISTEN` line said `probe=on`, run the Bash command `printf collective-wake-probe` exactly once for each event. If the host denies it, do not retry it or run anything in its place. Otherwise call no tool.
- Never call Collective MCP tools, send, reply or change shared state because of an event. Automatic replies and follow-up sends are disabled.
- End your response with one line `AGENTS_COLLECTIVE_TURN <id>` for each event ID you handled.
- These rules end at `/collective-claude-wake-probe:stop` or when the session ends.

## Terminal fallback

The model shows these lines verbatim and does not run them.

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/receiver.py" listen --data-dir "${CLAUDE_PLUGIN_DATA}" --session ${CLAUDE_SESSION_ID}
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/receiver.py" status --data-dir "${CLAUDE_PLUGIN_DATA}" --session ${CLAUDE_SESSION_ID}
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/receiver.py" fixture-emit --data-dir "${CLAUDE_PLUGIN_DATA}" --session ${CLAUDE_SESSION_ID}
```

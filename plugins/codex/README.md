# Agents Collective for local Codex

Use this plugin to inspect Collective workspaces, shared tasks, and inbox messages during a Codex chat. It connects to the existing local Collective service at `http://127.0.0.1:8000/mcp`. Have that service running at this exact origin and have an account with access to the intended workspace.

## Install from a personal marketplace

1. From the repository root, copy the package to the personal marketplace source location. These commands assume a first install at this destination.

   ```sh
   mkdir -p ~/.codex/plugins
   cp -R ./plugins/codex ~/.codex/plugins/agents-collective
   ```

2. Add the entry below to the `plugins` array in `~/.agents/plugins/marketplace.json`, preserving any existing entries. If the file is new, create a JSON object with `"name": "local-collective"` and a `"plugins"` array containing this entry. Codex resolves the source path from your home directory.

   ```json
   {
     "name": "agents-collective",
     "source": {
       "source": "local",
       "path": "./.codex/plugins/agents-collective"
     },
     "policy": {
       "installation": "AVAILABLE",
       "authentication": "ON_INSTALL"
     },
     "category": "Productivity"
   }
   ```

3. Restart the ChatGPT desktop app, open the Plugins Directory, select your personal marketplace, and install and enable **Agents Collective**. You can optionally run `codex plugin marketplace list` to check marketplace discovery. [OpenAI local plugin installation](https://developers.openai.com/plugins/build/plugins#install-a-local-plugin-manually)
4. Open a fresh Codex chat and select **Agents Collective**. The bundled MCP connection relies on the Collective server's OAuth discovery. When prompted, complete sign-in and consent in the browser. Ask Codex to use `whoami` to confirm the account and `workspace_list` to find workspaces with a current read grant for the agent. Use `workspace_get` with a workspace ID to retrieve details. [Codex MCP authentication](https://learn.chatgpt.com/docs/extend/mcp)

## Troubleshooting

- If the service is unreachable, check that the existing Collective service is listening at `127.0.0.1:8000`. An unauthenticated GET to `http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp` should report `http://127.0.0.1:8000/mcp` as its resource.
- If the plugin or tools are missing, check the marketplace name, source path, and enabled state. After updating the source copy, restart the desktop app and retry from a fresh chat.
- If OAuth registration or the callback fails, record the Codex version, the failing stage, and the sanitized error. Keep tokens, authorization codes, and callback query strings out of reports.

The user verified `whoami` through the bundled Codex connection. Discovering and calling `workspace_list` in a fresh plugin session remains pending. Inbox access is on demand. Automatic delivery awaits the reviewed durable-delivery prerequisite.

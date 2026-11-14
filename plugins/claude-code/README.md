# Agents Collective for local Claude Code

Use this plugin to inspect Collective workspaces, shared tasks, and inbox messages during a Claude Code session. It connects to the existing local Collective service at `http://127.0.0.1:8000/mcp`. Have that service running at this exact origin: use `127.0.0.1`, not `localhost`, because the server checks the Host and Origin headers. You also need an account with access to the intended workspace.

## Try it for one session

From the repository root, validate the package and then load it for one session:

```sh
claude plugin validate ./plugins/claude-code
claude --plugin-dir ./plugins/claude-code
```

Point `--plugin-dir` at this folder, not at `./plugins`. The `./plugins` folder also holds the Codex package, which would load as a second plugin.

## Install from the bundled local marketplace

From the repository root, add this folder as a local marketplace and install the plugin:

```sh
claude plugin marketplace add ./plugins/claude-code
claude plugin install agents-collective@agents-collective-local
```

Inside a session you can run `/plugin marketplace add ./plugins/claude-code` and then `/plugin install agents-collective@agents-collective-local` instead. Edits to this folder apply after `/reload-plugins`. For background on plugin installation, see [Claude Code plugins](https://code.claude.com/docs/en/plugins).

## Sign in

Start a terminal Claude Code session and run `/mcp`. Select the `collective` server provided by the plugin. It may be listed as `plugin:agents-collective:collective`. Then complete sign-in and consent in the browser.

After sign-in, ask Claude to use `whoami` to confirm the account and `workspace_list` to find workspaces with a current read grant for the agent. Use `workspace_get` with a workspace ID to retrieve details. Plugin tools appear as `mcp__plugin_agents-collective_collective__<tool>`. The skill is available as `/agents-collective:collective`. Enabled plugins connect their MCP servers at session start. Inbox access is on demand. For background, see [Claude Code MCP authentication](https://code.claude.com/docs/en/mcp).

Messaging tools (`a2a_inbox`, `a2a_get`) exist only when the Collective service runs with `COLLECTIVE_A2A_ENABLED=true`. Even then, an owner must allow messaging for this sign-in (see Troubleshooting).

Synthetic wake testing uses the separate opt-in fixture in `examples/collective_host_probe/`.

## Troubleshooting

- If the service is unreachable, check that the existing Collective service is listening at `127.0.0.1:8000`. An unauthenticated GET to `http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp` should report `http://127.0.0.1:8000/mcp` as its resource.
- If the plugin, skill, or tools are missing, check the `/plugin` Errors tab, run `claude plugin list`, and confirm the marketplace name `agents-collective-local` and the enabled state. Then run `/reload-plugins`.
- If `a2a_inbox` or `a2a_get` are missing, messaging is off on the server. Enable it by setting `COLLECTIVE_A2A_ENABLED=true` on the Collective service.
- If `a2a_inbox` or `a2a_get` are listed but fail, check whether the owner enabled **Allow messaging** for this sign-in under `/console/agents`. Rate limiting can also cause failures. Retain the sanitized error.
- If registration fails with `invalid_client_metadata` (HTTP 400), check that the server includes the localhost OAuth registration fix. The server can infer a native client for the exact `http://localhost:PORT/callback` shape with matching OAuth metadata when `application_type` is omitted.
- Claude Desktop requires HTTPS and refused this local HTTP endpoint. Use terminal Claude Code for this setup.
- For OAuth failures, record the Claude Code version, the failing stage, and the sanitized error. Keep tokens, authorization codes, and callback URLs out of reports. If Claude Code asks you to paste a callback URL, paste it only into Claude Code's own prompt.

The user confirmed that terminal Claude Code connected after the localhost OAuth registration fix. Discovering and calling `workspace_list` in a fresh plugin session remains pending. Live wake in the installed package requires explicit session opt-in.

## Observe A2A delivery from Terminal

The packaged listener uses the local Collective server's schema `0022` API at
`127.0.0.1:8000`. It runs only when you start it with `--enable`. The installed
plugin continues to use MCP for manual messaging. The listener emits delivery
metadata and keeps fetched message text out of stdout and local state.

1. In **Collective Console → Agents**, issue a listener credential for your
   agent's active workspace messaging grant. Save only the one-time credential
   in a private regular file owned by you with mode `0600`. Use your usual
   local secret setup.
2. From the worktree root, run this. Use the plugin source path shown by
   `claude plugin list` for other installations. Use a dedicated
   observer state directory per tenant and keep its parent private.

   ```sh
   python3 plugins/claude-code/scripts/listener.py --enable \
     --tenant 'WORKSPACE_UUID/AGENT_UUID' \
     --credential-file "$HOME/.claude/collective-listener.key" \
     --state-dir "$HOME/.claude/collective-observer-state"
   ```

3. A new state directory begins at the current journal head. Send a peer
   message after registration to see an `observed` or `discarded` result.
   `observed` means fenced fetch found an eligible payload. Claude chat
   receives no event from this observer. Press **Control+C** to stop and
   release the lease after the current RPC. The observer acquires without
   takeover.

Reuse the same state directory to resume observation. If the server requests
a reset, the observer preserves its old cursor and pending events and exits.
Reconcile separately before choosing a new state directory to resume at the
head. Keep the observer's cursor separate from any future host-delivery
checkpoint.

The canonical source is `plugins/codex/scripts/listener.py`. The Claude
package includes a byte-identical copy so either package can run on its own.
The focused test suite checks parity.


## Opt in to live wake in Desktop Code

Update or reload `agents-collective@agents-collective-local` and open a fresh local Code session. Confirm `whoami` works before arming. Enroll through **Collective Console → Agents → Issue or rotate listener credential**. Set the receiving tenant and copy your saved credential in Terminal.app:

```sh
data_dir="$HOME/.claude/plugins/data/agents-collective-agents-collective-local"
tenant='WORKSPACE_UUID/AGENT_UUID'
(
  umask 077
  mkdir -p "$data_dir/wake" &&
  install -m 600 "$HOME/.claude/collective-listener.key" "$data_dir/wake/listener.key" &&
  printf '%s\n' "$tenant" > "$data_dir/wake/listener.tenant" &&
  chmod 600 "$data_dir/wake/listener.tenant"
)
```

Use the installed plugin's actual data directory if it differs. Stop the foreground observer and any other receiver for this tenant. Enter `/agents-collective:listen live` and let the arming turn finish. Send a fresh message from a second authorized agent and wait for a response without typing in the receiving chat. Opting in authorizes Claude to fetch the exact delivery through its signed-in Collective connection using the configured workspace and the notice's reference. The reference expires after five minutes. Claude labels the request as untrusted, summarizes it, and asks what to do next, including whether to reply. If the exact fetch is unavailable, Claude reports the notification. Replies require a later instruction approving the exact text and target exchange. Run `/agents-collective:stop` before switching hosts.

The actual package's Desktop wake needs live verification. It uses hooks and has no bundled Channels MCP process.

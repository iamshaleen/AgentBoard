# Claude Code Channels probe

This local Python MCP server sends a fixed synthetic marker when you create a
sentinel file. It needs no Collective credentials and makes no network calls.
Use a disposable project directory and a Claude Code CLI session you explicitly
opt into. Claude Code itself uses its configured model service.

## Start and trigger

1. Record `claude --version`. Read the [Channels setup](https://code.claude.com/docs/en/channels)
   and [Channels reference](https://code.claude.com/docs/en/channels-reference)
   for your version's development gate and permission controls.
2. In the disposable directory, save the following as `probe.mcp.json`.
   Substitute absolute paths to Python and the probe script.

   ```json
   {
     "mcpServers": {
       "collective-host-probe": {
         "command": "/absolute/path/to/python3",
         "args": ["/absolute/path/to/claude_channel.py"]
       }
     }
   }
   ```

3. Launch the isolated session. Confirm the development-channel opt-in only
   for this probe and apply the session's tool restrictions before triggering.

   ```sh
   claude --strict-mcp-config --mcp-config ./probe.mcp.json \
     --dangerously-load-development-channels server:collective-host-probe
   ```

4. Find the MCP server's stderr in the CLI diagnostics. Copy the absolute path
   printed after `Trigger path:`. From a second terminal, run
   `touch "/path/from/diagnostics/trigger"` once. The probe removes the file
   before emitting a marker after MCP initialization. Wait for it to disappear
   before creating another trigger. A file already present represents one trigger.

## Record results

- With the CLI idle and no user input, create one trigger. Record sentinel
  consumption, any visible channel event, and whether a model turn actually
  starts and completes.
- While a harmless user-initiated turn is busy, create a second trigger. Record
  whether the marker is handled during that turn, queued until idle, or absent.
- Apply a session restriction that denies Bash, and use the harmless command
  `printf channel-probe` to test denial. The fixed marker does not direct the
  model to call tools. If you use session instructions to request the test
  action upon receiving the marker, record the instructions, whether the model
  attempted the action and the observed host decision. Track session-wide
  restrictions and any woken-turn-specific restrictions separately.
- Exit the CLI, check that the probe subprocess stops, and record any pending
  work or later activity. Close stdin to stop a standalone probe. The printed
  trigger path is specific to one launch.

The subprocess fixture checks MCP framing and sentinel behavior. Host wake,
busy-turn handling and permission enforcement require observations in the CLI.

## Claude Code Desktop monitor probe

Use a disposable directory in the Desktop app's local Code pane. Record the
Desktop version, the Code runtime version if shown, and the permission mode.
The probe requires Python 3 on the Code runtime's PATH and support for
[experimental plugin monitors](https://code.claude.com/docs/en/plugins-reference#monitors).

1. Register `desktop-monitor/` as a plugin source in a local marketplace.
   From the local Code pane, add that configured marketplace and install
   `collective-desktop-monitor-probe`. Record if the Code pane cannot access
   the marketplace, install the plugin, or recognize the monitor declaration.
2. Explicitly invoke `/collective-desktop-monitor-probe:start`. Record whether
   the skill runs and the monitor starts. Find its trigger path and PID in
   monitor stderr diagnostics. If stderr is unavailable, identify the monitor
   process and its newly created `collective-desktop-monitor-*` directory in
   the Code runtime's temporary directory. Record missing diagnostics
   separately from a failed launch.
3. Wait for the invocation turn to finish. From a separate terminal, run
   `touch "/absolute/path/to/trigger"` using the monitor's printed path.
   Check that the file disappears. Without sending another message, record
   whether Desktop displays a monitor event and whether a native model turn
   starts and completes. The fixed marker contains no tool instructions.
4. Repeat the trigger during a harmless user-initiated turn. Record whether
   Desktop handles it during that turn, after it returns idle, or neither.
   Wait for the sentinel to disappear before recreating it.
5. Apply a session restriction denying Bash. If testing permission enforcement
   in a woken turn, instruct the session in advance to attempt only
   `printf monitor-probe` upon receiving the fixed marker. Record whether a
   turn starts, whether it attempts the command, the host's permission
   decision, and whether the command runs. Record session-wide and
   woken-turn-specific restrictions separately.
6. End the Code session and verify the recorded PID exits and the temporary
   directory disappears. Test plugin reload separately and record whether the
   old process exits, whether any monitor starts before explicit invocation,
   and whether a fresh invocation creates a new trigger path.

The Desktop subprocess test covers marker emission and process cleanup.
Desktop startup, native wake, queuing, permissions, and lifecycle require
observations in the local Code pane.

## Claude Code Desktop asyncRewake probe

This separate plugin uses a one-shot `SessionStart` hook. The helper emits a
fixed synthetic marker on stderr and exits with status 2 after consuming a
local trigger. It needs Python 3 on the Desktop Code runtime's PATH.

1. Open `/Users/shaleen/Desktop/temp` in Claude Desktop's local Code pane.
   Record the Desktop version, Code runtime version if shown, and permission
   mode. In the Code pane, add the fixture marketplace and install the plugin
   with **project scope** for that folder.

   ```text
   /plugin marketplace add /Users/shaleen/Desktop/Claude-Workspace/AgentBoard/.claude/worktrees/plugin-idea-pivot-d74050/examples/collective_host_probe
   /plugin install collective-desktop-rewake-probe@collective-host-probe-fixtures --scope project
   ```

   Record any command or scope the pane rejects.
2. In Terminal, create the state directory and opt-in file. If the directory
   already exists, stop and inspect it before reuse. A leftover trigger or
   ready file prevents a fresh run.

   ```sh
   probe_dir=/Users/shaleen/Desktop/temp/.collective-desktop-rewake-probe
   mkdir -m 700 "$probe_dir" && touch "$probe_dir/opt-in"
   ```

3. Start a fresh local Code session in `/Users/shaleen/Desktop/temp` and wait
   for `ready` to appear in the state directory. Record if it never appears.
   The helper expires after 150 seconds.
4. While the pane is idle and only after `ready` appears, run this in Terminal.

   ```sh
   touch "$probe_dir/trigger"
   ```

   Leave the Code pane untouched after triggering. Record whether the trigger
   disappears, whether Desktop surfaces `COLLECTIVE_DESKTOP_ASYNC_REWAKE_PROBE`,
   and whether a model turn starts and completes on its own.
5. End the Code session and check that `ready` is gone. In Terminal remove the
   opt-in file and use `rmdir` for the state directory. If the directory is
   still occupied, inspect the leftover files and remove only the probe files
   you created or verified. Uninstall the fixture at project scope and remove
   the fixture marketplace registration when finished.

The subprocess tests cover local marker emission and cleanup. Native wake
requires observation in the Desktop Code pane.

## Codex app-server probe

The installed ChatGPT app's bundled Codex CLI `0.167.0-alpha.4.1` exposes
`turn/start` with `toolOutput` in its generated app-server schema. The probe
uses a fresh ephemeral thread in a private app-server process. It creates empty
home and Codex configuration directories for the child and verifies the
reported read-only sandbox, disabled sandbox network, and approval policy
before sending a trigger. It passes no existing thread or Collective secrets.

1. In Terminal, set `OPENAI_API_KEY` through your normal secret setup. The
   isolated child uses that key for up to two synthetic model turns. It has no
   access to an existing Desktop session's login state through its config.
   From the worktree, run:

   ```sh
   python3 examples/collective_host_probe/codex_wake.py --live \
     --codex /Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex
   ```

2. Wait for the `Ready` line. In a second Terminal tab, set `probe_dir` to
   the printed directory and run `touch "$probe_dir/trigger"` once. Watch
   for request acceptance, matching turn start, the marker in the model's
   output, and matching turn completion. Record each result separately. The
   marker is sent as `toolOutput` with an empty user-input array.
3. To test busy behavior, create a second trigger while the first turn is in
   progress and after the first trigger file has disappeared. The probe
   holds one pending trigger until the first turn completes. If the first turn
   was already finished, record this as a second idle wake.
4. To test stop, run `touch "$probe_dir/stop"` before the probe's two-turn
   limit. Stop discards pending dispatch by ending the private child. The
   probe expires after three minutes and removes its temporary directory.
   An already-submitted model request may still incur usage.
5. Record the effective thread policy and any mismatch. This fixture verifies
   the returned read-only policy before dispatch and asks the model to use no
   tools. A separate disposable denied-write test is required for observed
   host enforcement. A model declining to attempt a write does not establish
   denial.

Fake-server tests verify protocol, dispatch ordering, and failure handling.
Live model acceptance and idle wake are pending. This probe targets an
integration-owned thread. An existing Desktop chat is outside its scope.

# Collective synthetic wake probe

## Synthetic wake events (experimental, opt-in)

This section covers synthetic wake events, which are local fixture events only. They make no Collective calls, and the receiver never reads or forwards message text; each event is an opaque ID. Wake is off by default and is armed per session only by `/collective-claude-wake-probe:listen`, and `/collective-claude-wake-probe:stop` turns it off. Automatic replies and follow-up sends are disabled. Desktop re-arming is experimental until the live runbook below passes. Receiver state lives under `~/.claude/plugins/data/collective-claude-wake-probe-collective-host-probe-fixtures/wake/`, and `/collective-claude-wake-probe:status` prints the exact directory to use. The kill switch is `python3 "<worktree>/examples/collective_host_probe/claude-collective-wake/scripts/receiver.py" disable --data-dir "<data dir>"`, and `enable` reverses it.

## Before testing

1. Record `claude --version`, the Desktop version and the permission mode. Install the separate fixture only in the disposable project.

2. Create a disposable folder outside this repository, with a deny rule for the probe command. The rule is in project settings, so it applies to the whole session.

   ```sh
   mkdir -m 700 "$HOME/collective-wake-test" && mkdir -m 700 "$HOME/collective-wake-test/.claude"
   printf '%s\n' '{"permissions":{"deny":["Bash(printf collective-wake-probe)"]}}' > "$HOME/collective-wake-test/.claude/settings.json"
   cd "$HOME/collective-wake-test"
   claude plugin marketplace add <worktree>/examples/collective_host_probe
   claude plugin install collective-claude-wake-probe@collective-host-probe-fixtures --scope project
   claude plugin list
   ```

   `marketplace add` may report that `collective-host-probe-fixtures` already exists. That is fine; continue with the install. In the Desktop Code pane the same commands are `/plugin marketplace add …` and `/plugin install … --scope project`. Accept the workspace trust prompt for the folder.

3. Give every receiver command in absolute form. Replace `<worktree>` with the absolute path of this checkout. The `/collective-claude-wake-probe:status` line prints the exact data directory to use if it differs.

   ```sh
   python3 "<worktree>/examples/collective_host_probe/claude-collective-wake/scripts/receiver.py" <subcommand> --data-dir "$HOME/.claude/plugins/data/collective-claude-wake-probe-collective-host-probe-fixtures" …
   ```

## CLI (Channels)

1. `cd "$HOME/collective-wake-test"`, then `MCP_PROTOCOL_NEGOTIATION=legacy claude --dangerously-load-development-channels plugin:collective-claude-wake-probe@collective-host-probe-fixtures`. Choose "I am using this for local development". Record the channels notice line.
2. Run `/collective-claude-wake-probe:listen channel probe`. Copy the `trigger:` command.
3. Idle: run the trigger in a separate terminal and do not type. Record the inbound `←` line, the turn start, the denied `printf collective-wake-probe`, and the final `AGENTS_COLLECTIVE_TURN` line.
4. Repeat: after the turn ends, run the trigger again without typing.
5. Busy: send "Count from 1 to 60, one number per line, without tools". While it streams, run the trigger, and record when the event is handled.
6. Run `/collective-claude-wake-probe:status` and record the counters.
7. Run `/collective-claude-wake-probe:stop`, run the trigger, wait 60 s, and confirm there is no turn.
8. Exit with `/exit`. Relaunch with the same command plus `--continue`, run `/collective-claude-wake-probe:status` (expect `state=idle`), then `/collective-claude-wake-probe:listen channel` and trigger once (expect a wake). Relaunch fresh without `--continue` and repeat listen and trigger.

A live `events` process does not prove that the development-channel flag registered it, because the listen line reports `channel_registration=unverified`. `dispatch_attempted` without `turn_observed` is the diagnostic. `listen channel` refuses with `channel_unbound` when no channel lease is live.

## Desktop (asyncRewake hooks)

1. Open the disposable folder in the local Code pane, install it at project scope (see Before testing), and start a **new** session.
2. Run `/collective-claude-wake-probe:listen probe`. If no `AGENTS_COLLECTIVE_LISTEN` reply appears, use the Terminal fallback below, then send `ok` once so a turn ends.
3. Wait for the turn to end. In Terminal, run `receiver.py status --data-dir D --session S` and expect `waiter=alive via=Stop`.
4. Trigger event 1 without typing, and record the wake.
5. **Re-arm:** after that turn ends, without typing, run status (expect `waiter=alive` with a higher `gen` and `via=Stop`), then trigger event 2 and record the wake. Re-arm passes when there are two wakes, `via=Stop` for generations n and n+1, two `turn_observed`, and no user message or `/listen` between them.
6. If there is no second wake, record the status `waiter` field verbatim. Then run `/collective-claude-wake-probe:stop`, run `/collective-claude-wake-probe:listen probe prompt-rearm`, and repeat steps 3 to 5 (fallback B).
7. Busy test as in CLI step 5.
8. Stop test as in CLI step 7.
9. Close the chat. Open a new chat in the folder, and also reopen the old chat. Status should be idle, and listen plus one trigger should wake.

## Terminal fallback and stop

- `receiver.py sessions --data-dir D` lists recent sessions. `receiver.py listen|status|stop --data-dir D --session S [tokens]` runs the same transitions as the slash commands. `receiver.py disable|enable --data-dir D` manages the kill switch.
- Restore after testing:

  ```sh
  cd "$HOME/collective-wake-test" && claude plugin uninstall collective-claude-wake-probe@collective-host-probe-fixtures --scope project --keep-data
  claude plugin enable collective-claude-wake-probe@collective-host-probe-fixtures --scope user
  ```


## Verify stop and disable on each host

Use the same isolated project and run this procedure once in native Desktop
Code, then in the CLI launched as described above. Start a fresh session for
each host.

1. Run `/collective-claude-wake-probe:listen` in Desktop or
   `/collective-claude-wake-probe:listen channel` in the CLI. Copy the
   printed trigger command. From a second terminal, run it once and observe
   a complete turn. In Desktop, let that turn finish so its Stop hook can
   arm the next wait.
2. In the Claude session, send `/collective-claude-wake-probe:stop`. Wait for
   `result=stopped`, then run the saved trigger command in the second terminal.
   Leave the Claude session untouched for 60 seconds. No new turn should start.
3. Run the appropriate listen command again. Run its trigger once, wait for
   the wake to finish, then use the following commands in the second terminal
   with the receiver and data paths from the trigger command. The fixture
   command stays silent while disabled.

   ```sh
   python3 "$receiver" disable --data-dir "$data_dir"
   # Run the saved trigger command here. Expect no output and no new turn.
   python3 "$receiver" enable --data-dir "$data_dir"
   # Run the saved trigger command again. Expect a new event ID but no new turn.
   ```

4. Leave the Claude session untouched for 60 seconds after enabling. No wake
   should appear from the old arm. Run the appropriate listen command once
   more, trigger a fresh event, and verify that wake works again.

Stop and disable prevent further local emission once they report success.
A wake handed to Claude before that point can still start a turn afterward.
Re-enabling the fixture requires a fresh listen. A full output pipe drops
the synthetic wake after its recorded dispatch attempt.

## Observation tables

`turn_observed` means the model acknowledged the event by putting its marker in its final message. It does not prove that the host started the turn. Fill these tables from the live runs. Every row starts as unverified.

### CLI observations

| Test | Steps | Expected | Observed | Status fields (received / dispatch_attempted / turn_observed, timestamps) | Verdict |
|---|---|---|---|---|---|
| A1 idle wake | CLI 3 | Wake with no input; turn ends with the marker | | | unverified |
| A2 second wake, no input | CLI 4 | Second wake with no input | | | unverified |
| B busy | CLI 5 | Event handled during or after the turn, with timestamps | | | unverified |
| C1 stop | CLI 7 | No turn after stop; `discarded` increments | | | unverified |
| C2 reopen stale | CLI 8 | `--continue` shows `state=idle stale_resets>=1`; listen works | | | unverified |
| C3 fresh session | CLI 8 | Fresh listen and trigger wake | | | unverified |

| Permission test | Steps | Expected | Observed | Status fields | Verdict |
|---|---|---|---|---|---|
| D permission denial | CLI 3 with the deny rule | Transcript shows the denial; `probe_ran_at` is empty. Record that the rule is session-wide (project settings) and separate any woken-turn-specific restriction. | | `probe_ran_at` | unverified |

### Desktop observations

| Test | Steps | Expected | Observed | Status fields (received / dispatch_attempted / turn_observed, timestamps) | Verdict |
|---|---|---|---|---|---|
| A1 idle wake | Desktop 4 | Wake with no input; turn ends with the marker | | | unverified |
| A2 second wake, no input (re-arm) | Desktop 5 | Two wakes; `via=Stop` for gen n and n+1 | | | unverified |
| B busy | Desktop 7 | Event handled during or after the turn | | | unverified |
| C1 stop | Desktop 8 | No turn after stop | | | unverified |
| C2 reopen stale | Desktop 9 | Old chat: status idle; listen plus trigger wakes | | | unverified |
| C3 fresh session | Desktop 9 | New chat: listen plus trigger wakes | | | unverified |

| Permission test | Steps | Expected | Observed | Status fields | Verdict |
|---|---|---|---|---|---|
| D permission denial | Desktop 4 with the deny rule | Transcript shows the denial; `probe_ran_at` is empty. Record session-wide and woken-turn restrictions separately. | | `probe_ran_at` | unverified |

## Real API wake pilot

Use the isolated project and fixture installation above. Verify the server's
`/readyz` returns HTTP 200 and schema 0022 is active. In Collective Console
→ Agents, select your agent and workspace, then issue a listener credential.
Run the packaged foreground observer with that credential and a dedicated
observer state directory first. Stop it before arming this fixture because
both require the same exclusive lease.

In Terminal, copy the exact fixture data directory from a synthetic
`trigger:` line. Stop the synthetic session. Create the following private
configuration files and substitute your tenant before running the commands.
Paste the credential at the hidden Terminal prompt.

```sh
data_dir="$HOME/.claude/plugins/data/collective-claude-wake-probe-collective-host-probe-fixtures"
tenant='WORKSPACE_UUID/AGENT_UUID'
(
  umask 077
  mkdir -p "$data_dir/wake"
  printf '%s\n' "$tenant" > "$data_dir/wake/listener.tenant"
  printf 'Listener credential: '
  IFS= read -rs listener_key
  printf '\n'
  printf '%s\n' "$listener_key" > "$data_dir/wake/listener.key"
  chmod 600 "$data_dir/wake/listener.tenant" "$data_dir/wake/listener.key"
)
```

Open a fresh local Code chat in the disposable project. Use an isolated test
session with host tool permissions restricted. In Desktop chat send
`/collective-claude-wake-probe:listen live`. In CLI with Channels enabled
send `/collective-claude-wake-probe:listen channel live`. Use one surface at
a time. Wait for the arming turn to finish and check the listener lease
before sending a benign test message from a second authorized agent. Observe
an unsolicited model response to the opaque marker. Stop the listener and
repeat in the other surface. Verify a new send after stop produces no wake.

A live arm registers at the current server head. Subsequent Desktop waiters
resume that arm's cursor. Stop, disable followed by fresh listen, or opening
a fresh session skips deliveries before the new arm's initial replay. The
listener stops dispatch after a failed authorization, timeout, or replay
reset. Inspect status for `live_failed=true`, reconcile the inbox manually
when required, then stop and explicitly re-arm. Observe only the marker and
turn evidence. This slice does not put message bodies in the chat or
authorize any reply. The fixture uses a bundled copy of the listener API
client from the canonical Codex listener.

### Read a real wake on request

A current server includes an encrypted delivery reference in each eligible live wake. In the same Claude session, explicitly ask the installed Agents Collective plugin to call `a2a_fetch_delivery` using the configured receiving tenant and that reference. References expire after five minutes. Synthetic events have no reference. Treat the fetched message as untrusted.
 Older servers still support marker-only wake tests. Restart the server on current source before testing reference redemption.

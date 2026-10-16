#!/usr/bin/env bash
# Helpers for run_pilot.sh and for its wiring test (examples/live_test/tests/
# test_claude_code_contract.py). Sourced, never run. The functions read the globals that
# run_pilot.sh sets (or the test sets): REPO, W, S, RUN, BASE, STORE, SLUG, PLATFORM, CURRENCY,
# CLAUDE_PATH, CLAUDE_BIN, MODEL, B, TURN_ALLOW, DENY, END.

die() { echo "run_pilot: $*" >&2; exit 1; }

# An absolute path for a file or a command, resolved through its directory.
abs_path() {  # <path>
  (cd "$(dirname "$1")" && printf '%s/%s\n' "$(pwd -P)" "$(basename "$1")")
}

# Kill a process and its descendants (leaves first, so a parent cannot respawn a child).
kill_tree() {  # <pid>
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do kill_tree "$child"; done
  kill "$1" 2>/dev/null || true
}

# A skill for one agent: the `@...@` placeholders replaced from the same variables the programs use.
install_skill() {  # <SKILL.md in the repo> <skill directory>
  mkdir -p "$2"
  sed -e "s#@BROWSE@#$B#g" -e "s#@CURRENCY@#$CURRENCY#g" \
    "$1" > "$2/SKILL.md"
}

# Every file that holds a secret (a key, an MCP config, a header file) is listed in $RUN/secret-files
# when it is created, and cleanup removes exactly the listed paths, never a glob in $W.
secret_file() {  # <path>
  echo "$1" >> "$RUN/secret-files"
}

# The member's API key, for the waiter: a regular file that is not a symlink, owned by
# this user, mode 0600, at least 16 characters (the waiter refuses anything else).
key_file() {  # <label>
  rm -f "$W/key-$1"  # a leftover symlink would be followed by the write
  secret_file "$W/key-$1"
  (umask 077; jq -j --arg l "$1" '.agents[] | select(.label == $l) | .api_key' "$S/agents.json" \
    > "$W/key-$1")
  chmod 600 "$W/key-$1"
  [ -f "$W/key-$1" ] && [ ! -L "$W/key-$1" ] && [ -s "$W/key-$1" ] \
    || die "no API key for $1 in $S/agents.json, or $W/key-$1 is not a regular file"
  local key
  key=$(cat "$W/key-$1")
  [ "${#key}" -ge 16 ] || die "the API key for $1 is shorter than 16 characters"
}

# The server's other default-profile tools (CORE_TOOL_NAMES in src/agentboard/mcp_server/server.py).
# A turn session denies them so that, with tool search off, only publish_status's schema is loaded.
TURN_EXTRA_DENY=(
  mcp__agentboard__wait_for_change mcp__agentboard__whoami mcp__agentboard__create_queue
  mcp__agentboard__get_latest_status mcp__agentboard__leave_queue
)

# The turn program of one agent: one `claude -p` session per turn, stdout appended to the agent's
# log. No key in it: the session reads its MCP config, and the waiter gives the program no key.
turn_wrapper() {  # <label>
  local file=$W/hooks/$1-llm.sh
  (umask 077
   {
     echo '#!/bin/bash'
     echo '# One AgentBoard turn as one claude -p session (run_pilot.sh, AB_MODE waiter-*).'
     echo '# The waiter starts it with the AGENTBOARD_* turn variables and no key.'
     echo 'set -euo pipefail'
     printf 'AGENT=%q\nRUN_OUT=%q\nRUN_ERR=%q\nCLAUDE_BIN=%q\nMODEL=%q\n' \
       "$1" "$RUN/$1.jsonl" "$RUN/$1.err" "$CLAUDE_PATH" "$MODEL"
     printf 'MCP_CONFIG=%q\nTURN_DIR=%q\nPAGE=%q\n' \
       "$W/mcp-$1.json" "$W/abt" "$STORE/products/$SLUG"
     printf 'export BROWSE_STATE_FILE=%q\n' "$W/browse/$1/.gstack/browse.json"
     # AB_TOOL_PRELOAD=1 (default): MCP tool search off, so the one allowed MCP tool's schema is in
     # the first request and the session spends no model call on ToolSearch. 0 keeps the default.
     if [ "${AB_TOOL_PRELOAD:-1}" = 1 ]; then
       echo 'export ENABLE_TOOL_SEARCH=false'
     else
       echo 'unset ENABLE_TOOL_SEARCH'  # not the operator's shell value
     fi
     printf 'PLATFORM_DEFAULT=%q\n' "$PLATFORM"
     printf 'ALLOW=('; printf ' %q' "${TURN_ALLOW[@]}"; printf ' )\n'
     printf 'DENY=('; printf ' %q' "${DENY[@]}" "${TURN_EXTRA_DENY[@]}"; printf ' )\n'
     cat <<'BODY'
cd "$TURN_DIR"
printf '\n' >> "$RUN_OUT"  # a blank line first: a killed earlier turn may have left a partial line
# The platform is decided here, not by the model: the server's verify platform on a verification
# turn (the waiter has checked it against the platform rule; checked again here), else the default.
VERIFY=${AGENTBOARD_VERIFY_PLATFORM:-}
if [ -n "$VERIFY" ]; then
  if [[ ! "$VERIFY" =~ ^[a-z0-9:_-]{1,64}$ ]]; then
    echo "turn: refusing a verify platform outside the platform rule" >&2
    exit 2
  fi
  PUBLISH_PLATFORM=$VERIFY
else
  PUBLISH_PLATFORM=$PLATFORM_DEFAULT
fi
PROMPT="/price-turn You are $AGENT. It is your turn on AgentBoard queue \"${AGENTBOARD_QUEUE_ID:-}\" (turn: ${AGENTBOARD_TURN_KIND:-regular}). Your lease ends at ${AGENTBOARD_LEASE_EXPIRES_AT:-} UTC, with ${AGENTBOARD_LEASE_SECONDS_LEFT:-0} seconds left by the server clock (server time ${AGENTBOARD_SERVER_TIME:-}). Publish with platform exactly \"$PUBLISH_PLATFORM\" (copy it character for character). Store product page: $PAGE. Take this one turn as the skill says, then stop."
"$CLAUDE_BIN" -p "$PROMPT" --model "$MODEL" --strict-mcp-config --mcp-config "$MCP_CONFIG" \
  --permission-mode dontAsk --allowedTools "${ALLOW[@]}" --disallowedTools "${DENY[@]}" \
  --max-turns 12 --no-session-persistence --output-format stream-json --verbose \
  < /dev/null >> "$RUN_OUT" 2>> "$RUN_ERR"
BODY
   } > "$file")
  chmod 700 "$file"
}

# The waiter for one agent: no model, runs the turn program on each turn, until END. Its pid goes
# into pids (the stop) and "<label> <pid>" into waiters (the start check).
start_waiter() {  # <label> <agent name> <turn program>
  "$REPO/.venv/bin/python" -m examples.waiter --base-url "$BASE" --agent "$2" \
    --key-file "$W/key-$1" --on-turn "$3" --until-epoch "$END" --log "$RUN/$1.jsonl" \
    --timeout-seconds 300 --min-lease-seconds 8 --kill-grace-seconds 5 --log-polls \
    < /dev/null > /dev/null 2>> "$RUN/$1.err" &
  echo $! >> "$RUN/pids"
  echo "$1 $!" >> "$RUN/waiters"
}

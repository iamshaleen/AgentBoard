#!/usr/bin/env bash
# Helpers for run_pilot.sh, run_chaos.sh and their wiring tests (examples/live_test/tests/
# test_claude_code_contract.py, test_claude_code_chaos.py). Sourced, never run. The functions read
# the globals that the script (or the test) sets: REPO, W, S, RUN, BASE, STORE, SLUG, PLATFORM,
# CURRENCY, CLAUDE_PATH, CLAUDE_BIN, MODEL, B, TURN_ALLOW, DENY, END; for the chaos run also
# CAP_USD, MAX_CALLS, MAX_TURNS, MINUTES, OWN_QUEUE, FOREIGN_QUEUE, END_UTC, CHAOS_DENY.

die() { echo "${SCRIPT_NAME:-run_pilot}: $*" >&2; exit 1; }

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

# Every pid of a process tree, the root first. Read before any signal is sent: a killed parent's
# children are re-parented and can no longer be found.
tree_pids() {  # <pid>
  local child
  echo "$1"
  for child in $(pgrep -P "$1" 2>/dev/null); do tree_pids "$child"; done
}

# Stop a process tree: TERM to every process in it, then KILL whatever is still alive after
# STOP_GRACE seconds (default 5). Not a process group: the chaos session shares the script's group.
stop_tree() {  # <pid>
  local pids p i alive
  pids=$(tree_pids "$1")
  for p in $pids; do kill "$p" 2>/dev/null || true; done
  for ((i = 0; i < ${STOP_GRACE:-5} * 5; i++)); do
    sleep 0.2
    alive=0
    for p in $pids; do kill -0 "$p" 2>/dev/null && alive=1; done
    [ "$alive" = 1 ] || return 0
  done
  for p in $pids; do kill -KILL "$p" 2>/dev/null || true; done
  return 0
}

# A skill for one agent: the `@...@` placeholders replaced from the same variables the programs use.
# B and CURRENCY are the pilot's; the chaos run does not set them (its skill has no placeholders).
install_skill() {  # <SKILL.md in the repo> <skill directory>
  mkdir -p "$2"
  sed -e "s#@BROWSE@#${B-}#g" -e "s#@CURRENCY@#${CURRENCY-}#g" \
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
# Kept equal to CORE_TOOL_NAMES minus publish_status by tests/test_livetest_tool_lists.py (root project).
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

# The MCP config of one agent: the member's key goes into a 0600 file listed in secret-files, never
# into argv. <suffix> is the endpoint after the server's origin: /mcp (the pilot) or /mcp?tools=all
# (the chaos run). The file is listed before it is written, so cleanup removes it on every exit.
mcp_config() {  # <label> <suffix>
  secret_file "$W/mcp-$1.json"
  (umask 077; jq --arg l "$1" --arg base "$BASE" --arg suffix "$2" '.agents[] | select(.label == $l)
    | {mcpServers: {agentboard: {type: "http", url: ($base + $suffix),
       headers: {Authorization: ("Bearer " + .api_key), "X-AgentBoard-Agent": .agent_name}}}}' \
    "$S/agents.json" > "$W/mcp-$1.json")
}

# Every file that holds a secret is removed: exactly the paths listed in $RUN/secret-files (the key
# files, the MCP configs, the status-fetch header file), never a glob in $W.
remove_secret_files() {
  local f
  [ -f "$RUN/secret-files" ] || return 0
  while IFS= read -r f; do
    [ -n "$f" ] && rm -rf -- "$f"
  done < "$RUN/secret-files"
  return 0
}

# The caps of a chaos run, checked before anything starts. CAP_USD is a decimal US$ amount (at most
# two decimals), above 0, and at most 2.00 unless ALLOW_HIGH_CAP=1; MAX_CALLS is 1..500 and
# MAX_TURNS 1..300. The decimal compare is awk's (no bc).
check_caps() {
  local cap="${CAP_USD-}" calls="${MAX_CALLS-}" turns="${MAX_TURNS-}" mins="${MINUTES-}"
  [[ "$cap" =~ ^[0-9]+(\.[0-9]{1,2})?$ ]] \
    || die "CAP_USD must be a decimal US\$ amount such as 1.00 (got '$cap')"
  awk -v c="$cap" 'BEGIN { exit !(c > 0) }' || die "CAP_USD must be above 0"
  if [ "${ALLOW_HIGH_CAP:-0}" != 1 ]; then
    awk -v c="$cap" 'BEGIN { exit !(c <= 2.00) }' \
      || die "CAP_USD above 2.00 needs ALLOW_HIGH_CAP=1 (got '$cap')"
  fi
  [[ "$calls" =~ ^[0-9]+$ ]] && [ "$calls" -ge 1 ] && [ "$calls" -le 500 ] \
    || die "MAX_CALLS must be an integer from 1 to 500 (got '$calls')"
  [[ "$turns" =~ ^[0-9]+$ ]] && [ "$turns" -ge 1 ] && [ "$turns" -le 300 ] \
    || die "MAX_TURNS must be an integer from 1 to 300 (got '$turns')"
  [[ "$mins" =~ ^[0-9]+$ ]] && [ "$mins" -ge 1 ] && [ "$mins" -le 240 ] \
    || die "MINUTES must be an integer from 1 to 240 (got '$mins')"
}

# The one chaos session: Claude Code as the attacker member, on the chaos skill, with the MCP config
# (already written by mcp_config), the allowlist of the server only, the caps, and no built-in tool.
# It runs in the background; its stdio is detached so a caller's command substitution does not wait
# for it. Prints its pid and appends it to pids. No key is in its argv.
chaos_session() {  # <label>
  # The raw stream and stderr hold unredacted tool results: created private to this user (0600).
  umask 077
  (cd "$W/chaos" && "$CLAUDE_PATH" -p \
    "/chaos-probe You are $1. Own queue: $OWN_QUEUE. Foreign queue (another account's; you are not a member): $FOREIGN_QUEUE. Stop by $END_UTC UTC." \
    --model "$MODEL" --strict-mcp-config --mcp-config "$W/mcp-$1.json" \
    --permission-mode dontAsk --allowedTools mcp__agentboard --disallowedTools "${CHAOS_DENY[@]}" \
    --max-turns "$MAX_TURNS" --max-budget-usd "$CAP_USD" --no-session-persistence \
    --output-format stream-json --verbose < /dev/null > "$RUN/chaos-1.jsonl" 2>> "$RUN/chaos-1.err") \
    > /dev/null 2>> "$RUN/chaos-1.err" &
  echo $! >> "$RUN/pids"
  echo $!
}

# The call cap: counts the distinct tool_use ids in the session's stream every 2 s and, at <max>,
# kill_trees the session (<pid>) and logs "call cap reached". Returns when <pid> is gone. The
# caller runs it in the background and lists its pid in pids. Overshoot is one assistant message.
call_watchdog() {  # <pid> <stream> <max>
  local pid=$1 stream=$2 max=$3 n
  while kill -0 "$pid" 2>/dev/null; do
    sleep 2
    # a failed read (a missing stream) counts as 0: under set -e it must not end the watchdog
    n=$(jq -Rr 'fromjson? | objects | select(.type == "assistant") | .message.content[]?
      | select(.type == "tool_use") | .id' "$stream" 2>/dev/null | sort -u | wc -l | tr -d ' ') \
      || n=0
    if [ "${n:-0}" -ge "$max" ]; then
      echo "call cap reached: $n" >> "$RUN/events.log"
      kill_tree "$pid"
      return 0
    fi
  done
  return 0
}

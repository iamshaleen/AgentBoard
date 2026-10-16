#!/usr/bin/env bash
# Claude Code pilot: N AgentBoard agents vs N independent agents watching ONE product.
# Runbook: examples/live_test/claude_code/README.md. Run from anywhere inside the repo, with the
# AgentBoard server (pilot30.env) and the store (--page-profile realistic) already running.
#
#   examples/live_test/claude_code/run_pilot.sh
#
# Knobs (environment): AB=10 SOLO=10 MINUTES=10 EVERY=30 MODEL=claude-haiku-5-5
#                      W=~/agentboard-smoke (work dir outside the repo)
#                      AB_TOOL_PRELOAD=1 (waiter-llm turns: ENABLE_TOOL_SEARCH=false; 0 = off)
#                      AB_MODE=session (session | waiter-llm; README "Modes")
#                      CLAUDE_BIN=claude (a fake binary for a zero-spend dry run)
#                      SCHEDULE=examples/live_test/schedules/schedule-pilot-10min.json (the store's
#                      --schedule; the report reads the goal time from it; README "Schedules")
# The helpers (key files, the turn program, the waiter start) are in lib.sh.
set -euo pipefail

AB=${AB:-10}
SOLO=${SOLO:-10}
MINUTES=${MINUTES:-10}
EVERY=${EVERY:-30}
MODEL=${MODEL:-claude-haiku-5-5}
W=${W:-$HOME/agentboard-smoke}
AB_MODE=${AB_MODE:-session}
AB_TOOL_PRELOAD=${AB_TOOL_PRELOAD:-1}
CLAUDE_BIN=${CLAUDE_BIN:-claude}
SLUG=aurora-kettle
TARGET_MINOR=6999
PLATFORM=hearthside-goods
CURRENCY=USD
BASE=http://127.0.0.1:8794
STORE=http://127.0.0.1:8100
B=$HOME/.claude/skills/gstack/browse/dist/browse

REPO=$(git rev-parse --show-toplevel)
HERE=$REPO/examples/live_test/claude_code
S=$REPO/examples/live_test/.secrets
SCHEDULE=${SCHEDULE:-$REPO/examples/live_test/schedules/schedule-pilot-10min.json}
cd "$REPO"
. "$HERE/lib.sh"

case "$AB_MODE" in
  session | waiter-llm) ;;
  *) die "AB_MODE must be session or waiter-llm (got '$AB_MODE')" ;;
esac
case "$AB_TOOL_PRELOAD" in 0 | 1) ;; *) die "AB_TOOL_PRELOAD must be 0 or 1 (got '$AB_TOOL_PRELOAD')" ;; esac

# --- pre-flight --------------------------------------------------------------------------------
for tool in jq curl uv; do command -v "$tool" >/dev/null || die "$tool not found"; done
CLAUDE_PATH=$(command -v "$CLAUDE_BIN") || die "CLAUDE_BIN '$CLAUDE_BIN' not found"
CLAUDE_PATH=$(abs_path "$CLAUDE_PATH")
[ -x "$REPO/.venv/bin/python" ] \
  || die "the repo venv is needed for the waiter and the report: $REPO/.venv (run: uv sync)"
"$REPO/.venv/bin/python" -c 'import httpx, examples.waiter.waiter' \
  || die "the repo venv cannot import examples.waiter (run: uv sync)"
[ -s "$SCHEDULE" ] || die "no schedule file at $SCHEDULE (set SCHEDULE to the store's --schedule file)"
jq -e 'type=="array" and length>0 and all(.[]; has("at_seconds") and has("slug"))' "$SCHEDULE" >/dev/null || die "SCHEDULE is not a JSON list of schedule entries: $SCHEDULE"
SCHEDULE=$(abs_path "$SCHEDULE")
# The store is not asked for its schedule (it has no such endpoint): the run assumes the store was
# started with this file. A store with another schedule makes the goal time and the accuracy wrong.
echo "store schedule assumed: $SCHEDULE (the store must have been started with --schedule $SCHEDULE)"
[ -x "$B" ] || die "gstack browse binary not found at $B"
[ -s "$W/oauth.token" ] || die "no subscription token at $W/oauth.token (run: claude setup-token)"
curl -sf "$BASE/healthz" >/dev/null || die "AgentBoard is not answering on $BASE (start it with pilot30.env)"
curl -sf "$STORE/healthz" >/dev/null || die "the store is not answering on $STORE"
PAGE_HTML=$(curl -sf "$STORE/products/$SLUG") || die "the store does not serve $SLUG"
case "$PAGE_HTML" in
  *'id="compare"'*) ;;
  *) die "the store is not serving the realistic page (start it with --page-profile realistic)" ;;
esac
[ ! -e "$S/agents.json" ] || die "$S/agents.json exists: reset the database and the secrets first"

export CLAUDE_CONFIG_DIR=$W/claude-home
CLAUDE_CODE_OAUTH_TOKEN=$(cat "$W/oauth.token")
export CLAUDE_CODE_OAUTH_TOKEN

# (not `seq 1 N`: on macOS `seq 1 0` prints 1 and 0, which would start agents for SOLO=0)
AB_NAMES=()
for ((i = 1; i <= AB; i++)); do AB_NAMES+=("ab-$i"); done
SOLO_NAMES=()
for ((i = 1; i <= SOLO; i++)); do SOLO_NAMES+=("solo-$i"); done
names=(${AB_NAMES[@]+"${AB_NAMES[@]}"} ${SOLO_NAMES[@]+"${SOLO_NAMES[@]}"})

RUN=$W/runs/$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$RUN" "$CLAUDE_CONFIG_DIR"
: > "$RUN/pids"
: > "$RUN/waiters"
: > "$RUN/secret-files"  # every file that holds a secret, listed as it is created (lib.sh secret_file)
echo "run folder: $RUN (AB_MODE $AB_MODE)"

# --- cleanup: every exit (normal end, a failed step, Ctrl-C, TERM) stops what runs and drops the
# key files. It runs once; the normal end calls it after the status history is saved.
CLEANED=0
stop_processes() {  # kill what is still running (the hard stop), stop the browsers
  local pid n
  for pid in $(cat "$RUN/pids" 2>/dev/null); do
    if kill -0 "$pid" 2>/dev/null; then
      echo "stopped: pid $pid" >> "$RUN/events.log"
      kill_tree "$pid"
    fi
  done
  for n in ${names[@]+"${names[@]}"}; do
    BROWSE_STATE_FILE="$W/browse/$n/.gstack/browse.json" "$B" stop >/dev/null 2>&1 || true
  done
}
# The key files, the MCP configs (each holds its member's key in its headers) and the header file of
# the status fetch: exactly the paths listed in $RUN/secret-files, not a glob in $W.
remove_secret_files() {
  local f
  [ -f "$RUN/secret-files" ] || return 0
  while IFS= read -r f; do
    [ -n "$f" ] && rm -rf -- "$f"
  done < "$RUN/secret-files"
  return 0
}
cleanup() {
  [ "$CLEANED" = 0 ] || return 0
  CLEANED=1
  stop_processes
  remove_secret_files
}
trap cleanup EXIT
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM

# --- skills (agent work dirs live outside the repo: no repo CLAUDE.md, hooks or skills) --------
if [ "$AB_MODE" = session ]; then
  install_skill "$HERE/skills/ab/SKILL.md" "$W/ab/.claude/skills/price-watch"
else
  install_skill "$HERE/skills/ab_turn/SKILL.md" "$W/abt/.claude/skills/price-turn"
fi
install_skill "$HERE/skills/solo/SKILL.md" "$W/solo/.claude/skills/price-watch"

# --- one headless browser per agent, started before the seed (Chromium takes seconds) ---------
start_browser() {
  mkdir -p "$W/browse/$1/.gstack"
  BROWSE_STATE_FILE="$W/browse/$1/.gstack/browse.json" "$B" goto "$STORE/" >/dev/null 2>&1
}
for ((k = 0; k < ${#names[@]}; k += 5)); do
  for n in "${names[@]:k:5}"; do start_browser "$n" & done
  wait
done
echo "browsers up: ${#names[@]}"

# --- tool allowlists: exact URLs only (a `:*` prefix rule needs a word boundary) -------------
STORE_RULE="Bash($B goto $STORE/products/$SLUG)"
ABT=(mcp__agentboard "Bash($B goto $BASE/llms.txt)" "$STORE_RULE" "Bash($B text)" "Bash(date:*)")
# A turn needs one tool: the publish. The session arm keeps the whole server (baseline parity).
TURN_ALLOW=(mcp__agentboard__publish_status "$STORE_RULE" "Bash($B text)" "Bash(date:*)")
SOT=("$STORE_RULE" "Bash($B text)" "Bash(date:*)")
DENY=(WebFetch WebSearch "Bash(curl:*)")

# --- seed + arm the store clock ---------------------------------------------------------------
uv run --project examples/live_test python -m examples.live_test.seed \
  --ab-per-product "$AB" --out "$S/agents.json" > "$RUN/seed.log" 2>&1 \
  || { cat "$RUN/seed.log"; die "seed failed"; }
curl -sf -X POST "$STORE/operator/run/start" \
  -H "Authorization: Bearer $(cat "$S/operator.token")" > "$RUN/run_start.json" \
  || die "could not start the store schedule"
T0=$(date +%s)
END=$((T0 + MINUTES * 60))
END_UTC=$(date -u -r "$END" +%H:%M:%S)
jq -n --arg slug "$SLUG" --arg model "$MODEL" --arg mode "$AB_MODE" --argjson t0 "$T0" \
  --argjson end "$END" --argjson ab "$AB" --argjson solo "$SOLO" --argjson every "$EVERY" \
  --argjson target "$TARGET_MINOR" --argjson preload "$AB_TOOL_PRELOAD" \
  --slurpfile schedule "$SCHEDULE" \
  '{slug: $slug, model: $model, ab_mode: $mode, ab_tool_preload: ($preload == 1 and $mode == "waiter-llm"), t0: $t0,
    end: $end, ab: $ab, solo: $solo, every: $every, target_minor: $target, initial_price_minor: 8999, initial_stock: 12,
    schedule: $schedule[0]}' \
  > "$RUN/meta.json"
echo "store clock started; END $END_UTC UTC"

# --- AgentBoard agents: every key file and program first, then the waiters start --------------
ab_labels=$(jq -r --arg slug "$SLUG" '.agents[] | select(.products | index($slug)) | .label' "$S/agents.json")
for label in $ab_labels; do
  secret_file "$W/mcp-$label.json"
  (umask 077; jq --arg l "$label" --arg base "$BASE" '.agents[] | select(.label == $l)
    | {mcpServers: {agentboard: {type: "http", url: ($base + "/mcp"),
       headers: {Authorization: ("Bearer " + .api_key), "X-AgentBoard-Agent": .agent_name}}}}' \
    "$S/agents.json" > "$W/mcp-$label.json")
  key_file "$label"
  if [ "$AB_MODE" = waiter-llm ]; then
    mkdir -p "$W/hooks"
    chmod 700 "$W/hooks"
    turn_wrapper "$label"
  fi
done

if [ "$AB_MODE" = session ]; then
  # one long session each, woken by wait_for_change (the session arm)
  for label in $ab_labels; do
    (cd "$W/ab" && BROWSE_STATE_FILE="$W/browse/$label/.gstack/browse.json" "$CLAUDE_PATH" -p \
      "/price-watch You are $label. Your END time is $END_UTC UTC." \
      --model "$MODEL" --strict-mcp-config --mcp-config "$W/mcp-$label.json" \
      --permission-mode dontAsk --allowedTools "${ABT[@]}" --disallowedTools "${DENY[@]}" \
      --max-turns 200 --no-session-persistence --output-format stream-json --verbose \
      < /dev/null > "$RUN/$label.jsonl" 2> "$RUN/$label.err") &
    echo $! >> "$RUN/pids"
  done
  echo "launched AgentBoard agents: $(echo $ab_labels | wc -w | tr -d ' ')"
else
  # waiter modes: the waiter waits without a model and starts one turn session per turn
  for label in $ab_labels; do
    agent_name=$(jq -r --arg l "$label" '.agents[] | select(.label == $l) | .agent_name' \
      "$S/agents.json")
    start_waiter "$label" "$agent_name" "$W/hooks/$label-llm.sh"
  done
  # a waiter that died at startup (a bad key, a stale venv) is seen now, not after the run
  sleep 3
  while read -r label pid; do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "run_pilot: the waiter for $label is not running; the end of its log:" >&2
      tail -n 5 "$RUN/$label.err" >&2 || true
      die "the waiter for $label exited at startup"
    fi
  done < "$RUN/waiters"
  echo "started AgentBoard waiters ($AB_MODE): $(echo $ab_labels | wc -w | tr -d ' ')"
fi

# --- independent agents: a fresh one-check session every EVERY seconds, staggered -------------
solo_loop() {
  local name=$1 offset=$2 started cur
  sleep "$offset"
  while started=$(date +%s); [ "$started" -lt "$END" ]; do
    cur=$RUN/$name.cur.jsonl
    (cd "$W/solo" && unset ENABLE_TOOL_SEARCH && BROWSE_STATE_FILE="$W/browse/$name/.gstack/browse.json" "$CLAUDE_PATH" -p \
      "/price-watch Check $STORE/products/$SLUG with target price \$69.99 ($TARGET_MINOR cents)." \
      --model "$MODEL" --strict-mcp-config --permission-mode dontAsk \
      --allowedTools "${SOT[@]}" --disallowedTools "${DENY[@]}" --max-turns 12 \
      --no-session-persistence --output-format stream-json --verbose \
      < /dev/null > "$cur" 2>> "$RUN/$name.err") || true
    cat "$cur" >> "$RUN/$name.jsonl"
    if jq -Rr 'fromjson? | select(.type == "result") | .result // ""' "$cur" | grep -qE '^GOAL_MET '; then
      echo "$name: GOAL_MET, stopping" >> "$RUN/events.log"
      break
    fi
    local next=$((started + EVERY)) now
    now=$(date +%s)
    [ "$now" -lt "$next" ] && sleep $((next - now))
  done
  rm -f "$cur"
}
i=0
for name in ${SOLO_NAMES[@]+"${SOLO_NAMES[@]}"}; do
  solo_loop "$name" $((i * EVERY / SOLO)) &
  echo $! >> "$RUN/pids"
  i=$((i + 1))
done
echo "launched independent agents: $SOLO (one check every ${EVERY}s each)"

# --- the server's record: every status of the store queue, all pages, read with one member's key
save_status_history() {  # every status of the store queue, all pages; 1 when it is not saved
  local qid label agent_name hdr tmp url cursor page pages=0 ok=1
  qid=$(jq -r --arg slug "$SLUG" '.queues[$slug] // empty' "$S/agents.json")
  label=$(printf '%s\n' "$ab_labels" | head -n 1)
  if [ -z "$qid" ] || [ -z "$label" ] || [ ! -s "$W/key-$label" ]; then
    echo "status history: skipped (no queue or no member key)" >> "$RUN/events.log"
    return 0
  fi
  agent_name=$(jq -r --arg l "$label" '.agents[] | select(.label == $l) | .agent_name' \
    "$S/agents.json")
  # the key goes to curl through a 0600 header file, never through argv; both paths are listed
  hdr=$W/.status-headers
  secret_file "$hdr"
  (umask 077; { printf 'Authorization: Bearer '; cat "$W/key-$label"
    printf '\nX-AgentBoard-Agent: %s\n' "$agent_name"; } > "$hdr")
  tmp=$(mktemp -d "$W/.status.XXXXXX")
  secret_file "$tmp"
  cursor=''
  while :; do
    url="$BASE/v1/queues/$qid/status?limit=100"  # the server's page limit is 100
    [ -n "$cursor" ] && url="$url&cursor=$(printf '%s' "$cursor" | jq -sRr @uri)"
    if ! page=$(curl -sf -H @"$hdr" "$url"); then ok=0; break; fi
    # a reply that is not a status page (a gateway's HTML, say) ends the fetch without a file
    if ! printf '%s' "$page" | jq -e '.items | type == "array"' >/dev/null 2>&1; then
      ok=0
      break
    fi
    pages=$((pages + 1))
    printf '%s' "$page" > "$tmp/page-$pages.json"
    cursor=$(printf '%s' "$page" | jq -r '.next_cursor // empty')
    if [ -z "$cursor" ] || [ "$pages" -ge 100 ]; then break; fi
  done
  rm -f "$hdr"  # the key is not needed past the last request
  if [ "$ok" = 1 ] && jq -s --arg qid "$qid" '{queue_id: $qid, items: [.[].items[]]}' \
    "$tmp"/page-*.json > "$tmp/history.json"; then
    mv "$tmp/history.json" "$RUN/status-history.json"
    rm -rf "$tmp"
    return 0
  fi
  rm -rf "$tmp"
  echo "status history: not saved (the server did not answer with a status page)" >> "$RUN/events.log"
  return 1
}

# --- wait for the end, then the hard stop for stragglers --------------------------------------
HARD_STOP=$((END + 90))
while [ "$(date +%s)" -lt "$HARD_STOP" ]; do
  alive=0
  for pid in $(cat "$RUN/pids"); do kill -0 "$pid" 2>/dev/null && alive=$((alive + 1)); done
  [ "$alive" -eq 0 ] && break
  sleep 5
done
stop_processes
[ -f "$W/changes.jsonl" ] && cp "$W/changes.jsonl" "$RUN/changes.jsonl"
save_status_history || echo "status history: failed" >> "$RUN/events.log"
cleanup
echo "run finished: $(date -u +%H:%M:%S) UTC"

"$REPO/.venv/bin/python" -I "$HERE/report.py" "$RUN" --call-totals "$RUN/call-totals.json" \
  --metrics "$RUN/metrics.json" \
  | tee "$RUN/summary.md"

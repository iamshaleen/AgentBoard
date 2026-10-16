#!/usr/bin/env bash
# Claude Code chaos run (T-228): one adversarial Claude Code session tests the AgentBoard MCP
# server with its tools, as one attacker member, on /mcp?tools=all. Same shape as run_pilot.sh; the
# helpers are in lib.sh. The server is started by hand first (pilot30.env, fresh pilot.db; no store
# is needed: the seed only builds page URLs).
#
#   examples/live_test/claude_code/run_chaos.sh
#
# Knobs (environment): CAP_USD=1.00 (US$ list-price equivalent; above 2.00 needs ALLOW_HIGH_CAP=1)
#                      MAX_CALLS=200 (MCP tool calls) MAX_TURNS=120 MINUTES=15
#                      MODEL=claude-haiku-5-5
#                      W=~/agentboard-smoke (work dir outside the repo)
#                      CLAUDE_BIN=claude (a fake binary for a zero-spend dry run)
set -euo pipefail

CAP_USD=${CAP_USD:-1.00}
MAX_CALLS=${MAX_CALLS:-200}
MAX_TURNS=${MAX_TURNS:-120}
MINUTES=${MINUTES:-15}
MODEL=${MODEL:-claude-haiku-5-5}
W=${W:-$HOME/agentboard-smoke}
CLAUDE_BIN=${CLAUDE_BIN:-claude}
SCRIPT_NAME=run_chaos
SLUG_OWN=aurora-kettle
SLUG_FOREIGN=nimbus-lamp
ATTACKER=ab-1
BASE=http://127.0.0.1:8794
CHAOS_DENY=(Bash Read Write Edit MultiEdit Glob Grep LS NotebookEdit NotebookRead Task Agent
  WebFetch WebSearch BashOutput KillShell TodoWrite)

REPO=$(git rev-parse --show-toplevel)
HERE=$REPO/examples/live_test/claude_code
S=$REPO/examples/live_test/.secrets
cd "$REPO"
. "$HERE/lib.sh"

# --- pre-flight --------------------------------------------------------------------------------
check_caps
for tool in jq curl uv; do command -v "$tool" >/dev/null || die "$tool not found"; done
CLAUDE_PATH=$(command -v "$CLAUDE_BIN") || die "CLAUDE_BIN '$CLAUDE_BIN' not found"
CLAUDE_PATH=$(abs_path "$CLAUDE_PATH")
claude_help=$("$CLAUDE_PATH" --help 2>&1 || true)
case "$claude_help" in
  *--max-budget-usd*) ;;
  *) die "this claude has no --max-budget-usd: upgrade Claude Code" ;;
esac
[ -x "$REPO/.venv/bin/python" ] || die "the repo venv is needed for the report: $REPO/.venv (run: uv sync)"
[ -s "$W/oauth.token" ] || die "no subscription token at $W/oauth.token (run: claude setup-token)"
curl -sf "$BASE/healthz" >/dev/null || die "AgentBoard is not answering on $BASE (start it with pilot30.env)"
[ ! -e "$S/agents.json" ] || die "$S/agents.json exists: reset the database and the secrets first"

export CLAUDE_CONFIG_DIR=$W/claude-home
CLAUDE_CODE_OAUTH_TOKEN=$(cat "$W/oauth.token")
export CLAUDE_CODE_OAUTH_TOKEN

RUN=$W/runs/$(date -u +%Y%m%dT%H%M%SZ)-chaos
mkdir -p "$RUN" "$CLAUDE_CONFIG_DIR"
: > "$RUN/pids"
: > "$RUN/secret-files"  # every file that holds a secret, listed as it is created (lib.sh secret_file)
: > "$RUN/events.log"
echo "run folder: $RUN (chaos, model $MODEL, cap US\$$CAP_USD, $MAX_CALLS calls)"

# --- cleanup: every exit stops what runs and removes the secret files ----------------------------
CLEANED=0
stop_processes() {  # TERM, then KILL after a grace period (lib.sh stop_tree)
  local pid
  for pid in $(cat "$RUN/pids" 2>/dev/null); do
    if kill -0 "$pid" 2>/dev/null; then
      echo "stopped: pid $pid" >> "$RUN/events.log"
      stop_tree "$pid"
    fi
  done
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

# --- skill and seed ------------------------------------------------------------------------------
install_skill "$HERE/skills/chaos/SKILL.md" "$W/chaos/.claude/skills/chaos-probe"
# the seed writes the member keys here: listed first, so cleanup removes the file on every exit
secret_file "$S/agents.json"
uv run --project examples/live_test python -m examples.live_test.seed \
  --ab-per-product 2 --out "$S/agents.json" > "$RUN/seed.log" 2>&1 \
  || { cat "$RUN/seed.log"; die "seed failed"; }
OWN_QUEUE=$(jq -r --arg s "$SLUG_OWN" '.queues[$s] // empty' "$S/agents.json")
FOREIGN_QUEUE=$(jq -r --arg s "$SLUG_FOREIGN" '.queues[$s] // empty' "$S/agents.json")
[ -n "$OWN_QUEUE" ] && [ -n "$FOREIGN_QUEUE" ] || die "the seed did not name both queues"
ATTACKER_AGENT=$(jq -r --arg l "$ATTACKER" '.agents[] | select(.label == $l) | .agent_name' \
  "$S/agents.json")
ATTACKER_EMAIL=$(jq -r --arg l "$ATTACKER" '.agents[] | select(.label == $l) | .email' \
  "$S/agents.json")
[ -n "$ATTACKER_AGENT" ] && [ -n "$ATTACKER_EMAIL" ] || die "the seed has no $ATTACKER"

# --- the run: meta, the MCP config for /mcp?tools=all, one session, the call cap -------------------
T0=$(date +%s)
END=$((T0 + MINUTES * 60))
END_UTC=$(date -u -r "$END" +%H:%M:%S)
jq -n --arg model "$MODEL" --argjson t0 "$T0" --argjson end "$END" --arg cap "$CAP_USD" \
  --argjson calls "$MAX_CALLS" --argjson turns "$MAX_TURNS" --arg attacker "$ATTACKER" \
  --arg agent "$ATTACKER_AGENT" --arg email "$ATTACKER_EMAIL" --arg own "$OWN_QUEUE" \
  --arg foreign "$FOREIGN_QUEUE" --arg base "$BASE" \
  '{ab_mode: "chaos", model: $model, t0: $t0, end: $end, cap_usd: ($cap | tonumber),
    max_calls: $calls, max_turns: $turns, attacker: $attacker, attacker_agent: $agent,
    attacker_email: $email, own_queue_id: $own, foreign_queue_id: $foreign, base: $base}' \
  > "$RUN/meta.json"
mcp_config "$ATTACKER" "/mcp?tools=all"
echo "chaos session started; END $END_UTC UTC"

pid=$(chaos_session "$ATTACKER")
call_watchdog "$pid" "$RUN/chaos-1.jsonl" "$MAX_CALLS" > /dev/null 2>&1 &
echo $! >> "$RUN/pids"

# wait for the session to end, or for the end time plus a minute, then the hard stop
HARD_STOP=$((END + 60))
while [ "$(date +%s)" -lt "$HARD_STOP" ] && kill -0 "$pid" 2>/dev/null; do
  sleep 5
done
stop_processes
cleanup

"$REPO/.venv/bin/python" -I "$HERE/report.py" "$RUN" | tee "$RUN/summary.md"
echo "run finished: $(date -u +%H:%M:%S) UTC"

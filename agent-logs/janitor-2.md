- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# janitor-2 — T-112 leftovers from T-111 (2026-09-30 ~12:49-12:53 +08)

## 1. BEFORE (12:49)
`ps -axo pid,ppid,etime,command | grep -E "[c]hrome|[u]vicorn|[a]gentboard|[t]est_ui_stub|[d]emo_agent|[n]ode |[p]ytest|until \[ -f"` (trimmed):
- 24872 ppid 76216 etime 14:43 `/bin/zsh -c ... eval 'cd .../AgentBoard/graphify-out && until [ -f /private/tmp/claude-501/x ] || [ $(find .graphify_chunk_01.json .graphify_chunk_02.json -mmin +0.7 | wc -l) -ge 2 ]; do sleep 10; done; ls -la .graphify_chunk_*'`
- Chrome (user, not headless, default profile): root 56616 (etime 1-05:00:49), crashpad 56625, renderer 56641, PasswordManagerBrowserExtensionHelper 56652
- Claude.app: main 75924 (08:07:55), crashpad 75937, renderer 75963, `disclaimer` 76215 (05:17:38), claude CLI 76216 (05:17:38, this session)
- No headless Chrome, no uvicorn / agentboard server / test_ui_stub / demo_agent / node --test / pytest.
- `lsof -nP -iTCP -sTCP:LISTEN`: only ControlCenter (676, :5000/:7000) and rapportd (712, :52060).

## 2. (a) Wait-loop PID 24872
- Full command shown above. It waits until EITHER `/private/tmp/claude-501/x` exists OR both `graphify-out/.graphify_chunk_01.json` and `.graphify_chunk_02.json` exist and are older than 0.7 min.
- `/private/tmp/claude-501/x`: does not exist (ls: No such file). `graphify-out/` contains no `.graphify_chunk_*` files at all (graph.json/GRAPH_REPORT.md last written 12:36-12:37, i.e. graphify run already finished). No project agent/subagent processes exist (only Claude.app helpers and the session CLI 76216).
- Additionally the loop can never succeed: this system's `find` (bfs) rejects `-mmin +0.7` ("0.7 is not a valid integer"), so the count is always 0 and the loop spins forever. Conclusion: stray.
- Only child at the time: `sleep 10` (28236). Action: `kill -TERM 24872` (killing the parent first so it cannot spawn another sleep). After 1 s: 24872 gone; 28236 gone; one orphan `sleep 10` (28265, PPID 1) that was mid-cycle expired on its own within 10 s (not signalled). No SIGKILL needed.

## 3. (b) Temp Chrome profile dirs
Exact paths (each: owner shaleen, contains `Default/` and `Local State`, 147M each, `lsof +D` empty, no process with the path in its command line):
- `/var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/cdp-8gDH0I` deleted (`rm -rf`, rc=0)
- `/var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/cdp-LVwMAV` deleted (rc=0)
- `/var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/cdp-KWrIsA` deleted (rc=0)
Total freed about 441M. `ls -d` afterwards: all three "No such file or directory".

## 4. AFTER (12:53)
- Same grep: no headless Chrome, no uvicorn/agentboard/stub/demo/node --test/pytest, no `until [ -f` loop, no `sleep 10`, nothing referencing `cdp-`. (The only zsh -c hits, ppid 76216 with etime 00:00, are this janitor's own shell running the grep.)
- Chrome (user): 56616 etime 1-05:00:49 (was 1-05:00:49 at re-check; crashpad 56625 / 56641 / 56652 still up, elapsed advanced only by real time).
- Claude.app 75924 up, 75937, 75963 up; `disclaimer` 76215 and claude CLI 76216 up, elapsed continuous (05:17:38 -> 05:18:21, i.e. never restarted).
- Listening sockets: only ControlCenter :5000/:7000 and rapportd :52060.

## 5. Left alone / notes
- About 94 other `cdp-*` directories remain in `/var/folders/cg/.../T/` (from earlier runs by other agents). Not in scope of T-112, not inspected, not deleted. Suggest a separate task if desired (check age and no lsof users first).
- Nothing else ambiguous.

## 6. Confirmation
Signalled only PID 24872 (SIGTERM). Deleted only the three named directories. No pkill/killall/pattern kill, no SIGKILL, no repo file edited (only this log written). The user's Chrome, Claude.app, and the Claude Code session (76215/76216) were not affected.

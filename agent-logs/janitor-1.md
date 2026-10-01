- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# janitor-1 — T-111 stray headless-Chrome cleanup (2026-09-30 ~12:48 +08)

## 1. BEFORE
Three headless Chrome trees, all `--headless=new`, started 09:02:30 / 09:02:46 / 09:02:57, PPID 1 (orphans), user-data-dir = `/var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/cdp-<id>` (temp dirs owned by shaleen, last touched 12:32-12:33; NOT the user's profile). Note: the user-data-dir is under the macOS temp dir, not the `.../scratchpad/` path named in the task rule; I treated them as fixer-5's because they match the task's ports 9785/9734/9748, start time ~09:02, `--headless=new`, and a throwaway `cdp-*` profile.

| Tree | Root PID | Command (trimmed) | Children PIDs |
|---|---|---|---|
| A | 3072 (etime 03:45:37) | `Google Chrome --headless=new --remote-debugging-port=9785 --user-data-dir=.../T/cdp-8gDH0I --no-first-run --disable-gpu about:blank` | 3074 (crashpad_handler, PPID 1), 3078 gpu, 3079 network, 3080 storage, 3082 renderer, 3087 renderer, 3110 renderer |
| B | 3175 (03:45:21) | same, port 9734, `cdp-LVwMAV` | 3177 (crashpad, PPID 1), 3179, 3180, 3181, 3183, 3187, 3228 |
| C | 3243 (03:45:10) | same, port 9748, `cdp-KWrIsA` | 3245 (crashpad, PPID 1), 3247, 3248, 3249, 3251, 3255, 3286 |

Listening-port map before (`lsof -nP -iTCP -sTCP:LISTEN`): 127.0.0.1:9785 -> PID 3072; 127.0.0.1:9734 -> PID 3175; 127.0.0.1:9748 -> PID 3243. Nothing listening on 8781, 8785-8799 or other 97xx ports. No uvicorn/agentboard server/tests.test_ui_stub.server/demo_agent/node --test/pytest processes found.

## 2. Killed
SIGTERM only, explicit PIDs: `kill 3072 3078 3079 3080 3082 3087 3110 3175 3179 3180 3181 3183 3187 3228 3243 3247 3248 3249 3251 3255 3286` (21 PIDs). No SIGKILL needed. The three crashpad_handler PIDs (3074, 3177, 3245) were not signalled; they exited by themselves when their monitored Chrome died. No pkill/killall/pattern kills used.

## 3. AFTER (about 5 s later)
- `ps` for PIDs 3072/3074/3175/3177/3243/3245 and any child of 3072/3175/3243: empty.
- Any process with `remote-debugging-port` or `cdp-8gDH0I|cdp-LVwMAV|cdp-KWrIsA` in its command: 0.
- Listening sockets now: only macOS ControlCenter (:5000, :7000) and rapportd (:52060). Ports 9785, 9734, 9748 are free.

## 4. Not touched / ambiguous
- PID 24872 (zsh -c ... `cd .../AgentBoard/graphify-out && until [ -f /private/t...`), PPID 76216 (the current Claude Code session), etime ~13 min: a wait-loop from the orchestrating session; matched my "agentboard" grep only via its path. Left alone.
- User's own Chrome (root PID 56616, `--restart`, no `--headless`, default profile, running ~1 day; helpers, crashpad 56625, PasswordManagerBrowserExtensionHelper 56652, renderers): untouched.
- Claude.app (75924 main, 75937 crashpad, 75963 renderer, 76215/76216 claude-code CLI, Helper node services): untouched.
- Temp profile dirs `/var/folders/.../T/cdp-8gDH0I`, `cdp-LVwMAV`, `cdp-KWrIsA` remain on disk (not deleted; no rm was performed).

## 5. Confirmation
Only the 21 PIDs above were signalled. After the kill, the user's Chrome (56616), Claude.app (75924) and the Claude Code session (76216) were still running with unchanged elapsed times.

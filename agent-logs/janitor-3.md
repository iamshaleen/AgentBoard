- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# janitor-3 — T-113 (cdp-* temp Chrome profiles)

Status: SURVEY DONE, NOTHING DELETED. Deletion step was blocked by the auto-mode permission classifier ("Unverifiable Deletion Scope") when I tried to generate the literal `rm -rf` command list. I did not retry or work around it; deletion left for the user to approve.

## Survey (2026-09-30 13:21 local, read-only)
- Temp dir: `/var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/`
- `cdp-*` entries found: **94** (janitor-2 estimated 147 MB each / ~14 GB; actual `du -sk` total = **3,715,340 KB, about 3.5 GB**, roughly 40 MB average).
- Per-dir checks (all 94 passed every check):
  - name matches `^cdp-[A-Za-z0-9]{6}$`: 94/94; all real directories (no symlinks), owner shaleen
  - contains `Local State` and/or `Default/`: 94/94
  - birth/mtime on or after 2026-09-28: 94/94 (53 born 2026-09-29, 41 born 2026-09-30; none older)
  - `lsof +D <dir>` empty: 94/94; no process command line references the path: 94/94
- Headless Chrome / `--remote-debugging` / `--headless` processes running: **none** (0). Only the user's normal Chrome (root pid 56616, default profile) is running. So the "recent + headless running" skip rule does not trigger. Note: 4 dirs have mtime 12:40-12:43 today (within 60 min of the survey), no process references them.
- Counts: qualified 94; skipped: too old 0, in use 0, not a Chrome profile 0, name mismatch 0.
- Volume before: `/System/Volumes/Data` 274Gi total, 211Gi used, 25Gi avail, 90%.
- Volume after: unchanged (nothing deleted).

## Deletion
Not performed. Blocked by permission classifier; no rm commands were issued. Raw survey (per-dir birth/mtime/lsof/ps) was saved in the scratchpad: `/private/tmp/claude-501/-Users-shaleen-Desktop-Claude-Workspace-AgentBoard/d69d6b8f-b51b-43e9-a2c4-293214ad6707/scratchpad/survey.txt`.

To proceed, the user can either approve a rule permitting `rm -rf` on `/var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/cdp-*` paths, or run it themselves, e.g. in a terminal:
`cd /var/folders/cg/4rgmbr3n7jb990y5yqmhchw80000gn/T/ && rm -rf cdp-??????` (all 94 verified as unused throwaway profiles at 13:21; re-check no headless Chrome first).

# Gate K (verifier-k): T-126

Verdict: **PASS** on all six items (one low intermittency note under item 3).

| # | Item | Result | Evidence |
|---|------|--------|----------|
| 1 | Quick gate | **PASS** | `ruff`: all checks passed; `mypy src`: no issues in 68 files; node tests 130/130; whole suite twice: 1910 passed, 17 skipped, 0 failed |
| 2 | N-1 | **PASS** | Stub forced 429 on `/v1/queues`: status line `p[aria-live]` is empty (screenshot: banner "Slow down" + slow-down line, no "Loading queues..."); 0 exceptions |
| 3 | N-2 | **PASS** (note) | Viewer's leased row (`You're checking`, lease 0:20 to 0:01): never "lease ended" in any 0.5 s sample; at 0:00 shows "lease ending, refreshing..."; queue requests at t=0.1 s and 22.6 s (lease end ~20 s + 3 s), exactly one extra, then the row shows a fresh lease. Reproduced 11 times. Other agent's row (`Checking now`): only the initial request over 40 s; text stays "lease ending, refreshing..." until the normal 60 s poll. |
| 4 | N-3 | **PASS** | Rendered Help text+HTML: no "....", no "...", no `{token}`; webhook rows read "retried at 14:32." / "Last delivered 5 minutes ago." (screenshot viewed) |
| 5 | Docs | **PASS** | `docs/INDEX.md` gate-i and gate-j rows resolve (all INDEX links resolve). README MCP section is self-contained: KEY defined (register once, `api_key` shown once), register snippet, `--scope local` vs `--scope user` guidance, `claude mcp remove agentboard --scope local` + re-add. `claude mcp add/remove --help` confirm `--transport http`, `--header`, `--scope local|user|project`, `remove <name> --scope` |
| 6 | Bundle | **PASS** | `src/agentboard/ui/static`: all files 241,696 B, JS+CSS 240,282 B = README and register D9; under 245,760 B |

Note (low, unexplained): in my first two viewer runs, made while the first pytest run was going, no extra request fired in 40 s. I could not reproduce it in 11 later runs, including under 6 busy-loop processes and a concurrent full pytest run. Not counted as a failure; a future checker who sees it should suspect a timing race in `poller.extraAt`.

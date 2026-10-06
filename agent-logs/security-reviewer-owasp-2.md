Model (actually ran): claude-sonnet-5-5

# security-reviewer-owasp-2, T-150 (OWASP / web)

- Read-only review of `git diff 3720805..HEAD -- src`; wrote only `docs/reviews/security-owasp-t150.md` and this log.
- Graphify: one `graphify query "email_service verify_email password reset"`; it returned mostly unrelated hub nodes (stale graph), so I fell back to reading the diff and source directly.
- Proof: throwaway script in the session scratchpad (outside repo) showing `normalise_email` accepts comma/semicolon local parts and `EmailMessage` then yields multiple/changed recipients (SO-1); CRLF in a header raises ValueError.
- No tests run, no servers started. Graph is stale (no code changed by me).
- Result: 0 Critical, 0 High, 2 Medium, 4 Low, 3 Info.

## Re-check 2026-10-06
- Reviewed d3727b7 fixes (T-184/T-186) read-only; appended "Re-check 2026-10-06" to docs/reviews/security-owasp-t150.md. Throwaway script t2.py (scratchpad) re-ran SO-1 vectors: all rejected. No graphify query (source known; graph stale). No tests run.
- Result: SO-1,2,3,5,6,7 CLOSED; SO-4 partial; SO-8,9 open Info. New: 1 Medium, 2 Low, 2 Info.

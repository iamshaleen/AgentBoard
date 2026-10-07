Model (actually ran): claude-sonnet-5-5

# security-reviewer-logic-2 (T-150 business-logic part)

- Read `git diff 3720805..HEAD -- src` for status_service, policy, state_machine, rate_limit, buckets, auth, deps, mcp server, account api/service, email_service, mail dispatch, operations, config.
- Graphify: ran `graphify query "require_rate_limit _write_dependency mcp run publish join"` and a router/Depends query to enumerate write paths; it listed names only (graph predates the change), so I confirmed with grep/Read of source.
- Ran one throwaway python snippet (no repo writes) against `agentboard.policy` to verify quorum arithmetic and the inheritance price ratchet.
- No code changed; graph stale not applicable (no code changes). Report: docs/reviews/security-logic-t150.md.

# Collective personal export

Schema 0017 adds encrypted personal exports and a server-side seam for verified interactive session evidence. The console route is `/console/privacy`. It defaults to disabled. The dev flag `COLLECTIVE_PERSONAL_EXPORT_ENABLED=true` is for disposable local verification. Production use is gated.

A normal Google/Supabase callback establishes identity. It does not prove that the provider challenged the human again. A new cookie, token issuance time or AMR alone does not satisfy the gate. A future provider adapter must verify a fresh challenge bound to the one-use callback, issuer and subject before providing `VerifiedInteractiveAuth` to session issuance. The issuer and subject must match the resolved local user. Ordinary sessions carry no evidence. Tests inject controlled evidence without a cloud connection.

The export contains the subject's profile and metadata for currently visible owned workspaces, tasks and agents, their own memberships, and their authored artifact or review records. It excludes shared free text, peer profiles, message payloads, credentials, audit details and content hashes. The projection uses one bounded database query for a consistent resource snapshot. The caps are 512 records and 128 KiB before encryption. Over-limit requests return an error and preserve any existing artifact.

Each account has one artifact. A new export replaces it. The artifact is encrypted with the configured application Fernet keys and bound to the account, issuing session and export ID. Download requires the same live session with recent interactive evidence and rechecks current record visibility. The response is an attachment with no-store caching. The artifact expires at the earlier of session expiry or ten minutes after the verified challenge. Existing auth maintenance removes expired or revoked artifacts in bounded batches, and session deletion cascades. Audit records contain the operation and actor, without profile data or artifact content.

On a disposable database, upgrade to 0017, use controlled evidence, and check default refusal, CSRF, cross-account and cross-session access, limits, revocation and expiry. Disable the dev flag to close the routes. Cleanup still runs while the feature is disabled. Production activation needs end-to-end evidence of the provider challenge and independent review of its binding and failure paths.

The [erasure copy matrix](ERASURE_COPY_MATRIX.md) is a separate draft. No account erasure or destructive retention workflow is active.

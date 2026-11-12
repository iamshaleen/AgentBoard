# Local expiry and restore verification

Schema 0018 adds an index for global A2A expiry and a typed operator sweep audit action. The operator and the A2A send path use the same inclusive expiry selector. Send still limits deletion to its workspace and prioritizes the expired request it is about to replay. Existing live requests retain their original exchange ID. An expired request follows the existing new-exchange behavior.

## Schedule a bounded local sweep

For a disposable database, set `COLLECTIVE_ENV=dev` and the operator-only `COLLECTIVE_RETENTION_DATABASE_URL`. Use a disposable SQLite URL or a loopback PostgreSQL URL with the existing `collective_runtime` login. The local command reuses the application permissions used by lazy A2A expiry. A dedicated production maintenance credential and its least-privilege grants are pending review. The current PostgreSQL command requires `collective_runtime` for rehearsal. Use of the reserved `collective_maintenance` role requires a separate change to the command and grants. Run this command from an operator scheduler if recurring local cleanup is needed.

```sh
python -m agents_collective.admin retention-sweep
```

One invocation removes up to 50 expired A2A exchanges and 100 expired or revoked export artifacts. The same export selector remains in the existing auth cleanup job. The sweep uses a single UTC cutoff across bounded transaction retries. It prints counts and records a metadata-only audit action when rows are removed. Repeating an invocation after commit can safely drain remaining expired rows. Audit rows, checkpoint ranges and receipt history are outside this sweep.

## Gate a disposable restore before starting traffic

Enable `COLLECTIVE_RESTORE_GATE_ENABLED=true` in a dev application process. Configure the following with inputs retained independently of the restored database.

- `COLLECTIVE_RESTORE_CHECKPOINT_KEY_ID` and `COLLECTIVE_RESTORE_CHECKPOINT_PUBLIC_KEY_FILE` identify the trusted Ed25519 verifier key. The app needs no private key or checkpoint writer credential.
- `COLLECTIVE_RESTORE_CHECKPOINT_PIN_FILE` contains the independently retained head JSON with `epoch`, `last` and `digest`. `COLLECTIVE_RESTORE_CHECKPOINT_TEST_DIR` contains the simulated checkpoint objects.
- `COLLECTIVE_RESTORE_SUPPRESSION_JOURNAL_FILE` contains a version-1 JSON object with `version`, `head` (the same independently pinned head), and `entries` (a list of opaque subject UUIDs). Set `COLLECTIVE_RESTORE_SUPPRESSION_JOURNAL_SHA256` from an independently retained digest of the exact journal bytes. An independently reviewed empty journal is the only supported startup case in this slice.

Startup requires the database audit tail epoch and sequence to equal the independent pin. A committed but unpublished suffix blocks startup. Keep all database writers stopped during restore verification. Startup then verifies the exact restored checkpoint head against the pin, recomputes projected roots from the application database and checks the simulated sink. It verifies the journal before OAuth startup and keeps HTTP closed until application startup succeeds. Missing, modified, stale or inconsistent inputs block startup. Any nonempty journal also blocks startup. Suppression replay and erased-identity refusal need separate implementation before such a restore can serve traffic.

Keep the gate enabled during the rehearsal and refresh the independent inputs if the verified head changes. The gate is opt-in and dev-only. A successful check verifies the local simulation. Production restore authority, retention-locked external storage and suppression replay remain pending.

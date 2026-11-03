# P3a4 implementation plan review provenance

Parent-supplied independent plan-review dispatch: `gpt-6-astra`; gstack `/plan-eng-review`. Supplied receipt source `/tmp/p3a4-implementation-e35gaqlg/PLAN_REVIEW-r2.md`. This is a provenance copy, not a newly performed review or model self-attestation. The implementation coder read both the original findings and the re-review before editing.

The original review of hash `70bd33b9175d1f7552b8ddb9a606b286989da43512833044550b825211b27a83` required four corrections: portable non-null receipt actor/target identity; expected membership generation on revoke; retained raw credential with post-lock revalidation for bearer and console; current creator/admin cancel permission before historical receipt disclosure.

Exact supplied re-review follows:

# P3a4 implementation plan re-review

**Approved for implementation.** Verified IMPLEMENTATION_PLAN.md SHA-256 `cb4049ab1793759d239e59e8490d3fd0dd843629454675baa22db2b84697eaac`. Targeted gstack /plan-eng-review of the four previously required corrections.

| Finding | Resolution and planned regression evidence |
|---|---|
| Receipt identity | Steps 1 and 4 use a non-null server-derived actor key and bind the fingerprint to task and attempt. Step 9 covers direct duplicate human insertion, cross-target conflict, same-member agent isolation and concurrent identical human keys. |
| Grant revoke | Steps 2 and 6 require the expected membership generation and restrict deletion to owned matching rows and requested permissions. Step 9 covers a stale form after regrant and matching removal after membership loss. |
| Post-wait freshness | Steps 3 and 6 retain the original credential and revalidate under the existing lock order in the same transaction before disclosure or effects. Step 9 isolates credential expiry from lease expiry for bearer and console requests, including exact replay, with actual PostgreSQL blocking and file-backed SQLite serialization. |
| Cancel replay | Step 4 requires current creator/admin/owner authority before receipt disclosure. Step 9 pairs denial after a noncreator admin's downgrade with successful exact terminal replay by an authorized creator, checking for duplicate effects. |

All four findings are closed at the plan stage. No further plan corrections required. Implementation and execution of the specified two-store tests remain pending.

Implementation, finished-code review, full verification and operational acceptance are separate stages. No such results are implied by plan approval. Graph stale relative to implementation.

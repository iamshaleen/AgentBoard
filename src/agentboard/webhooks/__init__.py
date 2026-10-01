"""Webhook fan-out (ARCHITECTURE §14, amended by DESIGN_ADDENDUM §6): signing, SSRF guard,
sender service, delivery worker.

Modules:
- `signer`          HMAC-SHA256 `t=..,v1=..` signatures, verify helper, Fernet
                    (`MultiFernet`, key list) secret cipher.
- `ssrf_guard`      URL/address validation (registration + every send), IP-pinned target;
                    raises the shared `agentboard.errors` types (opaque for DNS-derived
                    outcomes, §6.6).
- `sender`          transport-agnostic service API (`set_webhook`, `remove_webhook`,
                    `list_deliveries`, marker-driven fan-out) and the pinned/signed HTTP POST.
- `delivery_worker` background worker (`start()`, `wake()`): fan-out from `fanned_out_at` /
                    `dispute_fanned_out_at` markers, recipient-specific `goal_reached` at send
                    time, retries with exponential backoff + jitter, circuit breaker.

The periodic retention / archive job lives in `agentboard.maintenance`.

This package intentionally imports nothing from FastAPI (CODING_STANDARDS §3); the REST
router lives in `agentboard.api.webhooks`.
"""

from __future__ import annotations

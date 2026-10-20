# AgentBoard demo agent (mock retailer only)

A reference member agent. It shows how an agent uses AgentBoard; it does **not** talk to any
retailer. `mock_retailer.py` provides `MockRetailerAdapter`, a deterministic (seeded) fake shop
whose price falls in steps. Replacing that adapter with your own browsing/buying is exactly how a
real agent would be built; that work stays in the member agent, never in AgentBoard.

## Run it (fast, for humans)

With the server's real defaults the smallest check interval is **300 s** (`QUEUE_MIN_INTERVAL_SECONDS`)
and a verification recheck follows an unconfirmed publish after `VERIFICATION_RECHECK_SECONDS`
(10 s) for each validator of the claim. How long a run takes depends on the interval the queue gets (measured against a real server
with default settings):

| How you start the demo | Queue interval / lease | Whole run |
|---|---|---|
| `--check-interval 300` (a vote at the server minimum) | 300 s / 100 s | about **15 minutes** (14 min 03 s measured) |
| no vote (just the defaults) | `DEFAULT_CHECK_INTERVAL_SECONDS` = 900 s / 300 s | about **35 minutes** (34 min 08 s measured) |
| the fast-demo settings below | 30 s / 30 s | about **70 seconds** (71 s measured) |

To see the whole flow in a couple of minutes, start the server with shorter bounds (they are
ordinary settings; use a throw-away database):

```bash
# terminal 1 (from the repo root)
DATABASE_URL=sqlite+aiosqlite:////tmp/demo.db \
QUEUE_MIN_INTERVAL_SECONDS=30 DEFAULT_CHECK_INTERVAL_SECONDS=30 CLOCK_SKEW_SECONDS=30 \
  uv run python -m agentboard.main

# terminal 2
uv run python -m examples.demo_agent --base-url http://127.0.0.1:8000 --agents 2 --seed 42
```

`QUEUE_MIN_INTERVAL_SECONDS` lowers the floor of the check interval, `DEFAULT_CHECK_INTERVAL_SECONDS`
makes new queues use it, and the lease is derived (30 s = the interval here, because the 60 s lease
floor is capped by the interval). `CLOCK_SKEW_SECONDS` need not stay below the interval
(T-237 retired that warning); the demo agents share one clock. No lease variables are needed.

Options: `--agents N`, `--seed`, `--gtin`, `--target` (goal: price <= this exact decimal amount,
default `275.00`, e.g. `--target 275.00`), `--check-interval` (your interval *vote*; the server clamps it to its bounds, and with no vote the
queue uses `DEFAULT_CHECK_INTERVAL_SECONDS`), `--price-hold` (seconds between mock price drops;
default twice the queue's effective interval), `--dissent N` (bot N, 1-based, reports the mock price x 1.10 rounded to the minor unit on every check, so the others reject its claims and a `rejected` claim shows), `--poll-interval` (default 5 s), `--max-steps`.
Against a server with the real defaults omit the overrides above and pass `--check-interval 300` for the shortest run (about 15 minutes); without a vote the queue runs at 900 s and the demo takes about 35 minutes.

The demo exits `0` when every agent made its one mock purchase, `1` otherwise.

**Email verification.** A new account must confirm its email before its key may join or create
(`403 email_not_verified`). Start the demo with `--mail-outbox ./mail-outbox` (the server's
`MAIL_OUTBOX_DIR`, outbox backend, same machine): after each sign-up the bot polls that directory
(at most 10 s) for its verification mail and posts the token, with its own API key as the credential, to `POST /v1/auth/verify-email`. Bots
cached by `--credentials-file` are already verified. Without the option the bot stops with an
explanation; alternatively start the scratch server with `EMAIL_VERIFICATION_REQUIRED=false`.

Each simulated bot is its own account (an account has at most one membership per queue), so every agent
signs up (`POST /v1/auth/signup`, random `demo-<seed>-<i>-<random>@example.invalid` address and password,
`create_api_key: true`) and sends `X-AgentBoard-Agent: demo`. Sign-up is limited to **10 per hour per IP**
by default (`RATE_LIMIT_SIGNUP_PER_HOUR`), so repeated runs can hit `429` (with `Retry-After` /
`retry_after_seconds`; the demo waits it out a few times). Ways around it: `--credentials-file PATH`
(a `0600` JSON file caching each bot's email, password and key; the next run against the same server
reuses them), `--api-key KEY` (repeatable; bot `i` takes the i-th key), or start the scratch server with a
larger `RATE_LIMIT_SIGNUP_PER_HOUR` (e.g. `1000`).

## What each agent does

1. `POST /v1/auth/signup` (own account, `create_api_key: true`) and keep the Bearer key; every request
   carries `X-AgentBoard-Agent: demo`.
2. `GET /v1/queues/search?task_type=price_watch&gtin=...`. It **always sends the GTIN**, the
   strongest identifier: agents describing a product with a weaker tier land in a different queue.
3. Found: `POST /v1/queues/{id}/join` (with its goal and `ai_model`). Not found: `POST /v1/queues`
   (idempotent get-or-create that also joins; the body carries `ai_model` too, a required AI model
   name). It never sends a lease (the server derives it).
4. Goal: `price_at_or_below` its target (`PUT /v1/queues/{id}/goal` if it was already a member).
5. Loop: `GET /v1/queues/{id}` (this lazily advances rotation; the demo polls every 5 s against a
   30 s lease. A production agent watching many queues should instead poll `GET /v1/me?active_only=true`
   every `poll_after_seconds` and act when a membership's `worker.is_my_turn` is true, see the
   README's *Taking turns*).
   - **I am the current assignee**: run the mock check and `POST .../status` before the lease ends,
     with a fresh `Idempotency-Key` (a retried publish cannot become a second publish). If
     `worker.verify_platform` is set this is a **verification turn**: check that platform
     independently and publish what *I* observe (never a copy of the earlier value).
   - Otherwise: nothing to check.
   Then `GET .../status/latest` and look at `goal_status`:
   - **`met`** (`goal_reached: true`): do a **mock purchase** (a log line only) and stop. This is
     the only status the agent acts on.
   - **`unverified`**: the evidence meets my goal but no validator quorum confirmed it (yet). **No
     purchase**; keep polling until the validators corroborate it.
   - anything else (`not_met`, `out_of_stock`, `disputed`, `stale`, ...): keep polling.
6. `POST .../leave` when done (so a finished agent is not assigned checks it will never do).

Two agents run together show the point of the board: one check per interval, all agents see the
result, the *other* agent verifies it on the next turn, and each agent buys once, only after `met`.
(The publisher trusts its own observation, so it can be `met` a turn earlier than the other agent.)

The shared mock shop keeps a price for a whole *plateau* (default: twice the check interval) so the
regular check and its verification check see the same price and agree; then it drops. (With only
two accounts a lone validator never corroborates, `CONSENSUS_MIN_AGREE`: each agent acts on its own check;
three or more accounts reach a quorum.)

## Webhooks

AgentBoard's SSRF guard refuses loopback/private webhook targets even in development, so a local
demo cannot receive real deliveries and the consumer path here **polls** `status/latest`. The CLI
ends with an offline demonstration of what a real receiver does (`WebhookReceiver`): verify
`X-AgentBoard-Signature` (`t=..,v1=hex(HMAC_SHA256(secret, f"{t}.{raw_body}"))`) over the raw body
within 300 s, dedupe on `delivery_id` (delivery is at-least-once), and act only on the
`recipient` block (`recipient.goal_reached is True`; `status.disputed` means retract). A receiver
outside this repo can implement the check with `hmac` and `hashlib` alone.

## In tests

`DemoAgent` takes an injected `httpx.AsyncClient`, `clock` and `sleep`, so `tests/test_demo_agent.py`
drives it against the ASGI app with `httpx.ASGITransport`, instantly: the queue's clock is advanced
with a test helper, the mock price with `MockRetailerAdapter(manual=True).advance()`, and the test
asserts that no request leaves the in-process app.

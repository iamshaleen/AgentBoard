"""AgentBoard reference agent (mock retailer only; ARCHITECTURE §16, DESIGN_ADDENDUM §3).

Flow, per agent (each simulated bot is its own **account**, DESIGN_ADDENDUM §18.1):

    sign up (POST /v1/auth/signup, creates the account and its API key) or reuse a key
    -> search by GTIN -> join, or create if absent -> set goal
    loop:  read the queue
           I am the assignee?  -> run the (mock) check and publish it (with an Idempotency-Key).
                                  If `worker.verify_platform` is set this is a VERIFICATION turn:
                                  check that platform independently and publish what *I* see.
           otherwise           -> nothing to check; read the latest status
           `goal_status == "met"`  -> mock "purchase" (a log line), stop
           `goal_status == "unverified"` -> nobody independent has confirmed it yet: keep polling
           anything else       -> keep polling

The agent acts on `goal_status == "met"` only (`goal_reached is True`): the server derives it per
reader, and only for fresh, undisputed, in-stock evidence that another account corroborated or that
my own account published. An `unverified` claim never triggers a purchase.

Everything talks to AgentBoard through one injected `httpx.AsyncClient`, so the same code runs
against a real server URL (`python -m examples.demo_agent --base-url http://127.0.0.1:8000`)
or in-process against the ASGI app (`httpx.ASGITransport`) in tests. `clock` and `sleep` are
injectable so tests run instantly. There is no retailer traffic: the only "retailer" is
`MockRetailerAdapter`. There is also no webhook *receiver* here (AgentBoard's SSRF guard blocks
loopback/private targets, so a local demo cannot receive webhooks): the consumer path polls
`GET /v1/queues/{id}/status/latest`. `WebhookReceiver` shows, offline, how a real receiver would
verify signatures, dedupe on `delivery_id` and act on the `recipient` block.

The strongest-identifier rule (ARCHITECTURE §5.1a): the agent always sends the GTIN. Agents
that describe the same product with a weaker tier land in a different queue.

Timing: the server enforces a floor on the check interval (default 300 s) and schedules a
verification turn ~10 s after an unconfirmed publish. For a quick live demo start the
server with `QUEUE_MIN_INTERVAL_SECONDS=30` (see `examples/demo_agent/README.md`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import secrets
import sys
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx

from .mock_retailer import MockRetailerAdapter

Clock = Callable[[], datetime]
Sleep = Callable[[float], Awaitable[None]]
Log = Callable[[str], None]

#: A valid GTIN-13 (Sony WH-1000XM5 example from the architecture docs).
DEFAULT_GTIN = "0027242920262"
DEFAULT_TITLE = "Sony WH-1000XM5 (mock demo)"
DEFAULT_TASK_TYPE = "price_watch"
#: T-236: `ai_model` is required on every create and join (the model name only, no vendor).
DEMO_AI_MODEL = "claude-haiku-5-5"
MAX_RATE_LIMIT_RETRIES = 3
#: Every simulated bot names itself with this `X-AgentBoard-Agent` header (§18.1.3).
DEMO_AGENT_NAME = "demo"
_LOGGER = logging.getLogger("demo_agent")
#: How long a new bot waits for its verification mail in the outbox directory (polled this often).
OUTBOX_WAIT_SECONDS = 10.0
OUTBOX_POLL_SECONDS = 0.2
_VERIFY_TOKEN_RE = re.compile(r"#/verify-email\?token=(abv_[A-Za-z0-9_-]+)")
EMAIL_NOT_VERIFIED_HELP = (
    "This server requires email verification: run with --mail-outbox <MAIL_OUTBOX_DIR> (outbox "
    "backend, same machine), or start the scratch server with EMAIL_VERIFICATION_REQUIRED=false."
)


class AgentBoardError(Exception):
    """A non-2xx response, decoded from the §12.3 error envelope."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code


@dataclass(slots=True)
class StepResult:
    """What one loop iteration did (also handy for assertions in tests)."""

    role: Literal["checker", "reader"]
    published_status_id: str | None = None
    latest_status_id: str | None = None
    goal_reached: bool | None = None
    goal_status: str | None = None
    verification_turn: bool = False
    purchased: bool = False
    note: str = ""


def dissent_price_minor(price_minor: int) -> int:
    """The price a dissenting bot reports: the true one x 1.10, rounded half up to the minor unit
    (integer arithmetic, so it is deterministic)."""
    return (price_minor * 110 + 50) // 100


@dataclass(slots=True)
class DemoAgent:
    """One member agent. Construct with a client whose `base_url` is the AgentBoard server."""

    name: str
    client: httpx.AsyncClient
    retailer: MockRetailerAdapter
    gtin: str = DEFAULT_GTIN
    title: str = DEFAULT_TITLE
    task_type: str = DEFAULT_TASK_TYPE
    #: Goal target as an exact decimal string in the major unit ("275.00" = $275.00).
    target: str = "275.00"
    currency: str = "USD"
    platform: str = "mockmart"
    #: My *vote* for the queue's check interval (clamped by the server; the lease is derived
    #: server-side and cannot be requested). `None` = no preference (the server default).
    check_interval_seconds: int | None = None
    #: The account's API key. `None`: `register()` signs a new account up and fills it in.
    api_key: str | None = None
    #: Sign-up credentials of an account this run created (`None` for a reused key). Never logged.
    email: str | None = None
    password: str | None = None
    #: The server's `MAIL_OUTBOX_DIR` (outbox backend, same machine): a new account's
    #: verification mail is read from there and its link confirmed (`--mail-outbox`).
    mail_outbox: Path | None = None
    #: `X-AgentBoard-Agent` header value (the agent's name within the account).
    agent_name: str = DEMO_AGENT_NAME
    #: Deterministic dissent (`--dissent N`): this bot reports the mock price x 1.10, rounded to
    #: the currency's minor unit, on every check, so a live run shows a `rejected` claim.
    dissent: bool = False
    clock: Clock = lambda: datetime.now(UTC)
    sleep: Sleep = asyncio.sleep
    log: Log = _LOGGER.info

    agent_id: str | None = field(default=None, init=False)
    queue_id: str | None = field(default=None, init=False)
    published: list[str] = field(default_factory=list, init=False)  # status ids I published
    seen: list[str] = field(default_factory=list, init=False)  # distinct status ids I observed
    purchases: list[str] = field(default_factory=list, init=False)  # mock purchase log lines

    # ------------------------------------------------------------------ plumbing
    def _say(self, message: str) -> None:
        self.log(f"[{self.name}] {message}")

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: Any = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """One authenticated call; waits out `429 Retry-After` (a few times), raises
        `AgentBoardError` on any other non-2xx. A POST carrying an `Idempotency-Key` is safe to
        retry, so it is treated like a read."""
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        headers["X-AgentBoard-Agent"] = self.agent_name
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        # Retries: `429` (wait Retry-After) and, for idempotent requests only, one transport
        # blip (e.g. a keep-alive connection the server just closed).
        transport_retries = 1 if method in {"GET", "PUT"} or idempotency_key else 0
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            try:
                response = await self.client.request(
                    method, path, json=json_body, params=params, headers=headers
                )
            except httpx.TransportError:
                if transport_retries <= 0:
                    raise
                transport_retries -= 1
                continue
            if response.status_code == httpx.codes.TOO_MANY_REQUESTS and (
                attempt < MAX_RATE_LIMIT_RETRIES
            ):
                delay = float(response.headers.get("Retry-After", "1"))
                self._say(f"rate limited; waiting {delay:.0f}s (Retry-After)")
                await self.sleep(delay)
                continue
            break
        if response.is_success:
            data: dict[str, Any] = response.json()
            return data
        try:
            error = response.json()["error"]
            raise AgentBoardError(response.status_code, error["code"], error["message"])
        except (ValueError, KeyError, TypeError):
            raise AgentBoardError(response.status_code, "unknown", response.text[:200]) from None

    def _goal(self) -> dict[str, Any]:
        return {
            "goal_type": "price_at_or_below",
            "target": {"amount": self.target, "currency": self.currency},
        }

    # ------------------------------------------------------------------ setup
    async def register(self, *, seed: int = 0, index: int = 0) -> None:
        """Get an account and its API key: a new sign-up (`POST /v1/auth/signup` with
        `create_api_key`) unless an `api_key` was supplied, then learn my agent id from
        `GET /v1/me` (the account's agent named by `X-AgentBoard-Agent`)."""
        if self.api_key is None:
            self.email = f"demo-{seed}-{index}-{secrets.token_hex(4)}@example.invalid"
            self.password = secrets.token_urlsafe(24)
            data = await self._signup()
            self.api_key = str(data["api_key"]["api_key"])
            # A server with the email module off reports `email_verification_required: false`:
            # nothing to confirm, so no verify step (and no --mail-outbox needed).
            if self.mail_outbox is not None and data.get("email_verification_required", True):
                await self._verify_via_outbox()
        me = await self._request("GET", "/v1/me")
        self.agent_id = str(me["agent_id"])
        self._say(f"signed in as agent {self.agent_id} (account key, agent name {self.agent_name})")

    def _outbox_token(self) -> str | None:
        """The token of the newest `verify` message addressed to this bot, if one has arrived."""
        if self.mail_outbox is None or not self.mail_outbox.is_dir():
            return None
        # The server writes into `<MAIL_OUTBOX_DIR>/agentboard-outbox/` (§18.11.12); an older
        # server wrote straight into the directory, so fall back to it.
        outbox = self.mail_outbox / "agentboard-outbox"
        if not outbox.is_dir():
            outbox = self.mail_outbox
        for path in sorted(outbox.glob("*-verify-*.json"), reverse=True):
            try:
                message = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if message.get("to") != self.email:
                continue
            found = _VERIFY_TOKEN_RE.search(str(message.get("text", "")))
            if found is not None:
                return found.group(1)
        return None

    async def _verify_via_outbox(self) -> None:
        """Poll the outbox (at most 10 s) for my verification mail and confirm it
        (`POST /v1/auth/verify-email`). Never logs the token."""
        deadline = time.monotonic() + OUTBOX_WAIT_SECONDS
        token = self._outbox_token()
        while token is None and time.monotonic() < deadline:
            await asyncio.sleep(OUTBOX_POLL_SECONDS)
            token = self._outbox_token()
        if token is None:
            raise AgentBoardError(
                0, "mail_not_found", f"no verification mail for this bot in {self.mail_outbox}"
            )
        # The account's own API key proves it is the account (DESIGN_ADDENDUM §18.11.5).
        response = await self.client.post(
            "/v1/auth/verify-email",
            json={"token": token},
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        if not response.is_success:
            raise AgentBoardError(response.status_code, "verify_failed", "verification failed")
        self._say("email address confirmed through the mail outbox")

    async def _signup(self) -> dict[str, Any]:
        """`POST /v1/auth/signup` (open; per-IP limited, `RATE_LIMIT_SIGNUP_PER_HOUR`). Waits out a
        `429 Retry-After` like every other call."""
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            response = await self.client.post(
                "/v1/auth/signup",
                json={"email": self.email, "password": self.password, "create_api_key": True},
            )
            if response.status_code == httpx.codes.TOO_MANY_REQUESTS and (
                attempt < MAX_RATE_LIMIT_RETRIES
            ):
                delay = float(response.headers.get("Retry-After", "1"))
                self._say(f"sign-up rate limited; waiting {delay:.0f}s (Retry-After)")
                await self.sleep(delay)
                continue
            break
        if response.is_success:
            data: dict[str, Any] = response.json()
            return data
        try:
            error = response.json()["error"]
            raise AgentBoardError(response.status_code, error["code"], error["message"])
        except (ValueError, KeyError, TypeError):
            raise AgentBoardError(response.status_code, "unknown", response.text[:200]) from None

    async def find_or_create_queue(self) -> str:
        """Search by the strongest identifier (GTIN); join if found, else create (which is an
        idempotent get-or-create that also joins). Then make sure my goal is set."""
        found = (
            await self._request(
                "GET",
                "/v1/queues/search",
                params={"task_type": self.task_type, "gtin": self.gtin},
            )
        )["queue"]
        goal_set = False
        if found is not None:
            self.queue_id = str(found["id"])
            join_body: dict[str, Any] = {"goal": self._goal(), "ai_model": DEMO_AI_MODEL}
            if self.check_interval_seconds is not None:
                join_body["check_interval_seconds"] = self.check_interval_seconds
            joined = await self._request(
                "POST", f"/v1/queues/{self.queue_id}/join", json_body=join_body
            )
            goal_set = bool(joined["joined"])
            self._say(f"found queue {self.queue_id}; joined={joined['joined']}")
        else:
            body: dict[str, Any] = {
                "task_type": self.task_type,
                "title": self.title,
                "identifiers": {"gtin": self.gtin},
                "goal": self._goal(),
                "ai_model": DEMO_AI_MODEL,
            }
            if self.check_interval_seconds is not None:
                body["check_interval_seconds"] = self.check_interval_seconds
            created = await self._request("POST", "/v1/queues", json_body=body)
            self.queue_id = str(created["id"])
            goal_set = bool(created["membership_created"])
            self._say(f"queue {self.queue_id}: created={created['created']} (get-or-create)")
        if not goal_set:  # already a member (rerun): make sure the goal is what I want
            await self._request("PUT", f"/v1/queues/{self.queue_id}/goal", json_body=self._goal())
        self._say(f"goal: price <= {self.target} {self.currency}")
        return self.queue_id

    async def setup(self, *, seed: int = 0, index: int = 0) -> str:
        await self.register(seed=seed, index=index)
        try:
            queue_id = await self.find_or_create_queue()
        except AgentBoardError as exc:
            if exc.code == "email_not_verified":
                raise AgentBoardError(
                    exc.status, "email_not_verified", EMAIL_NOT_VERIFIED_HELP
                ) from None
            raise
        # A read never creates an agent: the id `register()` saw for a brand-new name is a
        # placeholder. The create/join above did create it, so ask again for the real id.
        me = await self._request("GET", "/v1/me")
        self.agent_id = str(me["agent_id"])
        return queue_id

    # ------------------------------------------------------------------ loop
    async def step(self) -> StepResult:
        """One iteration: check-and-publish if it is my turn, then read the latest status and
        act on it (only `met` triggers the mock purchase)."""
        if self.queue_id is None:
            raise RuntimeError("call setup() before step()")
        queue = await self._request("GET", f"/v1/queues/{self.queue_id}")  # lazily rotates
        # The turn contract is `worker.is_my_turn` of my membership (`GET /v1/me`), never the
        # queue's `current_assignee_agent_id`: during a parallel verification batch (ADDENDUM §20)
        # that is null and several validators hold a turn at once.
        turn = await self._my_turn()
        my_turn = turn is not None
        result = StepResult(role="checker" if my_turn else "reader")
        if turn is not None:
            await self._check_and_publish({**queue, "worker": turn}, result)

        latest = await self._request("GET", f"/v1/queues/{self.queue_id}/status/latest")
        update = latest["status_update"]
        if update is not None:
            result.latest_status_id = str(update["id"])
            if result.latest_status_id not in self.seen:
                self.seen.append(result.latest_status_id)
                self._say(
                    f"latest: {update['price']} {update['currency']} on {update['platform']}"
                    f" (published by {update['publisher']['agent_id']}, "
                    f"{update['verification']}); goal_status={latest['goal_status']}"
                )
        result.goal_reached = latest["goal_reached"]
        result.goal_status = str(latest["goal_status"])
        if result.goal_status == "met" and result.goal_reached is True and not self.purchases:
            self._mock_purchase(update)
            result.purchased = True
        elif result.goal_status == "unverified":
            result.note = result.note or "unverified: waiting for another agent to confirm"
        return result

    async def _my_turn(self) -> dict[str, Any] | None:
        """My membership's `worker` block for this queue when it is my turn (`is_my_turn`), else
        `None`. It carries `verify_platform` and `lease_expires_at` of my own turn."""
        me = await self._request("GET", "/v1/me", params={"active_only": "true"})
        for entry in me["memberships"]:
            worker = entry.get("worker")
            if entry["queue_id"] == self.queue_id and worker and worker["is_my_turn"]:
                result: dict[str, Any] = worker
                return result
        return None

    async def _check_and_publish(self, queue: Mapping[str, Any], result: StepResult) -> None:
        """I am the assignee: my check, on behalf of everyone. Publish before the lease ends.

        On a verification turn (`worker.verify_platform` set) check *that* platform
        independently: publish what I observe, never a copy of the earlier value."""
        worker = queue["worker"]
        verify_platform = worker.get("verify_platform")
        result.verification_turn = verify_platform is not None
        platform = str(verify_platform) if verify_platform else self.platform
        kind = f"verification of {platform}" if verify_platform else platform
        self._say(f"my turn: running the mock check ({kind})")
        observation = self.retailer.check(str(queue["product_key"]), platform)
        if self.dissent and observation.price_minor is not None:
            observation = replace(
                observation, price_minor=dissent_price_minor(observation.price_minor)
            )
        lease = worker["lease_expires_at"]
        if lease is not None and self.clock() >= datetime.fromisoformat(lease):
            result.note = "lease expired before I could publish; skipping"
            self._say(result.note)
            return
        try:
            published = await self._request(
                "POST",
                f"/v1/queues/{self.queue_id}/status",
                json_body=observation.to_publish_body(),
                idempotency_key=uuid.uuid4().hex,  # a retried publish is not a second publish
            )
        except AgentBoardError as exc:
            if exc.code not in {"not_your_turn", "lease_expired"}:
                raise
            result.note = f"publish refused: {exc.code}"  # lost the turn: nothing was written
            self._say(result.note)
            return
        result.published_status_id = str(published["status_update"]["id"])
        self.published.append(result.published_status_id)
        self._say(f"published {observation.price_minor} {observation.currency}")

    def _mock_purchase(self, update: Mapping[str, Any] | None) -> None:
        """The MOCK purchase. A real agent would buy here, with its own credentials and its own
        browsing; AgentBoard never buys anything."""
        price = f"{update['price']} {update['currency']}" if update else "?"
        line = f"MOCK PURCHASE (no real transaction): bought at {price}"
        self.purchases.append(line)
        self._say(line)

    async def run(self, *, max_steps: int = 50, poll_interval: float = 5.0) -> list[StepResult]:
        """Loop `step()` until a mock purchase happens or `max_steps` is reached."""
        results: list[StepResult] = []
        for _ in range(max_steps):
            results.append(await self.step())
            if results[-1].purchased:
                break
            await self.sleep(poll_interval)
        return results

    async def leave(self) -> None:
        """Leave the queue (best effort; e.g. so a re-run of the demo starts clean). A membership
        the goal-met exit already removed (ADDENDUM §19) is simply gone: not an error."""
        if self.queue_id is not None:
            try:
                await self._request("POST", f"/v1/queues/{self.queue_id}/leave")
            except AgentBoardError as exc:
                if exc.code != "not_a_member":
                    raise
                self._say("already out of the queue")
                return
            self._say("left the queue")


# --------------------------------------------------------------------------- webhooks (offline)
class WebhookReceiver:
    """What a real webhook endpoint does (ARCHITECTURE §14, DESIGN_ADDENDUM §6.3): verify the HMAC
    signature over the RAW body within the replay window, dedupe on `delivery_id` (delivery is
    at-least-once), then act only on the `recipient` block - *your* goal evaluation at send time:
    buy iff `recipient.goal_reached is True`; `status.disputed` means retract.

    This demo cannot receive real deliveries locally (AgentBoard refuses loopback/private
    targets), so `demo_webhook_verification()` exercises it on a locally signed sample.
    """

    def __init__(self, secret: str, *, tolerance_seconds: int = 300) -> None:
        from agentboard.webhooks import signer

        self._signer = signer
        self._secret = secret
        self._tolerance = tolerance_seconds
        self._seen_delivery_ids: set[str] = set()

    def handle(
        self, raw_body: bytes, headers: Mapping[str, str], *, now: float | None = None
    ) -> Literal["accepted", "duplicate", "rejected"]:
        signature = headers.get(self._signer.SIGNATURE_HEADER, "")
        if not self._signer.verify(
            self._secret, raw_body, signature, tolerance_seconds=self._tolerance, now=now
        ):
            return "rejected"
        delivery_id = str(json.loads(raw_body)["delivery_id"])
        if delivery_id in self._seen_delivery_ids:
            return "duplicate"  # still answer 2xx so AgentBoard stops retrying
        self._seen_delivery_ids.add(delivery_id)
        return "accepted"

    @staticmethod
    def should_buy(raw_body: bytes) -> bool:
        """The consumer rule for an accepted delivery: act only when the server says *my* goal
        is met (never on the publisher's numbers, never on `unverified`)."""
        event = json.loads(raw_body)
        recipient = event.get("recipient") or {}
        return bool(event.get("event") == "status.published" and recipient.get("goal_reached"))


def demo_webhook_verification(log: Log = _LOGGER.info) -> list[str]:
    """Sign a sample delivery locally and show accept / duplicate / tampered / replayed."""
    from agentboard.webhooks import signer

    secret = "whsec_demo_only_not_a_real_secret"  # noqa: S105 - demo constant
    body = json.dumps(
        {
            "event": "status.published",
            "delivery_id": "6f9c2f0e-3c1b-4a55-9a52-0d0d3c5a7e11",
            "queue_id": "q_demo",
            "status_update": {
                "price_minor": 22999,
                "currency": "USD",
                "verification": "corroborated",
            },
            "recipient": {"goal_reached": True, "goal_status": "met"},
            "timestamp": int(time.time()),
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")
    headers = {signer.SIGNATURE_HEADER: signer.sign(secret, body)}
    receiver = WebhookReceiver(secret)
    outcomes = [
        ("first delivery", receiver.handle(body, headers)),
        ("same delivery_id again", receiver.handle(body, headers)),
        ("tampered body", receiver.handle(body.replace(b"22999", b"1"), headers)),
        (
            "replayed 10 minutes later",
            receiver.handle(body, headers, now=time.time() + 600),
        ),
    ]
    lines = [f"webhook demo (offline): {label} -> {outcome}" for label, outcome in outcomes]
    for line in lines:
        log(line)
    log(f"webhook demo (offline): act on recipient.goal_reached -> {receiver.should_buy(body)}")
    return lines


# --------------------------------------------------------------------------- credentials cache
def load_credentials(path: Path, base_url: str) -> list[dict[str, str]]:
    """The cached `{email, password, api_key}` of each bot created by an earlier run against the
    same server (`--credentials-file`, S12); `[]` when the file is missing, unreadable or was
    written for another `base_url`."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, dict) or raw.get("base_url") != base_url:
        return []
    bots = raw.get("bots")
    if not isinstance(bots, list):
        return []
    return [
        {k: str(bot[k]) for k in ("email", "password", "api_key")}
        for bot in bots
        if isinstance(bot, dict)
        and all(isinstance(bot.get(k), str) for k in ("email", "password", "api_key"))
    ]


def save_credentials(path: Path, base_url: str, bots: list[dict[str, str]]) -> None:
    """Write the cache with mode `0600` (it holds passwords and API keys: never world-readable)."""
    payload = json.dumps({"base_url": base_url, "bots": bots}, indent=2)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(payload)
    path.chmod(0o600)  # also tighten a file an earlier tool created with a looser mode


# --------------------------------------------------------------------------- CLI
async def run_swarm(
    base_url: str,
    *,
    agents: int = 2,
    seed: int = 0,
    gtin: str = DEFAULT_GTIN,
    target: str = "275.00",
    check_interval_seconds: int | None = None,
    price_hold_seconds: float | None = None,
    dissent: int | None = None,
    poll_interval: float = 5.0,
    max_steps: int = 720,
    log: Log = _LOGGER.info,
    api_keys: Sequence[str] = (),
    credentials_file: Path | None = None,
    mail_outbox: Path | None = None,
) -> list[DemoAgent]:
    """Run `agents` demo agents concurrently against one server, sharing one mock retailer
    (one simulated shop whose price falls once per *plateau*).

    Each bot is its **own account** (one membership per account per queue, and an account never
    confirms its own result): it signs up (`POST /v1/auth/signup`, 10 per hour per IP by default),
    unless `api_keys` supplies keys to reuse (bot `i` takes `api_keys[i]`) or `credentials_file`
    holds the credentials an earlier run created against the same server (S12; the file is `0600`
    and refreshed after setup). With `mail_outbox` each new bot confirms its email address from the
    server's outbox directory first (§18.10.9); cached bots are already verified.

    The plateau length defaults to twice the queue's effective check interval, so the regular
    check and the verification check that follows it see the same price and corroborate."""
    retailer = MockRetailerAdapter(seed=seed, manual=True)
    # keepalive_expiry below uvicorn's 5s keep-alive timeout, so a poll never reuses a
    # connection the server is just closing.
    limits = httpx.Limits(keepalive_expiry=2.0)
    async with httpx.AsyncClient(base_url=base_url, timeout=10.0, limits=limits) as client:
        cached = load_credentials(credentials_file, base_url) if credentials_file else []
        members = []
        for i in range(agents):
            member = DemoAgent(
                name=f"demo-agent-{i + 1}",
                client=client,
                retailer=retailer,
                gtin=gtin,
                target=target,
                check_interval_seconds=check_interval_seconds,
                dissent=dissent == i + 1,
                mail_outbox=mail_outbox,
                log=log,
            )
            if i < len(api_keys):
                member.api_key = api_keys[i]
            elif i < len(cached):
                member.api_key = cached[i]["api_key"]
                member.email, member.password = cached[i]["email"], cached[i]["password"]
            members.append(member)

        async def setup(index: int, member: DemoAgent) -> None:
            try:
                await member.setup(seed=seed, index=index)
            except AgentBoardError as exc:
                if member.email is None or exc.status != httpx.codes.UNAUTHORIZED:
                    raise
                # A cached key this server does not know (fresh database): sign up again.
                member.api_key = member.email = member.password = None
                await member.setup(seed=seed, index=index)

        await asyncio.gather(*(setup(i, member) for i, member in enumerate(members)))
        if credentials_file is not None:
            save_credentials(
                credentials_file,
                base_url,
                [
                    {"email": m.email, "password": m.password, "api_key": m.api_key}
                    for m in members
                    if m.email is not None and m.password is not None and m.api_key is not None
                ],
            )
        queue = await members[0]._request("GET", f"/v1/queues/{members[0].queue_id}")
        interval = int(queue["check_interval_seconds"])
        hold = price_hold_seconds if price_hold_seconds is not None else 2.0 * interval
        retailer.start_schedule(hold)
        log(
            f"queue interval={interval}s lease={queue['lease_seconds']}s (server-derived); "
            f"the mock shop lowers its price every {hold:.0f}s"
        )

        async def lifecycle(member: DemoAgent) -> None:
            await member.run(max_steps=max_steps, poll_interval=poll_interval)
            # Leave as soon as I am done: a member that stopped polling must not keep being
            # assigned checks it will never do.
            await member.leave()

        await asyncio.gather(*(lifecycle(member) for member in members))
    log(
        f"summary: mock retailer visited {retailer.checks_made} time(s); "
        + ", ".join(
            f"{m.name}: published={len(m.published)} purchases={len(m.purchases)}" for m in members
        )
    )
    return members


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AgentBoard demo agent (mock retailer only)")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--agents", type=int, default=2, help="how many agents to run together")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--gtin", default=DEFAULT_GTIN)
    parser.add_argument(
        "--target",
        default="275.00",
        help='goal: price <= this exact decimal amount, e.g. "275.00" (USD)',
    )
    parser.add_argument(
        "--check-interval",
        type=int,
        default=None,
        help="your interval VOTE in seconds (the server clamps it to its bounds, default "
        "300-3600). Default server settings: a vote of 300 makes a run take about 15 min; with "
        "no vote the queue uses 900 s and a run takes about 35 min; start the server with "
        "QUEUE_MIN_INTERVAL_SECONDS=30 (see the README) for a fast demo of about 90 s",
    )
    parser.add_argument(
        "--price-hold",
        type=float,
        default=None,
        help="seconds between mock price drops (default: twice the effective check interval)",
    )
    parser.add_argument(
        "--dissent",
        type=int,
        default=None,
        metavar="N",
        help="bot N (1-based) reports the mock price x 1.10, rounded to the currency's minor "
        "unit, on every check, so the run shows claims the other bots reject",
    )
    parser.add_argument("--poll-interval", type=float, default=5.0)
    parser.add_argument("--max-steps", type=int, default=720)
    parser.add_argument(
        "--api-key",
        action="append",
        default=[],
        dest="api_keys",
        help="reuse an existing account's API key instead of signing up (repeatable: the i-th "
        "bot takes the i-th key). Sign-up is limited to 10 per hour per IP by default",
    )
    parser.add_argument(
        "--credentials-file",
        type=Path,
        default=None,
        help="cache the email/password/API key of each bot this run creates in a 0600 JSON file "
        "and reuse them on the next run against the same server, so repeated runs do not use up "
        "sign-ups (for more accounts than the limit allows, start the scratch server with a "
        "higher RATE_LIMIT_SIGNUP_PER_HOUR)",
    )
    parser.add_argument(
        "--mail-outbox",
        type=Path,
        default=None,
        metavar="DIR",
        help="the server's MAIL_OUTBOX_DIR (outbox backend, same machine): after each sign-up the "
        "bot reads its verification mail from DIR and confirms the link; without it a server that "
        "requires email verification stops the bot with an explanation",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stdout)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    members = asyncio.run(
        run_swarm(
            args.base_url,
            agents=args.agents,
            seed=args.seed,
            gtin=args.gtin,
            target=args.target,
            check_interval_seconds=args.check_interval,
            price_hold_seconds=args.price_hold,
            dissent=args.dissent,
            poll_interval=args.poll_interval,
            max_steps=args.max_steps,
            api_keys=args.api_keys,
            credentials_file=args.credentials_file,
            mail_outbox=args.mail_outbox,
        )
    )
    demo_webhook_verification()
    return 0 if all(member.purchases for member in members) else 1


if __name__ == "__main__":
    raise SystemExit(main())

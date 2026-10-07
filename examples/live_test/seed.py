"""Live-test seed (T-198): the AgentBoard side of the live test, made through the public REST API.

    uv run python -m examples.live_test.seed --base-url http://127.0.0.1:8794 \\
        --store-url http://127.0.0.1:8100 --out examples/live_test/.secrets/agents.json [--reset]

What it makes (all through `/v1/**`, exactly like `examples/demo_agent`):

* **N accounts** `ab-1`..`ab-N` (`--agents N`, default 4, at most `profile.MAX_AB_AGENTS` = 12;
  `POST /v1/auth/signup` with `create_api_key`), each with its own
  API key and its own agent (the `X-AgentBoard-Agent` name equals the label). Email features are
  off by default (`EMAIL_FEATURES_ENABLED=false`), so there is no verification step. The
  passwords are random, used once to sign up and then dropped (never stored, never printed).
* **1 queue per test-store product** (`examples.live_test.store.catalog.PRODUCTS`). A queue's
  identity is `task_type` + (barcode | brand+mpn | brand+model), so a queue cannot carry a URL:
  the product is `brand=LiveTest`, `mpn=<slug>` and the title names the store page
  `{store_url}/products/{slug}`. The first agent creates it (or finds it: create is an idempotent
  get-or-create), the others find it by the same identifiers (`GET /v1/queues/search`) and join.
* **2N memberships** (N agents x 2 queues), every one with the catalog goal
  `price_at_or_below <= target_price_minor`. Being in stock is part of the *server's* goal check:
  `goal_reached` / the verification rounds treat a status that is not `in_stock` as not meeting
  any goal (`policy.goal_met_filter`), so a cheap price while out of stock (the schedule's decoy)
  is correctly "not met" without any agent judgement.

The result is the shared-contract JSON (`{"base_url", "store_url", "agents": [...], "queues"}`),
written atomically with mode 0600 into a 0700 directory, **after every sign-up** (a failure on
the third account leaves keys 1-2 in the file; the next run resumes with the missing ones). No key
or password is ever printed.

**Wrong-target protection (SEC-LT-1).** The default server is `http://127.0.0.1:8794` (the
live-test profile's port, not the dev server's 8000). `--base-url` and `--store-url` must be
loopback unless `--allow-remote`. Before any queue or membership is created the seed browses the
server's queues (`GET /v1/queues`, archived included) with agent 1's key and refuses (exit 1) when
it holds a queue that is not one of the live-test products, or when that check cannot run (fail
closed). Only the first account is created before this check, because browsing needs a key and the
server offers no key-less way to see its data (`/healthz` reports component health only, no counts;
the `/api` board and every `/v1` read need a key). A run against a non-throwaway server therefore
leaves one `ab-1@livetest.example.test` account and its key file behind: accepted and documented
(CR-LT-36, SEC-LT-15). `--out` must sit under a `.secrets/` directory (ignored by git)
unless `--allow-any-out`.

**Idempotent.** With an existing secrets file the run only verifies (`GET /v1/me` per agent) and
changes nothing; a membership that is missing is re-joined and reported as a repair. A key the
server no longer knows (the database was replaced) is an error that asks for `--reset`.

**`--reset`** ignores the old file's accounts: they stay in the database (AgentBoard has no
account-deletion API), but each old agent best-effort *leaves* both queues first so a stale member
never holds a lease and stalls the new agents, then N brand-new accounts replace the file.
An existing file with `ab-1..ab-k`, `k <= N` is completed to N; `k > N` is an error that asks for
`--reset`.
Old emails are taken, so new ones get a random suffix (`ab-1-3f9a2c@livetest.example.test`).

**Limits** (defaults, per client IP, all N accounts share the loopback IP): sign-up
`RATE_LIMIT_SIGNUP_PER_HOUR=10`, so two resets in one hour exhaust it; the run then stops with the
`Retry-After` and the setting to raise (the T-197 profile does) instead of waiting an hour.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import secrets
import stat
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from examples.live_test import profile
from examples.live_test.store.catalog import PRODUCTS, Product
from examples.live_test.store.operator_auth import is_loopback_host

__all__ = ["SeedError", "SeedReport", "amain", "main", "run_seed"]

#: Default number of AgentBoard accounts (`--agents`); the maximum is `profile.MAX_AB_AGENTS`.
DEFAULT_AGENT_COUNT = 4
LABEL_PREFIX = "ab-"
EMAIL_DOMAIN = "livetest.example.test"
TASK_TYPE = "price_watch"
BRAND = "LiveTest"
AGENT_HEADER = "X-AgentBoard-Agent"
GOAL_TYPE = "price_at_or_below"
PRIVATE_DIR_MODE = 0o700
PRIVATE_FILE_MODE = 0o600
DEFAULT_OUT = Path("examples/live_test/.secrets/agents.json")
SECRETS_DIR_NAME = ".secrets"
DEFAULT_BASE_URL = f"http://127.0.0.1:{profile.SERVER_PORT}"
DEFAULT_STORE_URL = "http://127.0.0.1:8100"
#: Queue page size of the wrong-target check; a server with more queues is foreign by definition.
BROWSE_LIMIT = 100
#: A 429 whose `Retry-After` is at most this is waited out (a minute bucket); longer is an error.
MAX_RETRY_WAIT_SECONDS = 65
MAX_RETRIES = 2

Log = Callable[[str], None]


class SeedError(Exception):
    """A failure with a message that is safe to print (never contains a key or password)."""


@dataclass(slots=True)
class SeedReport:
    """What a run did. `unchanged` is true when nothing in AgentBoard had to be created."""

    accounts_created: int = 0
    queues_created: int = 0
    memberships_joined: int = 0
    goals_repaired: int = 0
    old_agents_left: int = 0
    agents: int = 0
    queues: int = 0
    memberships: int = 0
    wrote_file: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def unchanged(self) -> bool:
        return not (
            self.accounts_created
            or self.queues_created
            or self.memberships_joined
            or self.goals_repaired
        )


# --------------------------------------------------------------------------- the API
class _Api:
    """One injected `httpx.AsyncClient` (base_url set) -> JSON calls that raise `SeedError`."""

    def __init__(self, client: httpx.AsyncClient, log: Log) -> None:
        self.client = client
        self.log = log

    async def call(
        self,
        method: str,
        path: str,
        *,
        key: str | None = None,
        agent: str | None = None,
        json_body: Any = None,
        params: dict[str, str] | None = None,
        ok_statuses: Sequence[int] = (),
    ) -> tuple[int, dict[str, Any]]:
        headers: dict[str, str] = {}
        if key is not None:
            headers["Authorization"] = f"Bearer {key}"
        if agent is not None:
            headers[AGENT_HEADER] = agent
        for attempt in range(MAX_RETRIES + 1):
            try:
                response = await self.client.request(
                    method, path, json=json_body, params=params, headers=headers
                )
            except httpx.TransportError as exc:
                raise SeedError(
                    f"cannot reach AgentBoard at {self.client.base_url}: {type(exc).__name__}"
                ) from None
            if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
                delay = _retry_after(response)
                if attempt < MAX_RETRIES and delay <= MAX_RETRY_WAIT_SECONDS:
                    self.log(f"rate limited on {method} {path}; waiting {delay:.0f}s")
                    await asyncio.sleep(delay)
                    continue
                raise SeedError(
                    f"rate limited on {method} {path} (retry after {delay:.0f}s). Sign-ups are "
                    "limited per client IP (RATE_LIMIT_SIGNUP_PER_HOUR, default 10/hour): wait "
                    "or raise the limit on the throwaway server."
                )
            break
        if response.is_success or response.status_code in ok_statuses:
            try:
                data = response.json()
            except ValueError:
                data = {}
            return response.status_code, data if isinstance(data, dict) else {}
        code, message = _error_parts(response)
        raise SeedError(f"{method} {path} -> {response.status_code} {code}: {message}")


def _retry_after(response: httpx.Response) -> float:
    try:
        return max(0.0, float(response.headers.get("Retry-After", "1")))
    except ValueError:
        return 1.0


def _error_parts(response: httpx.Response) -> tuple[str, str]:
    try:
        error = response.json()["error"]
        return str(error["code"]), str(error["message"])[:200]
    except (ValueError, KeyError, TypeError):
        return "unknown", response.text[:200]


# --------------------------------------------------------------------------- model
@dataclass(slots=True)
class _Agent:
    label: str
    email: str
    agent_name: str
    api_key: str
    user_id: str

    def as_json(self) -> dict[str, str]:
        return {
            "label": self.label,
            "email": self.email,
            "agent_name": self.agent_name,
            "api_key": self.api_key,
            "user_id": self.user_id,
        }


@dataclass(slots=True)
class _State:
    base_url: str
    store_url: str
    agents: list[_Agent]
    queues: dict[str, str]

    def as_json(self) -> dict[str, Any]:
        return {
            "base_url": self.base_url,
            "store_url": self.store_url,
            "agents": [agent.as_json() for agent in self.agents],
            "queues": dict(self.queues),
        }


def _page_url(store_url: str, product: Product) -> str:
    return f"{store_url}/products/{product.slug}"


def _identifiers(product: Product) -> dict[str, str]:
    return {"brand": BRAND, "mpn": product.slug}


def _goal(product: Product) -> dict[str, Any]:
    return {
        "goal_type": GOAL_TYPE,
        "target": {"amount_minor": product.target_price_minor, "currency": product.currency},
    }


def _goal_matches(membership: dict[str, Any], product: Product) -> bool:
    goal = membership.get("goal") or {}
    target = goal.get("target") or {}
    return bool(
        goal.get("goal_type") == GOAL_TYPE
        and target.get("amount_minor") == product.target_price_minor
        and target.get("currency") == product.currency
    )


def _normalise_url(raw: str, what: str, *, allow_remote: bool = True) -> str:
    url = raw.strip().rstrip("/")
    if not url.startswith(("http://", "https://")) or " " in url:
        raise SeedError(f"{what} must be an http(s) URL, got {raw!r}")
    if not allow_remote:
        try:
            host = urlsplit(url).hostname
        except ValueError:
            host = None
        if host != "localhost" and not is_loopback_host(host):
            raise SeedError(
                f"{what} must be a loopback address (127.0.0.1, ::1 or localhost) so the "
                f"live-test keys and data stay on this machine, got {url!r}; "
                "pass --allow-remote to override"
            )
    return url


def _check_out(out: Path, *, allow_any_out: bool) -> None:
    """The secrets file must live under a `.secrets/` directory (git-ignored) unless allowed."""
    if allow_any_out:
        return
    if SECRETS_DIR_NAME not in out.resolve().parent.parts:
        raise SeedError(
            f"--out must be inside a {SECRETS_DIR_NAME}/ directory (git-ignored), got {out}; "
            "pass --allow-any-out to override"
        )


# --------------------------------------------------------------------------- secrets file
def _load_state(path: Path) -> _State | None:
    """The parsed secrets file, `None` when it is missing; `SeedError` when unusable."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise SeedError(f"{path} exists but is not readable JSON; fix it or use --reset") from None
    try:
        agents = [
            _Agent(*(str(item[k]) for k in ("label", "email", "agent_name", "api_key", "user_id")))
            for item in raw["agents"]
        ]
        queues = {str(slug): str(queue_id) for slug, queue_id in dict(raw["queues"]).items()}
        state = _State(str(raw["base_url"]), str(raw["store_url"]), agents, queues)
    except (KeyError, TypeError, ValueError):
        raise SeedError(f"{path} does not have the expected shape; use --reset") from None
    return state


def _write_secret_file(path: Path, payload: dict[str, Any]) -> None:
    """Atomic write: a 0600 temp file in the same 0700 directory, fsync, `os.replace`."""
    directory = path.parent
    created = not directory.exists()
    directory.mkdir(parents=True, exist_ok=True, mode=PRIVATE_DIR_MODE)
    mode = stat.S_IMODE(directory.stat().st_mode)
    if created or (directory.name == SECRETS_DIR_NAME and mode != PRIVATE_DIR_MODE):
        directory.chmod(PRIVATE_DIR_MODE)
    text = json.dumps(payload, indent=2) + "\n"
    descriptor, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, PRIVATE_FILE_MODE)
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise
    path.chmod(PRIVATE_FILE_MODE)


# --------------------------------------------------------------------------- steps
async def _signup_one(api: _Api, report: SeedReport, index: int, *, fresh_suffix: bool) -> _Agent:
    """Create account `ab-<index>` with an API key (the password is used once and dropped)."""
    label = f"{LABEL_PREFIX}{index}"
    emails = [f"{label}@{EMAIL_DOMAIN}", f"{label}-{secrets.token_hex(3)}@{EMAIL_DOMAIN}"]
    if fresh_suffix:
        emails.reverse()
    password = secrets.token_urlsafe(24)  # used once below, never stored or printed
    data: dict[str, Any] | None = None
    email = emails[0]
    for email in emails:
        status, data = await api.call(
            "POST",
            "/v1/auth/signup",
            json_body={"email": email, "password": password, "create_api_key": True},
            ok_statuses=(409,),
        )
        if status != httpx.codes.CONFLICT:
            break
        data = None  # email taken (an earlier run on this database): try the suffixed one
    if data is None:
        raise SeedError(f"could not create an account for {label}: email already taken")
    issued = data.get("api_key") or {}
    if not issued.get("api_key"):
        raise SeedError(f"sign-up for {label} returned no API key")
    report.accounts_created += 1
    api.log(f"account {label} created")
    return _Agent(label, email, label, str(issued["api_key"]), str(data["user_id"]))


async def _verify_key(api: _Api, agent: _Agent) -> dict[str, Any]:
    """`GET /v1/me` as the agent; a key the server rejects means the database was replaced."""
    try:
        _, me = await api.call(
            "GET",
            "/v1/me",
            key=agent.api_key,
            agent=agent.agent_name,
            params={"limit": "100"},
        )
    except SeedError as exc:
        if " 401 " in str(exc) or " 403 " in str(exc):
            raise SeedError(
                f"the key of {agent.label} is not accepted by this server (database replaced?). "
                "Re-run with --reset to create new accounts."
            ) from None
        raise
    if str(me.get("user_id")) != agent.user_id:
        raise SeedError(f"{agent.label}: the key belongs to another account; use --reset")
    return me


def _is_livetest_queue(item: object) -> bool:
    """A queue this seed makes: task type `price_watch`, titled
    `<product name> (<store>/products/<slug>)` for a catalog product (the store URL part may
    differ: an earlier run may have used another URL)."""
    if not isinstance(item, dict) or item.get("task_type") != TASK_TYPE:
        return False
    title = item.get("title")
    if not isinstance(title, str):
        return False
    return any(
        title.startswith(f"{product.name} (") and title.endswith(f"/products/{product.slug})")
        for product in PRODUCTS
    )


async def _refuse_foreign_queues(api: _Api, state: _State) -> None:
    """Fail closed unless the server holds only live-test queues (SEC-LT-1): this seed must never
    add accounts, queues and memberships to a development or production database."""
    first = state.agents[0]
    try:
        _, page = await api.call(
            "GET",
            "/v1/queues",
            key=first.api_key,
            agent=first.agent_name,
            params={"limit": str(BROWSE_LIMIT), "include_archived": "true"},
        )
    except SeedError as exc:
        raise SeedError(
            f"cannot check that the server holds only live-test data ({exc}); refusing to "
            "create queues. Use a fresh throwaway database (see README)."
        ) from None
    items = page.get("items")
    if not isinstance(items, list):
        raise SeedError(
            "cannot check that the server holds only live-test data (unexpected response); "
            "refusing to create queues"
        )
    foreign = [item for item in items if not _is_livetest_queue(item)]
    if foreign or page.get("next_cursor"):
        shown = foreign[0].get("title") if foreign and isinstance(foreign[0], dict) else None
        raise SeedError(
            f"the server at {api.client.base_url} holds queues that are not live-test queues "
            f"({len(foreign)} found{f', e.g. {str(shown)[:40]!r}' if shown else ''}); refusing "
            "to create anything there. Start the live-test server on a fresh throwaway database "
            "(livetest.env, port 8794)."
        )


async def _resolve_queue(api: _Api, state: _State, product: Product, report: SeedReport) -> str:
    """The product's queue id: the file's, else found by identifiers, else created (by agent 1,
    which also joins it with the goal)."""
    first = state.agents[0]
    known = state.queues.get(product.slug)
    if known is not None:
        status, _ = await api.call(
            "GET",
            f"/v1/queues/{known}",
            key=first.api_key,
            agent=first.agent_name,
            ok_statuses=(404,),
        )
        if status != httpx.codes.NOT_FOUND:
            return known
        api.log(f"queue {product.slug}: stored id no longer exists; re-resolving")
    _, found = await api.call(
        "GET",
        "/v1/queues/search",
        key=first.api_key,
        agent=first.agent_name,
        params={"task_type": TASK_TYPE, **_identifiers(product)},
    )
    queue = found.get("queue")
    if isinstance(queue, dict):
        return str(queue["id"])
    status, created = await api.call(
        "POST",
        "/v1/queues",
        key=first.api_key,
        agent=first.agent_name,
        json_body={
            "task_type": TASK_TYPE,
            "title": f"{product.name} ({_page_url(state.store_url, product)})",
            "identifiers": _identifiers(product),
            "goal": _goal(product),
        },
    )
    if created.get("created"):
        report.queues_created += 1
        api.log(f"queue {product.slug} created")
    return str(created["id"])


async def _ensure_memberships(api: _Api, state: _State, report: SeedReport) -> None:
    by_slug = {product.slug: product for product in PRODUCTS}
    for agent in state.agents:
        me = await _verify_key(api, agent)
        mine = {
            str(item["queue_id"]): item
            for item in me.get("memberships", [])
            if isinstance(item, dict) and item.get("active")
        }
        for slug, queue_id in state.queues.items():
            product = by_slug[slug]
            membership = mine.get(queue_id)
            if membership is None:
                _, joined = await api.call(
                    "POST",
                    f"/v1/queues/{queue_id}/join",
                    key=agent.api_key,
                    agent=agent.agent_name,
                    json_body={"goal": _goal(product)},
                )
                if joined.get("joined"):
                    report.memberships_joined += 1
                    api.log(f"{agent.label} joined {slug}")
            elif not _goal_matches(membership, product):
                await api.call(
                    "PUT",
                    f"/v1/queues/{queue_id}/goal",
                    key=agent.api_key,
                    agent=agent.agent_name,
                    json_body=_goal(product),
                )
                report.goals_repaired += 1
                api.log(f"{agent.label}: goal on {slug} reset to the catalog goal")


async def _leave_old_agents(
    api: _Api, old: _State | None, base_url: str, report: SeedReport
) -> None:
    """`--reset`: the previous agents leave both queues (best effort, errors ignored) so they do
    not keep holding leases for the new run."""
    if old is None or old.base_url != base_url:
        return
    for agent in old.agents:
        for queue_id in old.queues.values():
            try:
                await api.call(
                    "POST",
                    f"/v1/queues/{queue_id}/leave",
                    key=agent.api_key,
                    agent=agent.agent_name,
                )
            except SeedError:
                continue
            report.old_agents_left += 1


async def _complete_agents(
    api: _Api, state: _State, out: Path, report: SeedReport, *, fresh_suffix: bool, count: int
) -> None:
    """Sign up the missing agents `ab-<n+1>`..`ab-<count>`, saving the file after each one so a
    failure never orphans an issued key (CR-LT-11)."""
    for index in range(len(state.agents) + 1, count + 1):
        state.agents.append(await _signup_one(api, report, index, fresh_suffix=fresh_suffix))
        _write_secret_file(out, state.as_json())
        report.wrote_file = True


def _check_existing(
    existing: _State, base_url: str, store_url: str, out: Path, count: int = DEFAULT_AGENT_COUNT
) -> None:
    if existing.base_url != base_url or existing.store_url != store_url:
        raise SeedError(
            f"{out} was written for base_url={existing.base_url} "
            f"store_url={existing.store_url}; use --reset for these URLs"
        )
    labels = [agent.label for agent in existing.agents]
    expected = [f"{LABEL_PREFIX}{index}" for index in range(1, len(labels) + 1)]
    if not 1 <= len(labels) <= count or labels != expected:
        raise SeedError(f"{out} has agents {labels}, expected ab-1..ab-{count}; use --reset")


async def run_seed(
    client: httpx.AsyncClient,
    *,
    store_url: str,
    out: Path,
    reset: bool = False,
    allow_remote: bool = False,
    allow_any_out: bool = False,
    agents: int = DEFAULT_AGENT_COUNT,
    log: Log | None = None,
) -> SeedReport:
    """Create or verify the live-test accounts/queues/memberships; see the module docstring.
    `client.base_url` is the AgentBoard server."""
    if not 1 <= agents <= profile.MAX_AB_AGENTS:
        raise SeedError(f"--agents must be 1..{profile.MAX_AB_AGENTS}, not {agents}")
    say: Log = log if log is not None else (lambda _message: None)
    api = _Api(client, say)
    base_url = _normalise_url(str(client.base_url), "--base-url", allow_remote=allow_remote)
    store_url = _normalise_url(store_url, "--store-url", allow_remote=allow_remote)
    _check_out(out, allow_any_out=allow_any_out)
    report = SeedReport()
    existing: _State | None
    try:
        existing = _load_state(out)
    except SeedError:
        if not reset:
            raise
        existing = None

    if existing is not None and not reset:
        _check_existing(existing, base_url, store_url, out, agents)
        state = existing
        for agent in state.agents:  # fail early, before anything is created
            await _verify_key(api, agent)
        await _refuse_foreign_queues(api, state)
        await _complete_agents(
            api, state, out, report, fresh_suffix=False, count=agents
        )  # resume a partial run
    else:
        if reset:
            await _leave_old_agents(api, existing, base_url, report)
        first = await _signup_one(api, report, 1, fresh_suffix=reset)
        state = _State(base_url, store_url, [first], {})
        # Keys are saved the moment they exist, so no failure later can orphan one.
        _write_secret_file(out, state.as_json())
        report.wrote_file = True
        await _refuse_foreign_queues(api, state)  # before any further account, queue or join
        await _complete_agents(api, state, out, report, fresh_suffix=reset, count=agents)

    for product in PRODUCTS:
        queue_id = await _resolve_queue(api, state, product, report)
        if state.queues.get(product.slug) != queue_id:
            state.queues[product.slug] = queue_id
            _write_secret_file(out, state.as_json())
            report.wrote_file = True
    await _ensure_memberships(api, state, report)

    report.agents = len(state.agents)
    report.queues = len(state.queues)
    report.memberships = len(state.agents) * len(state.queues)
    return report


# --------------------------------------------------------------------------- CLI
def _agent_count(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if not 1 <= value <= profile.MAX_AB_AGENTS:
        raise argparse.ArgumentTypeError(f"must be an integer 1..{profile.MAX_AB_AGENTS}")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m examples.live_test.seed",
        description="Create (or verify) the live-test AgentBoard accounts, queues and memberships.",
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help="AgentBoard live-test server (default %(default)s; loopback only)",
    )
    parser.add_argument(
        "--store-url", default=DEFAULT_STORE_URL, help="test store (default %(default)s)"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help="secrets JSON (0600); must be inside a .secrets/ directory",
    )
    parser.add_argument(
        "--allow-remote",
        action="store_true",
        help="allow a non-loopback --base-url / --store-url (keys are sent there!)",
    )
    parser.add_argument(
        "--allow-any-out",
        action="store_true",
        help="allow --out outside a .secrets/ directory (it may then not be git-ignored)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="create N fresh accounts (old ones stay in the DB but leave the queues)",
    )
    parser.add_argument(
        "--agents",
        type=_agent_count,
        default=DEFAULT_AGENT_COUNT,
        metavar="N",
        help=f"number of AgentBoard accounts ab-1..ab-N, 1..{profile.MAX_AB_AGENTS} "
        "(default %(default)s)",
    )
    return parser


async def amain(
    argv: Sequence[str] | None = None,
    *,
    client: httpx.AsyncClient | None = None,
    stdout: Callable[[str], None] = print,
) -> int:
    """The CLI body. `client` (tests): an already-built client for the AgentBoard server."""
    args = _parser().parse_args(argv)
    owned = client is None
    try:
        if client is None:
            base_url = _normalise_url(args.base_url, "--base-url", allow_remote=args.allow_remote)
            # trust_env=False: proxy variables must never reroute the agents' keys
            client = httpx.AsyncClient(base_url=base_url, timeout=15.0, trust_env=False)
        report = await run_seed(
            client,
            store_url=args.store_url,
            out=args.out,
            reset=args.reset,
            allow_remote=args.allow_remote,
            allow_any_out=args.allow_any_out,
            agents=args.agents,
            log=stdout,
        )
    except SeedError as exc:
        print(f"seed failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if owned and client is not None:
            await client.aclose()
    if report.unchanged:
        stdout(
            f"verified: {report.agents} agents, {report.queues} queues, "
            f"{report.memberships} memberships; nothing changed"
        )
    else:
        stdout(
            f"seeded: {report.accounts_created} accounts, {report.queues_created} queues created, "
            f"{report.memberships_joined} joins, {report.goals_repaired} goal repairs "
            f"({report.agents} agents, {report.queues} queues, {report.memberships} memberships)"
        )
    if report.old_agents_left:
        stdout(f"old agents left {report.old_agents_left} queue memberships (accounts remain)")
    stdout(f"secrets file: {args.out} (mode 0600)")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    os.umask(0o077)  # every file and directory this process makes is owner-only
    return asyncio.run(amain(argv))


if __name__ == "__main__":
    raise SystemExit(main())

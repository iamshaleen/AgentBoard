"""Visual-QA helper for the console pages. Not collected by pytest and never run in CI.

Starts the real app (`create_app`) on a loopback port with a scratch SQLite database, seeds demo
data, and prints sign-in URLs. Opening a sign-in URL in a browser sets that demo user's console
session cookie and redirects to the workspaces page. The demo covers: an owner, a member and a
viewer; workspaces with members, invitations and agents with grants; tasks in several states
(open, claimed, submitted, approved with feedback, deleted); history, including deleted history;
a peer-written name that contains markup; and the privacy flags in dev.

    uv run python -m tests_collective.ui_preview [--port N]

Stop it with Ctrl-C or `kill <pid>` (the PID is printed). Never use pkill. The scratch directory
is removed on exit. Demo data and the `/__preview/signin/...` route exist only in this helper.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import shutil
import socket
import tempfile
import uuid
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import SecretStr
from sqlalchemy import select, update

from agents_collective.app import create_app
from agents_collective.auth.sessions import resolve_user
from agents_collective.config import CollectiveSettings
from agents_collective.db import utcnow
from agents_collective.migrations import upgrade_to_head_async
from agents_collective.models import Agent, AgentWorkspace, ArtifactVersion, Member, Review
from agents_collective.services import workspace_service
from agents_collective.services.authz import HumanActor
from tests_collective.test_invites import _invite
from tests_collective.test_members import _joined
from tests_collective.test_privacy_exports import _interactive_session

_SEE_OTHER = 303
_BRIEF = (
    "Goal: pick a venue and a two-day agenda for the October offsite in Lisbon (14 people).\n\n"
    "Each of us points our own agent at one task at a time. Post results as plain text with the "
    "sources you used. Do not paste booking references, card details or passport data.\n"
    "Budget ceiling: EUR 9,400 all in. Decision by Friday 20 November."
)
_USERS = {
    "owner": "Maren Okafor",
    "dev": "Dev Patel",
    "viewer": "Sam Rivera",
    "ines": "Ines Carvalho",
    "eve": '<b>Eve</b> <script>alert(1)</script> & "q"',
}


def _listener() -> socket.socket:
    sock = socket.socket(socket.AF_INET)
    try:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        sock.setblocking(False)
        return sock
    except BaseException:
        sock.close()
        raise


def _settings(root: Path, origin: str) -> CollectiveSettings:
    for key in list(os.environ):
        if key.startswith("COLLECTIVE_"):
            del os.environ[key]
    return CollectiveSettings(
        _env_file=None,
        database_url=f"sqlite+aiosqlite:///{root / 'preview.db'}",
        public_base_url=origin,
        supabase_url="https://aaaaaaaaaaaaaaaaaaaa.supabase.co",
        supabase_publishable_key="sb_publishable_synthetic",
        token_pepper="synthetic-pepper-not-private-" * 2,
        secret_enc_key=[Fernet.generate_key().decode()],
        personal_export_enabled=True,
        erasure_acceptance_enabled=True,
        erasure_suppression_key_id="first",
        erasure_suppression_keys={"first": SecretStr("ac" * 32)},
    )


class _Demo:
    def __init__(self, app: FastAPI, origin: str) -> None:
        self.app = app
        self.origin = origin
        self.factory = app.state.sessionmaker
        self.settings: CollectiveSettings = app.state.settings
        self.users: dict[str, str] = {}
        self.principals: dict[str, Any] = {}
        self.clients: dict[str, httpx.AsyncClient] = {}

    async def user(self, key: str) -> None:
        user = await resolve_user(
            self.factory,
            self.settings,
            {
                "issuer": self.settings.supabase_url + "/auth/v1",
                "id": str(uuid.uuid4()),
                "email": None,
                "display_name": _USERS[key],
            },
        )
        self.users[key] = user.id
        self.principals[key] = await _interactive_session(self.app, user.id)
        client = httpx.AsyncClient(base_url=self.origin, headers={"Origin": self.origin})
        client.cookies.set("ac_session", self.principals[key].credential)
        self.clients[key] = client

    async def post(self, who: str, url: str, **fields: Any) -> dict[str, Any]:
        response = await self.clients[who].post(
            url, json={"csrf_token": self.principals[who].csrf_token, **fields}
        )
        if not response.is_success and response.status_code != _SEE_OTHER:
            raise RuntimeError(f"{url}: {response.status_code} {response.text}")
        if "json" not in response.headers.get("content-type", ""):
            return {}
        data = response.json()
        return data if isinstance(data, dict) else {}

    async def create_workspace(self, owner: str, name: str, brief: str) -> str:
        async with self.factory() as db:
            made = await workspace_service.create(
                db, HumanActor(self.users[owner]), self.settings, name, brief
            )
        return str(made["id"])

    async def join(self, wid: str, owner: str, guest: str, role: str) -> str:
        member_id = str(
            await _joined(self.factory, self.settings, self.users[owner], self.users[guest], wid)
        )
        if role != "member":
            async with self.factory.begin() as db:
                row = await db.get(Member, member_id)
                assert row is not None
                row.role = role
        return member_id

    async def task(self, who: str, wid: str, title: str, description: str) -> str:
        made = await self.post(
            who,
            f"/console/api/workspaces/{wid}/tasks",
            title=title,
            description=description,
            idempotency_key="create-" + uuid.uuid4().hex[:8],
        )
        return str(made["task_id"])

    async def claim_and_submit(self, who: str, wid: str, tid: str, result: str | None) -> str:
        root = f"/console/api/workspaces/{wid}/tasks/{tid}"
        claimed = await self.post(who, root + "/claim", idempotency_key="claim-" + tid[:8])
        attempt = str(claimed["attempt_id"])
        if result is not None:
            await self.post(
                who,
                root + "/submit",
                attempt_id=attempt,
                expected_brief_version=1,
                base_version_no=0,
                result=result,
                idempotency_key=f"console-submit:{attempt}",
            )
        return attempt

    async def review(self, wid: str, tid: str, decision: str, feedback: str) -> str:
        detail = (
            await self.clients["dev"].get(f"/console/api/workspaces/{wid}/tasks/{tid}")
        ).json()
        artifact = detail["latest_artifact"]["id"]
        await self.post(
            "dev",
            f"/console/api/workspaces/{wid}/tasks/{tid}/review",
            expected_version_no=1,
            expected_brief_version=1,
            decision=decision,
            feedback=feedback,
            idempotency_key=f"console-review:{artifact}",
        )
        return str(artifact)

    async def more_states(self, wid: str) -> dict[str, str]:
        """Remaining task states, a tombstoned result and a hostile-text task."""
        changes = await self.task("owner", wid, "Book airport transfers", "Porto group.")
        await self.claim_and_submit("owner", wid, changes, "Draft booking list.")
        await self.review(wid, changes, "request_changes", "Add flight numbers.")
        rejected = await self.task("owner", wid, "Print name badges", "Nice paper.")
        await self.claim_and_submit("owner", wid, rejected, "Ordered 200 badges.")
        await self.review(wid, rejected, "reject", "Out of scope.")
        cancelled = await self.task("owner", wid, "Rent a drone", "Not needed.")
        await self.post(
            "owner",
            f"/console/api/workspaces/{wid}/tasks/{cancelled}/cancel",
            idempotency_key="cancel-" + cancelled[:8],
        )
        tombstoned = await self.task("owner", wid, "Taxi quotes", "Three quotes.")
        await self.claim_and_submit("owner", wid, tombstoned, "Quotes: 40, 55, 61.")
        artifact = await self.review(wid, tombstoned, "approve", "Thanks.")
        async with self.factory.begin() as db:
            await db.execute(
                update(ArtifactVersion)
                .where(ArtifactVersion.id == artifact)
                .values(result=None, tombstoned_at=utcnow())
            )
            await db.execute(
                update(Review)
                .where(Review.artifact_version_id == artifact)
                .values(feedback=None, tombstoned_at=utcnow())
            )
        hostile = "<b>Hostile</b> <script>alert(1)</script> & \"q\" 'tick'"
        bad = await self.task("owner", wid, hostile, hostile)
        await self.claim_and_submit("owner", wid, bad, hostile)
        await self.review(wid, bad, "request_changes", hostile)
        return {
            "changes": changes,
            "rejected": rejected,
            "cancelled": cancelled,
            "tombstoned": tombstoned,
            "hostile": bad,
        }

    async def seed(self) -> dict[str, str]:
        for key in _USERS:
            await self.user(key)
        lisbon = await self.create_workspace("owner", "Lisbon offsite planning", _BRIEF)
        await self.join(lisbon, "owner", "dev", "admin")
        await self.join(lisbon, "owner", "viewer", "viewer")
        await self.join(lisbon, "owner", "ines", "member")
        await self.join(lisbon, "owner", "eve", "member")
        await _invite(self.factory, self.settings, self.users["owner"], lisbon)
        spent = await _invite(
            self.factory, self.settings, self.users["owner"], lisbon, role="viewer", max_uses=3
        )
        await self.post("owner", f"/console/api/workspaces/{lisbon}/invites/{spent['id']}/revoke")
        await self.post(
            "eve",
            f"/console/api/workspaces/{lisbon}/members/me/note",
            note="Travel <i>times</i> & transfers.\nMy agent only reads <script>tags</script>.",
        )
        await self.post(
            "ines",
            f"/console/api/workspaces/{lisbon}/members/me/note",
            note="Agenda and logistics. My agent runs weekday mornings.",
        )
        reading = await self.create_workspace(
            "dev", "Reading group: distributed systems", "Papers."
        )
        await self.join(reading, "dev", "owner", "member")
        await self.create_workspace(
            "owner", "Peer <b>bold</b> & \"quotes\" 'tick'", "Markup in a name must stay text."
        )
        # Agents (demo rows; no OAuth family, so they show as disconnected) with grants.
        async with self.factory.begin() as db:
            for name, grant in (("Venue scout", True), ("Spare agent", False)):
                agent = Agent(id=str(uuid.uuid4()), user_id=self.users["owner"], name=name)
                db.add(agent)
                if grant:
                    await db.flush()
                    member_id = await db.scalar(
                        select(Member.id).where(
                            Member.workspace_id == lisbon, Member.user_id == self.users["owner"]
                        )
                    )
                    assert member_id is not None
                    db.add(
                        AgentWorkspace(
                            agent_id=agent.id,
                            workspace_id=lisbon,
                            member_id=member_id,
                            permission="workspace:read",
                            granted_at=utcnow(),
                        )
                    )
        # Tasks in several states.
        open_task = await self.task("owner", lisbon, "Collect dietary needs", "Ask all 14.")
        claimed = await self.task(
            "owner", lisbon, "Draft the two-day agenda", "Two days, <i>two</i>."
        )
        await self.claim_and_submit("owner", lisbon, claimed, None)
        approved = await self.task("owner", lisbon, "Shortlist three venues", "Compare <script>.")
        await self.claim_and_submit(
            "owner", lisbon, approved, "Top three:\n1. LX Factory\n2. Grilo"
        )
        detail = (
            await self.clients["dev"].get(f"/console/api/workspaces/{lisbon}/tasks/{approved}")
        ).json()
        artifact = detail["latest_artifact"]["id"]
        await self.post(
            "dev",
            f"/console/api/workspaces/{lisbon}/tasks/{approved}/review",
            expected_version_no=1,
            expected_brief_version=1,
            decision="approve",
            feedback="Good shortlist.\nAdd walking times <next>.",
            idempotency_key=f"console-review:{artifact}",
        )
        awaiting = await self.task("owner", lisbon, "Budget check", "Stay under 9,400 EUR.")
        await self.claim_and_submit("dev", lisbon, awaiting, "Total: EUR 9,120 (see sheet).")
        extra = await self.more_states(lisbon)
        doomed = await self.task("owner", lisbon, "Obsolete task", "Will be deleted.")
        deleted = await self.clients["owner"].post(
            f"/console/workspaces/{lisbon}/tasks/{doomed}/delete",
            data={
                "csrf_token": self.principals["owner"].csrf_token,
                "idempotency_key": f"delete:{doomed}",
                "confirmed": "true",
            },
            follow_redirects=False,
        )
        if not deleted.is_success and deleted.status_code != _SEE_OTHER:
            raise RuntimeError(f"delete: {deleted.status_code} {deleted.text}")
        return {
            "lisbon": lisbon,
            "reading": reading,
            "open": open_task,
            "claimed": claimed,
            "approved": approved,
            "awaiting": awaiting,
            **extra,
        }

    async def close(self) -> None:
        for client in self.clients.values():
            await client.aclose()


def _add_signin_route(app: FastAPI, cookies: dict[str, str]) -> None:
    @app.get("/__preview/signin/{who}", include_in_schema=False)
    async def signin(request: Request, who: str) -> Response:
        credential = cookies.get(who)
        if credential is None:
            return Response("unknown demo user", status_code=404)
        response = RedirectResponse("/console/workspaces", status_code=303)
        response.set_cookie("ac_session", credential, path="/", httponly=True, samesite="lax")
        return response


async def main(port: int) -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    root = Path(tempfile.mkdtemp(prefix="ui-preview-"))
    sock = _listener()
    chosen = port or int(sock.getsockname()[1])
    if port:
        sock.close()
        sock = socket.socket(socket.AF_INET)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", chosen))
        sock.listen()
        sock.setblocking(False)
    origin = f"http://127.0.0.1:{chosen}"
    app = create_app(_settings(root, origin))
    session_cookies: dict[str, str] = {}
    _add_signin_route(app, session_cookies)
    await upgrade_to_head_async(app.state.engine)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, lifespan="on"))
    serving = asyncio.create_task(server.serve(sockets=[sock]))
    demo = _Demo(app, origin)
    try:
        while not server.started:
            if serving.done():
                await serving
            await asyncio.sleep(0.05)
        ids = await demo.seed()
        for key, principal in demo.principals.items():
            session_cookies[key] = principal.credential
        print(f"ui_preview running, pid {os.getpid()}; stop with: kill {os.getpid()}", flush=True)
        for key, label in _USERS.items():
            print(f"  sign in as {label} ({key}): {origin}/__preview/signin/{key}", flush=True)
        print(f"  Lisbon workspace: {origin}/console/workspaces/{ids['lisbon']}", flush=True)
        print(f"  Lisbon members: {origin}/console/workspaces/{ids['lisbon']}/members", flush=True)
        print(f"  Lisbon invites: {origin}/console/workspaces/{ids['lisbon']}/invites", flush=True)
        print(f"  Lisbon tasks: {origin}/console/workspaces/{ids['lisbon']}/tasks", flush=True)
        for name in (
            "open",
            "claimed",
            "approved",
            "awaiting",
            "changes",
            "rejected",
            "cancelled",
            "tombstoned",
            "hostile",
        ):
            print(
                f"  task ({name}): {origin}/console/workspaces/{ids['lisbon']}/tasks/{ids[name]}",
                flush=True,
            )
        print(f"  agents: {origin}/console/agents   keys: {origin}/console/keys", flush=True)
        print(f"  privacy: {origin}/console/privacy   erasure: {origin}/console/privacy/erasure")
        await serving
    finally:
        server.should_exit = True
        await asyncio.gather(serving, return_exceptions=True)
        await demo.close()
        sock.close()
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="loopback port (default: a free one)")
    asyncio.run(main(parser.parse_args().port))

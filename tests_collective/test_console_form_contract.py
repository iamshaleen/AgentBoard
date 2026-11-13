"""Byte-level snapshots of every console form: the contract the UI integration must keep.

Each page is rendered by the real mounted app. For every ``<form>`` the test compares, against
literal expected values, the raw start tags of the form and of every input, select, textarea and
option inside it (quoting style, attribute order and the exact hidden-input format), plus the
parsed text and ``disabled`` flag of each button. A button's ``class`` is deliberately ignored so
later phases may style buttons. Only per-render values are masked, with regexes on the raw text.
"""

# ruff: noqa: F811, PLR2004, PLR0915
from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any

import httpx
from pydantic import SecretStr
from sqlalchemy import update

from agents_collective.api.console_agents import _agents_html
from agents_collective.api.console_ui import STYLESHEET_HREF
from agents_collective.models import Member, Workspace
from tests_collective.test_agents import agent_world  # noqa: F401
from tests_collective.test_console_ui import assert_classes_in_stylesheet
from tests_collective.test_invites import _invite, _workspace
from tests_collective.test_members import _joined
from tests_collective.test_oauth_flow import mounted_flow, token_pair  # noqa: F401
from tests_collective.test_privacy_exports import _interactive_session
from tests_collective.test_tasks import decision, submission

_ORIGIN = {"Origin": "http://testserver"}
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_MASKS = (
    (re.compile(r"(name='csrf_token' value=')[^']+(')"), "{CSRF}"),
    (re.compile(r"(name='confirmation' value=')[^']+(')"), "{CONF}"),
    (re.compile(r"(name='idempotency_key' value=')" + _UUID + r"(')"), "{UUID}"),
    (re.compile(r"()" + _UUID + r"()"), "{ID}"),
)

# Literal expected fragments. Quoting, attribute order and spacing are the contract.
CSRF = "<input type='hidden' name='csrf_token' value='{CSRF}'>"
IDEM = "<input type='hidden' name='idempotency_key' value='{UUID}'>"
FormShape = tuple[str, tuple[str, ...], tuple[tuple[str, bool], ...]]


class _Form:
    def __init__(self, start: str) -> None:
        self.start = start
        self.controls: list[str] = []
        self.buttons: list[tuple[str, bool]] = []
        self.transfer_options: list[str] = []

    def shape(self) -> FormShape:
        return self.start, tuple(self.controls), tuple(self.buttons)


class _FormParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.forms: list[_Form] = []
        self._form: _Form | None = None
        self._button: list[str] | None = None
        self._button_disabled = False
        self._select: str | None = None
        self._option: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raw = _mask(self.get_starttag_text() or "")
        if tag == "form":
            self._form = _Form(raw)
            self.forms.append(self._form)
            return
        if self._form is None:
            return
        if tag in {"input", "select", "textarea", "option"}:
            self._form.controls.append(raw)
        if tag == "select":
            self._select = dict(attrs).get("name")
        elif tag == "option" and self._select == "member_id":
            self._option = []
        elif tag == "button":
            self._button = []
            self._button_disabled = any(name == "disabled" for name, _ in attrs)

    def handle_data(self, data: str) -> None:
        if self._button is not None:
            self._button.append(data)
        if self._option is not None:
            self._option.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._form = None
        elif tag == "select":
            self._select = None
        elif tag == "option" and self._option is not None and self._form is not None:
            self._form.transfer_options.append("".join(self._option))
            self._option = None
        elif tag == "button" and self._button is not None and self._form is not None:
            self._form.buttons.append(("".join(self._button), self._button_disabled))
            self._button = None


def _mask(raw: str) -> str:
    for pattern, token in _MASKS:
        raw = pattern.sub(r"\g<1>" + token + r"\g<2>", raw)
    return raw


def _forms(page: str) -> list[_Form]:
    parser = _FormParser()
    parser.feed(page)
    parser.close()
    return parser.forms


def _assert_no_form_newlines(page: str, count: int) -> None:
    blocks = re.findall(r"<form\b.*?</form>", page, re.DOTALL)
    assert len(blocks) == count
    for block in blocks:
        # User and peer values (textarea contents, option text) may legitimately hold newlines.
        emitted = re.sub(r"(<textarea\b[^>]*>).*?(</textarea>)", r"\1\2", block, flags=re.DOTALL)
        emitted = re.sub(r"(<option\b[^>]*>).*?(</option>)", r"\1\2", emitted, flags=re.DOTALL)
        assert "\n" not in emitted


def check(page: str, expected: list[FormShape]) -> list[_Form]:
    forms = _forms(page)
    assert [form.shape() for form in forms] == expected
    _assert_no_form_newlines(page, len(expected))
    return forms


async def _html(client: httpx.AsyncClient, url: str) -> str:
    """GET a page and insist on an HTML 200, so an empty-form check cannot pass on a JSON error."""
    response = await client.get(url)
    assert response.status_code == 200, response.text
    assert "text/html" in response.headers["content-type"]
    return response.text


def _client(app: Any, credential: str | None = None) -> httpx.AsyncClient:
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    if credential is not None:
        client.cookies.set("ac_session", credential)
    return client


async def _create_workspace(client: httpx.AsyncClient, principal: Any, name: str) -> str:
    created = await client.post(
        "/console/api/workspaces",
        headers=_ORIGIN,
        json={"name": name, "csrf_token": principal.csrf_token},
    )
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


async def test_workspace_pages(workspace_app: Any) -> None:
    app, (owner, peer) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    async with _client(app, owner.credential) as client:
        await _html(client, "/console/workspaces")
        wid = await _create_workspace(client, owner, "Contract workspace")
        listing = await _html(client, "/console/workspaces")
        check(
            listing,
            [
                (
                    "<form method='post' action='/console/api/workspaces'>",
                    (
                        CSRF,
                        "<input name='name' required maxlength='80'>",
                        "<textarea name='brief' maxlength='8192'>",
                    ),
                    (("Create workspace", False),),
                )
            ],
        )
        owner_page = await _html(client, f"/console/workspaces/{wid}")
        assert f"href='/console/workspaces/{wid}/invites'" in owner_page
        check(
            owner_page,
            [
                (
                    "<form method='post' action='/console/workspaces/{ID}/delete'>",
                    (
                        CSRF,
                        "<input type='hidden' name='idempotency_key' value='delete:{ID}'>",
                        "<input type='checkbox' name='confirmed' value='true' required>",
                    ),
                    (("Delete workspace", False),),
                )
            ],
        )
    mid = await _joined(factory, settings, owner.user_id, peer.user_id, wid)
    async with _client(app, peer.credential) as client:
        check(await _html(client, f"/console/workspaces/{wid}"), [])
        root = f"/console/workspaces/{wid}"
        invite_link = f"href='{root}/invites'"
        for role in ("admin", "member", "viewer"):
            async with factory.begin() as db:
                await db.execute(update(Member).where(Member.id == mid).values(role=role))
            for suffix in ("", "/members", "/tasks"):
                assert (invite_link in await _html(client, root + suffix)) == (role == "admin")


async def test_tasks_pages_and_every_task_state(workspace_app: Any) -> None:
    app, (author, reviewer) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    async with _client(app, author.credential) as a, _client(app, reviewer.credential) as b:
        wid = await _create_workspace(a, author, "Task contract")
        mid = await _joined(factory, settings, author.user_id, reviewer.user_id, wid)
        async with factory.begin() as db:
            await db.execute(update(Member).where(Member.id == mid).values(role="admin"))
        root = f"/console/api/workspaces/{wid}/tasks"
        # Active member (owner): the create form is present.
        tasks_page = await _html(a, f"/console/workspaces/{wid}/tasks")
        assert f"href='/console/workspaces/{wid}/invites'" in tasks_page
        create_task: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/tasks'>",
            (
                CSRF,
                IDEM,
                "<input name='title' required maxlength='200'>",
                "<textarea name='description'>",
            ),
            (("Create task", False),),
        )
        check(tasks_page, [create_task])
        created = await a.post(
            root,
            headers=_ORIGIN,
            json={
                "title": "Reviewable",
                "idempotency_key": "create",
                "csrf_token": author.csrf_token,
            },
        )
        assert created.status_code == 200, created.text
        tid = created.json()["task_id"]
        detail, page = f"{root}/{tid}", f"/console/workspaces/{wid}/tasks/{tid}"
        assert f"href='/console/workspaces/{wid}/invites'" not in await _html(a, page)

        claim: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/tasks/{ID}/claim'>",
            (CSRF, IDEM),
            (("Claim", False),),
        )
        renew: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/tasks/{ID}/claim'>",
            (CSRF, IDEM, "<input type='hidden' name='attempt_id' value='{ID}'>"),
            (("Renew", False),),
        )
        release: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/tasks/{ID}/release'>",
            (CSRF, IDEM, "<input type='hidden' name='attempt_id' value='{ID}'>"),
            (("Release", False),),
        )
        cancel: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/tasks/{ID}/cancel'>",
            (CSRF, IDEM),
            (("Cancel task", False),),
        )
        delete: FormShape = (
            "<form method='post' action='/console/workspaces/{ID}/tasks/{ID}/delete'>",
            (
                CSRF,
                "<input type='hidden' name='idempotency_key' value='delete:{ID}'>",
                "<input type='checkbox' name='confirmed' value='true' required>",
            ),
            (("Delete task", False),),
        )
        submit: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/tasks/{ID}/submit'>",
            (
                CSRF,
                "<input type='hidden' name='idempotency_key' value='console-submit:{ID}'>",
                "<input type='hidden' name='attempt_id' value='{ID}'>",
                "<input type='hidden' name='expected_brief_version' value='1'>",
                "<input type='hidden' name='base_version_no' value='0'>",
                "<textarea name='result' required maxlength='65536'>",
            ),
            (("Submit result", False),),
        )
        review: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/tasks/{ID}/review'>",
            (
                CSRF,
                "<input type='hidden' name='idempotency_key' value='console-review:{ID}'>",
                "<input type='hidden' name='expected_version_no' value='1'>",
                "<input type='hidden' name='expected_brief_version' value='1'>",
                "<select name='decision' required>",
                "<option value=''>",
                "<option value='approve'>",
                "<option value='request_changes'>",
                "<option value='reject'>",
                "<textarea name='feedback' maxlength='2048'>",
            ),
            (("Record review", False),),
        )
        redact: FormShape = (
            "<form method='post' "
            "action='/console/workspaces/{ID}/tasks/{ID}/review-feedback/redact'>",
            (CSRF, "<input type='hidden' name='review_id' value='{ID}'>"),
            (("Remove review feedback", False),),
        )

        # Open, owner-can-delete.
        check((await _html(a, page)), [claim, cancel, delete])

        # Claimed by you.
        claimed = await a.post(
            f"{detail}/claim",
            headers=_ORIGIN,
            json={"idempotency_key": "claim", "csrf_token": author.csrf_token},
        )
        assert claimed.status_code == 200, claimed.text
        aid = claimed.json()["attempt_id"]
        check((await _html(a, page)), [renew, release, cancel, delete, submit])

        # Submitted: the author keeps cancel and delete; the admin reviewer gets cancel and review.
        sent = await a.post(
            f"{detail}/submit",
            headers=_ORIGIN,
            json=submission(aid, result="Contract result", idempotency_key=f"console-submit:{aid}")
            | {"csrf_token": author.csrf_token},
        )
        assert sent.status_code == 200, sent.text
        check((await _html(a, page)), [cancel, delete])
        reviewer_view = await _html(b, page)
        check(reviewer_view, [cancel, review])

        # Reviewed with feedback: the reviewer can remove feedback; the author can still delete.
        artifact_id = (await b.get(detail)).json()["latest_artifact"]["id"]
        reviewed = await b.post(
            f"{detail}/review",
            headers=_ORIGIN,
            json=decision(
                feedback="Contract feedback", idempotency_key=f"console-review:{artifact_id}"
            )
            | {"csrf_token": reviewer.csrf_token},
        )
        assert reviewed.status_code == 200, reviewed.text
        check((await _html(b, page)), [redact])
        check((await _html(a, page)), [delete])

        # An active member who is not an admin gets only the create form on the list page.
        # A viewer gets no forms at all (and no "Create task" text).
        async with factory.begin() as db:
            await db.execute(update(Member).where(Member.id == mid).values(role="member"))
        check((await _html(b, f"/console/workspaces/{wid}/tasks")), [create_task])
        async with factory.begin() as db:
            await db.execute(update(Member).where(Member.id == mid).values(role="viewer"))
        viewer_list = await _html(b, f"/console/workspaces/{wid}/tasks")
        check(viewer_list, [])
        assert "Create task" not in viewer_list
        check((await _html(b, page)), [])


async def test_members_and_invites_pages(workspace_app: Any) -> None:
    app, (owner, peer) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    wid = await _workspace(factory, settings, owner.user_id)
    async with _client(app, owner.credential) as client:
        note: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/members/me/note' "
            "data-kind='mutation'>",
            (CSRF, "<textarea name='note' maxlength='500'>"),
            (("Save note", False),),
        )
        leave: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/leave' data-kind='mutation'>",
            (
                CSRF,
                "<input type='hidden' name='expected_member_id' value='{ID}'>",
                "<input type='checkbox' data-confirm required>",
            ),
            (("Leave workspace", False),),
        )
        # Owner without candidates: no transfer form, a disabled script-free placeholder button.
        alone = await _html(client, f"/console/workspaces/{wid}/members")
        assert f"href='/console/workspaces/{wid}/invites'" in alone
        check(alone, [note, leave])
        assert "No other active members are available for ownership transfer." in alone
        assert re.search(r"<button\b[^>]*\bdisabled\b[^>]*>Transfer ownership</button>", alone)

        # Owner with candidates.
        await _joined(factory, settings, owner.user_id, peer.user_id, wid)
        members = await _html(client, f"/console/workspaces/{wid}/members")
        forms = check(
            members,
            [
                (
                    "<form method='post' "
                    "action='/console/api/workspaces/{ID}/members/{ID}/role' "
                    "data-kind='mutation'>",
                    (CSRF, "<select name='role'>", "<option>", "<option selected>", "<option>"),
                    (("Save role", False),),
                ),
                (
                    "<form method='post' "
                    "action='/console/api/workspaces/{ID}/members/{ID}/revoke' "
                    "data-kind='mutation'>",
                    (CSRF,),
                    (("Revoke", False),),
                ),
                note,
                leave,
                (
                    "<form method='post' "
                    "action='/console/api/workspaces/{ID}/transfer-owner' data-kind='mutation'>",
                    (
                        CSRF,
                        "<select name='member_id' required>",
                        "<option value='{ID}'>",
                        "<input type='hidden' name='confirmed' value='true'>",
                        "<input type='checkbox' data-confirm required>",
                    ),
                    (("Transfer ownership", False),),
                ),
            ],
        )
        assert forms[-1].transfer_options == ["Synthetic owner · member"]
        assert "<option selected>member</option>" in members
        assert "<label>New owner <select name='member_id' required>" in members
        assert "<input type='checkbox' data-confirm required> Confirm transfer" in members
        assert "<input type='checkbox' data-confirm required> Confirm leaving" in members
        # The members page offers the roles it allows, as bare options.
        assert (
            "<option>admin</option><option selected>member</option><option>viewer</option>"
            in members
        )

        # The invitation used for joining is exhausted. Only the fresh row gets a revoke form.
        active_invite = await _invite(factory, settings, owner.user_id, wid)
        invites = await _html(client, f"/console/workspaces/{wid}/invites")
        assert f"href='/console/workspaces/{wid}/invites' aria-current='page'" in invites
        revoke_invite: FormShape = (
            "<form method='post' action='/console/api/workspaces/{ID}/invites/{ID}/revoke' "
            "data-kind='mutation'>",
            (CSRF,),
            (("Revoke", False),),
        )
        check(
            invites,
            [
                revoke_invite,
                (
                    "<form method='post' action='/console/api/workspaces/{ID}/invites' "
                    "data-kind='invite-create'>",
                    (
                        CSRF,
                        "<select name='role'>",
                        "<option>",
                        "<option>",
                        "<input name='max_uses' type='number' min='1' max='50' value='1'>",
                        "<input name='expiry_days' type='number' min='1' max='30' value='7'>",
                    ),
                    (("Create invitation", True),),
                ),
            ],
        )
        assert "<option>member</option><option>viewer</option>" in invites
        assert invites.count("data-invite-select") == invites.count("Revoke selected") == 1
        assert all(
            "data-invite-select" not in form for form in re.findall(r"<form\b.*?</form>", invites)
        )
        revoke = f"/console/api/workspaces/{wid}/invites/{active_invite['id']}/revoke"
        denied = await client.post(revoke, headers=_ORIGIN, data={"csrf_token": "invalid"})
        assert denied.status_code == 403
        assert "data-invite-select" in await _html(client, f"/console/workspaces/{wid}/invites")
        native = await client.post(revoke, headers=_ORIGIN, data={"csrf_token": owner.csrf_token})
        assert native.status_code == 303
        retired = await _html(client, native.headers["location"])
        assert "data-invite-select" not in retired and "Revoke selected" not in retired
        assert "<span class='badge badge--danger'>revoked</span>" in retired
        assert "data-kind='invite-create'" in retired
        active_invite = await _invite(factory, settings, owner.user_id, wid)
        batch = re.search(
            r"<script src='(/console/_assets/invite-batch\.[a-f0-9]{16}\.js)' defer>", invites
        )
        assert batch is not None
        asset = await client.get(batch.group(1))
        assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
        result = await client.post(
            f"/console/api/workspaces/{wid}/invites/{active_invite['id']}/revoke",
            headers={**_ORIGIN, "Accept": "application/json"},
            data={"csrf_token": owner.csrf_token},
        )
        assert result.status_code == 200
        assert result.json() == {"next_path": native.headers["location"]}
        assert "data-invite-select" not in await _html(client, result.json()["next_path"])

    async with _client(app, peer.credential) as client:
        # A plain member has the note and leave forms but no owner-only controls.
        check((await _html(client, f"/console/workspaces/{wid}/members")), [note, leave])


async def test_agents_page_forms(agent_world: Any) -> None:
    from tests_collective.test_task_mcp import grant as grant_tasks

    w = agent_world
    register: FormShape = (
        "<form method='post' action='/console/api/agents'>",
        (
            CSRF,
            "<select name='family_id' required>",
            "<option value=''>",
            "<option value='{ID}'>",
            "<input name='name' required maxlength='40'>",
        ),
        (("Register", False),),
    )
    disable: FormShape = (
        "<form method='post' action='/console/api/agents/{ID}/disable'>",
        (CSRF,),
        (("Disable", False),),
    )
    grant_read: FormShape = (
        "<form method='post' action='/console/api/workspaces/{ID}/agents/{ID}/grant'>",
        (
            CSRF,
            "<input type='hidden' name='expected_member_id' value='{ID}'>",
            "<input type='hidden' name='permission' value='workspace:read'>",
        ),
        (("Grant workspace read", False),),
    )
    delete_agent: FormShape = (
        "<form method='post' action='/console/agents/{ID}/delete'>",
        (
            CSRF,
            "<input type='hidden' name='idempotency_key' value='delete:{ID}'>",
            "<input type='checkbox' name='confirmed' value='true' required>",
        ),
        (("Delete agent", False),),
    )
    grant_tasks_form: FormShape = (
        "<form method='post' action='/console/api/workspaces/{ID}/agents/{ID}/tasks/grant'>",
        (
            CSRF,
            "<input type='hidden' name='expected_member_id' value='{ID}'>",
            "<input type='checkbox' name='task_read' value='true'>",
            "<input type='checkbox' name='task_write' value='true'>",
        ),
        (("Grant selected task permissions", False),),
    )
    revoke_read: FormShape = (
        "<form method='post' action='/console/api/workspaces/{ID}/agents/{ID}/revoke'>",
        (CSRF, "<input type='hidden' name='expected_member_id' value='{ID}'>"),
        (("Revoke", False),),
    )

    def revoke_task(permission: str, field: str) -> FormShape:
        return (
            "<form method='post' action='/console/api/workspaces/{ID}/agents/{ID}/tasks/revoke'>",
            (
                CSRF,
                "<input type='hidden' name='expected_member_id' value='{ID}'>",
                f"<input type='hidden' name='{field}' value='true'>",
            ),
            ((f"Revoke {permission}", False),),
        )

    # Fresh registration, messaging off.
    fresh = await _html(w.b, "/console/agents")
    check(fresh, [register, disable, grant_read, delete_agent, grant_tasks_form])
    assert "Messaging shares your agent name" not in fresh

    # Workspace read and task grants, messaging still off.
    assert (
        await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{w.aid}/grant",
            expected_member_id=w.mid,
            permission="workspace:read",
        )
    ).status_code == 200
    assert (await grant_tasks(w, ["task:read", "task:write"])).status_code == 200
    granted = await _html(w.b, "/console/agents")
    check(
        granted,
        [
            register,
            disable,
            grant_read,
            delete_agent,
            grant_tasks_form,
            revoke_task("task:read", "task_read"),
            revoke_task("task:write", "task_write"),
            revoke_read,
        ],
    )

    # Messaging on, before and after a messaging grant.
    w.h.settings.a2a_enabled = True
    allow: FormShape = (
        "<form method='post' action='/console/api/workspaces/{ID}/agents/{ID}/messaging/grant'>",
        (
            CSRF,
            "<input type='hidden' name='expected_member_id' value='{ID}'>",
            "<select name='api_key_id'>",
            "<option value=''>",
        ),
        (("Allow messaging", False),),
    )
    revoke_messaging: FormShape = (
        "<form method='post' action='/console/api/workspaces/{ID}/agents/{ID}/messaging/revoke'>",
        (CSRF, "<input type='hidden' name='expected_member_id' value='{ID}'>"),
        (("Revoke messaging", False),),
    )
    before = await _html(w.b, "/console/agents")
    assert "Messaging shares your agent name" in before
    check(
        before,
        [
            register,
            disable,
            grant_read,
            delete_agent,
            grant_tasks_form,
            revoke_task("task:read", "task_read"),
            revoke_task("task:write", "task_write"),
            allow,
            revoke_read,
        ],
    )
    assert (
        await w.post(
            f"/console/api/workspaces/{w.wid}/agents/{w.aid}/messaging/grant",
            expected_member_id=w.mid,
        )
    ).status_code == 200
    after = await _html(w.b, "/console/agents")
    check(
        after,
        [
            register,
            disable,
            grant_read,
            delete_agent,
            grant_tasks_form,
            revoke_task("task:read", "task_read"),
            revoke_task("task:write", "task_write"),
            allow,
            revoke_messaging,
            revoke_read,
        ],
    )


def test_agent_task_revoke_labels_use_escaped_workspace_names_and_fallback() -> None:
    data = {
        "items": [{"id": "agent", "name": "Agent", "disabled": True, "grants": []}],
        "next_cursor": None,
        "task_controls": {
            "workspaces": [{"id": "listed", "name": "Research <notes>"}],
            "items": [
                {
                    "id": "agent",
                    "task_grants": [
                        {
                            "workspace_id": wid,
                            "expected_member_id": "member",
                            "permission": "task:read",
                        }
                        for wid in ("listed", "unlisted")
                    ],
                }
            ],
        },
    }
    page = _agents_html(data, {"items": [], "next_cursor": None}, "csrf")
    for wid, label in (("listed", "Research &lt;notes&gt;"), ("unlisted", "unlisted")):
        assert (
            f"{label}</span> · Granted task:read</p><form method='post' "
            f"action='/console/api/workspaces/{wid}/agents/agent/tasks/revoke'>"
        ) in page


async def test_agent_delete_sheets_target_their_own_agent(agent_world: Any) -> None:
    w = agent_world
    pair = await token_pair(w.h, w.b)
    access = await w.h.app.state.oauth_store.load_access(pair["access_token"])
    assert access is not None and access.claims
    registered = await w.post(
        "/console/api/agents", family_id=access.claims["family_id"], name="Second agent"
    )
    assert registered.status_code == 201, registered.text
    second_id = registered.json()["id"]
    page = await _html(w.b, "/console/agents")

    class _Sheets(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.ids: list[str] = []
            self.triggers: list[str] = []
            self.forms: dict[str, str] = {}
            self.current: str | None = None
            self.depth = 0

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            values = dict(attrs)
            if "id" in values:
                self.ids.append(str(values["id"]))
            if (
                tag == "button"
                and "popovertarget" in values
                and "popovertargetaction" not in values
            ):
                self.triggers.append(str(values["popovertarget"]))
            if tag == "div" and "popover" in values:
                self.current = str(values["id"])
                self.depth = 1
            elif tag == "div" and self.current is not None:
                self.depth += 1
            elif tag == "form" and self.current is not None:
                self.forms[self.current] = str(values["action"])

        def handle_endtag(self, tag: str) -> None:
            if tag == "div" and self.current is not None:
                self.depth -= 1
                if self.depth == 0:
                    self.current = None

    parser = _Sheets()
    parser.feed(page)
    parser.close()
    expected = {f"del-agent-{w.aid}", f"del-agent-{second_id}"}
    assert len(parser.ids) == len(set(parser.ids))
    assert set(parser.triggers) == expected
    assert len(parser.triggers) == len(expected)
    assert {ref: parser.forms[ref] for ref in expected} == {
        f"del-agent-{w.aid}": f"/console/agents/{w.aid}/delete",
        f"del-agent-{second_id}": f"/console/agents/{second_id}/delete",
    }


async def test_keys_and_login_pages(key_app: Any) -> None:
    app, (owner, _) = key_app
    create_key: FormShape = (
        "<form method='post' action='/console/api/api-keys'>",
        (
            CSRF,
            "<input name='name' required maxlength='40'>",
            "<input name='expires_in_days' type='number' min='1' max='90'>",
        ),
        (("Create API key", False),),
    )
    async with _client(app, owner.credential) as client:
        check((await _html(client, "/console/keys")), [create_key])
        created = await client.post(
            "/console/api/api-keys",
            data={"name": "Contract key", "csrf_token": owner.csrf_token, "expires_in_days": "1"},
            headers=_ORIGIN,
        )
        assert created.status_code == 201
        check(
            (await _html(client, "/console/keys")),
            [
                (
                    "<form method='post' action='/console/api/api-keys/{ID}/revoke'>",
                    (CSRF,),
                    (("Revoke", False),),
                ),
                create_key,
            ],
        )
        # Signed-in account page: the sign-out form.
        check(
            (await _html(client, "/login")),
            [
                (
                    "<form method='post' action='/logout'>",
                    (CSRF,),
                    (("Sign out", False),),
                )
            ],
        )


async def test_privacy_and_erasure_pages(workspace_app: Any) -> None:
    app, (ordinary, _) = workspace_app
    settings = app.state.settings
    settings.personal_export_enabled = True
    settings.erasure_acceptance_enabled = True
    settings.erasure_suppression_key_id = "first"
    settings.erasure_suppression_keys = {"first": SecretStr("ac" * 32)}
    owner = await _interactive_session(app, ordinary.user_id)
    async with _client(app, owner.credential) as client:
        check(
            (await _html(client, "/console/privacy")),
            [
                (
                    "<form method='post' action='/console/privacy/exports'>",
                    (CSRF,),
                    (("Create and download export", False),),
                )
            ],
        )
        check(
            (await _html(client, "/console/privacy/erasure")),
            [
                (
                    "<form method='post' action='/console/privacy/erasure'>",
                    (
                        CSRF,
                        "<input type='checkbox' name='confirmed' value='true' required>",
                    ),
                    (("Submit erasure request", False),),
                )
            ],
        )


async def test_join_pages(workspace_app: Any) -> None:
    app, (owner, guest) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    wid = await _workspace(factory, settings, owner.user_id)
    made = await _invite(factory, settings, owner.user_id, wid)
    cancel: FormShape = (
        "<form method='post' action='/join/cancel' data-kind='join'>",
        (CSRF,),
        (("Cancel", True),),
    )
    async with _client(app, guest.credential) as client:
        # Code entry.
        entry = await _html(client, "/join")
        check(
            entry,
            [
                (
                    "<form method='post' action='/join' data-kind='join'>",
                    (CSRF, "<input name='code' required maxlength='32' autocomplete='off'>"),
                    (("Preview invitation", True),),
                ),
                cancel,
            ],
        )
        # Preview of a valid invitation.
        selected = await client.post(
            "/join",
            data={"csrf_token": guest.csrf_token, "code": made["code"]},
            headers={**_ORIGIN, "Accept": "application/json"},
        )
        assert selected.status_code == 200, selected.text
        preview = await _html(client, "/join")
        assert "Review invitation" in preview
        check(
            preview,
            [
                (
                    "<form method='post' action='/join/accept' data-kind='join'>",
                    (
                        CSRF,
                        "<input type='hidden' name='confirmation' value='{CONF}'>",
                        "<textarea name='note' maxlength='500'>",
                        "<input type='checkbox' data-confirm required>",
                    ),
                    (("Accept and join", True),),
                ),
                cancel,
            ],
        )


async def test_page_sweep_shell_csp_and_headers(workspace_app: Any) -> None:
    """Phase 2: Every page family loads only same-origin UI assets."""
    app, (owner, peer) = workspace_app
    pages: dict[str, str] = {}

    async def sweep(
        client: httpx.AsyncClient, url: str, referrer: str, *, signed_in: bool = True
    ) -> None:
        response = await client.get(url)
        assert response.status_code == 200, (url, response.text)
        assert "text/html" in response.headers["content-type"]
        policy = response.headers["content-security-policy"]
        assert "style-src 'self'" in policy and "unsafe-inline" not in policy, url
        assert policy.count("style-src") == 1 and "style-src 'none'" not in policy
        text = response.text
        assert STYLESHEET_HREF in text, url
        assert policy.count("script-src 'self'") == 1, url
        theme = re.search(r"<script src='(/console/_assets/theme\.[a-f0-9]{16}\.js)'>", text)
        assert theme is not None, url
        logout = re.search(
            r"<script src='(/console/_assets/logout\.[a-f0-9]{16}\.js)' defer>", text
        )
        assert (logout is not None) == signed_in, url
        assert ("data-logout-csrf=" in text) == signed_in, url
        if signed_in:
            assert text.count("data-logout-csrf=") == 1
            assert policy.count("connect-src 'self'") == 1, url
        elif url.startswith("/login"):
            assert "connect-src" not in policy, url
        if logout is not None and url == "/join":
            asset = await client.get(logout.group(1))
            assert asset.status_code == 200
            assert asset.headers["content-type"] == "application/javascript"
            assert "immutable" in asset.headers["cache-control"]
        if url == "/login":
            asset = await client.get(theme.group(1))
            assert asset.status_code == 200
            assert asset.headers["content-type"] == "application/javascript"
            assert "immutable" in asset.headers["cache-control"]
        assert "style=" not in text and "<style" not in text, url
        assert text.count("<main") == 1, url
        assert response.headers["cache-control"] == "no-store", url
        assert response.headers["referrer-policy"] == referrer, url
        if url in {"/login", "/login?join=1"}:
            assert "class='brand'" in text and "class='tabbar'" not in text
            assert "aria-label='Console'" not in text
        pages[url] = text
        if "/join/_forms.js" in text:
            # Hard rule 8: the live status and the submit buttons come after `<main`, never in
            # the chrome, so `_forms.js` finds them first.
            main_at = text.index("<main")
            status_at = text.find("role='status'")
            assert status_at == -1 or status_at > main_at, url
            for form in re.finditer(r"<form\b[^>]*data-kind=.*?</form>", text):
                assert form.start() > main_at and "<button" in form.group(0), url

    async with _client(app, owner.credential) as client:
        wid = await _create_workspace(client, owner, "Sweep workspace")
        created = await client.post(
            f"/console/api/workspaces/{wid}/tasks",
            headers=_ORIGIN,
            json={"title": "Sweep", "idempotency_key": "sweep", "csrf_token": owner.csrf_token},
        )
        assert created.status_code == 200, created.text
        tid = created.json()["task_id"]
        root = f"/console/workspaces/{wid}"
        await sweep(client, "/login", "same-origin")
        await sweep(client, "/join", "no-referrer")
        await sweep(client, "/console/workspaces", "same-origin")
        await sweep(client, root, "same-origin")
        await sweep(client, root + "/tasks", "same-origin")
        await sweep(client, f"{root}/tasks/{tid}", "same-origin")
        await sweep(client, root + "/members", "same-origin")
        await sweep(client, root + "/invites", "same-origin")
        await sweep(client, root + "/history", "same-origin")
        await sweep(client, root + "/deleted-history", "same-origin")
        await sweep(client, "/console/agents", "same-origin")
        await sweep(client, "/console/keys", "same-origin")
        await sweep(client, f"{root}/tasks/{tid}/history", "same-origin")
        # Non-HTML responses keep today's policy: no style-src (S1).
        script = await client.get("/join/_forms.js")
        assert "style-src" not in script.headers["content-security-policy"]
        invite = await client.post(
            f"/console/api/workspaces/{wid}/invites",
            data={"csrf_token": owner.csrf_token, "role": "member"},
            headers={**_ORIGIN, "Accept": "application/json"},
        )
        assert invite.status_code == 201
        assert "style-src" not in invite.headers["content-security-policy"]
    async with _client(app) as anonymous:
        await sweep(anonymous, "/login", "same-origin", signed_in=False)
        await sweep(anonymous, "/login?join=1", "no-referrer", signed_in=False)
        await sweep(anonymous, "/join", "no-referrer", signed_in=False)
    async with _client(app, peer.credential) as joiner:
        await sweep(joiner, "/login?join=1", "no-referrer")
    settings = app.state.settings
    settings.personal_export_enabled = True
    settings.erasure_acceptance_enabled = True
    settings.erasure_suppression_key_id = "first"
    settings.erasure_suppression_keys = {"first": SecretStr("ac" * 32)}
    interactive = await _interactive_session(app, owner.user_id)
    async with _client(app, interactive.credential) as privacy_client:
        await sweep(privacy_client, "/console/privacy", "same-origin")
        await sweep(privacy_client, "/console/privacy/erasure", "same-origin")
    assert "class='chrome'" in pages[f"/console/workspaces/{wid}/members"]
    assert "class='chrome'" not in pages["/join"] and "class='tabbar'" not in pages["/join"]
    assert_classes_in_stylesheet("".join(pages.values()))


async def test_chrome_privacy_entry_follows_the_flags(workspace_app: Any) -> None:
    app, (ordinary, _) = workspace_app
    settings = app.state.settings
    session = await _interactive_session(app, ordinary.user_id)
    async with _client(app, session.credential) as client:
        assert "Privacy" not in await _html(client, "/console/workspaces")
        settings.personal_export_enabled = True
        on = await _html(client, "/console/workspaces")
        assert on.count("href='/console/privacy'") == 2  # top bar and tab bar
        privacy = await _html(client, "/console/privacy")
        assert privacy.count("href='/console/privacy' aria-current='page'") == 2
        settings.personal_export_enabled = False
        settings.erasure_acceptance_enabled = True
        settings.erasure_suppression_key_id = "first"
        settings.erasure_suppression_keys = {"first": SecretStr("ac" * 32)}
        erasure = await _html(client, "/console/privacy/erasure")
        assert erasure.count("href='/console/privacy/erasure' aria-current='page'") == 2
        assert "data-logout-csrf" in erasure and "Sign out" not in erasure


async def test_workspace_pages_render_peer_text_inert_and_the_delete_sheet(
    workspace_app: Any,
) -> None:
    app, (owner, peer) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    name = "Peer <b>bold</b> & \"q\" 'tick'"
    escaped = "Peer &lt;b&gt;bold&lt;/b&gt; &amp; &quot;q&quot; &#x27;tick&#x27;"
    async with _client(app, owner.credential) as client:
        empty = await _html(client, "/console/workspaces")
        assert "You are not in any workspace yet" in empty and "<ul class='rows'>" not in empty
        assert "<a href='/join'>Join a workspace</a>" in empty and "rel='next'" not in empty
        created = await client.post(
            "/console/api/workspaces",
            headers=_ORIGIN,
            json={
                "name": name,
                "brief": "Brief <script>alert(1)</script>",
                "csrf_token": owner.csrf_token,
            },
        )
        wid = created.json()["id"]
        listing = await _html(client, "/console/workspaces")
        pi = f"<span class='pi'><span class='vh'>Peer-written: </span>{escaped}</span>"
        assert pi in listing and "<b>" not in listing
        assert f"<a class='row' href='/console/workspaces/{wid}'>" in listing
        assert "<span class='badge'>owner</span>" in listing
        assert "<ul class='rows'>" in listing and "<p class='legend'>" in listing
        page = await _html(client, f"/console/workspaces/{wid}")
        assert page.count(pi) >= 3  # breadcrumb, h1 and the sheet text
        assert "<b>" not in page and "<script>" not in page
        assert (
            "<figure class='peer'>" in page
            and "Brief &lt;script&gt;alert(1)&lt;/script&gt;" in page
        )
        assert "<nav class='wsnav' aria-label='Workspace sections'>" in page
        assert f"href='/console/workspaces/{wid}/tasks'" in page
        assert "<nav class='crumbs'" in page and "<ol" not in page
        # One sheet, with matching trigger; the delete form sits inside it, Keep button after it.
        assert page.count("popovertarget='del-workspace'") == 2
        assert page.count("<div class='sheet' id='del-workspace' popover") == 1
        assert page.index("<form method='post' action='/console/workspaces/") < page.index(
            "popovertargetaction='hide'"
        )
    await _joined(factory, settings, owner.user_id, peer.user_id, wid)
    async with _client(app, peer.credential) as client:
        member = await _html(client, f"/console/workspaces/{wid}")
        assert "del-workspace" not in member and "Delete workspace" not in member
        assert "<form" not in member


async def test_task_pages_render_hostile_text_inert_in_every_state(workspace_app: Any) -> None:
    from agents_collective.db import utcnow
    from agents_collective.models import ArtifactVersion, Review

    app, (author, reviewer) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    hostile = "<b>x</b><script>alert(1)</script>"
    escaped = "&lt;b&gt;x&lt;/b&gt;&lt;script&gt;alert(1)&lt;/script&gt;"
    pages: list[str] = []
    async with _client(app, author.credential) as a, _client(app, reviewer.credential) as b:
        wid = await _create_workspace(a, author, "Hostile tasks")
        mid = await _joined(factory, settings, author.user_id, reviewer.user_id, wid)
        async with factory.begin() as db:
            await db.execute(update(Member).where(Member.id == mid).values(role="admin"))
        root = f"/console/api/workspaces/{wid}/tasks"
        created = await a.post(
            root,
            headers=_ORIGIN,
            json={
                "title": hostile,
                "description": hostile,
                "idempotency_key": "hostile",
                "csrf_token": author.csrf_token,
            },
        )
        tid = created.json()["task_id"]
        detail, page = f"{root}/{tid}", f"/console/workspaces/{wid}/tasks/{tid}"

        async def look(client: httpx.AsyncClient, step: str | None) -> str:
            text = await _html(client, page)
            pages.append(text)
            assert "<b>" not in text and "<script>" not in text
            assert (
                text.count(f"<h1><span class='pi'><span class='vh'>Peer-written: </span>{escaped}")
                == 1
            )
            assert f"<pre>{escaped}</pre>" in text
            assert "Claiming coordinates ownership; it does not execute work." in text
            assert text.count("<ol") == 1 and "class='life" in text
            assert "<a href='/console/workspaces'>Workspaces</a>" in text
            assert f"<a href='/console/workspaces/{wid}/tasks'>Tasks</a>" in text
            assert (
                f"<a href='/console/workspaces/{wid}/tasks/{tid}/history'>Task history</a>" in text
            )
            if step is not None:
                assert _step(text) == step
            return text

        def _step(text: str) -> str:
            found = re.search(
                r"aria-current='step'><span><span class='vh'>Current step: </span>([^<]+)", text
            )
            assert found is not None
            return found.group(1)

        opened = await look(a, "Open")
        assert opened.count("<div class='sheet' id='del-task' popover") == 1
        assert opened.count("popovertarget='del-task'") == 2
        listing = await _html(a, f"/console/workspaces/{wid}/tasks")
        pages.append(listing)
        assert f"<a class='row' href='/console/workspaces/{wid}/tasks/{tid}'>" in listing
        assert "<span class='badge badge--outline'>open</span>" in listing
        assert f"<span class='pi'><span class='vh'>Peer-written: </span>{escaped}" in listing
        claimed = await a.post(
            f"{detail}/claim",
            headers=_ORIGIN,
            json={"idempotency_key": "claim", "csrf_token": author.csrf_token},
        )
        aid = claimed.json()["attempt_id"]
        text = await look(a, "Claimed")
        assert "<h2>Claim</h2>" in text and "<h2>Submit a result</h2>" in text
        assert "<h2>Other actions</h2>" in text and "<h2>Review this result</h2>" not in text
        sent = await a.post(
            f"{detail}/submit",
            headers=_ORIGIN,
            json=submission(aid, result=hostile, idempotency_key=f"console-submit:{aid}")
            | {"csrf_token": author.csrf_token},
        )
        assert sent.status_code == 200, sent.text
        text = await look(b, "Submitted")
        assert "<h2>Review this result</h2>" in text and "<h2>Submit a result</h2>" not in text
        assert f"<pre>{escaped}</pre>" in text and "Untrusted peer result text" in text
        artifact_id = (await b.get(detail)).json()["latest_artifact"]["id"]
        reviewed = await b.post(
            f"{detail}/review",
            headers=_ORIGIN,
            json=decision(feedback=hostile, idempotency_key=f"console-review:{artifact_id}")
            | {"csrf_token": reviewer.csrf_token},
        )
        assert reviewed.status_code == 200, reviewed.text
        text = await look(b, "Accepted")
        assert "Untrusted peer review feedback" in text and "<h2>Review this result</h2>" in text
        assert "<span class='badge'>approve</span>" in text
        # Tombstoned result and feedback: only the notices remain, with neutral captions.
        async with factory.begin() as db:
            await db.execute(
                update(ArtifactVersion)
                .where(ArtifactVersion.id == artifact_id)
                .values(result=None, tombstoned_at=utcnow())
            )
            await db.execute(
                update(Review)
                .where(Review.artifact_version_id == artifact_id)
                .values(feedback=None, tombstoned_at=utcnow())
            )
        text = await look(a, "Accepted")
        assert "Result text removed." in text and "Review feedback removed." in text
        assert "Untrusted peer result text" not in text and "peer result" not in text
        assert "<p class='removed'>Result text removed.</p>" in text
    assert_classes_in_stylesheet("".join(pages))


class _FirstStatus(HTMLParser):
    """Finds the first element with role='status' and whether it is empty."""

    def __init__(self) -> None:
        super().__init__()
        self.tag: str | None = None
        self.empty = False
        self._watch = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.tag is None and ("role", "status") in attrs:
            self.tag = tag
            self._watch = True
            self.empty = True

    def handle_data(self, data: str) -> None:
        if self._watch:
            self.empty = False

    def handle_endtag(self, tag: str) -> None:
        if self._watch and tag == self.tag:
            self._watch = False


def _first_status(page: str) -> _FirstStatus:
    parser = _FirstStatus()
    parser.feed(page)
    parser.close()
    return parser


async def test_first_status_element_is_the_empty_live_status(workspace_app: Any) -> None:
    """Plan 5.3: `_forms.js` writes into the first `[role=status]`, so it must be the live one."""
    app, (owner, guest) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    wid = await _workspace(factory, settings, owner.user_id)
    async with factory.begin() as db:
        await db.execute(
            update(Workspace).where(Workspace.id == wid).values(secret_scan="suspected")  # noqa: S106
        )
    made = await _invite(factory, settings, owner.user_id, wid)
    async with _client(app, owner.credential) as client:
        for url in (f"/console/workspaces/{wid}/members", f"/console/workspaces/{wid}/invites"):
            status = _first_status(await _html(client, url))
            assert status.tag == "p" and status.empty, url
    async with _client(app, guest.credential) as client:
        entry_html = await _html(client, "/join")
        assert "class='page page--narrow'" in entry_html
        entry = _first_status(entry_html)
        assert entry.tag == "p" and entry.empty
        selected = await client.post(
            "/join",
            data={"csrf_token": guest.csrf_token, "code": made["code"]},
            headers={**_ORIGIN, "Accept": "application/json"},
        )
        assert selected.status_code == 200, selected.text
        preview_html = await _html(client, "/join")
        assert "<main id='main' class='page'>" in preview_html and "class='split'" in preview_html
        preview = _first_status(preview_html)
        assert preview.tag == "p" and preview.empty
        assert "Content scan flagged" in preview_html


async def test_members_and_invites_render_peer_text_inert_and_keep_the_notes(
    workspace_app: Any,
) -> None:
    from agents_collective.models import User

    app, (owner, peer) = workspace_app
    factory, settings = app.state.sessionmaker, app.state.settings
    hostile = "<b>x</b><script>alert(1)</script> & \"q\" 'tick'"
    escaped = (
        "&lt;b&gt;x&lt;/b&gt;&lt;script&gt;alert(1)&lt;/script&gt; "
        "&amp; &quot;q&quot; &#x27;tick&#x27;"
    )
    wid = await _workspace(factory, settings, owner.user_id)
    await _joined(factory, settings, owner.user_id, peer.user_id, wid)
    async with factory.begin() as db:
        user = await db.get(User, peer.user_id)
        assert user is not None
        user.display_name = hostile
    note = "line one <i>x</i>\nline two & more"
    async with _client(app, peer.credential) as client:
        saved = await client.post(
            f"/console/api/workspaces/{wid}/members/me/note",
            headers=_ORIGIN,
            json={"note": note, "csrf_token": peer.csrf_token},
        )
        assert saved.status_code in {200, 303}, saved.text
        mine = await _html(client, f"/console/workspaces/{wid}/members")
        # The user's own text is neither altered nor stripped: the newline survives.
        assert (
            "<textarea name='note' maxlength='500'>line one &lt;i&gt;x&lt;/i&gt;\n"
            "line two &amp; more</textarea>"
        ) in mine
        assert "<b>" not in mine and "<script>" not in mine
    async with _client(app, owner.credential) as client:
        page = await _html(client, f"/console/workspaces/{wid}/members")
        pi = "<span class='pi'><span class='vh'>Peer-written: </span>"
        assert f"<strong>{pi}{escaped}</span></strong>" in page
        assert f"{pi}line one &lt;i&gt;x&lt;/i&gt;\nline two &amp; more</span>" in page
        assert "<b>" not in page and "<script>" not in page and "<i>x" not in page
        assert "<span class='badge'>You</span>" in page
        assert "<li class='row-item'><div class='row row--stack'>" in page
        assert "<nav class='wsnav'" in page and "<p role='status'></p>" in page
        assert "<details class='disc'><summary>Transfer ownership</summary>" in page
        assert "<details class='disc'><summary>Leave workspace</summary>" in page
        # The transfer option carries the escaped label and role only.
        assert f"{escaped} · member</option>" in page
        await _invite(factory, settings, owner.user_id, wid)
        invites = await _html(client, f"/console/workspaces/{wid}/invites")
        assert invites.count("<li class='row-item'>") == 2
        assert re.search(r"<span class='mono'>\d/\d</span> uses", invites)
        assert re.search(r"Expires <span class='mono'>\d{4}-\d\d-\d\d</span>", invites)
        assert "<span class='badge badge--ok'>active</span>" in invites
        assert invites.count("/revoke' data-kind='mutation'>") == 1
        assert (
            "<p class='note'>JavaScript is required to create an invitation; "
            "other forms submit normally.</p>"
        ) in invites
        assert "<section data-result hidden aria-live='polite'></section>" in invites
        assert_classes_in_stylesheet(page + invites)

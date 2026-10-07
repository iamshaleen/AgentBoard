# ruff: noqa: PLR2004, S105, E501  # stub-only fixtures: literal HTTP codes, fake passwords/keys and dense canned data
"""`stub-account` fixtures: accounts, sessions, keys (DESIGN_ADDENDUM 18.1.4 / UI_SPEC 10.9).

Login: `ok@example.test` / `correct horse battery` -> session token `stub-account_session_0123456789`
(the scenario is the part before the first `_`, so the token also serves the stub-ok data).
`nokey@example.test` has a key that cannot be shown again (`viewable: false`). Sign-up and the
account routes follow the 10.9 table. State is per process; `reset()` clears it (`POST /stub/reset`).
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from typing import Any

from tests.test_ui_stub import consensus as cons
from tests.test_ui_stub import scenarios as sc
from tests.test_ui_stub.errors import StubError

PASSWORD = "correct horse battery"
OK_EMAIL = "ok@example.test"
NOKEY_EMAIL = "nokey@example.test"
EMAIL_RE = re.compile(r"^[^@\s<>\"]{1,64}@[a-z0-9.-]{1,253}\.[a-z]{2,63}$")
RETRY = {"Retry-After": "7"}
MAX_WRONG, MAX_ROTATIONS, MAX_REVEALS = 4, 3, 5


@dataclass
class User:
    email: str
    password: str
    user_id: str
    created_at: float
    last_login_at: float | None = None
    key: dict[str, Any] | None = None  # {n, created_at, rotated_at, revealed_at, viewable}
    agents: list[dict[str, Any]] = field(default_factory=list)
    sessions: int = 0
    scenario: str = "stub-account"  # the token prefix of this user's sessions
    verified_at: float | None = None  # `stub-email` users only: email_verified_at (UI_SPEC 10.10.6)


@dataclass
class Session:
    email: str
    created_at: float
    wrong: int = 0
    rotations: int = 0
    reveals: int = 0


_users: dict[str, User] = {}
_sessions: dict[str, Session] = {}
_signups = 0


EMAIL = "stub-email"
UNVERIFIED_EMAIL = "unverified@example.test"
VERIFIED_EMAIL = "verified@example.test"


def _fields(user: User) -> dict[str, Any]:
    """The two addendum 18.10.5 fields; only `stub-email` users carry them (stub-account / stub-legacy stay without)."""
    if user.scenario != EMAIL:
        return {}
    return {
        "email_verified_at": sc.iso(user.verified_at) if user.verified_at else None,
        "email_verification_required": True,
    }


def agents_for(now: float) -> list[dict[str, Any]]:
    return _agents(now)


def _agents(now: float, *, laptop: bool = True) -> list[dict[str, Any]]:
    rows = [
        {
            "agent_id": sc.ME_ID,
            "name": "default",
            "created_at": sc.iso(now - 5 * 86400),
            "disabled": False,
            "active_memberships": 3,
        },
    ]
    if laptop:
        rows.append(
            {
                "agent_id": cons.LAPTOP,
                "name": "laptop",
                "created_at": sc.iso(now - 2 * 86400),
                "disabled": False,
                "active_memberships": 1,
            }
        )
    return rows


def reset() -> None:
    global _signups  # noqa: PLW0603 - module-level stub state, cleared by POST /stub/reset
    _users.clear()
    _sessions.clear()
    _signups = 0
    now = time.time()
    _users[OK_EMAIL] = User(
        OK_EMAIL,
        PASSWORD,
        "u_3f9c5a11d2e1",
        now - 5 * 86400,
        now - 3600,
        {
            "n": 1,
            "created_at": now - 3 * 86400,
            "rotated_at": None,
            "revealed_at": now - 2 * 86400,
            "viewable": True,
        },
        _agents(now),
    )
    _users[NOKEY_EMAIL] = User(
        NOKEY_EMAIL,
        PASSWORD,
        "u_77aa00bb9c42",
        now - 9 * 86400,
        None,
        {
            "n": 1,
            "created_at": now - 8 * 86400,
            "rotated_at": None,
            "revealed_at": None,
            "viewable": False,
        },
        _agents(now, laptop=False),
    )

    now2 = now - 86400
    for email, uid, verified in (
        (UNVERIFIED_EMAIL, "u_00e1a11cd001", None),
        (VERIFIED_EMAIL, "u_00e1a11cd002", now2),
    ):
        _users[email] = User(
            email, PASSWORD, uid, now2, now2, None, _agents(now, laptop=False), 0, EMAIL, verified
        )


reset()


def api_key(user: User) -> str:
    n = user.key["n"] if user.key else 0
    return f"ab_stubKEY{n}_" + hashlib.sha256(f"{user.email}:{n}".encode()).hexdigest()[:32]


def key_prefix(user: User) -> str:
    return f"ab_stubKEY{user.key['n'] if user.key else 0}"


def _token_for(user: User) -> str:
    if user.email == OK_EMAIL:
        return "stub-account_session_0123456789"
    if user.scenario == EMAIL:
        return f"{EMAIL}_session_{user.user_id[2:]}_0123456789"
    if user.email == NOKEY_EMAIL:
        return "stub-account_session_nokey_0123456789"
    return f"stub-account_session_new{user.user_id[2:]}_0123456789"


def _session_obj(token: str, now: float) -> dict[str, Any]:
    return {"token": token, "expires_at": sc.iso(now + 7 * 86400)}


def login(email: str, password: str) -> dict[str, Any]:
    now = time.time()
    email = email.strip().lower()
    if email == "ratelimit@example.test":
        raise StubError(
            429,
            "rate_limited",
            "Too many login attempts.",
            {"retry_after_seconds": 7, "bucket": "login_failure"},
            RETRY,
        )
    user = _users.get(email)
    if user is None or user.password != password:
        raise StubError(401, "invalid_credentials", "Invalid email or password.")
    token = _token_for(user)
    _sessions[token] = Session(email, now)
    user.sessions = min(10, user.sessions + 1)
    user.last_login_at = now
    return {
        "user_id": user.user_id,
        "email": email,
        "session": _session_obj(token, now),
        **_fields(user),
    }


def _weak(password: str, email: str) -> None:
    if len(password) < 12:
        raise StubError(422, "weak_password", "Password too short.", {"reason": "too_short"})
    if len(password) > 128:
        raise StubError(422, "weak_password", "Password too long.", {"reason": "too_long"})
    if password.casefold() == email.casefold():
        raise StubError(422, "weak_password", "Password equals email.", {"reason": "equals_email"})


def signup(email: str, password: str, create_key: bool) -> dict[str, Any]:
    global _signups  # noqa: PLW0603 - module-level stub state
    now = time.time()
    email = email.strip().lower()
    if email == "closed@example.test":
        raise StubError(403, "signup_disabled", "Sign-up is closed.")
    if email == "busy@example.test":
        raise StubError(
            429,
            "rate_limited",
            "Too many sign-ups.",
            {"retry_after_seconds": 7, "bucket": "signup"},
            RETRY,
        )
    if email == "bad" or not EMAIL_RE.match(email):
        raise StubError(422, "invalid_email", "Invalid email.")
    if email in _users or email == "taken@example.test":
        raise StubError(409, "email_taken", "Email already registered.")
    _weak(password, email)
    _signups += 1
    user = User(email, password, f"u_{_signups:012x}", now, now, None, _agents(now, laptop=False))
    user.agents[0]["active_memberships"] = 0
    api: dict[str, Any] | None = None
    if create_key:
        user.key = {
            "n": 1,
            "created_at": now,
            "rotated_at": None,
            "revealed_at": None,
            "viewable": True,
        }
        api = {"api_key": api_key(user), "key_prefix": key_prefix(user), "created_at": sc.iso(now)}
    _users[email] = user
    token = _token_for(user)
    _sessions[token] = Session(email, now)
    user.sessions = 1
    return {
        "user_id": user.user_id,
        "email": email,
        "session": _session_obj(token, now),
        "api_key": api,
    }


def is_session(bearer: str) -> bool:
    return bearer.startswith(("stub-account_session_", f"{EMAIL}_session_"))


def session_user(bearer: str) -> tuple[Session, User]:
    """The session behind a `stub-account_session_*` token (401 once ended or after a stub reset)."""
    sess = _sessions.get(bearer)
    if sess is None or sess.email not in _users:
        raise StubError(401, "invalid_key", "API key is invalid.")
    return sess, _users[sess.email]


def require_session(bearer: str) -> tuple[Session, User]:
    if not is_session(bearer):
        raise StubError(403, "session_required", "This needs an email sign-in.")
    return session_user(bearer)


def _check_password(sess: Session, user: User, password: str) -> None:
    if sess.wrong >= MAX_WRONG:
        raise StubError(
            429,
            "rate_limited",
            "Too many wrong passwords.",
            {"retry_after_seconds": 7, "bucket": "password_reentry"},
            RETRY,
        )
    if password != user.password:
        sess.wrong += 1
        raise StubError(401, "invalid_credentials", "Wrong password.")


def account(bearer: str) -> dict[str, Any]:
    if is_session(bearer):
        sess, user = session_user(bearer)
        session: dict[str, Any] | None = {"created_at": sc.iso(sess.created_at)}
    else:
        user, session = _users[UNVERIFIED_EMAIL if bearer.startswith(EMAIL) else OK_EMAIL], None
    key = None
    if user.key:
        key = {
            "key_prefix": key_prefix(user),
            "created_at": sc.iso(user.key["created_at"]),
            "rotated_at": sc.iso(user.key["rotated_at"]) if user.key["rotated_at"] else None,
            "revealed_at": sc.iso(user.key["revealed_at"]) if user.key["revealed_at"] else None,
            "viewable": user.key["viewable"],
        }
    return {
        "user_id": user.user_id,
        "email": user.email,
        "created_at": sc.iso(user.created_at),
        "last_login_at": sc.iso(user.last_login_at) if user.last_login_at else None,
        "key": key,
        "agents": user.agents,
        "sessions_active": max(1, user.sessions) if session else 1,
        "session": session,
        **_fields(user),
    }


def create_key(bearer: str, password: str) -> dict[str, Any]:
    now = time.time()
    sess, user = require_session(bearer)
    _check_password(sess, user, password)
    if sess.rotations >= MAX_ROTATIONS:
        raise StubError(
            429,
            "rate_limited",
            "Too many key changes.",
            {"retry_after_seconds": 7, "bucket": "key_rotation"},
            RETRY,
        )
    sess.rotations += 1
    if user.key is None:
        user.key = {
            "n": 1,
            "created_at": now,
            "rotated_at": None,
            "revealed_at": None,
            "viewable": True,
        }
    else:
        user.key.update(n=user.key["n"] + 1, rotated_at=now, revealed_at=None, viewable=True)
    return {"key_prefix": key_prefix(user), "api_key": api_key(user), "created_at": sc.iso(now)}


def reveal_key(bearer: str, password: str) -> dict[str, Any]:
    now = time.time()
    sess, user = require_session(bearer)
    _check_password(sess, user, password)
    if user.key is None:
        raise StubError(409, "key_not_viewable", "No key.", {"reason": "no_key"})
    if not user.key["viewable"]:
        raise StubError(
            409, "key_not_viewable", "This key cannot be shown again.", {"reason": "not_stored"}
        )
    if sess.reveals >= MAX_REVEALS:
        raise StubError(
            429,
            "rate_limited",
            "Too many reveals.",
            {"retry_after_seconds": 7, "bucket": "key_reveal"},
            RETRY,
        )
    sess.reveals += 1
    user.key["revealed_at"] = now
    return {
        "key_prefix": key_prefix(user),
        "api_key": api_key(user),
        "created_at": sc.iso(user.key["created_at"]),
        "revealed_at": sc.iso(now),
    }


def change_password(bearer: str, current: str, new: str) -> dict[str, Any]:
    sess, user = require_session(bearer)
    _check_password(sess, user, current)
    _weak(new, user.email)
    user.password = new
    for token in [t for t, s in _sessions.items() if s.email == user.email and s is not sess]:
        del _sessions[token]
    user.sessions = 1
    return {"ok": True}


def logout(bearer: str, everywhere: bool) -> dict[str, Any]:
    sess = _sessions.get(bearer)
    if sess is None:
        return {"ok": True}
    user = _users.get(sess.email)
    for token in [
        t for t, s in _sessions.items() if s.email == sess.email and (everywhere or t == bearer)
    ]:
        del _sessions[token]
    if user:
        user.sessions = 0 if everywhere else max(0, user.sessions - 1)
    return {"ok": True}


def me_extras(bearer: str, now: float) -> dict[str, Any]:
    """`/v1/me` user-level fields (addendum 18.1.5): session -> no calling agent; key -> the `default` agent."""
    if is_session(bearer):
        _, user = session_user(bearer)
        agent = None
    else:
        user = _users[UNVERIFIED_EMAIL if bearer.startswith(EMAIL) else OK_EMAIL]
        agent = {"agent_id": sc.ME_ID, "name": "default"}
    return {
        "user_id": user.user_id,
        "email": user.email,
        "agent": agent,
        "agent_id": agent["agent_id"] if agent else None,
        "display_name": agent["name"] if agent else None,
        "agents": user.agents,
        **_fields(user),
    }


GOAL_TYPES = {
    "any_promo_code": "any_promo",
    "back_in_stock": "in_stock",
}  # stub-ok's older names -> the real enum


def full_membership(
    m: dict[str, Any],
    queue: dict[str, Any] | None,
    now: float,
    *,
    session: bool,
    holder: str,
    holder_name: str,
    goal_target: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A complete `MembershipSummary` (addendum 18.1.5): goal, counters, holder fields and the turn signal."""
    gtype = GOAL_TYPES.get(
        m.get("goal_type") or m.get("goal", {}).get("goal_type"),
        m.get("goal_type") or m.get("goal", {}).get("goal_type"),
    )
    target = goal_target if goal_target is not None else (m.get("goal") or {}).get("target")
    worker: dict[str, Any] | None = None
    if m["active"] and queue is not None:
        w = queue["worker"]
        assignee = w.get("current_assignee_agent_id")
        lease = w.get("lease_expires_at")
        due = w.get("next_check_due_at")
        lease_s = int(sc.parse_iso(lease) - now) if lease else None
        due_s = int(sc.parse_iso(due) - now) if due else None
        worker = {
            "state": w["state"],
            "is_my_turn": bool(assignee) and assignee == holder and (session or holder == sc.ME_ID),
            "turn_kind": (w.get("turn_kind") or "regular") if w["state"] == "ASSIGNED" else None,
            "assigned_at": w.get("assigned_at"),
            "lease_expires_at": lease,
            "lease_remaining_seconds": max(0, lease_s) if lease_s is not None else None,
            "verify_platform": w.get("verify_platform"),
            "verify_status_id": w.get("verify_status_id"),
            "next_check_due_at": due,
            "next_check_in_seconds": max(0, due_s) if due_s is not None else None,
            "check_interval_seconds": queue["check_interval_seconds"],
            "lease_seconds": queue["lease_seconds"],
        }
    row = {
        "queue_id": m["queue_id"],
        "active": m["active"],
        "goal_type": gtype,
        "goal": {"goal_type": gtype, "target": target if gtype == "price_at_or_below" else None},
        "joined_at": m["joined_at"],
        "left_at": m.get("left_at"),
        "consecutive_misses": 0,
        "publish_count": 12,
        "quarantined_until": None,
        "requested_interval_seconds": None,
        "webhook": None,
        "queue": None,
        "holder_agent_id": holder,
        "holder_agent_name": holder_name,
        "held_by_me": False if session else holder == sc.ME_ID,
        "worker": worker,
    }
    return row

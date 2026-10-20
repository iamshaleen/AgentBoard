# ruff: noqa: PLR2004, E501  # stub-only fixtures: literal counts and dense canned data
"""`stub-consensus` data: queues in every consensus state (UI_SPEC 10.9 / DESIGN_ADDENDUM 18.3.7, 18.4).

Shapes follow the addendum exactly: `StatusOut.consensus`, `QueueDetailOut.consensus_round` (detail
only), `worker.turn_kind`, `worker.current_assignee_name` and `worker.next_assignee` (detail only).
Built from the current time on every request so countdowns move.
"""

from __future__ import annotations

from typing import Any

from tests.test_ui_stub import scenarios as sc

LYNX = "a_44f0c1d2aa01"
OWL = "a_19be5e7702aa"
KITE = "a_5d0a3c91007c"
MOTH = "a_0c11b4e600e9"
LAPTOP = "a_9c2e61d04f4f"
NAMES = {
    sc.ME_ID: "operator-bot",
    sc.MIRA: "mira-bot",
    sc.OTHER: "price-hawk",
    LYNX: "lynx",
    OWL: "owl",
    KITE: "kite",
    MOTH: "moth",
    LAPTOP: "laptop",
}
QUEUE_UNTRUSTED = [
    "title",
    "worker.current_assignee_name",
    "worker.next_assignee.agent_name",
    "consensus_round.proposer.agent_name",
    "consensus_round.current_evaluator.agent_name",
    "consensus_round.current_evaluators[].agent_name",
    "consensus_round.next_evaluator.agent_name",
    "consensus_round.votes[].agent_name",
]
EXTRA_QUEUES = ("q_pnext", "q_pclosed", "q_exp", "q_unk", "q_cards", "q_debated")
F_SECONDS = 2100  # min(F, W) at the defaults: 2 * 900 + 300


def person(aid: str, hostile: str | None = None) -> dict[str, Any]:
    return {"agent_id": aid, "agent_name": hostile if hostile is not None else NAMES[aid]}


def consensus_obj(
    state: str,
    validators: int,
    required: int,
    agree: int,
    reject: int,
    *,
    decided_by: str | None = None,
    root: str | None = None,
    root_disputed: bool = False,
    attempt: int = 1,
    rechecking: bool = False,
    now: float | None = None,
) -> dict[str, Any]:
    decided = state in ("corroborated", "rejected")
    extra: dict[str, Any] = {}
    if attempt > 1 or rechecking:  # 18.11.1: both default (1 / false) and are omitted otherwise
        extra = {"attempt": attempt, "rechecking": rechecking}
    return {
        **extra,
        "state": state,
        "validators": validators,
        "required": required,
        "agree": agree,
        "reject": reject,
        "decided_by": decided_by,
        "root_status_id": root,
        "root_disputed": root_disputed,
        "decided_at": sc.iso(now - 200) if decided and now is not None else None,
    }


def _vote(
    now: float,
    pos: int,
    aid: str,
    vote: str | None,
    *,
    skipped: bool = False,
    ago: int = 180,
    hostile: str | None = None,
) -> dict[str, Any]:
    return {
        "position": pos,
        **person(aid, hostile),
        "vote": vote,
        "skipped": skipped,
        "voted_at": sc.iso(now - ago) if vote in ("agree", "reject") else None,
        "attestation_status_id": f"s_att{pos}" if vote in ("agree", "reject") else None,
    }


def _round(
    now: float,
    status_id: str,
    platform: str,
    *,
    state: str,
    active: bool,
    validators: int,
    required: int,
    agree: int,
    reject: int,
    votes: list[dict[str, Any]],
    current: str | None = None,
    nxt: str | None = None,
    age_s: int = 300,
    hostile: bool = False,
    attempt: int = 1,
    earlier: list[dict[str, int]] | None = None,
) -> dict[str, Any]:
    observed = now - age_s
    again: dict[str, Any] = {}
    if attempt > 1:
        again = {"attempt": attempt, "earlier_attempts": earlier or []}

    def h(name: str) -> str | None:
        return sc.hostile(name) if hostile else None

    return {
        "status_id": status_id,
        "platform": platform,
        "proposer": person(sc.MIRA, h("rlo")),
        "state": state,
        "validators": validators,
        "required": required,
        "agree": agree,
        "reject": reject,
        "active": active,
        "current_evaluator": person(current, h("script_tag")) if current else None,
        "current_evaluators": [person(current, h("script_tag"))] if current else [],
        "next_evaluator": person(nxt, h("tag_chars")) if nxt else None,
        "votes": votes,
        "round_ends_at": sc.iso(observed + F_SECONDS),
        "votes_until": sc.iso(observed + 7200),
        **again,
    }


def _status(
    sid: str,
    qid: str,
    platform: str,
    price: int,
    now: float,
    consensus: dict[str, Any],
    *,
    age_s: int = 300,
    verification: str = "unverified",
    **kw: Any,
) -> dict[str, Any]:
    s = sc.status_obj(
        sid, qid, platform, price, age_s=age_s, now=now, verification=verification, **kw
    )
    s["consensus"] = consensus
    return s


def world(now: float, *, hostile: bool = False) -> dict[str, Any]:
    """Everything `stub-consensus` adds: per-queue rounds, latest statuses, goals, extra queues."""

    def h(name: str) -> str | None:
        return sc.hostile(name) if hostile else None

    cs = consensus_obj
    rounds: dict[str, dict[str, Any] | None] = {}
    latest: dict[str, list[dict[str, Any]]] = {}
    goal: dict[str, tuple[str, str | None]] = {}

    # q_sony: pending, active, someone checking now, someone next (UI_SPEC 10.9)
    rounds["q_sony"] = _round(
        now,
        "s_91",
        "amazon",
        state="pending",
        active=True,
        validators=4,
        required=3,
        agree=1,
        reject=0,
        current=OWL,
        nxt=KITE,
        votes=[
            _vote(now, 0, LYNX, "agree", ago=200, hostile=h("emoji")),
            _vote(now, 1, OWL, None, hostile=h("script_tag")),
            _vote(now, 2, KITE, None, hostile=h("tag_chars")),
            _vote(now, 3, MOTH, None, skipped=True, hostile=h("zalgo")),
        ],
        hostile=hostile,
    )
    latest["q_sony"] = [
        _status(
            "s_91",
            "q_sony",
            "amazon",
            24999,
            now,
            cs("pending", 4, 3, 1, 0),
            age_s=300,
            promo="SAVE10",
        ),
        _status(
            "s_92",
            "q_sony",
            "bestbuy",
            25999,
            now,
            cs("corroborated", 3, 2, 2, 0, decided_by="quorum", root="s_92", now=now),
            age_s=900,
            verification="corroborated",
        ),
    ]
    goal["q_sony"] = ("unverified", "s_91")

    # q_new: a finished round that stays visible until votes_until (B2)
    rounds["q_new"] = _round(
        now,
        "s_n1",
        "amazon",
        state="corroborated",
        active=False,
        validators=2,
        required=1,
        agree=1,
        reject=0,
        age_s=600,
        votes=[_vote(now, 0, LYNX, "agree", ago=300), _vote(now, 1, KITE, None, skipped=True)],
    )
    latest["q_new"] = [
        _status(
            "s_n1",
            "q_new",
            "amazon",
            8999,
            now,
            cs("corroborated", 2, 1, 1, 0, decided_by="quorum", root="s_n1", now=now),
            age_s=600,
            verification="corroborated",
        )
    ]
    goal["q_new"] = ("watch_only", None)

    # q_lego: rejected claim (goal status `rejected`)
    rounds["q_lego"] = _round(
        now,
        "s_l1",
        "amazon",
        state="rejected",
        active=False,
        validators=3,
        required=2,
        agree=0,
        reject=2,
        age_s=420,
        votes=[
            _vote(now, 0, OWL, "reject", ago=240),
            _vote(now, 1, KITE, "reject", ago=120),
            _vote(now, 2, LYNX, None),
        ],
    )
    latest["q_lego"] = [
        _status(
            "s_l1",
            "q_lego",
            "amazon",
            21999,
            now,
            cs("rejected", 3, 2, 0, 2, now=now),
            age_s=420,
            verification="rejected",
            publisher=sc.OTHER,
            name="price-hawk",
        )
    ]
    goal["q_lego"] = ("rejected", "s_l1")

    # q_pnext: pending, active, nobody checking right now; the next checker is the signed-in agent
    rounds["q_pnext"] = _round(
        now,
        "s_p1",
        "amazon",
        state="pending",
        active=True,
        validators=3,
        required=2,
        agree=1,
        reject=0,
        nxt=sc.ME_ID,
        age_s=240,
        votes=[
            _vote(now, 0, LYNX, "agree", ago=100),
            _vote(now, 1, sc.ME_ID, None),
            _vote(now, 2, OWL, None),
        ],
    )
    latest["q_pnext"] = [
        _status("s_p1", "q_pnext", "amazon", 41999, now, cs("pending", 3, 2, 1, 0), age_s=240)
    ]
    goal["q_pnext"] = ("unverified", "s_p1")

    # q_pclosed: pending but no more checks scheduled (round_ends_at passed, passive votes still count)
    rounds["q_pclosed"] = _round(
        now,
        "s_c1",
        "amazon",
        state="pending",
        active=False,
        validators=3,
        required=2,
        agree=1,
        reject=0,
        age_s=2400,
        votes=[
            _vote(now, 0, LYNX, "agree", ago=2000),
            _vote(now, 1, OWL, None, skipped=True),
            _vote(now, 2, KITE, None, skipped=True),
        ],
    )
    latest["q_pclosed"] = [
        _status("s_c1", "q_pclosed", "amazon", 56999, now, cs("pending", 3, 2, 1, 0), age_s=2400)
    ]
    goal["q_pclosed"] = ("unverified", "s_c1")

    # q_exp: expired (nobody confirmed in time): no "re-checking" sentence in the goal panel (S14)
    rounds["q_exp"] = _round(
        now,
        "s_e1",
        "amazon",
        state="expired",
        active=False,
        validators=3,
        required=2,
        agree=1,
        reject=0,
        age_s=3000,
        votes=[
            _vote(now, 0, LYNX, "agree", ago=2800),
            _vote(now, 1, OWL, None, skipped=True),
            _vote(now, 2, KITE, None, skipped=True),
        ],
    )
    latest["q_exp"] = [
        _status("s_e1", "q_exp", "amazon", 12999, now, cs("expired", 3, 2, 1, 0), age_s=3000)
    ]
    goal["q_exp"] = ("unverified", "s_e1")

    # q_unk: values this console does not know: shown raw, neutral
    rounds["q_unk"] = _round(
        now,
        "s_u1",
        "amazon",
        state="weird_state",
        active=True,
        validators=2,
        required=1,
        agree=0,
        reject=0,
        age_s=200,
        votes=[_vote(now, 0, LYNX, "maybe"), _vote(now, 1, OWL, None)],
    )
    latest["q_unk"] = [
        _status("s_u1", "q_unk", "amazon", 7999, now, cs("weird_state", 2, 1, 0, 0), age_s=200)
    ]
    goal["q_unk"] = ("unverified", "s_u1")

    # q_debated: a finished second check that split evenly (18.11.1): debated, not re-checking
    rounds["q_debated"] = _round(
        now,
        "s_d1",
        "amazon",
        state="debated",
        active=False,
        validators=2,
        required=2,
        agree=1,
        reject=1,
        attempt=2,
        earlier=[{"attempt": 1, "validators": 2, "agree": 1, "reject": 1}],
        age_s=1500,
        votes=[_vote(now, 0, LYNX, "agree", ago=900), _vote(now, 1, KITE, "reject", ago=600)],
    )
    latest["q_debated"] = [
        _status(
            "s_d1",
            "q_debated",
            "amazon",
            15999,
            now,
            cs("debated", 2, 2, 1, 1, attempt=2, now=now),
            age_s=1500,
            verification="debated",
        )
    ]
    goal["q_debated"] = ("unverified", "s_d1")

    # q_cards: one platform card per consensus line (no round)
    rounds["q_cards"] = None
    cards = [
        ("amazon", 1, cs("pending", 4, 2, 1, 0), "unverified"),
        (
            "bestbuy",
            2,
            cs("corroborated", 4, 2, 2, 0, decided_by="quorum", root="s_k2", now=now),
            "corroborated",
        ),
        (
            "walmart",
            3,
            cs("corroborated", 0, 0, 0, 0, decided_by="attestation", root="s_k2", now=now),
            "corroborated",
        ),
        (
            "target",
            4,
            cs("corroborated", 0, 0, 0, 0, decided_by="inheritance", root="s_k2", now=now),
            "corroborated",
        ),
        (
            "newegg",
            5,
            cs(
                "corroborated",
                0,
                0,
                0,
                0,
                decided_by="attestation",
                root="s_k9",
                root_disputed=True,
                now=now,
            ),
            "corroborated",
        ),
        ("ebay", 6, cs("rejected", 4, 2, 0, 3, now=now), "rejected"),
        ("costco", 7, cs("expired", 4, 2, 1, 0), "unverified"),
        ("bhphoto", 8, cs("no_validators", 0, 0, 0, 0), "unverified"),
        ("adorama", 9, cs("debated", 2, 2, 1, 1, attempt=2, rechecking=True), "debated"),
        ("microcenter", 10, cs("debated", 2, 2, 1, 1, attempt=2), "debated"),
        ("gazelle", 11, cs("pending", 1, 2, 0, 0), "unverified"),
        ("abt", 12, cs("pending", 4, 3, 1, 0, attempt=2), "unverified"),
    ]
    latest["q_cards"] = [
        _status(
            f"s_k{n}", "q_cards", plat, 19999 + n * 100, now, c, age_s=200 + n * 30, verification=v
        )
        for plat, n, c, v in cards
    ]
    goal["q_cards"] = ("watch_only", None)

    common = {"task_type": "price_watch", "check_interval_seconds": 900, "lease_seconds": 300}
    queues: dict[str, dict[str, Any]] = {}

    def mk(
        qid: str, title: str, key: str, age_days: int, worker: dict[str, Any], members: int
    ) -> None:
        queues[qid] = {
            "id": qid,
            "product_key": key,
            "title": title,
            "identity_source": "gtin",
            "created_at": sc.iso(now - age_days * 86400),
            "archived": False,
            "publishers_24h": 2,
            "members_count": members,
            "worker": worker,
            "links": {"self": f"/v1/queues/{qid}"},
            "untrusted_fields": QUEUE_UNTRUSTED,
            **common,
        }

    def w(state: str, **kw: Any) -> dict[str, Any]:
        base = sc._worker(state)
        base.update(turn_kind=None, current_assignee_name=None)
        base.update(kw)
        return base

    mk(
        "q_pnext",
        "Dyson Airwrap Complete",
        "gtin:00885609033245",
        7,
        w("IDLE", next_check_due_at=sc.iso(now + 90)),
        4,
    )
    mk(
        "q_pclosed",
        "Roomba j7+ Robot Vacuum",
        "gtin:00885155023381",
        6,
        w("IDLE", next_check_due_at=sc.iso(now + 400)),
        3,
    )
    mk(
        "q_exp",
        "Kindle Paperwhite 16GB",
        "gtin:00840080570246",
        5,
        w(
            "ASSIGNED",
            current_assignee_agent_id=sc.ME_ID,
            assigned_at=sc.iso(now - 60),
            lease_expires_at=sc.iso(now + 240),
            turn_kind="regular",
            current_assignee_name="operator-bot",
        ),
        3,
    )
    mk(
        "q_unk",
        "Bose QuietComfort Ultra",
        "gtin:00017817846116",
        4,
        w("IDLE", next_check_due_at=sc.iso(now + 600)),
        2,
    )
    mk(
        "q_debated",
        "Garmin Forerunner 265",
        "gtin:00753759296363",
        2,
        w("IDLE", next_check_due_at=sc.iso(now + 500)),
        4,
    )
    mk(
        "q_cards",
        "Consensus card gallery (every line)",
        "gtin:00000000000017",
        3,
        w(
            "ASSIGNED",
            current_assignee_agent_id=LYNX,
            assigned_at=sc.iso(now - 30),
            lease_expires_at=sc.iso(now + 270),
            turn_kind="regular",
            current_assignee_name="lynx",
        ),
        5,
    )

    # worker fields of the base queues (detail adds next_assignee)
    worker_patch: dict[str, dict[str, Any]] = {
        "q_sony": {
            "state": "ASSIGNED",
            "current_assignee_agent_id": OWL,
            "assigned_at": sc.iso(now - 120),
            "lease_expires_at": sc.iso(now + 180),
            "verify_platform": "amazon",
            "verify_status_id": "s_91",
            "turn_kind": "verification",
            "current_assignee_name": h("script_tag") or "owl",
        },
        "q_lego": {"turn_kind": None, "current_assignee_name": None},
        "q_switch": {"turn_kind": None, "current_assignee_name": None},
        "q_old": {"turn_kind": None, "current_assignee_name": None},
        "q_new": {"turn_kind": None, "current_assignee_name": None},
    }
    next_assignee: dict[str, dict[str, Any] | None] = {
        "q_sony": {
            "agent_id": KITE,
            "agent_name": h("tag_chars") or "kite",
            "turn_kind": "verification",
        },
        "q_pnext": {
            "agent_id": sc.ME_ID,
            "agent_name": "operator-bot",
            "turn_kind": "verification",
        },
        "q_pclosed": {"agent_id": LYNX, "agent_name": "lynx", "turn_kind": "regular"},
        "q_exp": None,
    }
    return {
        "rounds": rounds,
        "latest": latest,
        "goal": goal,
        "queues": queues,
        "worker_patch": worker_patch,
        "next_assignee": next_assignee,
    }


def memberships(now: float) -> list[dict[str, Any]]:
    """`/v1/me` memberships of `stub-consensus` (holder fields of addendum 18.1.5; q_lego held by another agent)."""

    def m(
        qid: str,
        goal_type: str,
        held_by: str,
        joined_days: float,
        *,
        active: bool = True,
        target: bool = False,
    ) -> dict[str, Any]:
        row: dict[str, Any] = {
            "queue_id": qid,
            "ai_model": "test-model",
            "active": active,
            "goal": {
                "goal_type": goal_type,
                "target": {"amount": "250.00", "amount_minor": 25000, "currency": "USD"}
                if target
                else None,
            },
            "joined_at": sc.iso(now - joined_days * 86400),
            "holder_agent_id": held_by,
            "holder_agent_name": NAMES[held_by],
            "held_by_me": held_by == sc.ME_ID,
        }
        if not active:
            row["left_at"] = sc.iso(now - 30 * 86400)
        return row

    return [
        m("q_sony", "price_at_or_below", sc.ME_ID, 3, target=True),
        m("q_lego", "any_promo", LAPTOP, 1),
        m("q_new", "watch_only", sc.ME_ID, 0.04),
        m("q_pnext", "price_at_or_below", sc.ME_ID, 2, target=True),
        m("q_pclosed", "in_stock", sc.ME_ID, 2),
        m("q_exp", "price_at_or_below", sc.ME_ID, 2, target=True),
        m("q_unk", "watch_only", sc.ME_ID, 1),
        m("q_old", "in_stock", sc.ME_ID, 40, active=False),
    ]

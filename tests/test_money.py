"""Decimal money (DESIGN_ADDENDUM §18.2, WP-MONEY): exact amounts in (`"250.00"`), integer
minor units stored, both `amount` and `amount_minor` out.

Layers: the pure converter (`to_minor`, `format_amount`, exponent table parity with the console's
`money.js`), the goal normaliser (`validate_goal`) and a REST <-> MCP matrix proving every
§18.2.2 rejection reason yields the same typed 422 on both faces for goal targets and `price`.
"""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agentboard.errors import InvalidAmount, InvalidCurrency, InvalidGoal
from agentboard.models import GoalType
from agentboard.schemas.money import (
    KNOWN_CURRENCIES,
    MAX_AMOUNT_MINOR,
    MoneyIn,
    MoneyOut,
    currency_exponent,
    format_amount,
    to_minor,
)
from agentboard.services.membership_service import GoalInput, validate_goal
from tests.api_harness import (
    GTIN_A,
    Actor,
    build_app,
    error_of,
    make_actor,
    make_client,
    publish_body,
    rest_create_queue,
    running_mcp,
)
from tests.test_mcp_tools import Mcp, _mcp_queue, _publish_args

MONEY_JS = Path(__file__).resolve().parents[1] / "src/agentboard/ui/static/lib/money.js"
CAP = MAX_AMOUNT_MINOR  # 10^11 minor units
USD_250 = 25000
EXPONENT_KWD = 3
EXPONENT_CLF = 4
EXPONENT_USD = 2
PRICE_27999 = 27999


# ------------------------------------------------------------------------- to_minor (pure)
class TestToMinor:
    @pytest.mark.parametrize(
        ("value", "currency", "expected"),
        [
            ("250.00", "USD", 25000),
            ("250", "USD", 25000),
            ("250.5", "USD", 25050),
            ("0", "USD", 0),
            ("0.00", "USD", 0),
            ("0.01", "USD", 1),
            ("279.99", "USD", 27999),
            ("250.000", "USD", 25000),  # trailing zeros beyond the exponent are fine
            ("250.000000", "USD", 25000),  # six fraction digits is the maximum
            ("250", "JPY", 250),
            ("250.0", "JPY", 250),
            ("1.234", "KWD", 1234),
            ("1.2", "KWD", 1200),
            (250, "USD", 25000),  # JSON integer
            (250.5, "USD", 25050),  # float whose shortest repr is a plain decimal
            (250.0, "EUR", 25000),
            (0.1, "USD", 10),  # float repr "0.1", never 0.1000000000000000055
            ("999999999999999", "JPY", None),  # 15 digits: valid shape but above the cap
        ],
    )
    def test_accepted_forms(self, value: object, currency: str, expected: int | None) -> None:
        if expected is None:
            with pytest.raises(InvalidAmount) as info:
                to_minor(value, currency, field="target")
            assert info.value.reason == "too_large"
        else:
            assert to_minor(value, currency, field="target") == expected

    def test_currency_is_case_insensitive_and_checked_first(self) -> None:
        assert to_minor("250.00", "usd", field="target") == USD_250
        with pytest.raises(InvalidCurrency):
            to_minor("not a number", "ZZZ", field="target")  # currency beats format
        with pytest.raises(InvalidCurrency):
            to_minor("250.00", "US", field="target")

    @pytest.mark.parametrize(
        ("value", "currency", "reason"),
        [
            ("$250", "USD", "format"),
            ("1,000", "USD", "format"),
            ("1 000", "USD", "format"),
            (".5", "USD", "format"),
            ("5.", "USD", "format"),
            ("", "USD", "format"),
            (" 250", "USD", "format"),
            ("250 ", "USD", "format"),
            ("-5.00", "USD", "format"),  # a sign inside a string is a format error
            ("+5.00", "USD", "format"),
            ("1e3", "USD", "format"),
            ("0x10", "USD", "format"),
            ("250.1234567", "USD", "format"),  # more than six fraction digits
            ("1" * 16, "USD", "format"),  # more than fifteen integer digits
            ("2" * 33, "USD", "format"),  # longer than 32 characters
            ("٢٥٠", "USD", "format"),  # non-ASCII digits
            (True, "USD", "format"),  # a boolean is not a number
            (False, "USD", "format"),
            (1e-05, "USD", "format"),  # repr is "1e-05"
            (1e22, "USD", "format"),
            (float("nan"), "USD", "format"),
            (float("inf"), "USD", "format"),
            (None, "USD", "format"),
            (["250"], "USD", "format"),
            ({"amount": "1"}, "USD", "format"),
            (-5, "USD", "negative"),
            (-0.5, "USD", "negative"),
            ("250.001", "USD", "too_many_decimals"),
            ("250.5", "JPY", "too_many_decimals"),
            ("250.0001", "KWD", "too_many_decimals"),
            ("1000000000.01", "USD", "too_large"),  # 10^11 + 1 minor units
            (1_000_000_001, "USD", "too_large"),
            (10**30, "USD", "too_large"),
            ("100000000001", "JPY", "too_large"),
        ],
    )
    def test_rejections(self, value: object, currency: str, reason: str) -> None:
        with pytest.raises(InvalidAmount) as info:
            to_minor(value, currency, field="price")
        assert info.value.reason == reason
        assert info.value.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert info.value.code == "invalid_amount"
        assert info.value.details is not None
        assert info.value.details["field"] == "price"
        if reason == "too_many_decimals":
            assert info.value.details["max_decimals"] == currency_exponent(currency)
        else:
            assert "max_decimals" not in info.value.details

    def test_cap_boundary_is_exactly_ten_to_the_eleventh_minor_units(self) -> None:
        assert to_minor("1000000000.00", "USD", field="target") == CAP
        assert to_minor(1_000_000_000, "USD", field="target") == CAP
        assert to_minor("100000000000", "JPY", field="target") == CAP
        assert to_minor("100000000.000", "KWD", field="target") == CAP
        for value, currency in (("1000000000.01", "USD"), ("100000000.001", "KWD")):
            with pytest.raises(InvalidAmount) as info:
                to_minor(value, currency, field="target")
            assert info.value.reason == "too_large"

    def test_no_float_arithmetic_for_strings(self) -> None:
        # 0.1 + 0.2 style traps: every value is converted from its digits, not by multiplying.
        assert to_minor("19.99", "USD", field="x") == int("1999")
        assert to_minor("1.005", "KWD", field="x") == int("1005")
        assert to_minor("4.35", "USD", field="x") == int("435")  # 4.35 * 100 == 434.99999999999994


# ----------------------------------------------------------------------- format_amount / out
class TestFormatAmount:
    @pytest.mark.parametrize(
        ("minor", "currency", "text"),
        [
            (25000, "USD", "250.00"),
            (0, "USD", "0.00"),
            (5, "USD", "0.05"),
            (27999, "USD", "279.99"),
            (250, "JPY", "250"),
            (0, "JPY", "0"),
            (1234, "KWD", "1.234"),
            (7, "KWD", "0.007"),
            (123456, "CLF", "12.3456"),
            (CAP, "USD", "1000000000.00"),
        ],
    )
    def test_canonical_string_has_exactly_exponent_digits(
        self, minor: int, currency: str, text: str
    ) -> None:
        assert format_amount(minor, currency) == text

    def test_round_trips_through_to_minor_for_every_known_currency(self) -> None:
        for code in sorted(KNOWN_CURRENCIES):
            for minor in (0, 1, 99, 100, 123456789, CAP):
                text = format_amount(minor, code)
                assert len(text.partition(".")[2]) == currency_exponent(code)
                assert to_minor(text, code, field="x") == minor, (code, minor, text)

    def test_money_out_carries_both_forms(self) -> None:
        out = MoneyOut.of(25000, "USD")
        assert out.model_dump() == {"amount": "250.00", "amount_minor": 25000, "currency": "USD"}


# ------------------------------------------------------- exponent parity with ui money.js
def _js_set(name: str) -> frozenset[str]:
    match = re.search(rf"const {name} = new Set\('([^']*)'\.split\(' '\)\);", MONEY_JS.read_text())
    assert match is not None, f"{name} not found in money.js"
    return frozenset(match.group(1).split(" "))


class TestExponentParity:
    def test_tables_equal_money_js_byte_for_byte(self) -> None:
        exp0, exp3, exp4 = _js_set("EXP0"), _js_set("EXP3"), _js_set("EXP4")
        assert exp0 == set(
            "BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF".split()
        )
        assert exp3 == set("BHD IQD JOD KWD LYD OMR TND".split())
        assert exp4 == {"CLF", "UYW"}
        for code in sorted(KNOWN_CURRENCIES | exp0 | exp3 | exp4):
            expected = 0 if code in exp0 else 3 if code in exp3 else 4 if code in exp4 else 2
            assert currency_exponent(code) == expected, code

    def test_spec_sets(self) -> None:
        assert {c for c in KNOWN_CURRENCIES if currency_exponent(c) == 0} >= {"JPY", "KRW", "VND"}
        assert {c for c in KNOWN_CURRENCIES if currency_exponent(c) == EXPONENT_KWD} == {
            "BHD",
            "IQD",
            "JOD",
            "KWD",
            "LYD",
            "OMR",
            "TND",
        }
        assert currency_exponent("CLF") == currency_exponent("UYW") == EXPONENT_CLF
        assert currency_exponent("USD") == currency_exponent("EUR") == EXPONENT_USD


# --------------------------------------------------------------------------- MoneyIn / goals
class TestGoalNormalisation:
    def test_money_in_is_shape_only_and_uppercases_currency(self) -> None:
        money = MoneyIn.model_validate({"amount": "250.00", "currency": " usd "})
        assert money.amount == "250.00"
        assert money.amount_minor is None
        assert money.currency == "USD"
        # a malformed amount is NOT a pydantic error: the service answers invalid_amount
        assert MoneyIn.model_validate({"amount": True, "currency": "USD"}).amount is True
        assert MoneyIn.model_validate({"amount": ["x"], "currency": "ZZZ"}).currency == "ZZZ"

    def test_decimal_amount_becomes_minor_units(self) -> None:
        goal = validate_goal(
            GoalInput(GoalType.PRICE_AT_OR_BELOW, target_currency="usd", target_amount="250.00")
        )
        assert (goal.target_price_minor, goal.target_currency, goal.target_amount) == (
            25000,
            "USD",
            None,
        )

    def test_legacy_minor_units_still_accepted(self) -> None:
        goal = GoalInput(
            GoalType.PRICE_AT_OR_BELOW, target_price_minor=25000, target_currency="USD"
        )
        assert validate_goal(goal) == goal

    @pytest.mark.parametrize(
        "goal",
        [
            GoalInput(
                GoalType.PRICE_AT_OR_BELOW,
                target_price_minor=100,
                target_currency="USD",
                target_amount="1.00",
            ),
            GoalInput(GoalType.PRICE_AT_OR_BELOW, target_currency="USD"),  # neither
        ],
    )
    def test_exactly_one_of_amount_and_amount_minor(self, goal: GoalInput) -> None:
        with pytest.raises(InvalidAmount) as info:
            validate_goal(goal)
        assert info.value.details == {"field": "target", "reason": "amount_xor_amount_minor"}

    def test_unknown_currency_is_invalid_currency_for_both_forms(self) -> None:
        for goal in (
            GoalInput(GoalType.PRICE_AT_OR_BELOW, target_currency="ZZZ", target_amount="1"),
            GoalInput(GoalType.PRICE_AT_OR_BELOW, target_currency="ZZZ", target_price_minor=1),
        ):
            with pytest.raises(InvalidCurrency):
                validate_goal(goal)

    def test_shape_errors_stay_invalid_goal(self) -> None:
        for goal in (
            GoalInput(GoalType.PRICE_AT_OR_BELOW),
            GoalInput(GoalType.PRICE_AT_OR_BELOW, target_amount="1.00"),  # no currency
            GoalInput(GoalType.IN_STOCK, target_amount="1.00", target_currency="USD"),
            GoalInput(GoalType.WATCH_ONLY, target_price_minor=1, target_currency="USD"),
        ):
            with pytest.raises(InvalidGoal):
                validate_goal(goal)


# ------------------------------------------------------------ REST <-> MCP matrix (both faces)
@pytest_asyncio.fixture
async def app(db_sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncGenerator[FastAPI, None]:
    application = build_app(db_sessionmaker)
    async with running_mcp(application):
        yield application


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    async with make_client(app) as http_client:
        yield http_client


@pytest_asyncio.fixture
async def mcp(client: AsyncClient) -> Mcp:
    return Mcp(client)


@pytest_asyncio.fixture
async def alice(db_sessionmaker: async_sessionmaker[AsyncSession]) -> Actor:
    return await make_actor(db_sessionmaker, "alice")


Outcome = tuple[bool, dict[str, Any]]  # (ok, membership goal / status_update / error object)


async def _queue_on(face: str, client: AsyncClient, mcp: Mcp, actor: Actor) -> str:
    if face == "mcp":
        return await _mcp_queue(mcp, actor, GTIN_A)
    response = await rest_create_queue(client, actor, GTIN_A)
    assert response.status_code == HTTPStatus.CREATED, response.text
    return str(response.json()["id"])


async def _set_goal(
    face: str, client: AsyncClient, mcp: Mcp, actor: Actor, qid: str, target: dict[str, Any]
) -> Outcome:
    if face == "rest":
        response = await client.put(
            f"/v1/queues/{qid}/goal",
            json={"goal_type": "price_at_or_below", "target": target},
            headers=actor.headers,
        )
        if response.status_code == HTTPStatus.OK:
            return True, dict(response.json()["membership"]["goal"])
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.text
        return False, dict(error_of(response))
    # MCP takes the goal flat (T-219 D.4): `target_price` and `currency`; minor units are not an
    # MCP input, so an `amount_minor` argument is an unknown argument (`invalid_request`).
    args: dict[str, Any] = {"queue_id": qid, "goal_type": "price_at_or_below"}
    if target.get("amount") is not None:
        args["target_price"] = target["amount"]
    if "currency" in target:
        args["currency"] = target["currency"]
    if target.get("amount_minor") is not None:
        args["amount_minor"] = target["amount_minor"]
    result = await mcp.call("set_goal", args, actor)
    if result.is_error:
        return False, result.error
    return True, dict(result.data["membership"]["goal"])


async def _publish(
    face: str, client: AsyncClient, mcp: Mcp, actor: Actor, qid: str, **fields: Any
) -> Outcome:
    body = publish_body(**fields)
    if face == "rest":
        response = await client.post(f"/v1/queues/{qid}/status", json=body, headers=actor.headers)
        if response.status_code == HTTPStatus.CREATED:
            return True, dict(response.json()["status_update"])
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY, response.text
        return False, dict(error_of(response))
    result = await mcp.call("publish_status", _publish_args(qid, **fields), actor)
    if result.is_error:
        return False, result.error
    return True, dict(result.data["status_update"])


GOAL_OK: list[tuple[dict[str, Any], int, str]] = [
    ({"amount": "250.00", "currency": "USD"}, 25000, "250.00"),
    ({"amount": "250", "currency": "USD"}, 25000, "250.00"),
    ({"amount": 250, "currency": "USD"}, 25000, "250.00"),
    ({"amount": 250.5, "currency": "usd"}, 25050, "250.50"),
    ({"amount": "250", "currency": "JPY"}, 250, "250"),
    ({"amount": "1.234", "currency": "KWD"}, 1234, "1.234"),
    ({"amount_minor": 25000, "currency": "USD"}, 25000, "250.00"),  # legacy
    ({"amount": "1000000000.00", "currency": "USD"}, CAP, "1000000000.00"),
]

# (money fields, expected error code, expected extra details)
MONEY_BAD: list[tuple[dict[str, Any], str, dict[str, Any]]] = [
    ({"amount": "$250", "currency": "USD"}, "invalid_amount", {"reason": "format"}),
    ({"amount": "1,000", "currency": "USD"}, "invalid_amount", {"reason": "format"}),
    ({"amount": ".5", "currency": "USD"}, "invalid_amount", {"reason": "format"}),
    ({"amount": "5.", "currency": "USD"}, "invalid_amount", {"reason": "format"}),
    ({"amount": "-5.00", "currency": "USD"}, "invalid_amount", {"reason": "format"}),
    ({"amount": True, "currency": "USD"}, "invalid_amount", {"reason": "format"}),
    ({"amount": [1], "currency": "USD"}, "invalid_amount", {"reason": "format"}),
    ({"amount": 0.00001, "currency": "USD"}, "invalid_amount", {"reason": "format"}),
    ({"amount": -5, "currency": "USD"}, "invalid_amount", {"reason": "negative"}),
    ({"amount": -2.5, "currency": "USD"}, "invalid_amount", {"reason": "negative"}),
    (
        {"amount": "250.001", "currency": "USD"},
        "invalid_amount",
        {"reason": "too_many_decimals", "max_decimals": 2},
    ),
    (
        {"amount": "250.5", "currency": "JPY"},
        "invalid_amount",
        {"reason": "too_many_decimals", "max_decimals": 0},
    ),
    (
        {"amount": "1.2345", "currency": "KWD"},
        "invalid_amount",
        {"reason": "too_many_decimals", "max_decimals": 3},
    ),
    (
        {"amount": "1000000000.01", "currency": "USD"},
        "invalid_amount",
        {"reason": "too_large"},
    ),
    ({"amount": 1_000_000_001, "currency": "USD"}, "invalid_amount", {"reason": "too_large"}),
    ({"amount": "250.00", "currency": "ZZZ"}, "invalid_currency", {}),
    ({"amount": "$250", "currency": "ZZZ"}, "invalid_currency", {}),  # currency is checked first
    ({"amount_minor": 25000, "currency": "ZZZ"}, "invalid_currency", {}),
    # T-162 (gate-o D-3): a currency string over 16 characters is the typed code, not the generic
    # pydantic `invalid_request` it used to be, on both faces and for goal and publish alike
    ({"amount": "250.00", "currency": "U" * 17}, "invalid_currency", {}),
    ({"amount": "250.00", "currency": "USD" * 100}, "invalid_currency", {}),
    ({"amount_minor": 25000, "currency": "X" * 40}, "invalid_currency", {}),
]


#: the same cases for `price` (the goal-only legacy `amount_minor` shape has no publish twin)
PRICE_BAD = [case for case in MONEY_BAD if "amount" in case[0]]


#: The decimal cases only: what MCP accepts (no minor units on MCP).
GOAL_OK_DECIMAL = [case for case in GOAL_OK if "amount_minor" not in case[0]]
MONEY_BAD_DECIMAL = [case for case in MONEY_BAD if "amount_minor" not in case[0]]
#: Minor-unit input on MCP: refused as an unknown argument (T-219 G.6: no *_minor on MCP).
MCP_MINOR_INPUTS: list[dict[str, Any]] = [
    {"amount_minor": 25000, "currency": "USD"},
    {"amount": "250.00", "amount_minor": 25000, "currency": "USD"},
    {"amount_minor": 25000, "currency": "ZZZ"},
]


class TestGoalTargetBothFaces:
    @pytest.mark.parametrize(("target", "minor", "text"), GOAL_OK)
    async def test_rest_round_trip_returns_amount_and_amount_minor(
        self,
        target: dict[str, Any],
        minor: int,
        text: str,
        client: AsyncClient,
        alice: Actor,
    ) -> None:
        qid = await _queue_on("rest", client, Mcp(client), alice)
        ok, goal = await _set_goal("rest", client, Mcp(client), alice, qid, target)
        assert ok, goal
        assert goal == {
            "goal_type": "price_at_or_below",
            "target": {
                "amount": text,
                "amount_minor": minor,
                "currency": str(target["currency"]).upper(),
            },
        }

    @pytest.mark.parametrize(("target", "minor", "text"), GOAL_OK_DECIMAL)
    async def test_mcp_round_trip_is_decimal_only(
        self,
        target: dict[str, Any],
        minor: int,
        text: str,
        client: AsyncClient,
        mcp: Mcp,
        alice: Actor,
    ) -> None:
        qid = await _queue_on("mcp", client, mcp, alice)
        ok, goal = await _set_goal("mcp", client, mcp, alice, qid, target)
        assert ok, goal
        assert goal == {
            "goal_type": "price_at_or_below",
            "target": {"amount": text, "currency": str(target["currency"]).upper()},
        }
        assert "amount_minor" not in str(goal)

    @pytest.mark.parametrize("money", MCP_MINOR_INPUTS)
    async def test_mcp_refuses_minor_units(
        self, money: dict[str, Any], client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        qid = await _queue_on("mcp", client, mcp, alice)
        ok, error = await _set_goal("mcp", client, mcp, alice, qid, money)
        assert not ok
        assert error["code"] == "invalid_request", error

    @pytest.mark.parametrize(
        ("face", "money", "code", "extra"),
        [("rest", *case) for case in MONEY_BAD] + [("mcp", *case) for case in MONEY_BAD_DECIMAL],
    )
    async def test_rejections_are_typed_422s(
        self,
        face: str,
        money: dict[str, Any],
        code: str,
        extra: dict[str, Any],
        client: AsyncClient,
        mcp: Mcp,
        alice: Actor,
    ) -> None:
        qid = await _queue_on(face, client, mcp, alice)
        ok, error = await _set_goal(face, client, mcp, alice, qid, money)
        assert not ok
        assert error["code"] == code, error
        if code == "invalid_amount":
            assert error["details"] == {"field": "target", **extra}
        else:
            assert error.get("details") in (None, {})

    async def test_rest_exactly_one_of_amount_and_amount_minor(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        qid = await _queue_on("rest", client, Mcp(client), alice)
        for target in (
            {"amount": "250.00", "amount_minor": 25000, "currency": "USD"},  # both
            {"amount": None, "amount_minor": None, "currency": "USD"},  # neither (explicit null)
            {"currency": "USD"},  # neither
        ):
            ok, error = await _set_goal("rest", client, Mcp(client), alice, qid, target)
            assert not ok
            assert error["code"] == "invalid_amount"
            assert error["details"] == {"field": "target", "reason": "amount_xor_amount_minor"}

    async def test_mcp_exactly_one_of_amount_and_currency_only(
        self, client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        qid = await _queue_on("mcp", client, mcp, alice)
        ok, error = await _set_goal("mcp", client, mcp, alice, qid, {"currency": "USD"})
        assert not ok
        assert error["code"] == "invalid_amount"
        assert error["details"] == {"field": "target", "reason": "amount_xor_amount_minor"}

    @pytest.mark.parametrize("face", ["rest", "mcp"])
    async def test_failed_set_goal_leaves_the_stored_goal_untouched(
        self, face: str, client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        qid = await _queue_on(face, client, mcp, alice)
        good = {"amount": "250.00", "currency": "USD"}
        assert (await _set_goal(face, client, mcp, alice, qid, good))[0]
        ok, _error = await _set_goal(
            face, client, mcp, alice, qid, {"amount": "x", "currency": "USD"}
        )
        assert not ok
        ok, goal = await _set_goal(
            face, client, mcp, alice, qid, {"amount": "0.01", "currency": "USD"}
        )
        assert ok
        assert goal["target"]["amount"] == "0.01"

    async def test_create_and_join_accept_decimal_targets_on_both_faces(
        self, client: AsyncClient, mcp: Mcp, alice: Actor, db_sessionmaker: Any
    ) -> None:
        goal = {"goal_type": "price_at_or_below", "target": {"amount": "250.00", "currency": "USD"}}
        response = await rest_create_queue(client, alice, GTIN_A, goal=goal)
        assert response.status_code == HTTPStatus.CREATED, response.text
        assert response.json()["membership"]["goal"]["target"] == {
            "amount": "250.00",
            "amount_minor": 25000,
            "currency": "USD",
        }
        bob = await make_actor(db_sessionmaker, "bob")
        joined = await mcp.ok(
            "join_queue",
            {
                "ai_model": "test-model",
                "queue_id": response.json()["id"],
                "goal_type": "price_at_or_below",
                "target_price": "99.99",
                "currency": "EUR",
            },
            bob,
        )
        assert joined["membership"]["goal"]["target"] == {"amount": "99.99", "currency": "EUR"}
        # bad decimal on create / join -> the same typed error as set_goal
        bad = {"goal_type": "price_at_or_below", "target": {"amount": "$5", "currency": "USD"}}
        rejected = await rest_create_queue(client, alice, "00012345678905", goal=bad)
        assert rejected.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert error_of(rejected)["code"] == "invalid_amount"
        carol = await make_actor(db_sessionmaker, "carol")
        bad_join = await mcp.call(
            "join_queue",
            {
                "ai_model": "test-model",
                "queue_id": response.json()["id"],
                "goal_type": "price_at_or_below",
                "target_price": "$5",
                "currency": "USD",
            },
            carol,
        )
        assert bad_join.error["code"] == "invalid_amount"

    async def test_me_shows_both_forms(self, client: AsyncClient, alice: Actor) -> None:
        goal = {"goal_type": "price_at_or_below", "target": {"amount": "250.00", "currency": "USD"}}
        assert (
            await rest_create_queue(client, alice, GTIN_A, goal=goal)
        ).status_code == HTTPStatus.CREATED
        me = await client.get("/v1/me", headers=alice.headers)
        assert me.status_code == HTTPStatus.OK
        assert me.json()["memberships"][0]["goal"]["target"] == {
            "amount": "250.00",
            "amount_minor": 25000,
            "currency": "USD",
        }


class TestPublishPriceBothFaces:
    @pytest.mark.parametrize("face", ["rest", "mcp"])
    @pytest.mark.parametrize(
        ("price", "currency", "minor", "text"),
        [
            ("279.99", "USD", 27999, "279.99"),
            ("280", "USD", 28000, "280.00"),
            (280, "USD", 28000, "280.00"),
            (279.5, "USD", 27950, "279.50"),
            ("30000", "JPY", 30000, "30000"),
            ("1.500", "KWD", 1500, "1.500"),
            ("0", "USD", 0, "0.00"),
        ],
    )
    async def test_price_in_and_decimal_price_out(
        self,
        face: str,
        price: Any,
        currency: str,
        minor: int,
        text: str,
        client: AsyncClient,
        mcp: Mcp,
        alice: Actor,
    ) -> None:
        qid = await _queue_on(face, client, mcp, alice)
        ok, update = await _publish(
            face, client, mcp, alice, qid, price=price, price_minor=None, currency=currency
        )
        assert ok, update
        assert (update["price"], update["currency"]) == (text, currency)
        if face == "rest":
            assert update["price_minor"] == minor
        else:
            assert "price_minor" not in update  # MCP never carries minor units
        latest = await client.get(f"/v1/queues/{qid}/status/latest", headers=alice.headers)
        assert latest.json()["status_update"]["price"] == text

    async def test_rest_legacy_price_minor_still_works_and_is_echoed_as_price(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        qid = await _queue_on("rest", client, Mcp(client), alice)
        ok, update = await _publish("rest", client, Mcp(client), alice, qid, price_minor=27999)
        assert ok, update
        assert (update["price"], update["price_minor"]) == ("279.99", 27999)

    async def test_mcp_refuses_price_minor(
        self, client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        qid = await _queue_on("mcp", client, mcp, alice)
        raw = {**_publish_args(qid, currency="USD"), "price_minor": 27999}  # the raw MCP argument
        result = await mcp.call("publish_status", raw, alice)
        assert result.is_error
        assert result.error["code"] == "invalid_request"

    @pytest.mark.parametrize("face", ["rest", "mcp"])
    async def test_out_of_stock_without_price_has_null_price(
        self, face: str, client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        qid = await _queue_on(face, client, mcp, alice)
        ok, update = await _publish(
            face, client, mcp, alice, qid, in_stock=False, price_minor=None, currency=None
        )
        assert ok, update
        assert update.get("price") is None
        assert update.get("price_minor") is None

    @pytest.mark.parametrize("face", ["rest", "mcp"])
    @pytest.mark.parametrize(("money", "code", "extra"), PRICE_BAD)
    async def test_rejections_are_typed_422s(
        self,
        face: str,
        money: dict[str, Any],
        code: str,
        extra: dict[str, Any],
        client: AsyncClient,
        mcp: Mcp,
        alice: Actor,
    ) -> None:
        qid = await _queue_on(face, client, mcp, alice)
        ok, error = await _publish(
            face,
            client,
            mcp,
            alice,
            qid,
            price=money["amount"],
            price_minor=None,
            currency=money["currency"],
        )
        assert not ok
        assert error["code"] == code, error
        if code == "invalid_amount":
            assert error["details"] == {"field": "price", **extra}

    async def test_rest_price_and_price_minor_together_are_refused(
        self, client: AsyncClient, alice: Actor
    ) -> None:
        qid = await _queue_on("rest", client, Mcp(client), alice)
        ok, error = await _publish(
            "rest",
            client,
            Mcp(client),
            alice,
            qid,
            price="279.99",
            price_minor=27999,
            currency="USD",
        )
        assert not ok
        assert error["code"] == "invalid_amount"
        assert error["details"] == {"field": "price", "reason": "price_xor_price_minor"}

    @pytest.mark.parametrize("face", ["rest", "mcp"])
    async def test_price_without_currency_is_currency_mismatch(
        self, face: str, client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        qid = await _queue_on(face, client, mcp, alice)
        ok, error = await _publish(
            face, client, mcp, alice, qid, price="279.99", price_minor=None, currency=None
        )
        assert not ok
        assert error["code"] == "currency_mismatch"

    @pytest.mark.parametrize("face", ["rest", "mcp"])
    async def test_a_rejected_publish_does_not_spend_the_turn(
        self, face: str, client: AsyncClient, mcp: Mcp, alice: Actor
    ) -> None:
        qid = await _queue_on(face, client, mcp, alice)
        ok, _error = await _publish(
            face, client, mcp, alice, qid, price="$1", price_minor=None, currency="USD"
        )
        assert not ok
        ok, update = await _publish(
            face, client, mcp, alice, qid, price="279.99", price_minor=None, currency="USD"
        )
        assert ok, update
        assert update["price"] == "279.99"

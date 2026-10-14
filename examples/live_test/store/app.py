"""The store's ASGI app: public product pages + a loopback-only, token-protected operator.

Operator routes (all need a loopback client, a loopback `Host` header and the bearer token):
`GET /operator` (plain-text pointer to this JSON API), `POST /operator/products/{slug}` (change
price/stock) and `POST /operator/run/start` (LT-2: reset both products, log a `run_start`
marker, start the schedule clock; no schedule runs before the first call, a second call restarts).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from .catalog import PRODUCTS, PRODUCTS_BY_SLUG
from .operator_auth import (
    bearer_token,
    is_loopback_host,
    is_loopback_host_header,
    token_matches,
)
from .pages import PageBuilder
from .schedule import MAX_VALUE, ScheduleEntry, run_schedule
from .state import Clock, ProductState, StoreState, UnknownProductError, utc_now

logger = logging.getLogger("livetest.store")

DEFAULT_PAGE_PROFILE = "compact"
#: The padded profile's default weight (sensitivity runs); `compact` ignores the weight.
DEFAULT_PAGE_WEIGHT_KB = 40
MAX_OPERATOR_BODY_BYTES = 4096
NO_STORE = {"Cache-Control": "no-store"}
#: Added to every operator response (SEC-LT-9).
OPERATOR_HEADERS = {**NO_STORE, "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"}
OPERATOR_NOTE = (
    "Store operator: JSON API only (a browser cannot send the bearer token).\n"
    "  POST /operator/products/{slug}  {price_minor?, stock_count?}\n"
    "  POST /operator/run/start        {run_id?}\n"
    "Send 'Authorization: Bearer <token>' from the operator token file, e.g. with curl.\n"
)
_RUN_ID_PATTERN = r"^[A-Za-z0-9._:-]{1,64}$"


@dataclass(frozen=True, slots=True)
class StoreConfig:
    """Everything the app needs; built by the CLI, or directly by tests."""

    operator_token: str = field(repr=False)
    change_log: Path
    schedule: Sequence[ScheduleEntry] = ()
    page_profile: str = DEFAULT_PAGE_PROFILE
    #: Read only by the `padded` profile (KiB of HTML); 0 keeps a padded page minimal.
    page_weight_kb: int = 0


class OperatorUpdate(BaseModel):
    """`POST /operator/products/{slug}` body: at least one of the two fields."""

    model_config = ConfigDict(extra="forbid", strict=True)

    price_minor: int | None = Field(default=None, ge=0, le=MAX_VALUE)
    stock_count: int | None = Field(default=None, ge=0, le=MAX_VALUE)


class RunStart(BaseModel):
    """`POST /operator/run/start` body (optional, may be empty): a caller-chosen run id."""

    model_config = ConfigDict(extra="forbid", strict=True)

    run_id: str | None = Field(default=None, pattern=_RUN_ID_PATTERN)


def _error(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> Response:
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status, headers=headers
    )


class _ScheduleRunner:
    """Owns the running schedule task: started by `run/start`, cancelled by a restart or exit."""

    def __init__(
        self,
        state: StoreState,
        entries: Sequence[ScheduleEntry],
        clock: Callable[[], float],
        sleep: Callable[[float], Awaitable[None]],
    ) -> None:
        self._state = state
        self._entries = entries
        self._clock = clock
        self._sleep = sleep
        self._task: asyncio.Task[None] | None = None

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    def start(self) -> None:
        """Run the entries with offsets counted from now (no-op without a schedule)."""
        if not self._entries:
            return
        self._task = asyncio.create_task(
            run_schedule(
                self._state,
                self._entries,
                clock=self._clock,
                sleep=self._sleep,
                start=self._clock(),
            )
        )
        self._task.add_done_callback(self._log_end)

    @staticmethod
    def _log_end(task: asyncio.Task[None]) -> None:
        if not task.cancelled() and task.exception() is not None:
            logger.error("schedule task failed", exc_info=task.exception())


def create_app(
    config: StoreConfig,
    *,
    clock: Clock = utc_now,
    schedule_clock: Callable[[], float] = time.monotonic,
    schedule_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Starlette:
    """Build the store app. `clock` stamps changes; the schedule_* hooks drive the replay."""
    state = StoreState(PRODUCTS, config.change_log, clock=clock)
    pages = PageBuilder(PRODUCTS, page_weight_kb=config.page_weight_kb, profile=config.page_profile)
    runner = _ScheduleRunner(state, config.schedule, schedule_clock, schedule_sleep)

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await runner.stop()

    app = Starlette(
        routes=[*_public_routes(state, pages), *_operator_routes(config, state, runner)],
        lifespan=lifespan,
    )
    app.state.store = state
    return app


def _public_routes(state: StoreState, pages: PageBuilder) -> list[Route]:
    def lookup(request: Request) -> ProductState | None:
        try:
            return state.get(request.path_params["slug"])
        except UnknownProductError:
            return None

    async def index(_request: Request) -> Response:
        items = "".join(
            f'<li><a href="/products/{escape(item.slug)}">{escape(item.name)}</a></li>'
            for item in state.all()
        )
        return HTMLResponse(
            f"<!doctype html><html><head><title>Hearthside Goods</title></head>"
            f"<body><h1>Hearthside Goods</h1><ul>{items}</ul></body></html>",
            headers=NO_STORE,
        )

    async def healthz(_request: Request) -> Response:
        return PlainTextResponse("ok", headers=NO_STORE)

    async def product_html(request: Request) -> Response:
        product = lookup(request)
        if product is None:
            return PlainTextResponse("not found", status_code=404)
        return HTMLResponse(pages.render(product), headers=NO_STORE)

    async def product_json(request: Request) -> Response:
        product = lookup(request)
        if product is None:
            return _error(404, "not_found", "unknown product")
        return JSONResponse(product.to_json(), headers=NO_STORE)

    return [
        Route("/", index),
        Route("/healthz", healthz),
        Route("/products/{slug}.json", product_json),
        Route("/products/{slug}", product_html),
    ]


def _operator_routes(
    config: StoreConfig, state: StoreState, runner: _ScheduleRunner
) -> list[Route]:
    async def operator_page(request: Request) -> Response:
        refused = _guard(request, config.operator_token)
        if refused is not None:
            return refused
        return PlainTextResponse(OPERATOR_NOTE, headers=OPERATOR_HEADERS)

    async def operator_update(request: Request) -> Response:
        refused = _guard(request, config.operator_token)
        if refused is not None:
            return refused
        slug = request.path_params["slug"]
        if slug not in PRODUCTS_BY_SLUG:
            return _error(404, "not_found", "unknown product")
        body = await _read_limited_body(request)
        if isinstance(body, Response):
            return body
        try:
            update = OperatorUpdate.model_validate_json(body)
        except ValidationError as exc:
            return _error(422, "invalid_body", _first_problem(exc))
        if update.price_minor is None and update.stock_count is None:
            return _error(422, "invalid_body", "give price_minor and/or stock_count")
        new_state = state.update(
            slug,
            price_minor=update.price_minor,
            stock_count=update.stock_count,
            source="operator",
        )
        logger.info("operator updated %s", slug)
        return JSONResponse(new_state.to_json(), headers=OPERATOR_HEADERS)

    async def run_start(request: Request) -> Response:
        refused = _guard(request, config.operator_token)
        if refused is not None:
            return refused
        body = await _read_limited_body(request)
        if isinstance(body, Response):
            return body
        try:
            options = RunStart.model_validate_json(body) if body.strip() else RunStart()
        except ValidationError as exc:
            return _error(422, "invalid_body", _first_problem(exc))
        run_id = options.run_id or uuid.uuid4().hex[:12]
        await runner.stop()  # a second call restarts: the old clock must not fire again
        started_at = state.reset(run_id)
        runner.start()
        logger.info("run %s started (%d scheduled changes)", run_id, len(config.schedule))
        return JSONResponse(
            {"run_id": run_id, "started_at": started_at.isoformat()}, headers=OPERATOR_HEADERS
        )

    return [
        Route("/operator", operator_page),
        Route("/operator/products/{slug}", operator_update, methods=["POST"]),
        Route("/operator/run/start", run_start, methods=["POST"]),
    ]


def _guard(request: Request, token: str) -> Response | None:
    """403 for a non-loopback client or `Host`, then 401 for a missing/wrong bearer token."""
    client = request.client.host if request.client else None
    if not is_loopback_host(client):
        logger.warning("operator request refused: non-loopback client")
        return _error(403, "forbidden", "operator access is limited to loopback clients")
    if not is_loopback_host_header(request.headers.get("host")):
        logger.warning("operator request refused: non-loopback Host header")
        return _error(403, "forbidden", "operator access needs a loopback Host header")
    if not token_matches(bearer_token(request.headers.get("authorization")), token):
        logger.warning("operator request refused: missing or wrong token")
        return _error(
            401,
            "unauthorized",
            "a valid operator bearer token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return None


async def _read_limited_body(request: Request) -> bytes | Response:
    """The request body, or a 400/413 response; the cap is enforced on `Content-Length` and
    again while streaming, so an oversized body is never buffered (SEC-LT-9)."""
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            size = int(declared)
        except ValueError:
            return _error(400, "bad_request", "invalid Content-Length")
        if size < 0:
            return _error(400, "bad_request", "invalid Content-Length")
        if size > MAX_OPERATOR_BODY_BYTES:
            return _error(413, "too_large", "request body too large")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_OPERATOR_BODY_BYTES:
            return _error(413, "too_large", "request body too large")
        chunks.append(chunk)
    return b"".join(chunks)


def _first_problem(exc: ValidationError) -> str:
    problem = exc.errors(include_url=False, include_context=False, include_input=False)[0]
    location = ".".join(str(part) for part in problem["loc"]) or "body"
    return f"{location}: {problem['msg']}"

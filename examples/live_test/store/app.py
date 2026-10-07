"""The store's ASGI app: public product pages + a loopback-only, token-protected operator."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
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
from .operator_auth import bearer_token, is_loopback_host, token_matches
from .pages import PageBuilder, format_price
from .schedule import MAX_VALUE, ScheduleEntry, run_schedule
from .state import Clock, ProductState, StoreState, UnknownProductError, utc_now

logger = logging.getLogger("livetest.store")

DEFAULT_PAGE_WEIGHT_KB = 40
MAX_OPERATOR_BODY_BYTES = 4096
NO_STORE = {"Cache-Control": "no-store"}


@dataclass(frozen=True, slots=True)
class StoreConfig:
    """Everything the app needs; built by the CLI, or directly by tests."""

    operator_token: str = field(repr=False)
    change_log: Path
    schedule: Sequence[ScheduleEntry] = ()
    page_weight_kb: int = DEFAULT_PAGE_WEIGHT_KB


class OperatorUpdate(BaseModel):
    """`POST /operator/products/{slug}` body: at least one of the two fields."""

    model_config = ConfigDict(extra="forbid", strict=True)

    price_minor: int | None = Field(default=None, ge=0, le=MAX_VALUE)
    stock_count: int | None = Field(default=None, ge=0, le=MAX_VALUE)


def _error(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> Response:
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status, headers=headers
    )


def create_app(
    config: StoreConfig,
    *,
    clock: Clock = utc_now,
    schedule_clock: Callable[[], float] = time.monotonic,
    schedule_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Starlette:
    """Build the store app. `clock` stamps changes; the schedule_* hooks drive the replay."""
    state = StoreState(PRODUCTS, config.change_log, clock=clock)
    pages = PageBuilder(PRODUCTS, page_weight_kb=config.page_weight_kb)

    def lookup(request: Request) -> ProductState | None:
        try:
            return state.get(request.path_params["slug"])
        except UnknownProductError:
            return None

    async def index(request: Request) -> Response:
        items = "".join(
            f'<li><a href="/products/{escape(item.slug)}">{escape(item.name)}</a></li>'
            for item in state.all()
        )
        return HTMLResponse(
            f"<!doctype html><html><head><title>Hearthside Goods</title></head>"
            f"<body><h1>Hearthside Goods</h1><ul>{items}</ul></body></html>",
            headers=NO_STORE,
        )

    async def healthz(request: Request) -> Response:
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

    async def operator_page(request: Request) -> Response:
        refused = _guard(request, None)
        if refused is not None:
            return refused
        return HTMLResponse(_operator_html(state.all()), headers=NO_STORE)

    async def operator_update(request: Request) -> Response:
        refused = _guard(request, config.operator_token)
        if refused is not None:
            return refused
        slug = request.path_params["slug"]
        if slug not in PRODUCTS_BY_SLUG:
            return _error(404, "not_found", "unknown product")
        body = await request.body()
        if len(body) > MAX_OPERATOR_BODY_BYTES:
            return _error(413, "too_large", "request body too large")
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
        return JSONResponse(new_state.to_json(), headers=NO_STORE)

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        task: asyncio.Task[None] | None = None
        if config.schedule:
            task = asyncio.create_task(
                run_schedule(state, config.schedule, clock=schedule_clock, sleep=schedule_sleep)
            )
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    app = Starlette(
        routes=[
            Route("/", index),
            Route("/healthz", healthz),
            Route("/products/{slug}.json", product_json),
            Route("/products/{slug}", product_html),
            Route("/operator", operator_page),
            Route("/operator/products/{slug}", operator_update, methods=["POST"]),
        ],
        lifespan=lifespan,
    )
    app.state.store = state
    return app


def _guard(request: Request, token: str | None) -> Response | None:
    """403 for non-loopback clients, then (if `token` is given) 401 for a missing/wrong token."""
    client = request.client.host if request.client else None
    if not is_loopback_host(client):
        logger.warning("operator request refused: non-loopback client")
        return _error(403, "forbidden", "operator access is limited to loopback clients")
    if token is not None and not token_matches(
        bearer_token(request.headers.get("authorization")), token
    ):
        logger.warning("operator request refused: missing or wrong token")
        return _error(
            401,
            "unauthorized",
            "a valid operator bearer token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return None


def _first_problem(exc: ValidationError) -> str:
    problem = exc.errors(include_url=False, include_context=False, include_input=False)[0]
    location = ".".join(str(part) for part in problem["loc"]) or "body"
    return f"{location}: {problem['msg']}"


def _operator_html(states: list[ProductState]) -> str:
    rows = "".join(
        f"<tr><td>{escape(item.name)}</td>"
        f"<td>{escape(format_price(item.price_minor, item.currency))} ({item.price_minor})</td>"
        f"<td>{item.stock_count}</td></tr>"
        for item in states
    )
    options = "".join(
        f'<option value="{escape(item.slug)}">{escape(item.name)}</option>' for item in states
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Store operator</title></head>
<body>
<h1>Store operator</h1>
<table border="1" cellpadding="4">
<tr><th>Product</th><th>Price</th><th>Stock</th></tr>{rows}
</table>
<h2>Change a product</h2>
<form id="f">
<p><label>Operator token <input id="token" type="password" autocomplete="off" required></label></p>
<p><label>Product <select id="slug">{options}</select></label></p>
<p><label>Price (minor units, e.g. 8999) <input id="price" type="number" min="0"></label></p>
<p><label>Stock count <input id="stock" type="number" min="0"></label></p>
<p><button type="submit">Apply</button></p>
</form>
<pre id="out"></pre>
<script>
document.getElementById("f").addEventListener("submit", async (event) => {{
  event.preventDefault();
  const body = {{}};
  const price = document.getElementById("price").value;
  const stock = document.getElementById("stock").value;
  if (price !== "") body.price_minor = Number(price);
  if (stock !== "") body.stock_count = Number(stock);
  const slug = document.getElementById("slug").value;
  const response = await fetch("/operator/products/" + encodeURIComponent(slug), {{
    method: "POST",
    headers: {{
      "Content-Type": "application/json",
      "Authorization": "Bearer " + document.getElementById("token").value,
    }},
    body: JSON.stringify(body),
  }});
  document.getElementById("out").textContent = response.status + " " + await response.text();
}});
</script>
</body></html>
"""

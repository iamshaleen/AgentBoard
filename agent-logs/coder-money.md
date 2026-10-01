- **Model (assigned):** Sonnet 5.5
- **Model (actually ran):** claude-sonnet-5-5

# coder-money log (T-147, WP-MONEY)

## 2026-10-01 - session 1

### Task received
Implement DESIGN_ADDENDUM §18.2 (decimal money) and the WP-MONEY brief of §18.7: goal targets are entered
as exact decimal amounts (`{"amount": "250.00", "currency": "USD"}`) instead of minor units; `price`
accepted on publish; `amount`/`price` returned next to `amount_minor`/`price_minor`. No schema change.
Edit only the files WP-MONEY owns. §18.2 / the WP-MONEY paragraph were re-checked at the end of the run
(unchanged apart from other sections the architect is amending).

### Key decisions (and rejected alternatives)
- `schemas/money.py`: `to_minor(value, currency, *, field)` does integer arithmetic only. The decimal string is
  split at the dot and the minor value is `int(whole + fraction[:exp].ljust(exp, "0"))`; no float/Decimal
  multiplication anywhere (rejected: `Decimal.quantize`, which would add rounding modes the spec forbids).
  `currency_exponent` copies the three sets of `src/agentboard/ui/static/lib/money.js` (spec says
  `ui/static/lib/money.js`; the real path is `src/agentboard/ui/static/lib/money.js`). `format_amount(minor,
  currency)` renders the canonical string. `Money` was replaced by shape-only `MoneyIn` and `MoneyOut`.
- `MoneyIn.amount` is typed `object` (schema advertises string-or-number) so a malformed value (boolean, list)
  reaches the service and gets `invalid_amount`, not a generic pydantic `invalid_request`. `amount_minor` keeps
  its old pydantic bounds (back-compat). `currency` is `str(max_length=16)`, upper-cased by a validator;
  unknown codes are now `invalid_currency` from the service (they used to be `invalid_request` from pydantic).
- Value rules: strings only match `[0-9]{1,15}(\.[0-9]{1,6})?` and are <= 32 chars; a sign inside a string is a
  `format` error; a negative JSON *number* is `negative`; JSON ints above 10^11 are `too_large` straight away
  (avoids stringifying huge ints); floats go through `repr` (`1e-05` -> format, nan/inf -> format); bool is
  `format`. Order: currency, form, decimals, cap.
- `GoalInput` gained `target_amount: object = None`; `validate_goal` now RETURNS the normalised goal (decimal
  converted into `target_price_minor`, currency upper-cased). `join` and `set_goal` use the returned value;
  `queue_service.create_or_get` (not mine) calls `validate_goal` and discards the result, then hands the raw
  goal to `join`, which converts again - so no edit outside the owned list was needed. Exactly-one rule:
  currency given and (both or neither of amount/amount_minor) -> `invalid_amount amount_xor_amount_minor`.
  The legacy minor-units path keeps its old behaviour (currency stored as given, `tests/test_membership.py`
  asserts a lowercase `usd` round trips at service level); transports upper-case in `MoneyIn`.
- `StatusPublishInput.price: object = None`. `_validate_price_currency` now returns `(price_minor, currency)`;
  `_normalise` writes `price_minor` and clears `price`, so the idempotency hash of `price: "279.99"` equals
  that of `price_minor: 27999` (test: `TestDecimalPrice`). Both given -> `price_xor_price_minor` (before the
  currency check); price without currency -> `currency_mismatch`.
- `InvalidAmount(field="amount", reason="format")` has defaults so the generic `tests/test_errors.py`
  instantiate-every-class loop (not owned) keeps passing without edits.
- Out: `StatusOut.price` is a REQUIRED `str | None` (not defaulted) so DTO drift in the UI stub is caught.
  `GoalOut.target` is `MoneyOut` (`amount`, `amount_minor`, `currency`), used by `MembershipOut.goal` and
  `/v1/me`. Webhook `status_update` gained `price`.
- `/llms.txt`: examples switched to `"amount": "299.00"` / `"250.00"`, publish body lists `"price"?`, one short
  paragraph on the rules. It grew from 11480 to 11941 characters; `tests/test_llms_txt.py::MAX_CHARS` is 12000,
  so only ~59 characters of headroom remain for WP-CONSENSUS (which owns llms_txt next and may raise the cap).
- Demo agent: `DemoAgent.target: str = "275.00"` replaces `target_minor`, CLI `--target 275.00` replaces
  `--target-minor`; logs show the decimal `price`. The mock retailer (`mock_retailer.py`, not owned) still
  publishes `price_minor`, which is a supported form.

### Files changed (all inside the WP-MONEY list)
src/agentboard/schemas/money.py, errors.py, api/schemas.py, api/operations.py, services/membership_service.py,
services/status_service.py, mcp_server/server.py, webhooks/sender.py, web/llms_txt.py, README.md,
examples/demo_agent/agent.py, examples/demo_agent/README.md; tests: tests/test_money.py (new), test_rest_api.py,
test_mcp_tools.py, test_parity.py, test_status_service.py, test_llms_txt.py, test_webhook_delivery.py,
test_demo_agent.py, test_html_ui.py (the `StatusOut` fixture only); this log.
Not touched: models, ui/**, docs/**, graphify-out/, queue_service.py, tests/test_membership.py, test_errors.py.

### Commands run (results)
- `uv run pytest -q -x` on the untouched tree (baseline): 1 failed (`tests/test_ui_js_runner.py::test_node_suite_passes`,
  a UI JS subtest, pre-existing / WP-UI territory), 1787 passed, 17 skipped before `-x` stopped it.
- `uv run mypy src tests examples` baseline: Success, 136 files.
- Iterated with focused `uv run pytest` runs on the touched test files (see the failures fixed: membership
  currency passthrough, llms size budget, fixtures lacking `price`).
- `uv run python -m agentboard.admin db-reset-dev --force` + `db-check` on a scratch SQLite DB: `schema OK`
  (no model file changed: `git diff --stat -- src/agentboard/models` is empty).
- Live smoke on port 8791 (scratch DB, server PID 8279, killed; no listener left): POST /v1/queues with
  `{"amount":"250.00"}` -> goal `{"amount":"250.00","amount_minor":25000,"currency":"USD"}`; PUT goal
  `"250.001"` -> 422 `invalid_amount {field:"target",reason:"too_many_decimals",max_decimals:2}`; publish
  `"price":"199.99"` -> `price 199.99 / price_minor 19999`; `/llms.txt` shows the decimal examples.
- INCIDENT (harmless, noted for honesty): I ran `git stash` once to compare against the pre-change tree and popped
  it ~10 s later (`git stash pop` succeeded, 28 changed paths before and after, stash list empty). That briefly
  reverted every working-tree change, including other agents' uncommitted doc/log edits; nothing was lost, but
  an agent that wrote one of those files in that window could have seen a conflict.
- Final gates: see the "Final verification" section below.

### Graph
Source and docs changed: `graphify-out/` is STALE for money/goal/status/webhook symbols. I did not run
`graphify update` or write to `graphify-out/` (graphify CLI was not used at all; Read/Grep only).

## Final verification
- `uv run ruff check .` -> All checks passed. `uv run ruff format --check .` -> 137 files already formatted.
- `uv run mypy src tests examples` -> Success: no issues found in 137 source files. (Bare `uv run mypy` is not
  configured in pyproject - no `files =` - and errors with "Missing target"; the explicit targets are the gate.)
- `uv run pytest -q` -> 2 failed, 2263 passed, 17 skipped, 4 warnings (306 s). The two failures are outside WP-MONEY:
  1. `tests/test_ui_js_runner.py::test_node_suite_passes` - already failing on the untouched tree (a JS subtest
     "delivery details repeat every column of the narrow deliveries table"), WP-UI.
  2. `tests/test_ui_stub_contract.py::test_stub_status_matches_dto` - `StatusOut` now requires `price` and the UI
     stub scenario status (`tests/test_ui_stub/scenarios.py`, `server.py`) does not carry it. WP-UI owns the stub:
     add `"price": "<canonical string>"|null` next to `price_minor` in the stub statuses (and `amount` next to
     `amount_minor` in stub goal targets, `src/agentboard/ui/static/lib/model.js` readers if they validate).

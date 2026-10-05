# Gate O: T-147 (WP-MONEY) verification and T-158 confirmation

- Verifier: verifier-o. Model assigned/ran: Sonnet 5.5 (`claude-sonnet-5-5`).
- Date: 2026-10-01. Branch `claude/fervent-tesla-lpumyv`, HEAD `06086eb` + uncommitted working tree.
- Spec: `docs/DESIGN_ADDENDUM.md` §18.2 and the WP-MONEY paragraph of §18.7. Coder log: `agent-logs/coder-money.md`.
- Read-only on source/tests/docs. Evidence below is from commands I ran myself.

## Verdict

**WP-MONEY: PASS on behaviour (items 1, 3, 5, 6, 7), one conditional FAIL on the literal acceptance sentence "full suite ... clean" (item 2).**
The code does what §18.2 says on REST and MCP. The suite has exactly the two expected failures; one (T-158) is pre-existing and
environmental, the other (`test_stub_status_matches_dto`) is a deliberate hand-off to WP-UI that this package causes (defect D-1).
Decision for the orchestrator: accept WP-MONEY with D-1 tracked on WP-UI, or require the stub fix before WP-ACCOUNTS starts.

| # | Item | Result |
|---|---|---|
| 1 | Ownership | PASS |
| 2 | Full suite (x2) | FAIL (2 failures, both as predicted; see D-1) |
| 3 | ruff / format / mypy | PASS |
| 4 | T-158 on original tree | CONFIRMED pre-existing, Node-version dependent (root cause below) |
| 5 | Live acceptance on 8781 | PASS |
| 6 | No schema change, db-check | PASS |
| 7 | Adversarial read and edge forms | PASS (no float arithmetic; all edge forms behave per §18.2.2) |

## 1. Ownership: PASS

`git status --porcelain` (before my own files): 27 modified + 2 untracked. Changed non-doc paths:

- src: `schemas/money.py`, `errors.py`, `api/schemas.py`, `api/operations.py`, `services/membership_service.py`,
  `services/status_service.py`, `mcp_server/server.py`, `webhooks/sender.py`, `web/llms_txt.py`. All in the §18.7 list.
- `README.md`, `examples/demo_agent/agent.py`, `examples/demo_agent/README.md`. In the list.
- tests: `test_money.py` (new), `test_rest_api.py`, `test_mcp_tools.py`, `test_parity.py`, `test_status_service.py`,
  `test_llms_txt.py`, `test_webhook_delivery.py`, `test_demo_agent.py`, `test_html_ui.py`. All in the list; `test_html_ui.py`
  diff is one fixture line (`"price": "1.00"`), fixture only as required.
- Log `agent-logs/coder-money.md`: in the list.
- Expected non-WP-MONEY: `docs/DESIGN_ADDENDUM.md`, `UI_SPEC.md`, `UI.md`, `INDEX.md`, `agent-logs/{architect,orchestrator,tasks}.md`,
  `docs/reviews/design-review-18.md` (appeared during my run, plan-reviewer).
- Nothing else. `queue_service.py`, `tests/test_membership.py`, `tests/test_errors.py`, `ui/**`, `tests/test_ui_stub/**`, `graphify-out/` untouched.
- `git diff HEAD --name-only -- src/agentboard/models` is empty.

## 2. Full suite: FAIL (as predicted)

`uv run pytest -q`, run twice, identical:
- Run 1: `2 failed, 2263 passed, 17 skipped, 4 warnings in 299.38s`
- Run 2: `2 failed, 2263 passed, 17 skipped, 4 warnings in 308.40s`
- Failing, both runs: `tests/test_ui_js_runner.py::test_node_suite_passes` and `tests/test_ui_stub_contract.py::test_stub_status_matches_dto`.

`test_stub_status_matches_dto`: pydantic `price: Field required` on `StatusOut` built from the UI stub status (`tests/test_ui_stub/*`, WP-UI).
On the HEAD tree this test passes (`pytest tests/test_ui_js_runner.py tests/test_ui_stub_contract.py` in a HEAD worktree: `1 failed, 2 passed`),
so this failure is caused by WP-MONEY's required `StatusOut.price` (which §18.2.1 mandates). See D-1.

## 3. Lint / types: PASS

- `uv run ruff check .` -> `All checks passed!`
- `uv run ruff format --check .` -> `137 files already formatted`
- `uv run mypy src tests examples` -> `Success: no issues found in 137 source files`

## 4. T-158: `test_node_suite_passes` on the ORIGINAL tree

Reproduced on a clean `git worktree add <scratch>/base HEAD` (+ `uv sync`): `uv run pytest tests/test_ui_js_runner.py` fails there too.
Direct run, 3 times, deterministic:

```
node --test tests/test_ui_js/*.test.mjs
not ok 8 - network, offline and timeout errors      (tests/test_ui_js/api.test.mjs:86)
not ok 9 - view abort surfaces as AbortError, not a UiError   (api.test.mjs:95)
# tests 132  # pass 130  # fail 0  # cancelled 2
error: 'Promise resolution is still pending but the event loop has already resolved'   (Node v22.22.0)
```

Same 2 cancelled subtests in the modified tree. Root cause: `src/agentboard/ui/static/api.js:51` builds the request timeout with
`AbortSignal.timeout(timeoutMs)`. Node's `AbortSignal.timeout` timer is **unref'd**. In the "timeout" case of subtest 8
(`api.test.mjs:90`, `timeoutMs: 20`, a fetch stub that only settles when the signal aborts) nothing else keeps the event loop alive, so the
loop drains before the timer fires; node:test reports the pending promise as cancelled and cancels subtest 9 with it
(`cancelledByParent`). Minimal proof: `node -e "const s=AbortSignal.timeout(20); new Promise((_,r)=>s.addEventListener('abort',()=>r())); process.on('beforeExit',()=>console.log('loop drained before timeout fired'))"` prints the "drained" line on this Node 22.22.0
(`/opt/node22/bin/node`). `docs/UI_SPEC.md` §7.3 says Node >= 20 with v25 installed, so it passes where the dev ran Node 25. Environment (Node
version) dependent, not time-of-day dependent, not caused by WP-MONEY.
Fix directions (not applied; WP-UI/test owner): in the test keep the loop alive (a `setTimeout` keepalive or `ref`'d timer in the stub) or in
`api.js` use a ref'd `setTimeout`+`AbortController` instead of `AbortSignal.timeout`.
Note: `agent-logs/coder-money.md` names the failing subtest as "delivery details repeat every column..."; that subtest passes
(`ok 122`); the log quoted the truncated tail of the pytest output. The failure is the api.test.mjs pair above.

## 5. Live acceptance (port 8781, fresh DB, my own PID 14305, killed; no listener left)

Server: `.venv/bin/python -m uvicorn --factory agentboard.app:create_app --no-proxy-headers --port 8781`, `DATABASE_URL` in my scratchpad.
Scripts: `$SCRATCH/live2.py` .. `live5.py`, `mcp1.py` (not part of the repo).

REST:
- `POST /v1/queues` goal `{"amount":"250.00","currency":"USD"}` -> 201, `membership.goal.target = {"amount":"250.00","amount_minor":25000,"currency":"USD"}`.
- `"250.001"` USD -> 422 `invalid_amount {"field":"target","reason":"too_many_decimals","max_decimals":2}`.
- JPY `"250.5"` -> 422 `too_many_decimals` `max_decimals:0`; JPY `"250"` -> `amount:"250", amount_minor:250`; KWD `"1.234"` -> `1234`; KWD `"1.2345"` refused (`max_decimals:3`).
- `amount` + `amount_minor` -> 422 `{"field":"target","reason":"amount_xor_amount_minor"}`; neither -> same.
- Legacy `{"amount_minor":25000,"currency":"USD"}` -> 201, `amount:"250.00"`.
- `PUT /v1/queues/{id}/goal` flat body works; join as a second agent `"180.5"` -> `amount:"180.50", amount_minor:18050`.
- `GET /v1/me` shows both forms for each membership (`goal.target.amount` + `amount_minor`).
- Publish `"price":"199.99"` USD -> 201 `price:"199.99", price_minor:19999`; `price`+`price_minor` -> 422 `price_xor_price_minor`; `price` without currency -> 422 `currency_mismatch`;
  `"199.999"` -> `too_many_decimals`; `"-1"` -> `format`; bad currency -> `invalid_currency`.
- Replay: key `r1` with `price:"199.99"`, then the same key and observed_at with `price_minor:19999` and with `price:"199.990"` -> both 200 `replayed:true`, same status id; with `"199.98"` -> 409 `idempotency_key_reused`. Hash equality holds.
- `GET .../status/latest`, `/status`, `/queues/{id}` `latest_status` all carry `price` + `price_minor`.

MCP (`/mcp`, python `mcp` streamable-http client): `create_queue` with `amount` -> same `target` object; `250.001`, JPY `250.5`, both-forms refused with the identical code/details as REST;
`set_goal` `"199.99"` ok, `"199.999"` `too_many_decimals`; `join_queue` with `amount` ok; `publish_status` `price:"199.99"` -> `price 199.99 / price_minor 19999`, with `price_minor` too -> `price_xor_price_minor`.
Tool input schemas advertise `amount`/`price` as string-or-number.

`/llms.txt`: 11941 characters (<= 12000; `wc -c` and python `len` agree); documents `"amount": "299.00"`, `"250.00"`, `"price"?`, the rules paragraph, `invalid_amount`.
Only 59 characters of headroom for WP-CONSENSUS (D-5).

## 6. No schema change: PASS

`git diff HEAD --name-only -- src/agentboard/models` empty. A DB created by the HEAD code (HEAD worktree server, `$SCRATCH/headdb.sqlite`)
checked with the modified tree: `uv run python -m agentboard.admin db-check` -> `schema OK`, exit 0.
(Disclosure: to create that DB I started the HEAD worktree's server with its default port 8000 for about 5 seconds before killing its PIDs 14151/14156; I should have passed 8781. No other process touched port 8000.)

## 7. Adversarial read and edge forms: PASS

Code read (`schemas/money.py`, `membership_service.validate_goal`, `status_service._validate_price_currency`): no `float` arithmetic or `Decimal`.
The only float contact is `repr(float)` after `math.isfinite`, as §18.2.2 prescribes. Minor units are `int(whole + fraction[:exp].ljust(exp,"0"))`; digits beyond the exponent
must be all zeros, so there is no rounding anywhere. Regex is `fullmatch` over `[0-9]` ASCII (no `$` newline hole, no Unicode digits). Order: currency, form, decimals, cap, as the spec.

Live (REST `PUT goal`, USD unless noted), behaviour vs §18.2:

| input | result | vs spec |
|---|---|---|
| `"2.5e2"`, `"1e2"` | 422 format | ok |
| `" 250 "`, `"250\n"`, `"250\t"`, NBSP, ZWSP | 422 format | ok |
| `"+250"`, `"-5"`, `"-0"` | 422 format | ok (signs are format) |
| `"250."`, `".5"` | 422 format | ok |
| `"٢٥٠"`, `"１２３"`, Arabic `"٫5"` | 422 format | ok |
| `"250,00"`, `"$250"`, `"1_000"`, `"0x10"`, `"25 0"`, `""`, `"NaN"`, `"Infinity"` | 422 format | ok |
| 7 decimals `"250.0000001"`, 16 int digits, 33 chars | 422 format | ok (regex/length) |
| `"250"`, `"250.000"`, `"0"`, `"0.00"`, `"0.1"` | 200 -> 25000, 25000, 0, 0, 10 | ok |
| `"1000000000.00"` | 200, 10^11 minor (boundary) | ok |
| `"1000000000.01"`, `"999999999999999"` | 422 too_large | ok |
| `"123456789012345.123456"` | 422 too_many_decimals (before too_large) | ok per order |
| JSON `250`, `250.5`, `250.0`, `2.5E2`, `1e2` | 200 (`2.5E2` -> 25000) | ok (repr `250.0`/`100.0` match the pattern) |
| JSON `-1` | 422 `negative` | ok |
| JSON `-0.0` | 422 format | acceptable (not "negative" strictly) |
| JSON `1e-05`, `1e16`, `1e400`, `0.30000000000000004` | 422 format | ok |
| JSON `2.675`, `1.005` | 422 too_many_decimals (no float rounding) | ok |
| JSON `true`/`false`/`[]`/`{}` | 422 format | ok |
| JSON `null` amount, no `amount_minor` | 422 amount_xor_amount_minor | ok |
| JSON int `100000000000`, `...01`, 30 digits | 422 too_large | ok |
| JPY `"250"`,`"250.0"`,`"250.00"` ok; `"250.5"` refused; JPY `100000000000` ok, `...01` too_large | | ok |
| currency `"usd"`, `" usd "`, `"USD\n"` | 200, stored `USD` | tolerated (D-4) |
| currency `""`, `"US"`, `"USDX"`, `"XXX"`, `"ZZZ"` | 422 invalid_currency | ok |
| currency 17+ chars | 422 `invalid_request` (pydantic max_length 16) | low (D-3) |
| legacy `amount_minor` `-1`, `10^11+1`, `1.5` | 422 `invalid_request` (pydantic bounds, unchanged legacy) | ok |
| `amount_minor:"250"` (string) | 200, 250 | pre-existing lax coercion |
| MCP `amount: True`, `"-1"`, `"2.5e2"` | 422 invalid_amount format | same as REST |
| publish `price` `"2.5e2"`, `""`, `"-1"` | 422 format | ok |

Test inventory: `tests/test_money.py` has the table-driven `to_minor` matrix, exponent parity against `money.js` over every `KNOWN_CURRENCIES` code, REST/MCP parametrised matrix, replay/hash tests; `test_parity.py::TestMoneyErrorParity` pins identical errors on both faces.

## Defects

| ID | Severity | Description | Suggested owner |
|---|---|---|---|
| D-1 | Medium (gate: suite not green) | `tests/test_ui_stub_contract.py::test_stub_status_matches_dto` fails because `StatusOut.price` is required (per §18.2.1) and the UI stub scenarios in `tests/test_ui_stub/**` have no `price`; the suite is therefore not green after WP-MONEY, contradicting "full suite clean". Known and logged by the coder, not a code bug in WP-MONEY. | orchestrator/architect: either add the stub `price` (and goal-target `amount`) fields to WP-UI's first task, or let WP-MONEY own that one fixture edit; WP-UI to fix before final integration |
| D-2 | Low | T-158 (`test_node_suite_passes` cancelled subtests 8 and 9 of `api.test.mjs`) fails on the HEAD tree under Node 22.22: unref'd `AbortSignal.timeout` timer. Needs a ref'd timer in the test stub or in `api.js:51`. Passes on Node 25. Also pin Node version in CI (`UI_SPEC` R-5). | WP-UI coder (test) / ui owner |
| D-3 | Low | Over-long currency (> 16 chars) returns generic `invalid_request` instead of `invalid_currency` (REST). Cosmetic, not a spec case. | WP-MONEY coder (optional) |
| D-4 | Info | Surrounding whitespace in `currency` (`"USD\n"`, `" usd "`) is accepted and stripped, while whitespace in `amount` is refused; spec silent. | architect to decide, no action needed |
| D-5 | Info | `/llms.txt` is 11941/12000 chars; WP-CONSENSUS (and WP-ACCOUNTS if it touches the file) must raise the cap `tests/test_llms_txt.py::MAX_CHARS` or trim; the coder already flagged this. | architect (cap decision) |
| D-6 | Info | `agent-logs/coder-money.md` misnames the failing node subtest as "delivery details..." (it passes; the real failures are the two api.test.mjs cancellations). Also records a `git stash` incident (stash popped, no loss). | orchestrator (log accuracy) |
| D-7 | Info | A JSON number with more digits than a double holds (`250.1000000000000000001`) is rounded by the JSON parser before `to_minor`; the spec accepts floats via `repr`, "strings recommended". Not a defect. | none |

Graph: not touched; `graphify-out/` is stale for money/goal/status/webhook symbols (coder did not refresh, correct).

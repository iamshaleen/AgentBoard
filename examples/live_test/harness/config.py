"""Single source of truth for the harness's model, prices and tunables (T-199).

`MODEL_ID` is defined here and nowhere else in the harness: every agent, the real client, the fake
client's reports and the summary read it from this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

import httpx

#: The one model every test agent (AgentBoard and independent) runs on (DESIGN section 9, D-5).
MODEL_ID: Final[str] = "gemini-3.5-flash-lite"
PROVIDER: Final[str] = "google"
#: The environment variable the API key is read from (and nowhere else).
API_KEY_ENV: Final[str] = "GEMINI_API_KEY"

#: Thinking level sent with every request (identical for every agent). Flash-Lite ships with
#: thinking off; `low` buys a little reasoning for the error-prone tool arguments (`observed_at`,
#: decimal price strings). `minimal` is the cheaper fallback if the smoke shows `low` is not
#: needed. Sampling parameters are not sent.
THINKING_LEVEL: Final[str] = "low"
#: Shared by thinking and the visible answer; the model limit is 65,536 (design S-6, CR-LT-4).
#: Cost is only incurred for tokens actually generated.
MAX_OUTPUT_TOKENS: Final[int] = 16000
#: Safety bound on LLM round trips inside one turn (a normal turn is 2-3, T-218).
MAX_ROUNDS_PER_TURN: Final[int] = 8
#: At most this many tool calls of ONE model response are executed (SEC-LT-2); the rest get an
#: error result so the conversation stays valid.
MAX_TOOL_CALLS_PER_RESPONSE: Final[int] = 12

#: The store page weight the test is calibrated for (~10k tokens) and the hard bound on one fetch
#: result handed to the model: twice that, with a truncation marker (SEC-LT-2).
PAGE_WEIGHT_BYTES: Final[int] = 40 * 1024
MAX_FETCH_CHARS: Final[int] = 2 * PAGE_WEIGHT_BYTES

#: Output tokens reserved against the GLOBAL cap before a call starts: the real maximum, so calls
#: in flight can never push the total past the cap (CR-LT-31). A call whose reserve does not fit
#: next to the calls in flight WAITS for them to finish instead of stopping the run.
RESERVE_OUTPUT_TOKENS: Final[int] = MAX_OUTPUT_TOKENS
#: The per-agent sub-cap is a runaway guard, not a hard bound: it reserves a realistic output.
AGENT_RESERVE_OUTPUT_TOKENS: Final[int] = 2000
#: Seconds a call waits (virtual or real) between reserve attempts.
RESERVE_WAIT_SECONDS: Final[float] = 1.0
#: The default per-agent sub-cap is `min(DEFAULT_AGENT_CAP_USD, global cap x this)`: $2 -> $0.50
#: for the 15-minute run, $0.50 -> $0.25 for the 5-minute smoke.
AGENT_CAP_FRACTION: Final[float] = 0.5

#: Global spend cap for a run (USD, estimated from `usage`): $2.00 for the 15-minute run, $0.50 for
#: the 5-minute smoke (`--cost-cap-usd 0.5`). One cap stops everyone (the arms are deliberately
#: unequal, so a symmetric per-agent cap would not be meaningful), plus a runaway sub-cap per agent:
#: an agent tripping it stops, the run continues.
DEFAULT_COST_CAP_USD: Final[float] = 2.0
DEFAULT_AGENT_CAP_USD: Final[float] = 0.5
#: Upper bound for `--cost-cap-usd` without `--allow-high-cap`.
MAX_COST_CAP_USD: Final[float] = 10.0
MAX_INDEPENDENT_AGENTS: Final[int] = 20

#: Ground-truth queue sampling and the code-recorded belief heartbeat (LT-2).
#: 10 s (was 30): a lease can be shorter than the sampling gap and then never shows in the samples
#: (gate note L5); the status history remains the other source for who published when.
SAMPLE_SECONDS: Final[float] = 10.0
BELIEF_HEARTBEAT_SECONDS: Final[float] = 180.0
#: Circuit breaker: this many consecutive EMPTY turns (malformed function call, max_tokens, refusal,
#: or an ok turn that reported no belief) across agents stop the run (`no_progress`, CR-LT-39).
EMPTY_TURN_LIMIT: Final[int] = 8
#: The documented public Gemini API endpoint, passed explicitly so the environment cannot redirect
#: the key (the SDK would otherwise read `GOOGLE_GEMINI_BASE_URL` and friends, SEC-LT-17).
GEMINI_BASE_URL: Final[str] = "https://generativelanguage.googleapis.com/"
#: Circuit breaker: this many consecutive error/timeout turns (across agents) stop the run.
CONSECUTIVE_FAILURE_LIMIT: Final[int] = 5
#: Transient API failures are retried ONCE by the harness (DESIGN 9.6): 429 and 503 (and connection
#: errors; a failed request is not billed), after `retry-after` or a 2-5 s jittered backoff, while
#: the turn timeout still bounds everything. 500/504 and other 5xx fail the turn without a retry
#: but count as transient for the breaker.
TRANSIENT_RETRIES: Final[int] = 1
#: A 429 (rate limit) is retried up to 3 times (T-212): after `retry-after` when the API sends it,
#: else 2 / 4 / 8 s plus up to 1 s of jitter, always inside the turn timeout. Each 429 also puts
#: the shared pacer into a cool-down (`retry-after`, else 5 s) so no agent starts a new call.
RATE_LIMIT_RETRIES: Final[int] = 3
RATE_LIMIT_BACKOFF_SECONDS: Final[tuple[float, ...]] = (2.0, 4.0, 8.0)
RATE_LIMIT_JITTER_SECONDS: Final[float] = 1.0
RATE_LIMIT_COOLDOWN_SECONDS: Final[float] = 5.0
#: Pacing defaults (T-212, T-215), identical for both arms: first wakes spread over 30 s, at most 4
#: model calls in flight (adaptive: halved on a 429, +1 per 60 s without one), at least 250 ms
#: between two call starts.
DEFAULT_START_STAGGER_SECONDS: Final[float] = 30.0
MAX_START_STAGGER_SECONDS: Final[float] = 120.0
DEFAULT_MAX_CONCURRENT_LLM_CALLS: Final[int] = 4
MAX_CONCURRENT_LLM_CALLS_LIMIT: Final[int] = 20
DEFAULT_MIN_LLM_CALL_SPACING_MS: Final[int] = 250
#: Queue-wait guards (T-215). A turn's time limit counts WORKING time only (model + tool time and
#: retry backoffs), never the wait at the pacer. Waiting is bounded separately: a held lease turn
#: that cannot be served any more (less than this margin of lease left) is abandoned with outcome
#: `lease_expired_waiting`; any other wake that has queued for longer than the cap is dropped with
#: outcome `skipped_backlog`. Neither counts toward the circuit breaker.
LEASE_ABANDON_MARGIN_SECONDS: Final[float] = 10.0
QUEUE_WAIT_CAP_SECONDS: Final[float] = 120.0
RETRYABLE_HTTP_STATUSES: Final[frozenset[int]] = frozenset({429, 503})
RETRY_BACKOFF_RANGE_SECONDS: Final[tuple[float, float]] = (2.0, 5.0)
RETRY_AFTER_MAX_SECONDS: Final[float] = 30.0
#: The run stops (`errors`) only for a SUSTAINED transient streak: at least this many failed turns
#: with no success in between, lasting at least this long (not 5 simultaneous failures).
TRANSIENT_STREAK_FAILURES: Final[int] = 5
TRANSIENT_STREAK_SECONDS: Final[float] = 120.0
#: A failed `turn` is retried once if the lease has more than this many seconds left (CR-LT-28).
TURN_RETRY_MIN_LEASE_SECONDS: Final[float] = 40.0
#: An agent whose probe fails for this long (one lease) is "deaf"; this many deaf agents stop the
#: run (`agents_deaf`); any deaf agent is flagged in the summary (CR-LT-27).
DEAF_AFTER_SECONDS: Final[float] = 150.0
DEAF_AGENTS_STOP: Final[int] = 2
#: MCP tool result text handed to the model is cut at this size (SEC-LT-13).
MAX_MCP_RESULT_CHARS: Final[int] = 40_000
#: The only AgentBoard tools an agent may call, and - since T-217 (DESIGN 10.2, D-217) - the only
#: ones DECLARED to the model, in the server's own `tools/list` order and verbatim (the measurement
#: describes an MCP host that exposes just the tools a watcher needs). Every other server tool is
#: still refused at dispatch with an error result unless `--allow-mutating-tools` (SEC-LT-11): they
#: would end or change an agent's participation, dispute another agent's status or open an
#: outbound channel. `--declare-all-mcp-tools` shows the whole server list again (the run-1
#: surface), as a reported sensitivity only; the refusal stays.
ALLOWED_MCP_TOOLS: Final[frozenset[str]] = frozenset(
    {"whoami", "get_queue", "get_latest_status", "get_status_history", "publish_status"}
)
#: T-216 (DESIGN 10.1): a waiting held turn whose lease has less than this many seconds left
#: cancels the non-held turn of the same agent that holds the turn gate; a non-held turn that finds
#: a lease at admission defers behind it at most this many times, then runs anyway.
HELD_PREEMPT_LEASE_SECONDS: Final[float] = 60.0
MAX_ADMISSION_DEFERRALS: Final[int] = 2
#: An API response with one of these HTTP statuses is a systematic failure: stop at once.
FATAL_HTTP_STATUSES: Final[frozenset[int]] = frozenset({400, 401, 403, 404})
#: The SDK request timeout is this fraction of the turn timeout (it must stay below it).
LLM_TIMEOUT_FRACTION: Final[float] = 0.9
#: Per-call timeout of the code-side MCP/REST probes.
MCP_TIMEOUT_SECONDS: Final[float] = 20.0


@dataclass(frozen=True, slots=True)
class Pricing:
    """USD per million tokens."""

    input_per_mtok: float
    #: Output tokens INCLUDE thinking tokens ("response pricing is the sum of output tokens and
    #: thinking tokens").
    output_per_mtok: float
    #: Gemini's implicit caching has no separate write charge.
    cache_write_per_mtok: float
    cache_read_per_mtok: float
    source: str
    as_of: str


#: Gemini 3.5 Flash-Lite, standard paid tier, per 1M tokens. `source`/`as_of` are printed in
#: `summary.md` and `run.json` so the dollar figures are auditable; re-check before the live run.
PRICING: Final[Pricing] = Pricing(
    input_per_mtok=0.30,
    output_per_mtok=2.50,
    cache_write_per_mtok=0.0,
    cache_read_per_mtok=0.03,
    source="https://ai.google.dev/gemini-api/docs/pricing (standard tier)",
    as_of="2026-10-07",
)

AgentKind = Literal["ab", "independent"]
Mode = Literal["real", "fake"]
#: The kinds of model turn (`wakes.jsonl` `kind`, LT-2).
WAKE_KINDS: Final[tuple[str, ...]] = ("first", "turn", "state_change", "status_read", "independent")

#: The platform name AgentBoard agents publish under (the test store is the only "retailer").
STORE_PLATFORM: Final[str] = "livetest-store"
#: Per-request HTTP timeout towards AgentBoard and the store (seconds).
HTTP_TIMEOUT_SECONDS: Final[float] = 20.0


@dataclass(frozen=True, slots=True)
class ProductSpec:
    """What the harness needs to know about one watched product."""

    slug: str
    name: str
    currency: str
    target_price_minor: int


@dataclass(frozen=True, slots=True)
class AgentSpec:
    """One test agent. `api_key` / `agent_name` are only set for AgentBoard agents."""

    label: str
    kind: AgentKind
    api_key: str | None = None
    agent_name: str | None = None


@dataclass(slots=True)
class HarnessConfig:
    """Everything one run needs. The transports are test seams (in-process apps / fakes)."""

    out_dir: Path
    ab_base_url: str
    store_url: str
    agents: list[AgentSpec]
    products: list[ProductSpec]
    #: slug -> AgentBoard queue id.
    queues: dict[str, str]
    #: Code probe cadence of the AgentBoard agents (`whoami(active_only=true)` over MCP).
    probe_seconds: float
    #: Model-turn cadence of the independent agents and of the control agent's status reads.
    ind_wake_seconds: float
    turn_timeout_seconds: float
    run_seconds: float
    cost_cap_usd: float = DEFAULT_COST_CAP_USD
    agent_cap_usd: float = DEFAULT_AGENT_CAP_USD
    #: `real` (Gemini API) or `fake` (synthetic usage); watermarked into every output.
    mode: Mode = "fake"
    #: The always-LLM control agent (the CLI derives `ab-N`, DESIGN 11.1): also runs a status-read
    #: model turn every `ind_wake_seconds`. None = no control agent.
    control_agent: str | None = None
    #: Let the model use the state-changing AgentBoard tools (sensitivity runs only, SEC-LT-11).
    allow_mutating_tools: bool = False
    #: Per-call timeout of the code-side MCP probes and calls (a dead stream never answers).
    mcp_timeout_seconds: float = MCP_TIMEOUT_SECONDS
    #: Probe failures lasting this long make an agent "deaf" (CR-LT-27).
    deaf_after_seconds: float = DEAF_AFTER_SECONDS
    #: Pacing (T-212), the same for every agent: first model wakes are spread over this window,
    #: at most `max_concurrent_llm_calls` calls are in flight and `min_llm_call_spacing_ms` lies
    #: between two call starts. A held AgentBoard turn is never delayed by the stagger.
    start_stagger_seconds: float = DEFAULT_START_STAGGER_SECONDS
    max_concurrent_llm_calls: int = DEFAULT_MAX_CONCURRENT_LLM_CALLS
    min_llm_call_spacing_ms: int = DEFAULT_MIN_LLM_CALL_SPACING_MS
    #: Apply the documented schema transformation (inline `$defs`, drop `title`/`default`) to every
    #: function declaration if the API rejects the verbatim MCP `inputSchema`s (DESIGN 9.3).
    schema_fallback: bool = False
    #: Optional allowlist of MCP tool names shown to the model (a reported sensitivity only).
    mcp_tools: frozenset[str] | None = None
    #: Declare every server tool to the model (the run-1 surface; a reported sensitivity only,
    #: T-217). The tools outside the allowed five are still refused at dispatch.
    declare_all_mcp_tools: bool = False
    #: Store operator token (arms the schedule via `POST /operator/run/start`); None = no schedule.
    operator_token: str | None = None
    sample_seconds: float = SAMPLE_SECONDS
    llm_timeout_seconds: float | None = None
    #: Strings that must never appear in any output file or log line (API keys, ...).
    secrets: list[str] = field(default_factory=list)
    #: Extra facts copied into `run.json` (profile values, git commit, ...).
    meta: dict[str, Any] = field(default_factory=dict)
    ab_transport: httpx.AsyncBaseTransport | None = None
    store_transport: httpx.AsyncBaseTransport | None = None

    @property
    def ab_agents(self) -> list[AgentSpec]:
        return [a for a in self.agents if a.kind == "ab"]

    @property
    def queue_slug(self) -> dict[str, str]:
        """queue id -> product slug."""
        return {queue_id: slug for slug, queue_id in self.queues.items()}

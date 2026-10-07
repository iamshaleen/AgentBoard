"""Single source of truth for the harness's model, prices and tunables (T-199).

`MODEL_ID` is defined here and nowhere else in the harness: every agent, the real client, the fake
client's reports and the summary read it from this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

import httpx

#: The one model every test agent (AgentBoard and independent) runs on. Sonnet 5.5.
MODEL_ID: Final[str] = "claude-sonnet-5-5"

#: Effort level sent with every request (identical for every agent). Sonnet 5.5's default is
#: `high`; the levels were recalibrated, and `medium` is the recommended start for multistep tool
#: use. Thinking is left at the model default (adaptive); sampling parameters are not sent.
EFFORT: Final[str] = "medium"
MAX_OUTPUT_TOKENS: Final[int] = 4096
#: Safety bound on LLM round trips inside one wake (a normal AgentBoard wake is 3-4).
MAX_ROUNDS_PER_WAKE: Final[int] = 8

#: Default global spend cap for a run (USD, estimated from `usage`). Override with `--cost-cap-usd`.
#: Sizing: the store page is ~40 KiB (~10k tokens) by default, so a fetching agent pays ~$0.03-0.06
#: per wake and an independent agent fetches both pages every wake. A 60-minute, 60-wake run with
#: 4 AgentBoard + 1 independent agent is estimated at roughly $8-10 (T-200's dry-run page sizes
#: and T-201's first minutes refine this); the cap leaves headroom without being open-ended.
DEFAULT_COST_CAP_USD: Final[float] = 12.0


@dataclass(frozen=True, slots=True)
class Pricing:
    """USD per million tokens."""

    input_per_mtok: float
    output_per_mtok: float
    cache_write_per_mtok: float
    cache_read_per_mtok: float
    source: str
    as_of: str


#: Claude Sonnet 5.5 list prices. Cache write is the 5-minute-TTL price (1.25 x input), cache read
#: is 0.1 x input. Output tokens include any thinking tokens. `source`/`as_of` are printed in
#: `summary.md` so the dollar figures are auditable; re-check them before the live run.
PRICING: Final[Pricing] = Pricing(
    input_per_mtok=2.00,
    output_per_mtok=10.00,
    cache_write_per_mtok=2.50,
    cache_read_per_mtok=0.20,
    source="claude-api skill 'Current Models' table = Anthropic list prices (cache read $0.20)",
    as_of="2026-09-25",
)

AgentKind = Literal["ab", "independent"]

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
    wake_seconds: float
    turn_timeout_seconds: float
    run_seconds: float
    cost_cap_usd: float = DEFAULT_COST_CAP_USD
    #: Strings that must never appear in any output file or log line (API keys, ...).
    secrets: list[str] = field(default_factory=list)
    ab_transport: httpx.AsyncBaseTransport | None = None
    store_transport: httpx.AsyncBaseTransport | None = None
    #: Free-form notes copied into the summary (e.g. "fake model").
    notes: dict[str, Any] = field(default_factory=dict)

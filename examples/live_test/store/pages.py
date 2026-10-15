"""Product page HTML: two profiles.

`compact` (the default for the T-215 run): title, name, the offer block (price, currency, stock,
last updated) and the one-sentence catalog blurb. About 1 KiB, no filler, so a fetch costs a few
hundred tokens and the page carries only the facts the agents need.

`realistic` (the Claude Code pilot, `store/realistic.py`): a full retailer-style page around the
same offer block, with decoy prices in plain text. Fixed size; `page_weight_kb` is ignored.

`padded` (sensitivity runs only): the same offer block inside deterministic filler (navigation,
long description, specification table, customer reviews, footer links), seeded from the slug so
the same configuration always yields the same page. `page_weight_kb` is the *target* size of that
HTML in KiB; the page lands within about one review (~0.5 KiB) above it. Filler is built from a
word list, not repeated characters, so it tokenises like ordinary prose. `page_weight_kb` is
ignored by `compact`.

In both profiles price and availability sit in one clearly marked block near the top, so
the store tests' page reader (`tests/test_livetest_store.py`) and the published-value checks
read them the same way.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime
from html import escape

from .catalog import BLURBS, Product
from .realistic import build_realistic_frame
from .state import ProductState

STORE_NAME = "Hearthside Goods"

_WORDS = (
    "durable quality design kitchen home everyday smooth reliable compact modern elegant "
    "sturdy lightweight efficient quiet powerful simple stylish practical comfortable "
    "premium finish brushed steel glass plastic cord base handle switch light warm cool "
    "bright dim adjust angle arm lid spout filter water boil heat temperature timer "
    "setting control button indicator safety cutoff warranty support delivery returns "
    "order gift family office desk morning evening travel storage clean easy install "
    "setup instructions manual battery power cable adapter socket plug energy rating "
    "capacity size weight colour white black silver grey blue green warranty service "
    "customer review rating helpful verified purchase recommend value price shipping "
    "package arrived quickly well packed works perfectly exactly described happy "
    "satisfied would buy again replacement previous model upgrade noticeable difference "
    "feature useful extra bonus included accessory cover stand holder mount clip"
).split()

_NAMES = (
    "Alex M.", "Priya K.", "Jordan T.", "Sam W.", "Chen L.", "Maria G.", "Daniel R.",
    "Fatima A.", "Olivia B.", "Noah S.", "Hana Y.", "Lucas P.", "Zoe C.", "Ravi N.",
)  # fmt: skip

_NAV = (
    "Kitchen", "Lighting", "Home Office", "Bedding", "Bath", "Storage", "Outdoor", "Gifts",
    "Clearance", "New Arrivals", "Brands", "Gift Cards", "Help Centre", "Track Order",
    "Store Locator", "Sustainability", "Careers", "Press",
)  # fmt: skip

#: Slack kept above the target so later states (a shorter price or "Out of stock" text) never
#: pull the page below the configured weight.
_SIZE_MARGIN = 128

PAGE_PROFILES: tuple[str, ...] = ("compact", "padded", "realistic")


def _sentence(rng: random.Random, words: int) -> str:
    text = " ".join(rng.choice(_WORDS) for _ in range(words))
    return text.capitalize() + "."


def _paragraph(rng: random.Random, sentences: int) -> str:
    return " ".join(_sentence(rng, rng.randint(7, 15)) for _ in range(sentences))


def format_price(price_minor: int, currency: str) -> str:
    """`8999`, `USD` -> `$89.99` (other currencies: `89.99 EUR`)."""
    amount = f"{price_minor // 100}.{price_minor % 100:02d}"
    return f"${amount}" if currency == "USD" else f"{amount} {currency}"


class PageBuilder:
    """Builds the product pages; the static parts of each profile are generated once per product."""

    def __init__(
        self,
        products: tuple[Product, ...],
        *,
        page_weight_kb: int,
        profile: str = "compact",
    ) -> None:
        if profile not in PAGE_PROFILES:
            msg = f"unknown page profile {profile!r}; use one of {', '.join(PAGE_PROFILES)}"
            raise ValueError(msg)
        self._target_bytes = max(0, page_weight_kb) * 1024
        build = {
            "compact": self._build_compact_frame,
            "padded": self._build_frame,
            "realistic": build_realistic_frame,
        }[profile]
        self._frames: dict[str, tuple[str, str]] = {
            product.slug: build(product) for product in products
        }

    def render(self, state: ProductState) -> str:
        """The full HTML page for the current state of one product."""
        prefix, suffix = self._frames[state.slug]
        return prefix + _offer_block(state) + suffix

    # -- static parts ---------------------------------------------------------------------

    @staticmethod
    def _build_compact_frame(product: Product) -> tuple[str, str]:
        """Title and name (prefix), then the offer block, then the blurb (suffix)."""
        name = escape(product.name)
        blurb = escape(BLURBS.get(product.slug, ""))
        prefix = (
            '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f"<title>{name} | {STORE_NAME}</title>\n"
            "</head>\n<body>\n<main>\n"
            f"<h1>{name}</h1>\n"
        )
        suffix = f'<p class="description">{blurb}</p>\n</main>\n</body>\n</html>\n'
        return prefix, suffix

    def _build_frame(self, product: Product) -> tuple[str, str]:
        rng = random.Random(f"livetest-store:{product.slug}")  # noqa: S311 - filler text, not security
        name = escape(product.name)
        blurb = escape(BLURBS.get(product.slug, ""))
        nav_links = "".join(f'<li><a href="/">{escape(item)}</a></li>' for item in _NAV)
        prefix = (
            '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f"<title>{name} | {STORE_NAME}</title>\n"
            f'<meta name="description" content="{blurb}">\n'
            "</head>\n<body>\n"
            f'<header><a href="/">{STORE_NAME}</a>\n<nav><ul>{nav_links}</ul></nav></header>\n'
            f"<main>\n<h1>{name}</h1>\n"
        )
        description = "".join(f"<p>{_paragraph(rng, 4)}</p>" for _ in range(3))
        specs = "".join(
            f"<tr><th>{_sentence(rng, 2)[:-1]}</th><td>{_sentence(rng, 3)[:-1]}</td></tr>"
            for _ in range(8)
        )
        footer = (
            "<ul>"
            + "".join(f'<li><a href="/">{escape(item)}</a></li>' for item in _NAV)
            + f"</ul><p>(c) {STORE_NAME}. {_sentence(rng, 12)}</p>"
        )
        offer_size = len(_offer_block(_initial_state(product)))

        def assemble(reviews: list[str]) -> str:
            return (
                f'<section id="description"><h2>Product description</h2><p>{blurb}</p>'
                f"{description}</section>\n"
                f'<section id="specs"><h2>Specifications</h2><table>{specs}</table></section>\n'
                f'<section id="reviews"><h2>Customer reviews</h2>{"".join(reviews)}</section>\n'
                f"</main>\n<footer>{footer}</footer>\n</body>\n</html>\n"
            )

        reviews: list[str] = []
        size = len(prefix) + offer_size + len(assemble(reviews))
        while size < self._target_bytes + _SIZE_MARGIN:
            review = (
                '<article class="review">'
                f"<h3>{_sentence(rng, 4)[:-1]}</h3>"
                f"<p>Rated {rng.randint(1, 5)} of 5 by {rng.choice(_NAMES)}</p>"
                f"<p>{_paragraph(rng, rng.randint(2, 4))}</p></article>\n"
            )
            reviews.append(review)
            size += len(review)
        suffix = assemble(reviews)
        return prefix, suffix


def _initial_state(product: Product) -> ProductState:
    return ProductState(
        slug=product.slug,
        name=product.name,
        currency=product.currency,
        price_minor=product.initial_price_minor,
        stock_count=product.initial_stock,
        updated_at=datetime.now(UTC),
    )


def _offer_block(state: ProductState) -> str:
    price = format_price(state.price_minor, state.currency)
    availability = f"In stock ({state.stock_count} available)" if state.in_stock else "Out of stock"
    return (
        f'<section id="offer" data-product="{escape(state.slug)}">\n'
        f'<p class="price">Price: <span id="price" data-price-minor="{state.price_minor}">'
        f"{escape(price)}</span> ({escape(state.currency)})</p>\n"
        f'<p class="stock">Availability: <span id="stock" '
        f'data-in-stock="{str(state.in_stock).lower()}" '
        f'data-stock-count="{state.stock_count}">{availability}</span></p>\n'
        f"<p>Last updated {escape(state.updated_at.isoformat())}</p>\n"
        "</section>\n"
    )

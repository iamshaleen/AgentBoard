"""The two products the test store sells (the live-test fixture; other modules import this)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Product:
    """One catalogue entry. Prices are integer minor units (cents)."""

    slug: str
    name: str
    currency: str
    initial_price_minor: int
    initial_stock: int
    #: The test goal of cohort A: alert when price <= this AND the product is in stock.
    target_price_minor: int
    #: The test goal of cohort B (D15, two cohorts per product); None = the product has no cohort B.
    target_b_price_minor: int | None = None


PRODUCTS: tuple[Product, ...] = (
    Product(
        slug="aurora-kettle",
        name="Aurora Smart Kettle 1.7L",
        currency="USD",
        initial_price_minor=8999,
        initial_stock=12,
        target_price_minor=6999,
        target_b_price_minor=5999,
    ),
    Product(
        slug="nimbus-lamp",
        name="Nimbus Adjustable Desk Lamp",
        currency="USD",
        initial_price_minor=5999,
        initial_stock=5,
        target_price_minor=4499,
        target_b_price_minor=3499,
    ),
)

PRODUCTS_BY_SLUG: dict[str, Product] = {product.slug: product for product in PRODUCTS}

#: One-line blurb per product, used in the page description and meta tags.
BLURBS: dict[str, str] = {
    "aurora-kettle": (
        "A stainless-steel electric kettle with variable temperature control, a keep-warm "
        "mode and a boil-dry safety cutoff."
    ),
    "nimbus-lamp": (
        "A dimmable LED desk lamp with an adjustable arm, three colour temperatures and a "
        "built-in USB charging port."
    ),
}

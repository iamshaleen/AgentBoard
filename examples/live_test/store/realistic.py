"""The `realistic` page profile: a product page shaped like a real retailer's (Claude Code pilot).

A real product page is mostly not the offer: a promo bar, a mega menu, breadcrumbs, a gallery,
ratings, delivery and returns notes, "about this item" bullets, a long description, a
specification table, a review summary and reviews, questions and answers, bundles, related
products with their own prices, recently viewed items, a newsletter box, a link-heavy footer,
plus inline style, analytics and JSON-LD that a browser hides. This page has all of that, so a
check costs what a check on a real store costs, and the reader has to find the one live price
among decoys (the struck-through list price, a protection plan, a bundle total, related items).

Rules that keep the live tooling honest:

* The offer block (`pages._offer_block`) is the only element carrying `data-price-minor` and
  `data-in-stock`, so the store tests' page reader (`tests/test_livetest_store.py`) and the
  published-value checks still read the live price and stock. Every decoy price is plain
  text.
* Everything except the offer block is static per product and seeded from the slug, so the same
  configuration always yields the same page (only the offer block changes with the state).
* No decoy says "out of stock" and none uses the live product's price.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from html import escape

from .catalog import BLURBS, Product

STORE_NAME = "Hearthside Goods"

_MENU: dict[str, tuple[str, ...]] = {
    "Kitchen": ("Kettles", "Coffee Makers", "Toasters", "Blenders", "Cookware", "Knives"),
    "Lighting": ("Desk Lamps", "Floor Lamps", "Ceiling Lights", "Smart Bulbs", "Outdoor"),
    "Home Office": ("Desks", "Chairs", "Monitor Arms", "Storage", "Cable Management"),
    "Bedding": ("Duvets", "Pillows", "Sheets", "Throws", "Mattress Toppers"),
    "Bath": ("Towels", "Bath Mats", "Shower Caddies", "Mirrors"),
    "Outdoor": ("Garden Furniture", "Barbecues", "Planters", "Lighting"),
    "Gifts": ("Under $25", "Under $50", "For the Cook", "For the Home Office"),
    "Clearance": ("Kitchen Clearance", "Lighting Clearance", "Last Chance"),
}

_FOOTER: dict[str, tuple[str, ...]] = {
    "Customer service": (
        "Help Centre", "Track your order", "Returns and refunds", "Delivery options",
        "Product recalls", "Contact us",
    ),
    "About us": ("Our story", "Sustainability", "Careers", "Press", "Affiliate programme"),
    "Shop with us": (
        "Gift cards", "Hearthside Card", "Price promise", "Student discount", "Store locator",
    ),
    "Legal": ("Terms of use", "Privacy notice", "Cookie settings", "Accessibility"),
}  # fmt: skip

_NAMES = (
    "Alex M.", "Priya K.", "Jordan T.", "Sam W.", "Chen L.", "Maria G.", "Daniel R.",
    "Fatima A.", "Olivia B.", "Noah S.", "Hana Y.", "Lucas P.", "Zoe C.", "Ravi N.",
    "Grace O.", "Mateo F.", "Aisha D.", "Ben H.",
)  # fmt: skip

_CITIES = (
    "Portland, OR", "Austin, TX", "Columbus, OH", "Denver, CO", "Raleigh, NC", "Madison, WI",
    "Tucson, AZ", "Boise, ID", "Richmond, VA", "Omaha, NE",
)  # fmt: skip

_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September")


@dataclass(frozen=True, slots=True)
class _Copy:
    """The static text of one product page. Every price here is a decoy (plain text)."""

    brand: str
    category: tuple[str, ...]
    rating: str
    rating_count: str
    list_price: str
    plan: tuple[str, str]
    bundle: tuple[str, str]
    bullets: tuple[str, ...]
    specs: tuple[tuple[str, str], ...]
    box: tuple[str, ...]
    description: tuple[str, ...]
    summary: str
    reviews: tuple[tuple[str, int, str], ...]
    questions: tuple[tuple[str, str], ...]
    related: tuple[tuple[str, str], ...]
    viewed: tuple[tuple[str, str], ...]
    #: "From the manufacturer" paragraphs.
    manufacturer: tuple[str, ...] = ()
    #: Comparison table: header row, then one row per model (the first is this product; its price
    #: cell says "See price above" so the table never repeats or contradicts the live offer).
    compare: tuple[tuple[str, ...], ...] = ()


#: Per-product copy. Prices in this table are decoys (plain text, never the live price).
_COPY: dict[str, _Copy] = {
    "aurora-kettle": _Copy(
        brand="Aurora",
        category=("Kitchen", "Small Appliances", "Kettles"),
        rating="4.6",
        rating_count="1,284",
        list_price="$129.99",
        plan=("2-year protection plan", "$14.99"),
        bundle=("Aurora Smart Kettle 1.7L + Aurora Descaling Tablets (12 pack)", "$96.98"),
        bullets=(
            "Five preset temperatures (40, 70, 80, 90 and 100 C) for green tea, coffee and "
            "baby formula",
            "Keep-warm mode holds the selected temperature for up to 2 hours",
            "1.7 litre brushed stainless-steel body with a cool-touch handle and a soft-open lid",
            "Boil-dry protection and automatic shut-off for peace of mind",
            "360-degree swivel base with cord storage; 3000 W rapid boil",
            "Removable, washable limescale filter keeps your drinks clear",
        ),
        specs=(
            ("Brand", "Aurora"), ("Model", "AK-170S"), ("Capacity", "1.7 litres"),
            ("Power", "3000 W"), ("Voltage", "120 V, 60 Hz"),
            ("Material", "Stainless steel, BPA-free"),
            ("Temperature settings", "40, 70, 80, 90, 100 C"), ("Keep warm", "Up to 2 hours"),
            ("Cord length", "0.75 m"), ("Dimensions", "22.4 x 16.1 x 24.9 cm"),
            ("Weight", "1.36 kg"), ("Colour", "Brushed steel"), ("Warranty", "2 years limited"),
            ("Item number", "HG-118204"),
        ),
        box=("Aurora Smart Kettle 1.7L", "Power base", "Limescale filter", "Quick start guide"),
        summary=(
            "Customers like the heating speed, the build quality and the temperature accuracy. "
            "Some mention the ready signal is loud and the lid is firm."
        ),
        description=(
            "Mornings run on hot water. The Aurora Smart Kettle brings a litre of water to the "
            "boil in under three minutes and then gets out of the way: pick a preset for green "
            "tea, pour-over coffee or a bottle, and it stops at exactly that temperature.",
            "The double-wall body stays cool on the outside while keep-warm mode holds your "
            "chosen temperature for up to two hours, so the second cup is as good as the first. "
            "An illuminated water window shows the level from across the kitchen.",
            "Safety comes first: boil-dry protection switches the element off if the kettle runs "
            "empty, and the lid locks while the water is at a rolling boil. The washable filter "
            "lifts out for cleaning, and the base stores any extra cord.",
        ),
        reviews=(
            ("Best kettle we have owned", 5, "We drink a lot of green tea and the 80 degree "
             "setting makes a real difference. It is quiet compared to our old one and the keep "
             "warm feature is perfect on slow weekend mornings."),
            ("Fast and looks great", 5, "Boils a full kettle in about four minutes. The brushed "
             "steel does not show fingerprints much. Happy with it so far after two months."),
            ("Good, but the lid is stiff", 4, "Does everything it says. My only complaint is that "
             "the lid button takes a firm press, which is awkward with one hand."),
            ("Temperature presets are spot on", 5, "I checked the 90 degree setting with a "
             "thermometer and it was within a degree. Great for pour-over coffee."),
            ("Stopped working after 11 months", 2, "Loved it until the base stopped powering on. "
             "Customer service did replace it under warranty, which took about a week."),
            ("Great value for the features", 4, "Compared a few smart kettles and this one had the "
             "presets I wanted without needing an app. A little heavier than expected."),
            ("Water tastes better", 5, "The filter catches the scale from our hard water. "
             "Cleaning it takes a minute. Would buy again."),
            ("Beeps are loud", 3, "Works well but the beep when it reaches temperature is quite "
             "loud and cannot be turned off. Otherwise a solid kettle."),
            ("Perfect for formula", 5, "The 40 degree setting has been a lifesaver for night "
             "feeds. Keeps the water ready so we are not waiting."),
            ("Nice design, average speed", 4, "Not the fastest kettle we have had, but the design "
             "and the keep-warm mode make up for it."),
            ("Second one I have bought", 5, "Bought one for our office and liked it so much I got "
             "another for home. The presets are easy to read and the base is stable on the "
             "counter."),
            ("Handle gets warm", 3, "The body stays cool as advertised, but the top of the handle "
             "near the lid gets warmer than I expected after a full boil. Not dangerous, just "
             "noticeable."),
            ("Arrived dented", 2, "The box was fine but the kettle had a small dent near the "
             "spout. "
             "The exchange was quick and the replacement is perfect, so two stars for the hassle."),
            ("Keeps the water hot for ages", 5, "I work from home and the keep-warm mode means I "
             "can "
             "make a cup whenever I want without reboiling. Uses less power than I expected too."),
            ("Exactly what I wanted", 5, "Simple buttons, no app, accurate temperatures. The water "
             "window lights up blue while heating which my kids love."),
            ("Cord is short", 4, "Works brilliantly but the cord is short, so the base has to sit "
             "right next to the socket. Plan your counter space before you buy."),
        ),
        questions=(
            ("Can you turn off the beep?", "No, the ready signal cannot be muted, but it only "
             "sounds once when the water reaches the set temperature."),
            ("Does it work in the UK?", "This model is rated 120 V for North America. A 230 V "
             "version is sold in other regions."),
            ("Is the inside all stainless steel?", "Yes, the water only touches stainless steel "
             "and "
             "the BPA-free water window."),
            ("How long does keep-warm last?", "Up to two hours, after which the kettle switches "
             "off automatically."),
            ("Can I boil less than a cup?", "The minimum fill line is 0.5 litres to protect the "
             "element."),
        ),
        related=(
            ("Aurora Glass Kettle 1.5L", "$54.99"), ("Brightline Gooseneck Kettle", "$79.00"),
            ("Aurora Descaling Tablets (12 pack)", "$11.99"),
            ("Copperleaf Tea Infuser Set", "$24.50"),
            ("Hearthside Ceramic Mug Set of 4", "$32.00"), ("Aurora 2-Slice Toaster", "$49.99"),
            ("Brightline Pour-Over Coffee Kit", "$44.95"), ("Hearthside Bamboo Tea Tray", "$27.99"),
        ),
        viewed=(
            ("Brightline Electric Milk Frother", "$39.99"), ("Aurora Cold Brew Jug 1L", "$29.99"),
            ("Hearthside Linen Tea Towels", "$18.00"),
        ),
        manufacturer=(
            "Aurora has designed kitchen appliances in Portland, Oregon since 1998. Every kettle "
            "is tested for 10,000 lid openings and 5,000 boil cycles before it leaves the factory, "
            "and the heating element is covered by a separate five-year guarantee when you "
            "register the product online.",
            "Precise temperature matters. Green and white teas turn bitter above 80 C, oolong is "
            "best at 90 C, and pour-over coffee extracts most evenly just off the boil. The Aurora "
            "presets take the guesswork out of every cup, and the kettle remembers your last "
            "setting when it goes back on the base.",
            "Descale every four to six weeks in hard-water areas: fill to the MAX line with water "
            "and one Aurora descaling tablet, boil, leave for 30 minutes and rinse twice. Never "
            "immerse the kettle or the base in water, and do not use abrasive cleaners on the "
            "brushed finish.",
            "Recycling: the stainless-steel body and the packaging are fully recyclable. Return "
            "your old kettle to any Hearthside store and we will recycle it for free.",
        ),
        compare=(
            ("Model", "Capacity", "Presets", "Keep warm", "Rating", "Price"),
            ("Aurora Smart Kettle 1.7L (this item)", "1.7 L", "5", "2 hours", "4.6",
             "See price above"),
            ("Aurora Glass Kettle 1.5L", "1.5 L", "None", "No", "4.3", "$54.99"),
            ("Brightline Gooseneck Kettle", "0.9 L", "Variable", "1 hour", "4.5", "$79.00"),
            ("Copperleaf Classic Kettle 2L", "2.0 L", "None", "No", "4.1", "$39.99"),
        ),
    ),
    "nimbus-lamp": _Copy(
        brand="Nimbus",
        category=("Lighting", "Desk Lamps", "LED Desk Lamps"),
        rating="4.4",
        rating_count="862",
        list_price="$84.99",
        plan=("2-year protection plan", "$9.99"),
        bundle=("Nimbus Adjustable Desk Lamp + Nimbus Clamp Mount", "$74.98"),
        bullets=(
            "Three colour temperatures (warm, neutral, daylight) and seven brightness levels",
            "Adjustable arm and rotating head put the light exactly where you need it",
            "Built-in USB-A charging port for your phone",
            "Flicker-free LED rated for 50,000 hours",
            "Touch controls with memory for your last setting",
        ),
        specs=(
            ("Brand", "Nimbus"), ("Model", "NL-300"), ("Light source", "LED, 8 W"),
            ("Brightness", "Up to 520 lumens"), ("Colour temperature", "3000 K / 4000 K / 6500 K"),
            ("USB port", "USB-A, 5 V 1 A"), ("Arm reach", "42 cm"), ("Colour", "Matte black"),
            ("Warranty", "2 years limited"), ("Item number", "HG-220931"),
        ),
        box=("Nimbus lamp", "Power adapter", "Quick start guide"),
        summary="Customers like the light quality and the USB port. Some find the arm short.",
        description=(
            "The Nimbus lamp gives a home desk the light of an office one: three colour "
            "temperatures and seven brightness levels, all on a touch strip that remembers your "
            "last setting.",
            "The arm and head move independently, so you can light a keyboard, a sketchbook or a "
            "video call without glare. A USB port in the base charges your phone while you work.",
        ),
        reviews=(
            ("Great light for video calls", 5, "The neutral setting looks natural on camera. "
             "Sturdy base, does not tip over."),
            ("Bright and adjustable", 4, "Lots of brightness options. The touch strip is a bit "
             "sensitive."),
            ("USB port is handy", 5, "Charges my phone overnight. The light is even with no hot "
             "spots."),
            ("Arm could be longer", 3, "Good lamp but the arm does not quite reach across my "
             "large desk."),
        ),
        questions=(
            ("Is it dimmable?", "Yes, seven brightness levels on the touch strip."),
            ("Does it flicker on camera?", "No, the driver is flicker-free."),
        ),
        related=(
            ("Nimbus Clamp Mount", "$19.99"), ("Lumen Floor Lamp", "$119.00"),
            ("Hearthside Desk Organiser", "$22.50"), ("Brightline Monitor Light Bar", "$49.99"),
        ),
        viewed=(("Hearthside Cable Box", "$16.99"), ("Lumen Smart Bulb 2-pack", "$24.99")),
    ),
}  # fmt: skip

_STYLE = (
    "body{font-family:system-ui,sans-serif;margin:0;color:#1d1d1f}"
    ".promo{background:#123d32;color:#fff;padding:6px 16px;font-size:14px}"
    ".mega{display:flex;gap:24px;padding:8px 16px;border-bottom:1px solid #ddd}"
    ".crumbs{padding:8px 16px;font-size:13px}.gallery img{width:72px;height:72px}"
    ".buybox{border:1px solid #ddd;border-radius:8px;padding:16px;max-width:360px}"
    ".strike{text-decoration:line-through;color:#6e6e73}.stars{color:#b45309}"
    ".carousel{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}"
    ".review{border-top:1px solid #eee;padding:12px 0}.qa dt{font-weight:600}"
    "footer{background:#f5f5f7;padding:24px 16px;font-size:13px}"
    "@media (max-width:640px){.carousel{grid-template-columns:repeat(2,1fr)}}"
)

_ANALYTICS = (
    "window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments)}"
    "gtag('js',new Date());gtag('config','HG-0000000');"
    "(function(){var s=document.createElement('script');s.async=true;"
    "s.src='/static/tracking.js';document.head.appendChild(s);})();"
)


def _menu() -> str:
    columns = "".join(
        f'<li><a href="/">{escape(top)}</a><ul>'
        + "".join(f'<li><a href="/">{escape(item)}</a></li>' for item in items)
        + "</ul></li>"
        for top, items in _MENU.items()
    )
    return f'<nav class="mega" aria-label="Departments"><ul>{columns}</ul></nav>'


def _footer() -> str:
    columns = "".join(
        f"<div><h3>{escape(title)}</h3><ul>"
        + "".join(f'<li><a href="/">{escape(link)}</a></li>' for link in links)
        + "</ul></div>"
        for title, links in _FOOTER.items()
    )
    return (
        f"<footer>{columns}"
        '<form class="newsletter"><label>Get 10% off your first order: sign up for deals and '
        'new arrivals <input type="email" placeholder="Email address"></label>'
        "<button>Subscribe</button></form>"
        f"<p>(c) 2026 {STORE_NAME} Inc. All rights reserved. Prices and availability are subject "
        "to change. Free standard shipping on orders over $49 to the contiguous US.</p></footer>"
    )


def _cards(items: tuple[tuple[str, str], ...], rng: random.Random) -> str:
    cards = []
    for name, price in items:
        stars = f"{rng.randint(38, 49) / 10:.1f}"
        count = f"{rng.randint(40, 3200):,}"
        cards.append(
            f'<li class="card"><a href="/"><img src="/static/p/{rng.randint(1000, 9999)}.jpg" '
            f'alt="{escape(name)}"><span>{escape(name)}</span></a>'
            f'<span class="stars">{stars} out of 5 ({count})</span>'
            f"<span>{escape(price)}</span><button>Add to cart</button></li>"
        )
    return "".join(cards)


def _reviews(copy: _Copy, rng: random.Random) -> str:
    bars = "".join(
        f'<li>{stars} star <meter value="{share}" max="100"></meter> {share}%</li>'
        for stars, share in ((5, 71), (4, 17), (3, 6), (2, 3), (1, 3))
    )
    items = []
    for title, stars, body in copy.reviews:
        name = rng.choice(_NAMES)
        city = rng.choice(_CITIES)
        date = f"{rng.choice(_MONTHS)} {rng.randint(1, 28)}, 2026"
        helpful = rng.randint(0, 140)
        items.append(
            '<article class="review">'
            f'<p class="stars">{stars} out of 5 stars</p><h3>{escape(title)}</h3>'
            f"<p>Reviewed in {escape(city)} on {date} by {escape(name)}. Verified purchase</p>"
            f"<p>{escape(body)}</p><p>{helpful} people found this helpful. "
            '<button>Helpful</button> <a href="/">Report</a></p></article>'
        )
    return (
        '<section id="reviews"><h2>Customer reviews</h2>'
        f'<p class="stars">{copy.rating} out of 5</p><p>{copy.rating_count} global ratings</p>'
        f'<ul class="histogram">{bars}</ul>'
        f"<h3>Customers say</h3><p>{escape(copy.summary)}</p>"
        f'<h3>Top reviews from the United States</h3>{"".join(items)}'
        '<a href="/">See all reviews</a></section>'
    )


def _questions(copy: _Copy) -> str:
    pairs = "".join(
        f"<dt>Question: {escape(question)}</dt><dd>Answer: {escape(answer)}</dd>"
        for question, answer in copy.questions
    )
    return (
        '<section id="questions"><h2>Customer questions and answers</h2>'
        '<input type="search" placeholder="Have a question? Search for answers">'
        f'<dl class="qa">{pairs}</dl></section>'
    )


def _manufacturer(copy: _Copy) -> str:
    if not copy.manufacturer:
        return ""
    paragraphs = "".join(f"<p>{escape(text)}</p>" for text in copy.manufacturer)
    return f'<section id="manufacturer"><h2>From the manufacturer</h2>{paragraphs}</section>'


def _compare(copy: _Copy) -> str:
    if not copy.compare:
        return ""
    header, *rows = copy.compare
    head = "".join(f"<th>{escape(cell)}</th>" for cell in header)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return (
        '<section id="compare"><h2>Compare with similar items</h2>'
        f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></section>"
    )


def _policies() -> str:
    return (
        '<section id="policies"><h2>Delivery and returns</h2>'
        "<h3>Delivery</h3><p>Standard delivery takes 2-4 business days and is free on orders over "
        "$49; below that it costs $5.99. Next-day delivery is available in most areas for orders "
        "placed before 2 pm local time. Large items may be delivered by a two-person team; we "
        "will text you a one-hour window on the day.</p>"
        "<h3>Returns</h3><p>Changed your mind? Return most items within 30 days of delivery for a "
        "full refund. Items must be unused and in their original packaging. Start a return in "
        "your account, print the prepaid label and drop the parcel at any carrier location, or "
        "bring it to a Hearthside store. Refunds reach your original payment method within 5-7 "
        "business days of us receiving the item.</p>"
        "<h3>Warranty</h3><p>Electrical items come with the manufacturer's warranty. If an item "
        "develops a fault within the warranty period, contact us with your order number and we "
        "will arrange a repair or replacement.</p></section>"
    )


def _json_ld(product: Product, copy: _Copy) -> str:
    data = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": product.name,
        "brand": {"@type": "Brand", "name": copy.brand},
        "sku": dict(copy.specs).get("Item number", ""),
        "aggregateRating": {
            "@type": "AggregateRating",
            "ratingValue": copy.rating,
            "reviewCount": copy.rating_count.replace(",", ""),
        },
    }
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def build_realistic_frame(product: Product) -> tuple[str, str]:
    """The static page around the offer block, as (prefix, suffix)."""
    rng = random.Random(f"livetest-store-realistic:{product.slug}")  # noqa: S311 - filler, not security
    copy = _COPY.get(product.slug) or _COPY["aurora-kettle"]
    name = escape(product.name)
    blurb = escape(BLURBS.get(product.slug, ""))
    crumbs = " / ".join(f'<a href="/">{escape(part)}</a>' for part in ("Home", *copy.category))
    gallery = "".join(
        f'<li><img src="/static/{product.slug}-{index}.jpg" alt="{name} view {index}"></li>'
        for index in range(1, 7)
    )
    plan_name, plan_price = copy.plan
    bundle_name, bundle_price = copy.bundle
    bullets = "".join(f"<li>{escape(line)}</li>" for line in copy.bullets)
    specs = "".join(
        f"<tr><th>{escape(key)}</th><td>{escape(value)}</td></tr>" for key, value in copy.specs
    )
    box = "".join(f"<li>{escape(item)}</li>" for item in copy.box)
    description = "".join(f"<p>{escape(text)}</p>" for text in copy.description)

    prefix = (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{name} | {STORE_NAME}</title>\n"
        f'<meta name="description" content="{blurb}">\n'
        f"<style>{_STYLE}</style>\n<script>{_ANALYTICS}</script>\n"
        f"{_json_ld(product, copy)}\n</head>\n<body>\n"
        '<div class="promo">Free shipping on orders over $49. Members save an extra 5% with '
        'the Hearthside Card. <a href="/">Learn more</a></div>\n'
        f'<header><a class="logo" href="/">{STORE_NAME}</a>'
        '<form role="search"><input type="search" placeholder="Search kitchen, lighting and more">'
        '<button>Search</button></form><a href="/">Sign in</a> <a href="/">Orders</a> '
        '<a href="/">Cart (0)</a></header>\n'
        f"{_menu()}\n"
        f'<nav class="crumbs" aria-label="Breadcrumb">{crumbs}</nav>\n<main>\n'
        f'<ul class="gallery">{gallery}</ul>\n'
        f'<div class="buybox">\n<p><a href="/">Visit the {escape(copy.brand)} store</a></p>\n'
        f"<h1>{name}</h1>\n"
        f'<p class="stars">{copy.rating} out of 5 stars, {copy.rating_count} ratings | '
        "38 answered questions</p>\n"
        f'<p>List price: <span class="strike">{escape(copy.list_price)}</span></p>\n'
    )
    suffix = (
        "<p>Ships from and sold by Hearthside Goods. Free delivery in 2-4 business days, or "
        "next-day delivery for $7.99 when you order within 5 hrs 12 mins.</p>\n"
        "<p>Free 30-day returns. Price promise: if you find it cheaper at a major retailer, we "
        "will match it.</p>\n"
        "<label>Quantity <select><option>1</option><option>2</option><option>3</option></select>"
        "</label> <button>Add to cart</button> <button>Buy now</button>\n"
        f'<p><input type="checkbox"> Add a {escape(plan_name)} for {escape(plan_price)}</p>\n'
        '<p>Save 5% with the Hearthside Card. <a href="/">Apply now</a></p>\n</div>\n'
        f'<section id="about"><h2>About this item</h2><ul>{bullets}</ul></section>\n'
        f'<section id="bundle"><h2>Frequently bought together</h2><p>{escape(bundle_name)}</p>'
        f"<p>Total price: {escape(bundle_price)}</p><button>Add both to cart</button></section>\n"
        f'<section id="description"><h2>Product description</h2><p>{blurb}</p>{description}'
        "</section>\n"
        f"{_manufacturer(copy)}{_compare(copy)}\n"
        f'<section id="specs"><h2>Product information</h2><table>{specs}</table>'
        f"<h3>What is in the box</h3><ul>{box}</ul></section>\n"
        f"{_questions(copy)}\n{_reviews(copy, rng)}\n{_policies()}\n"
        '<section id="related"><h2>Customers who viewed this item also viewed</h2>'
        f'<ul class="carousel">{_cards(copy.related, rng)}</ul></section>\n'
        '<section id="recent"><h2>Your recently viewed items</h2>'
        f'<ul class="carousel">{_cards(copy.viewed, rng)}</ul></section>\n'
        f"</main>\n{_footer()}\n</body>\n</html>\n"
    )
    return prefix, suffix

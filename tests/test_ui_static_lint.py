# ruff: noqa: PLR2004, S105  # literal status codes/counts and fake scenario tokens are the point of these tests
"""Static checks over the console assets (UI_SPEC 7.2): structure, purity, budget, tokens."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "src" / "agentboard" / "ui" / "static"
JS_FILES = sorted(STATIC.rglob("*.js"))
LIB_FILES = sorted((STATIC / "lib").glob("*.js"))

BANNED = [
    "innerHTML",
    "outerHTML",
    "insertAdjacentHTML",
    "document.write",
    "writeln",
    "eval(",
    "new Function",
    "Function(",
    "createContextualFragment",
    "DOMParser",
    "parseFromString",
    "setHTMLUnsafe",
    "parseHTMLUnsafe",
    "srcdoc",
    "javascript:",
    "data:text",
    "import(",
    "Worker(",
    "window.open",
    "location.assign",
    "location.replace",
    "location.href",
    "localStorage",
    "indexedDB",
    "document.cookie",
    "debugger",
    "_blank",
    "cssText",
    "XMLHttpRequest",
    "sendBeacon",
    "WebSocket",
    "EventSource",
    "http://",
    "https://",
    "'POST'",
    '"POST"',
    "'PUT'",
    '"PUT"',
    "'PATCH'",
    '"PATCH"',
    "'DELETE'",
    '"DELETE"',
]
SVG_NS = "http://www.w3.org/2000/svg"
STRING_TIMER = re.compile(r"set(?:Timeout|Interval)\(\s*['\"`]")
STYLE_ACCESS = re.compile(r"\.style\b")
CONSOLE_CALL = re.compile(r"\bconsole\.(log|info|warn|error|debug|trace|dir|table)\b")
ON_ATTR = re.compile(r"setAttribute\(\s*['\"]on", re.IGNORECASE)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_js_files_found() -> None:
    assert len(JS_FILES) > 30
    assert (STATIC / "dom.js") in JS_FILES


@pytest.mark.parametrize("token", BANNED)
def test_banned_sinks(token: str) -> None:
    for path in JS_FILES:
        body = _text(path)
        if token == "http://":
            body = body.replace(SVG_NS, "") if path.name == "dom.js" else body
        assert token not in body, f"{token!r} found in {path.relative_to(STATIC)}"


def test_banned_patterns() -> None:
    for path in JS_FILES:
        body = _text(path)
        assert not STRING_TIMER.search(body), path
        assert not STYLE_ACCESS.search(body), path
        assert not ON_ATTR.search(body), path
        assert not CONSOLE_CALL.search(body), path


class _HtmlAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.problems: list[str] = []
        self.in_script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        names = {k for k, _ in attrs}
        for k, v in attrs:
            if k == "style" or k.startswith("on"):
                self.problems.append(f"{tag}[{k}]")
            if (
                k in ("href", "src")
                and v is not None
                and not (v.startswith("/ui/static/") or v == "#main")
            ):
                self.problems.append(f"{tag} {k}={v}")
        if tag == "script":
            self.in_script = True
            if "src" not in names or dict(attrs).get("type") != "module":
                self.problems.append("script must be <script type=module src=...>")
        if tag == "style":
            self.problems.append("<style>")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self.in_script = False

    def handle_data(self, data: str) -> None:
        if self.in_script and data.strip():
            self.problems.append("inline script text")


def test_html_no_inline() -> None:
    audit = _HtmlAudit()
    html = _text(STATIC / "index.html")
    audit.feed(html)
    assert audit.problems == []
    assert "javascript:" not in html


def test_css_no_external() -> None:
    css = _text(STATIC / "styles.css")
    for token in ("url(", "@import", "expression(", "http:", "https:", "@font-face"):
        assert token not in css, token


IMPORT_RE = re.compile(r"""^\s*(?:import|export)\b[^;]*?\bfrom\s+['"]([^'"]+)['"]""", re.MULTILINE)


def test_imports_relative() -> None:
    seen = 0
    for path in JS_FILES:
        for spec in IMPORT_RE.findall(_text(path)):
            seen += 1
            assert spec.startswith(("./", "../")), f"{path.name}: {spec}"
            assert spec.endswith(".js"), f"{path.name}: {spec}"
    assert seen > 30


_STRIP = re.compile(
    r"""//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`""", re.DOTALL
)


def _strip_strings_and_comments(body: str) -> str:
    """Purity applies to code, not to copy text or comments."""
    return _STRIP.sub("", body)


PURITY = re.compile(
    r"\b(window|document|navigator|location|localStorage|sessionStorage|setTimeout|setInterval)\b"
    r"|\bfetch\(|Date\.now|Math\.random"
)


@pytest.mark.parametrize("path", LIB_FILES, ids=lambda p: p.name)
def test_lib_purity(path: Path) -> None:
    body = _strip_strings_and_comments(_text(path))
    match = PURITY.search(body)
    assert match is None, f"{path.name}: {match and match.group(0)}"
    for spec in IMPORT_RE.findall(body):
        assert re.fullmatch(r"\./[a-z]+\.js", spec), f"{path.name}: {spec}"


def test_only_allowed_suffixes() -> None:
    for path in STATIC.rglob("*"):
        if path.is_file():
            assert (
                path.suffix in {".html", ".js", ".css", ".svg"} or path.name == "package.json"
            ), path


def test_size_budget() -> None:
    files = [p for p in STATIC.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    # The spec says 160 KB; the MVP has no build/minify step. Measured 242,911 bytes after T-140
    # (README "Console bundle size", register D9): raising this budget is a deliberate decision.
    assert total <= 240 * 1024, f"total {total}"
    for p in files:
        assert p.stat().st_size <= 40 * 1024, p


GOAL_STATUSES = [
    "met",
    "unverified",
    "not_met",
    "out_of_stock",
    "disputed",
    "currency_mismatch",
    "stale",
    "no_status",
    "watch_only",
    "not_a_member",
    "unknown",
    "legacy_true",
    "legacy_false",
    "legacy_null",
]
HEALTH_STATES = ["none", "turned_off", "failing", "retrying", "recovered", "healthy", "delivering"]
ERROR_KINDS = [
    "auth",
    "not_a_member",
    "forbidden",
    "not_found",
    "rate_limited",
    "host",
    "cursor",
    "validation",
    "unexpected",
    "server",
    "offline",
    "network",
    "timeout",
    "parse",
]


def _section(body: str, name: str) -> str:
    start = body.index(f"  {name}: {{")
    end = body.index("\n  },\n", start)
    return body[start:end]


@pytest.mark.parametrize(
    ("section", "keys"),
    [("goal", GOAL_STATUSES), ("health", HEALTH_STATES), ("errors", ERROR_KINDS)],
)
def test_strings_complete(section: str, keys: list[str]) -> None:
    body = _section(_text(STATIC / "lib" / "strings.js"), section)
    for key in keys:
        assert re.search(rf"^\s+{key}: \{{", body, re.MULTILINE), f"{section}.{key}"


class TestHistoryTableLayout:
    """Layout contract for the wide history table (promo codes never wrap mid-token; the
    low-priority columns drop out by container width instead of clipping)."""

    css = (STATIC / "styles.css").read_text(encoding="utf-8")

    def test_code_like_cells_never_wrap_mid_token(self) -> None:
        rule = re.search(r"table\.data \.code-cell \.ut \{([^}]*)\}", self.css)
        assert rule is not None
        assert "white-space: nowrap" in rule.group(1)
        assert "text-overflow: ellipsis" in rule.group(1)
        assert "overflow-wrap: normal" in rule.group(1)
        assert "table.data .code-cell { white-space: nowrap; }" in self.css

    def test_column_priority_uses_container_queries_and_keeps_details_pinned(self) -> None:
        for column in ("c-by", "c-flags", "c-stock"):
            assert re.search(
                rf"@container hist \(max-width: \d+rem\) \{{[^}}]*\.{column}", self.css
            )
        assert ".table-scroll--hist { container-type: inline-size;" in self.css
        assert re.search(r"\.c-details \{[^}]*position: sticky; right: 0", self.css)

    def test_history_columns_carry_the_priority_classes(self) -> None:
        queue_js = (STATIC / "views" / "queue.js").read_text(encoding="utf-8")
        for cls in ("c-by", "c-flags", "c-stock", "c-promo", "c-details", "code-cell"):
            assert cls in queue_js
        assert "tableClass: 'hist'" in queue_js


class TestDeliveriesTableLayout:
    """The sidebar webhook-deliveries table is built for the narrowest panel first: three columns
    always (Created, State, Details), the rest added by container width, low-priority fields only
    in the row's Details; it never scrolls sideways at the widths the console supports."""

    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    queue_js = (STATIC / "views" / "queue.js").read_text(encoding="utf-8")

    def test_optional_columns_are_hidden_by_default_and_added_by_container_width(self) -> None:
        assert (
            ".table-scroll--hooks { container-type: inline-size; container-name: hooks; }"
            in self.css
        )
        base = re.search(r"table\.data--hooks \.c-event[^{]*\{ display: none; \}", self.css)
        assert base is not None
        for column in ("c-attempts", "c-event", "c-response", "c-next"):
            assert column in base.group(0)
            assert re.search(
                rf"@container hooks \(min-width: \d+rem\) \{{[^}}]*\.{column}"
                rf"[^}}]*display: table-cell",
                self.css,
            ), column

    def test_details_stays_pinned_and_a_phone_gets_a_tighter_layout(self) -> None:
        assert "table.data--hooks .c-details" in self.css
        assert re.search(
            r"@container hooks \(max-width: \d+rem\) \{[^}]*\.dt-date \{ display: none", self.css
        )

    def test_columns_carry_the_classes_and_details_hold_the_dropped_fields(self) -> None:
        assert "tableClass: 'hooks'" in self.queue_js
        for cls in ("c-created", "c-event", "c-attempts", "c-response", "c-next", "c-details"):
            assert cls in self.queue_js
        assert "export function deliveryDetails" in self.queue_js
        for label in ("colError", "colLastAttempt", "colResponse"):
            assert (
                f"S.queue.{label}"
                in self.queue_js.split("export function deliveryDetails")[1][:900]
            )


class _SlotAudit(HTMLParser):
    """Records which landmark element each slot `id` sits in (a11y A-1)."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.inside_main: dict[str, bool] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        element_id = dict(attrs).get("id")
        if element_id:
            self.inside_main[element_id] = "main" in self.stack
        if tag not in {"meta", "link", "br", "img", "input", "hr"}:
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                pass


class TestLandmarks:
    """The agent-text notice and the freshness bar are inside the `main` landmark, so a screen
    reader user who jumps between landmarks does not skip them (gate-g2 A-1)."""

    def test_notice_and_freshness_slots_are_inside_main(self) -> None:
        audit = _SlotAudit()
        audit.feed(_text(STATIC / "index.html"))
        assert audit.inside_main["notice-slot"] is True
        assert audit.inside_main["freshness-slot"] is True
        assert audit.inside_main["view"] is True
        assert audit.inside_main["main"] is False  # main itself is the landmark
        assert audit.inside_main["site-header"] is False
        assert audit.inside_main["live"] is False

    def test_the_app_mounts_views_into_the_view_container_not_the_landmark(self) -> None:
        app_js = _text(STATIC / "app.js")
        assert "const main = $('view');" in app_js  # views (and `replace(main)`) use #view
        assert "mainLandmark.focus()" in app_js  # skip link and heading fallback focus <main>


class TestFactsLayout:
    """T-140: the Details/facts list (`dl.facts`) must never collapse its value column or spill
    out of its card. A bare `max-content` label column, sized by the longest label ("Source address
    (text only, not a link) (written by an agent)"), once left the values 0 px wide, one character
    per line."""

    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    facts_js = (STATIC / "components" / "facts.js").read_text(encoding="utf-8")

    def test_label_column_is_capped_and_chosen_by_the_host_width(self) -> None:
        # no viewport media query or uncapped max-content column for dl.facts
        assert not re.search(r"@media[^{]*\{[^}]*dl\.facts", self.css)
        for rule in re.findall(r"[^}]*dl\.facts \{[^}]*\}", self.css):
            assert "max-content" not in rule, rule
        assert re.search(
            r"@container facts \(min-width: \d+rem\) \{ dl\.facts \{ "
            r"grid-template-columns: fit-content\(\d+rem\) minmax\(0, 1fr\);",
            self.css,
        )
        base = re.search(r"\ndl\.facts \{([^}]*)\}", self.css)
        assert base is not None
        assert "grid-template-columns: minmax(0, 1fr)" in base.group(1)
        assert "min-width: 0" in base.group(1)

    def test_host_is_a_size_container_and_labels_and_values_wrap(self) -> None:
        host = re.search(r"\.facts-host \{([^}]*)\}", self.css)
        assert host is not None
        for decl in ("container-type: inline-size", "container-name: facts", "min-width: 0"):
            assert decl in host.group(1)
        for sel in ("dt", "dd"):
            rule = re.search(rf"dl\.facts {sel} \{{([^}}]*)\}}", self.css)
            assert rule is not None
            assert "overflow-wrap: anywhere" in rule.group(1), sel
            assert "min-width: 0" in rule.group(1), sel

    def test_table_detail_rows_fit_the_visible_scroll_region(self) -> None:
        rule = re.search(
            r"table\.data--hist \.detail-row \.facts-host, "
            r"table\.data--hooks \.detail-row \.facts-host \{([^}]*)\}",
            self.css,
        )
        assert rule is not None
        assert "position: sticky" in rule.group(1)
        assert "100cqw" in rule.group(1)

    def test_facts_component_wraps_the_list_in_the_host(self) -> None:
        assert "h('dl', { class: 'facts' })" in self.facts_js
        assert "h('div', { class: 'facts-host' }, dl)" in self.facts_js

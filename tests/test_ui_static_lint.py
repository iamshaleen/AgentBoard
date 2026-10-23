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
    "'PUT'",
    '"PUT"',
    "'PATCH'",
    '"PATCH"',
    "'DELETE'",
    '"DELETE"',
]
# POST only in api.js, the eleven account routes (UI_SPEC 10.1, 10.10, 10.12)
POST_TOKENS = ["'POST'", '"POST"']
ACCOUNT_POSTS = {
    "/v1/auth/signup",
    "/v1/auth/login",
    "/v1/auth/logout",
    "/v1/account/key",
    "/v1/account/key/reveal",
    "/v1/account/password",
    "/v1/auth/verify-email",
    "/v1/auth/password-reset",
    "/v1/auth/password-reset/confirm",
    "/v1/account/email/resend-verification",
    "/v1/auth/email-token/inspect",
}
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


@pytest.mark.parametrize("token", POST_TOKENS)
def test_post_method_only_in_api_js(token: str) -> None:
    for path in JS_FILES:
        if path != STATIC / "api.js":
            assert token not in _text(path), f"{token!r} found in {path.relative_to(STATIC)}"


METHOD_RE = re.compile(r"""\bmethod\s*[:=]|\bmethod\s*,""")
POST_CALL_RE = re.compile(r"""\bpost\(\s*['"](/v1/[^'"]*)['"]""")
LITERAL_PATH_RE = re.compile(r"""['"`](/v1/(?:auth|account)[^'"`]*)['"`]""")


def test_only_account_mutations() -> None:
    """UI_SPEC 10.1, 10.10: non-GET requests exist only in api.js, for the eleven account paths."""
    for path in JS_FILES:
        if path.name == "api.js":
            continue
        body = _text(path)
        assert not METHOD_RE.search(body), f"{path.relative_to(STATIC)} sets a request method"
        assert "fetch(" not in body, f"{path.relative_to(STATIC)} calls fetch"
    api = _text(STATIC / "api.js")
    declared = re.search(r"const POST_PATHS = new Set\(\[(.*?)\]\)", api, re.DOTALL)
    emails = re.search(r"const EMAIL_POSTS = new Set\(\[(.*?)\]\)", api, re.DOTALL)
    assert declared is not None
    assert (
        emails is not None
    )  # the five email paths: allowed only while FEATURES.email is on (T-192)
    base = set(re.findall(r"'([^']+)'", declared.group(1)))
    assert base | set(re.findall(r"'([^']+)'", emails.group(1))) == ACCOUNT_POSTS
    assert len(base) == 6
    assert set(POST_CALL_RE.findall(api)) <= ACCOUNT_POSTS
    # every account path literal anywhere in the console is one of the ten or the GET /v1/account
    for path in JS_FILES:
        for literal in LITERAL_PATH_RE.findall(_text(path)):
            assert literal in ACCOUNT_POSTS | {"/v1/account"}, f"{path.name}: {literal}"
    # the only request methods in api.js are GET and the guarded POST
    assert set(re.findall(r"method:\s*'([A-Z]+)'", api)) <= {"GET", "POST"}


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
                and not (v.startswith("/static/") or v == "#main")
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


@pytest.mark.parametrize("path", sorted(STATIC.rglob("*.css")), ids=lambda p: p.name)
def test_css_no_external(path: Path) -> None:
    css = _text(path)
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


# Raised for the account and consensus views (UI_SPEC 10.9, T-148); see docs/UI.md.
# was 325 KB until the email views (UI_SPEC 10.10, T-182) took 21.5 KB
BUNDLE_BUDGET = 420 * 1024  # T241 approved eight-screen ceiling; still 40 KiB per file


def test_size_budget() -> None:
    files = [p for p in STATIC.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    # The spec says 160 KB; the MVP has no build/minify step. Measured 242,911 bytes after T-140
    # (README "Console bundle size", register D9): raising this budget is a deliberate decision.
    assert total <= BUNDLE_BUDGET, f"total {total}"
    for p in files:
        assert p.stat().st_size <= 40 * 1024, p


GOAL_STATUSES = [
    "met",
    "rejected",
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


ACCOUNT_COPY_KEYS = {
    "consensus": [
        "pendingNow",
        "pendingNext",
        "pendingClosed",
        "corroborated",
        "rejected",
        "expired",
        "agreed",
        "disagreed",
        "checking",
        "missed",
        "waiting",
        "howBody",
        "lineQuorum",
        "lineAttestation",
        "lineInheritance",
        "lineRootDisputed",
        "lineRejected",
        "lineExpired",
        "lineNone",
        "verifying",
    ],
    "acct": [
        "invalidCredentials",
        "loginRate",
        "emailTaken",
        "signupDisabled",
        "signupRate",
        "tooShort",
        "tooLong",
        "equalsEmail",
        "mismatch",
        "wrongPassword",
        "revealRate",
        "reentryRate",
        "rotationRate",
        "otherRate",
        "notViewable",
        "needSession",
        "passwordChanged",
        "rotateToo",
        "currentWrong",
        "signedOutEverywhere",
        "sessionEnded",
    ],
}


@pytest.mark.parametrize("section", sorted(ACCOUNT_COPY_KEYS))
def test_account_and_consensus_copy_complete(section: str) -> None:
    """UI_SPEC 10.8: every copy line of section 10 exists (merged into `S` by strings.js)."""
    strings = _text(STATIC / "lib" / "strings.js")
    assert "...ACCOUNT_COPY" in strings
    body = _section(_text(STATIC / "lib" / "accountcopy.js"), section)
    for key in ACCOUNT_COPY_KEYS[section]:
        assert re.search(rf"^\s+{key}:", body, re.MULTILINE), f"{section}.{key}"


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


class TestThemeTokens:
    """T-212: both dark blocks are identical and define every new token; shadows stay list-safe."""

    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    NEW = (
        "--primary",
        "--on-primary",
        "--primary-hover",
        "--topbar",
        "--guide",
        "--track",
        "--thumb",
        "--shadow-1",
        "--shadow-pill",
    )

    @staticmethod
    def _decls(block: str) -> dict[str, str]:
        return dict(re.findall(r"(--[\w-]+):\s*([^;]+);", block))

    def test_dark_blocks_match_and_cover_new_tokens(self) -> None:
        light = re.search(r"^:root \{(.*?)^\}", self.css, re.MULTILINE | re.DOTALL)
        media = re.search(r':root:not\(\[data-theme="light"\]\) \{(.*?)\}', self.css, re.DOTALL)
        attr = re.search(r':root\[data-theme="dark"\] \{(.*?)\}', self.css, re.DOTALL)
        assert light and media and attr
        lt, md, at = (self._decls(m.group(1)) for m in (light, media, attr))
        assert md == at
        assert set(md) <= set(lt)
        for name in self.NEW:
            assert name in lt and name in md, name

    def test_shadow_tokens_are_never_none(self) -> None:
        assert not re.search(r"--shadow-[\w-]+:\s*none", self.css)

    def test_top_bar_guides_and_segmented(self) -> None:
        assert re.search(r"body::before \{[^}]*var\(--topbar\)", self.css)
        assert re.search(r"@media \(min-width: 80rem\) \{[^@]*main::after", self.css)
        assert self.css.count("@media (forced-colors: active)") == 1
        assert "main::before" in self.css.split("@media (forced-colors: active)")[1]
        assert ".segmented .radio:has(input:checked)" in self.css
        me_js = (STATIC / "views" / "me.js").read_text(encoding="utf-8")
        assert "h('div', { class: 'segmented' }, radios)" in me_js

    def test_eyebrow_rule_follows_legend_and_thead(self) -> None:
        eyebrow = self.css.index(".eyebrow, legend, .toc > p")
        assert self.css.index("\nlegend {") < eyebrow
        assert self.css.index("table.data thead th {") < eyebrow

    def test_t243_dark_surfaces_success_and_neutral_have_no_color_cast(self) -> None:
        block = re.search(r':root\[data-theme="dark"\] \{(.*?)\}', self.css, re.DOTALL)
        assert block
        dark = self._decls(block.group(1))
        for name in (
            "bg",
            "surface",
            "surface-2",
            "border",
            "border-strong",
            "text",
            "text-muted",
            "primary",
            "on-primary",
            "primary-hover",
            "guide",
            "track",
            "thumb",
            "ok-fg",
            "ok-bg",
            "neutral-fg",
            "neutral-bg",
            "spark",
            "skeleton",
        ):
            value = dark["--" + name]
            channels = [int(value[i : i + 2], 16) for i in (1, 3, 5)]
            assert channels[0] == channels[1] == channels[2], (name, value)
        for name in ("accent", "focus", "topbar", "warn-fg", "bad-fg", "info-fg", "ctl-fg"):
            value = dark["--" + name]
            red, green, blue = (int(value[i : i + 2], 16) for i in (1, 3, 5))
            assert red > green > blue, (name, value)

    @staticmethod
    def _contrast(foreground: str, background: str) -> float:
        def luminance(color: str) -> float:
            rgb = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
            linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
            return sum(
                c * weight for c, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True)
            )

        high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    def test_t243_dark_text_controls_focus_and_semantic_pairs_have_contrast(self) -> None:
        block = re.search(r':root\[data-theme="dark"\] \{(.*?)\}', self.css, re.DOTALL)
        assert block
        dark = self._decls(block.group(1))
        pairs = [
            (fg, bg, 4.5)
            for fg in ("text", "text-muted", "accent")
            for bg in ("bg", "surface", "surface-2")
        ]
        pairs += [
            (tone + "-fg", tone + "-bg", 4.5)
            for tone in ("ok", "warn", "bad", "info", "neutral", "ctl")
        ]
        pairs += [
            ("on-primary", "primary", 4.5),
            ("on-primary", "primary-hover", 4.5),
            ("on-accent", "accent", 4.5),
        ]
        pairs += [
            (fg, bg, 3)
            for fg in ("border", "focus", "spark")
            for bg in ("bg", "surface", "surface-2")
        ]
        # Regression R3 (/qa 2026-10-22): normal and selected controls consume text/thumb.
        pairs += [("text", "thumb", 4.5), ("thumb", "track", 3)]
        for fg, bg, minimum in pairs:
            ratio = self._contrast(dark["--" + fg], dark["--" + bg])
            assert ratio >= minimum, (fg, bg, ratio)

    def test_t243_light_palette_preserved_and_system_dark_excludes_explicit_light(self) -> None:
        block = re.search(r"^:root \{(.*?)^\}", self.css, re.MULTILINE | re.DOTALL)
        assert block
        light = self._decls(block.group(1))
        expected = {
            "bg": "#eceee9",
            "surface": "#f8f9f6",
            "surface-2": "#eceee9",
            "border": "#727a70",
            "border-strong": "#61695f",
            "text": "#11151b",
            "text-muted": "#5b6470",
            "accent": "#b32b08",
            "on-accent": "#f8f9f6",
            "focus": "#b32b08",
            "primary": "#11151b",
            "on-primary": "#f8f9f6",
            "primary-hover": "#454d42",
            "topbar": "#ff4f1f",
            "guide": "#727a70",
            "track": "#eceee9",
            "thumb": "#f8f9f6",
            "ok-fg": "#176b45",
            "ok-bg": "#e3f3ec",
            "warn-fg": "#8a4600",
            "warn-bg": "#fcefd9",
            "bad-fg": "#b0271c",
            "bad-bg": "#fbe8e5",
            "info-fg": "#b32b08",
            "info-bg": "#fbe6da",
            "neutral-fg": "#5b6470",
            "neutral-bg": "#eceee9",
            "spark": "#5b6470",
            "skeleton": "#e1e5db",
            "ctl-fg": "#8a4600",
            "ctl-bg": "#fcefd9",
        }
        assert {"--" + key: value for key, value in expected.items()} == {
            "--" + key: light["--" + key] for key in expected
        }
        system = re.search(
            r'@media \(prefers-color-scheme: dark\) \{\s*:root:not\(\[data-theme="light"\]\)',
            self.css,
        )
        assert system

    @pytest.mark.parametrize(
        "selector",
        [".btn", ".segmented .radio:has(input:checked)", '.tab[aria-selected="true"]'],
        ids=["normal-button", "selected-membership-filter", "selected-auth-tab"],
    )
    def test_t243_actual_dark_control_text_background_pairs(self, selector: str) -> None:
        """R3: test consumed normal-text pairs, not just page surface tokens."""
        block = re.search(r':root\[data-theme="dark"\] \{(.*?)\}', self.css, re.DOTALL)
        assert block
        dark = self._decls(block.group(1))
        rule = re.search(re.escape(selector) + r" \{([^}]+)\}", self.css)
        assert rule
        foreground = re.search(r"(?:^|;)\s*color: var\((--[\w-]+)\)", rule.group(1))
        background = re.search(r"(?:^|;)\s*background: var\((--[\w-]+)\)", rule.group(1))
        assert foreground and background
        fg, bg = foreground.group(1), background.group(1)
        assert (fg, bg) == ("--text", "--thumb")
        ratio = self._contrast(dark[fg], dark[bg])
        assert ratio >= 4.5, (selector, fg, bg, ratio)

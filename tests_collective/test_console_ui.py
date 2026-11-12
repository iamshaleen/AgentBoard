"""Console stylesheet asset: serving headers, 404 non-disclosure and stylesheet content rules."""

# ruff: noqa: PLR2004 (counts of repeated attributes in markup assertions)
from __future__ import annotations

import re
from html import escape
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from agents_collective.api.console_ui import (
    STYLESHEET_HREF,
    STYLESHEET_NAME,
    badge,
    crumbs,
    document,
    legend,
    mono,
    peer_block,
    peer_inline,
    privacy_href,
    privacy_links,
    row_item,
    row_link,
    sheet,
    sheet_trigger,
    with_styles,
    ws_nav,
)
from tests_collective.test_app_edge import Factory, _client, _migrated_app

_OK = 200
_NOT_FOUND = 404
_METHOD_NOT_ALLOWED = 405
_CSS = files("agents_collective").joinpath("console_static/console.css").read_bytes()


async def _get(collective_settings: Factory, tmp_path: Path, url: str) -> httpx.Response:
    app = await _migrated_app(collective_settings, tmp_path)
    async with _client(app) as client:
        return await client.get(url)


async def test_stylesheet_is_served_immutably_with_strict_headers(
    collective_settings: Factory, tmp_path: Path
) -> None:
    response = await _get(collective_settings, tmp_path, STYLESHEET_HREF)
    assert response.status_code == _OK
    assert response.content == _CSS
    assert response.headers["content-type"] == "text/css; charset=utf-8"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    assert response.headers["content-security-policy"] == (
        "default-src 'none'; frame-ancestors 'none'"
    )


@pytest.mark.parametrize(
    "name",
    [
        "nope.css",
        "console.css",
        "%2e%2e",
        STYLESHEET_NAME.upper(),
        STYLESHEET_NAME + ".",
        "..%2f" + STYLESHEET_NAME,
    ],
)
async def test_unknown_asset_names_get_the_generic_404(
    collective_settings: Factory, tmp_path: Path, name: str
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    async with _client(app) as client:
        unmatched = await client.get("/console/_nope")
        response = await client.get("/console/_assets/" + name)
    assert unmatched.status_code == _NOT_FOUND
    assert response.status_code == _NOT_FOUND
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"] == unmatched.json()["error"]["message"]
    assert name not in response.text
    assert response.headers["cache-control"] == "no-store"


async def test_stylesheet_url_rejects_other_methods(
    collective_settings: Factory, tmp_path: Path
) -> None:
    app = await _migrated_app(collective_settings, tmp_path)
    async with _client(app) as client:
        response = await client.post(STYLESHEET_HREF)
    assert response.status_code == _METHOD_NOT_ALLOWED


def test_stylesheet_has_no_external_or_dangerous_constructs() -> None:
    css = _CSS.decode("utf-8")
    for forbidden in ("url(", "@import", "@font-face", "expression(", "http:", "https:"):
        assert forbidden not in css
    # The restore script (`main.hidden`) and `<section data-result hidden>` depend on this rule.
    assert "[hidden] { display: none !important; }" in css


def test_stylesheet_name_is_fingerprinted() -> None:
    assert re.fullmatch(r"console\.[0-9a-f]{16}\.css", STYLESHEET_NAME)
    assert STYLESHEET_HREF == "/console/_assets/" + STYLESHEET_NAME


def test_stylesheet_uses_only_the_current_timeline_class() -> None:
    assert b".timeline" in _CSS and b".audit-timeline" not in _CSS


def test_stylesheet_names_none_of_the_dropped_font_families() -> None:
    css = _CSS.decode("utf-8")
    for family in ("Bricolage Grotesque", "Source Sans 3", "JetBrains Mono"):
        assert family not in css


# ---------------------------------------------------------------------------------------------
# Phase 2: shell, helpers and the escaping contract
# ---------------------------------------------------------------------------------------------

_PEER = "<script>x</script>&'\""
_PEER_ESCAPED = "&lt;script&gt;x&lt;/script&gt;&amp;"


def class_tokens(markup: str) -> set[str]:
    """Every class token emitted in `markup` (single- or double-quoted attributes)."""
    tokens: set[str] = set()
    for match in re.finditer(r"""\bclass=(?:'([^']*)'|"([^"]*)")""", markup):
        tokens.update((match.group(1) or match.group(2) or "").split())
    return tokens


def assert_classes_in_stylesheet(markup: str) -> None:
    """Hard rule 10: every emitted class has a `.token` selector in console.css."""
    css = _CSS.decode("utf-8")
    missing = {
        token
        for token in class_tokens(markup)
        if not re.search(r"\." + re.escape(token) + r"(?![\w-])", css)
    }
    assert not missing, f"classes without CSS: {sorted(missing)}"


def test_peer_helpers_escape_every_special_character() -> None:
    inline = peer_inline(_PEER)
    assert _PEER_ESCAPED in inline and "<script>" not in inline
    assert "&#x27;" in inline and "&quot;" in inline
    assert badge(_PEER, "ok").count(_PEER_ESCAPED) == 1 and "<script>" not in badge(_PEER)
    block = peer_block(_PEER, _PEER, meta=(_PEER,), removed=_PEER)
    assert block.count(_PEER_ESCAPED) == 4 and "<script>" not in block
    assert mono(_PEER) == f"<span class='mono'>{escape(_PEER)}</span>"
    assert "badge--" not in badge("Owner") and "badge--accent" in badge("Owner", "accent")


def test_peer_block_four_cases() -> None:
    assert peer_block("Label", None) == ""
    assert peer_block("Label", "t") == (
        "<figure class='peer'><figcaption><strong>Label</strong></figcaption><pre>t</pre></figure>"
    )
    assert peer_block("Label", None, removed="Gone.") == (
        "<figure class='peer'><figcaption><strong>Label</strong></figcaption>"
        "<p class='removed'>Gone.</p></figure>"
    )
    both = peer_block("Label", "t", meta=("a", "b"), removed="Gone.")
    assert both == (
        "<figure class='peer'><figcaption><strong>Label</strong><span>a</span><span>b</span>"
        "</figcaption><pre>t</pre><p class='removed'>Gone.</p></figure>"
    )
    assert peer_block("Label", "").endswith("<pre></pre></figure>")


def test_html_arguments_are_inserted_once_without_double_escaping() -> None:
    name = peer_inline(_PEER)
    crumb = crumbs(("/console/workspaces", "Workspaces"), (None, name))
    assert crumb.count(_PEER_ESCAPED) == 1 and "<script>" not in crumb
    assert "&amp;lt;" not in crumb
    assert "<span aria-current='page'>" in crumb and "<span aria-hidden='true'>/</span>" in crumb
    assert "<ol" not in crumb
    popup = sheet("del-ws", name, "<p>Body</p>", "<form></form>", "Keep")
    assert popup.count(_PEER_ESCAPED) == 1 and "<script>" not in popup
    assert "&amp;lt;" not in popup
    quote = crumbs(("/x'y", "Label"), (None, "Here"))
    assert "href='/x&#x27;y'" in quote


def test_sheet_ids_match_the_trigger_and_are_escaped() -> None:
    sid = "del-agent-0b6f4f0e-6a55-4a0f-9d0c-5f1b7a2c9e41"
    popup = sheet(
        sid, "Delete?", "", "<form method='post' action='/x'><button>Go</button></form>", "Keep it"
    )
    trigger = sheet_trigger(sid, "Delete")
    assert f"id='{sid}' popover role='group' aria-labelledby='{sid}-h'" in popup
    assert f"<h2 id='{sid}-h'>" in popup
    assert f"popovertarget='{sid}'" in trigger
    assert f"popovertarget='{sid}' popovertargetaction='hide'" in popup
    # The Keep button sits after the form, so the form keeps its single submit button.
    assert popup.index("</form>") < popup.index("popovertargetaction='hide'")
    assert popup.index("<button>Go</button>") < popup.index("</form>")
    odd = sheet("a'b", "H", "", "", "K")
    assert "a'b" not in odd and odd.count("a&#x27;b") == 4
    assert "a'b" not in sheet_trigger("a'b", "L")


def test_with_styles_adds_style_src_once() -> None:
    assert with_styles("default-src 'none'") == "default-src 'none'; style-src 'self'"
    with pytest.raises(ValueError, match="style-src"):
        with_styles(with_styles("default-src 'none'"))


@pytest.mark.parametrize("env", ["dev", "prod"])
@pytest.mark.parametrize("export", [False, True])
@pytest.mark.parametrize("erasure", [False, True])
def test_privacy_links_mirror_the_service_gates(env: str, export: bool, erasure: bool) -> None:
    settings = SimpleNamespace(
        env=env, personal_export_enabled=export, erasure_acceptance_enabled=erasure
    )
    assert privacy_links(settings) == (export and env == "dev", erasure and env == "dev")
    expected = None
    if env == "dev" and export:
        expected = "/console/privacy"
    elif env == "dev" and erasure:
        expected = "/console/privacy/erasure"
    assert privacy_href(settings) == expected


def test_document_shell_structure() -> None:
    page = document(title="Tasks", body="<h1>Hi</h1>", nav="workspaces")
    assert page.startswith("<!doctype html><html lang='en'>")
    assert page.count("<main") == 1 and "<title>Tasks · Agents Collective</title>" in page
    assert f"<link rel='stylesheet' href='{STYLESHEET_HREF}'>" in page
    assert "<meta name='robots' content='noindex'>" in page
    assert "<body class='has-tabbar'>" in page and "page--narrow" not in page
    assert "<a class='skip' href='#main'>Skip to content</a>" in page
    assert "<main id='main' class='page'><h1>Hi</h1></main>" in page
    assert page.count("aria-current='page'") == 2  # top bar and tab bar, same current item
    assert "Privacy" not in page and "logout" not in page and "Sign out" not in page
    for forbidden in ("style=", "<style", "http://", "https://", "<ol", "<input"):
        assert forbidden not in page
    assert "<script>" not in page
    assert re.search(r"<script src='/console/_assets/theme\.[a-f0-9]{16}\.js'>", page)
    assert "<label class='theme' hidden>Theme <select data-theme-picker>" in page
    assert "<option value='system'>System</option>" in page
    assert re.findall(r"<li class='nav-item'><a href='([^']+)'", page) == [
        "/console/workspaces",
        "/console/agents",
        "/console/keys",
    ]


def test_document_variants() -> None:
    bare = document(title="Join workspace", body="x", nav=None, narrow=True, scripts=("/a.js",))
    assert "<body>" in bare and "has-tabbar" not in bare and "class='chrome'" not in bare
    assert "tabbar" not in bare
    assert "<main id='main' class='page page--narrow'>x</main>" in bare
    assert "<script src='/a.js' defer></script></body></html>" in bare
    assert "page--narrow" not in document(title="T", body="", nav="keys")
    with_privacy = document(
        title="T", body="", nav="privacy", show_privacy="/console/privacy/erasure"
    )
    assert with_privacy.count("href='/console/privacy/erasure' aria-current='page'") == 2
    assert "Privacy" in with_privacy
    assert document(title="a<b", body="").count("a&lt;b") == 1


def test_ws_nav_and_rows() -> None:
    nav = ws_nav("w'1", "tasks")
    assert nav.count("w&#x27;1") == 5 and "<ol" not in nav
    assert "/invites" not in nav
    assert "/invites' aria-current='page'>Invitations" in ws_nav(
        "w'1", "invites", show_invites=True
    )
    assert nav.count("aria-current='page'") == 1 and ">Deleted task history</a>" in nav
    assert row_link("/x", "M", "E") == (
        "<li class='row-item'><a class='row' href='/x'><div class='main'>M</div>"
        "<div class='end'>E</div></a></li>"
    )
    assert (
        row_item("M")
        == "<li class='row-item'><div class='row'><div class='main'>M</div></div></li>"
    )
    assert "<ol" not in legend() and "task." not in legend()


def test_every_helper_class_has_a_stylesheet_rule() -> None:
    markup = "".join(
        [
            document(
                title="T",
                body="",
                nav="privacy",
                show_privacy="/console/privacy",
                narrow=True,
            ),
            peer_inline("a"),
            peer_block("L", "t", meta=("m",), removed="r"),
            mono("m"),
            badge("b", "accent"),
            legend(),
            crumbs(("/a", "A"), (None, "B")),
            ws_nav("w", "overview"),
            sheet("s", "H", "", "", "K"),
            sheet_trigger("s", "L"),
            row_link("/a", "m", "e"),
            row_item("m"),
        ]
    )
    assert class_tokens(markup)
    assert_classes_in_stylesheet(markup)
    for tone in ("ok", "warn", "danger", "accent", "outline"):
        assert_classes_in_stylesheet(badge("x", tone))


# ---------------------------------------------------------------------------------------------
# Phase 4: lifecycle strip, form button classes and the delete form's presentation classes
# ---------------------------------------------------------------------------------------------


def _current_step(strip: str) -> str:
    found = re.search(
        r"aria-current='step'><span><span class='vh'>Current step: </span>([^<]+)", strip
    )
    assert found is not None
    return found.group(1)


@pytest.mark.parametrize(
    ("state", "current", "done"),
    [
        ("open", "Open", []),
        ("claimed", "Claimed", ["Open"]),
        ("submitted", "Submitted", ["Open", "Claimed"]),
        ("changes_requested", "Changes requested", ["Open"]),
        ("accepted", "Accepted", ["Open", "Claimed", "Submitted"]),
        ("rejected", "Rejected", ["Open", "Claimed", "Submitted"]),
    ],
)
def test_lifecycle_strip_marks_the_current_step(state: str, current: str, done: list[str]) -> None:
    from agents_collective.api.console_tasks import _lifecycle

    strip = _lifecycle(state)
    assert strip.startswith("<ol class='life' aria-label='Task lifecycle'>")
    assert _current_step(strip) == current
    assert re.findall(r"<li class='done'><span>([^<]+)", strip) == done
    assert strip.count("<li") == 4 and "life--ended" not in strip
    assert_classes_in_stylesheet(strip)


def test_lifecycle_strip_for_a_cancelled_task_has_one_ended_item() -> None:
    from agents_collective.api.console_tasks import _lifecycle

    strip = _lifecycle("cancelled")
    assert strip.startswith("<ol class='life life--ended'") and strip.count("<li") == 1
    assert _current_step(strip) == "Cancelled"
    assert_classes_in_stylesheet(strip)


def test_form_helper_button_class_is_opt_in_and_escaped() -> None:
    from agents_collective.api.console_agents import _form

    plain = _form("/a", "tok", "", "Go")
    assert plain == (
        "<form method='post' action='/a'><input type='hidden' name='csrf_token' value='tok'>"
        "<button>Go</button></form>"
    )
    styled = _form("/a", "tok", "", "Go", button_class="btn btn--secondary btn--small")
    assert styled == plain.replace("<button>", "<button class='btn btn--secondary btn--small'>")
    assert "<button class='x&#x27;y'>" in _form("/a", "t", "", "Go", button_class="x'y")


def test_delete_form_keeps_everything_but_presentation_classes() -> None:
    from agents_collective.api.console_workspaces import _delete_form

    form = _delete_form("/console/workspaces/w/delete", "tok", "workspace", "w1")
    assert form == (
        "<form method='post' action='/console/workspaces/w/delete'>"
        "<input type='hidden' name='csrf_token' value='tok'>"
        "<input type='hidden' name='idempotency_key' value='delete:w1'>"
        "<label class='check check--danger'>"
        "<input type='checkbox' name='confirmed' value='true' required> "
        "Confirm workspace deletion</label>"
        "<button class='btn btn--danger'>Delete workspace</button></form>"
    )
    assert_classes_in_stylesheet(form)


def test_row_item_stack_variant() -> None:
    assert row_item("M", "E", stack=True) == (
        "<li class='row-item'><div class='row row--stack'><div class='main'>M</div>"
        "<div class='end'>E</div></div></li>"
    )
    assert row_item("M") == (
        "<li class='row-item'><div class='row'><div class='main'>M</div></div></li>"
    )


def test_logout_chrome_escapes_csrf_without_adding_a_form() -> None:
    page = document(title="Account", body="", brand=True, logout_csrf="'<&")
    assert "data-logout-csrf='&#x27;&lt;&amp;'" in page
    assert "<button type='button'" in page and ">Logout</button>" in page
    assert "<form" not in page

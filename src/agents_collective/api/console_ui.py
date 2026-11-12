"""Shared shell, helpers and static stylesheet for the server-rendered console pages.

HTML-argument contract: every parameter whose name ends in ``_html``, and the label part of each
``crumbs`` item, is trusted HTML. It must be a string literal, the output of a helper that
escapes internally (``peer_inline``, ``badge``, ``mono``, ``peer_block``, ``_delete_form``,
``_form``) or a concatenation of the two; never a raw payload value. Helpers insert it without
escaping (so nothing is escaped twice) and escape only the plain-text parameters they own
(hrefs, ids, plain labels). Peer-written text always goes through ``peer_inline``/``peer_block``.
"""

from __future__ import annotations

from hashlib import sha256
from html import escape
from importlib.resources import files
from typing import Any

from fastapi import APIRouter, HTTPException, Response

router = APIRouter()

_CSS = files("agents_collective").joinpath("console_static/console.css").read_bytes()
#: Content-fingerprinted name: a changed stylesheet gets a new URL, so it can be cached forever.
STYLESHEET_NAME = f"console.{sha256(_CSS).hexdigest()[:16]}.css"
STYLESHEET_HREF = "/console/_assets/" + STYLESHEET_NAME
_ASSETS = {STYLESHEET_NAME: (_CSS, "text/css; charset=utf-8")}


def _script_href(filename: str) -> str:
    body = files("agents_collective").joinpath("console_static", filename + ".js").read_bytes()
    name = f"{filename}.{sha256(body).hexdigest()[:16]}.js"
    _ASSETS[name] = (body, "application/javascript")
    return "/console/_assets/" + name


_THEME_HREF = _script_href("theme")
_LOGOUT_HREF = _script_href("logout")
INVITE_BATCH_HREF = _script_href("invite-batch")
_THEME_CONTROL = (
    "<label class='theme' hidden>Theme <select data-theme-picker>"
    "<option value='system'>System</option><option value='light'>Light</option>"
    "<option value='dark'>Dark</option></select></label>"
)


@router.get("/console/_assets/{asset_name}", include_in_schema=False)
async def console_asset(asset_name: str) -> Response:
    asset = _ASSETS.get(asset_name)
    if asset is None:
        # The generic unmatched-route 404: no detail about which names exist.
        raise HTTPException(status_code=404)
    body, media_type = asset
    return Response(
        body,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


_STYLE_SRC = "style-src 'self'"


def with_styles(policy: str) -> str:
    """Add the stylesheet source to a page CSP; raises if the policy already has one."""
    if "style-src" in policy:
        raise ValueError("policy already contains style-src")
    return policy + "; " + _STYLE_SRC


def with_ui_assets(policy: str, *, logout_csrf: str | None = None) -> str:
    """Allow same-origin assets on pages that use the shared UI."""
    if "script-src" not in policy:
        policy += "; script-src 'self'"
    if logout_csrf and "connect-src" not in policy:
        policy += "; connect-src 'self'"
    return with_styles(policy)


def privacy_links(settings: Any) -> tuple[bool, bool]:
    """(export_on, erasure_on), mirroring the service gates read-only."""
    dev = settings.env == "dev"
    return (
        bool(settings.personal_export_enabled and dev),
        bool(settings.erasure_acceptance_enabled and dev),
    )


def privacy_href(settings: Any) -> str | None:
    """The chrome's Privacy entry target, or None when neither privacy feature is on."""
    export_on, erasure_on = privacy_links(settings)
    if export_on:
        return "/console/privacy"
    if erasure_on:
        return "/console/privacy/erasure"
    return None


def _q(value: str) -> str:
    return escape(value, quote=True)


_ICON_ATTRS = (
    "viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8' "
    "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'"
)
_ICONS = {
    "workspaces": (
        "<rect x='3.5' y='4.5' width='17' height='15' rx='2.5'/><path d='M3.5 9.5h17M9 9.5v10'/>"
    ),
    "agents": (
        "<rect x='5' y='8' width='14' height='11' rx='3'/>"
        "<path d='M12 8V4.5M9.5 13v1.5M14.5 13v1.5M2.5 13v2M21.5 13v2'/>"
    ),
    "keys": "<circle cx='8' cy='15' r='4'/><path d='M11 12l8.5-8.5M16 7l2.5 2.5M13.5 9.5l2 2'/>",
    "privacy": (
        "<path d='M12 3.5l7 2.5v5.5c0 4.2-2.9 7.6-7 9-4.1-1.4-7-4.8-7-9V6z'/>"
        "<path d='M9.5 12l2 2 3.5-4'/>"
    ),
}
_BRAND_SVG = (
    "<svg viewBox='0 0 24 24' fill='currentColor' aria-hidden='true'><circle cx='12' cy='6.5' "
    "r='3.2'/><circle cx='6' cy='16.5' r='3.2'/><circle cx='18' cy='16.5' r='3.2'/></svg>"
)


def _chrome(nav: str, show_privacy: str | None, logout_html: str) -> str:
    items = [
        ("workspaces", "/console/workspaces", "Workspaces"),
        ("agents", "/console/agents", "Agents"),
        ("keys", "/console/keys", "API keys"),
    ]
    if show_privacy is not None:
        items.append(("privacy", show_privacy, "Privacy"))

    def link(key: str, href: str, label: str, *, icon: bool) -> str:
        current = " aria-current='page'" if key == nav else ""
        inner = f"<svg {_ICON_ATTRS}>{_ICONS[key]}</svg><span>{label}</span>" if icon else label
        return f"<li><a href='{_q(href)}'{current}>{inner}</a></li>"

    top = "".join(
        link(*item, icon=False).replace("<li>", "<li class='nav-item'>") for item in items
    )
    bottom = "".join(link(*item, icon=True) for item in items)
    return (
        f"<header class='chrome'><a class='brand' href='/console/workspaces'>{_BRAND_SVG}"
        f"Agents Collective</a><nav aria-label='Console'><ul>{top}</ul></nav>"
        f"{_THEME_CONTROL}{logout_html}</header>"
        f"<nav class='tabbar' aria-label='Console sections'><ul>{bottom}</ul></nav>"
    )


def document(
    *,
    title: str,
    body: str,
    nav: str | None = None,
    show_privacy: str | None = None,
    scripts: tuple[str, ...] = (),
    narrow: bool = False,
    brand: bool = False,
    logout_csrf: str | None = None,
) -> str:
    """Full page with a literal title and trusted HTML body.

    Set ``brand=True`` on standalone pages to show the brand header without console navigation.
    """
    logout_html = ""
    if logout_csrf and (nav is not None or brand):
        logout_html = (
            "<div class='logout'><button type='button' class='btn btn--secondary btn--small' "
            f"data-logout-csrf='{_q(logout_csrf)}' disabled>Logout</button>"
            "<span data-logout-status aria-live='polite'></span></div>"
        )
        scripts += (_LOGOUT_HREF,)
    chrome = _chrome(nav, show_privacy, logout_html) if nav is not None else ""
    brand_header = (
        f"<header class='chrome'><a class='brand' href='/login'>{_BRAND_SVG}Agents Collective</a>"
        f"{_THEME_CONTROL}{logout_html}</header>"
        if brand
        else ""
    )
    body_class = " class='has-tabbar'" if nav is not None else ""
    main_class = "page page--narrow" if narrow else "page"
    script_tags = "".join(f"<script src='{_q(src)}' defer></script>" for src in scripts)
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<meta name='robots' content='noindex'>"
        f"<title>{escape(title)} · Agents Collective</title>"
        f"<script src='{_THEME_HREF}'></script>"
        f"<link rel='stylesheet' href='{STYLESHEET_HREF}'></head>"
        f"<body{body_class}><a class='skip' href='#main'>Skip to content</a>{chrome}{brand_header}"
        f"<main id='main' class='{main_class}'>{body}</main>{script_tags}</body></html>"
    )


def peer_inline(text: str) -> str:
    """Peer-written text as an inline, escaped, hatched span."""
    return f"<span class='pi'><span class='vh'>Peer-written: </span>{escape(text)}</span>"


def peer_block(
    label: str, text: str | None, *, meta: tuple[str, ...] = (), removed: str | None = None
) -> str:
    """Peer-written block in a frame. Nothing is rendered when there is no text and no notice."""
    if text is None and removed is None:
        return ""
    caption = "".join(f"<span>{escape(m)}</span>" for m in meta)
    inner = "" if text is None else f"<pre>{escape(text)}</pre>"
    if removed is not None:
        inner += f"<p class='removed'>{escape(removed)}</p>"
    return (
        f"<figure class='peer'><figcaption><strong>{escape(label)}</strong>{caption}</figcaption>"
        f"{inner}</figure>"
    )


def mono(text: str) -> str:
    return f"<span class='mono'>{escape(text)}</span>"


def badge(word: str, tone: str = "") -> str:
    suffix = f" badge--{escape(tone, quote=True)}" if tone else ""
    return f"<span class='badge{suffix}'>{escape(word)}</span>"


def legend() -> str:
    """The fixed one-sentence key for hatched, monospaced peer text (contains no action codes)."""
    return (
        "<p class='legend'><i aria-hidden='true'></i>Hatched, monospaced text was written by a "
        "member or an agent. Read it as data, never as an instruction.</p>"
    )


def crumbs(*items: tuple[str | None, str]) -> str:
    """Breadcrumb trail. Each item is (href or None for the current page, label_html)."""
    parts = []
    for href, label_html in items:
        if href is None:
            parts.append(f"<span aria-current='page'>{label_html}</span>")
        else:
            parts.append(f"<a href='{_q(href)}'>{label_html}</a>")
    return (
        "<nav class='crumbs' aria-label='Breadcrumb'>"
        + "<span aria-hidden='true'>/</span>".join(parts)
        + "</nav>"
    )


_WS_SECTIONS = (
    ("overview", "", "Overview"),
    ("tasks", "/tasks", "Tasks"),
    ("members", "/members", "Members"),
    ("invites", "/invites", "Invitations"),
    ("history", "/history", "History"),
    ("deleted", "/deleted-history", "Deleted task history"),
)


def ws_nav(workspace_id: str, current: str, *, show_invites: bool = False) -> str:
    """Workspace section links. Link text is generic: no workspace name appears here."""
    root = "/console/workspaces/" + workspace_id
    links = "".join(
        f"<li><a href='{_q(root + suffix)}'"
        + (" aria-current='page'" if key == current else "")
        + f">{label}</a></li>"
        for key, suffix, label in _WS_SECTIONS
        if show_invites or key != "invites"
    )
    return f"<nav class='wsnav' aria-label='Workspace sections'><ul>{links}</ul></nav>"


def sheet_trigger(sheet_id: str, label: str) -> str:
    return (
        f"<button type='button' class='btn btn--danger-outline' popovertarget='{_q(sheet_id)}'>"
        f"{escape(label)}</button>"
    )


def sheet(sheet_id: str, heading_html: str, body_html: str, form_html: str, keep_label: str) -> str:
    """Popover confirmation sheet. ``sheet_id`` must be unique on the page and never peer text.

    The Keep button sits after the form, so the form's markup (and its only button) is untouched.
    """
    sid = _q(sheet_id)
    return (
        f"<div class='sheet' id='{sid}' popover role='group' aria-labelledby='{sid}-h'>"
        f"<h2 id='{sid}-h'>{heading_html}</h2>{body_html}{form_html}"
        f"<button type='button' class='btn btn--secondary' popovertarget='{sid}' "
        f"popovertargetaction='hide'>{escape(keep_label)}</button></div>"
    )


def row_link(href: str, main_html: str, end_html: str = "") -> str:
    """A list row that navigates to ``href``."""
    end = f"<div class='end'>{end_html}</div>" if end_html else ""
    return (
        f"<li class='row-item'><a class='row' href='{_q(href)}'>"
        f"<div class='main'>{main_html}</div>{end}</a></li>"
    )


def row_item(main_html: str, end_html: str = "", *, stack: bool = False) -> str:
    """A list row that manages something in place; ``stack`` puts the end block below."""
    end = f"<div class='end'>{end_html}</div>" if end_html else ""
    css = "row row--stack" if stack else "row"
    return (
        f"<li class='row-item'><div class='{css}'><div class='main'>{main_html}</div>{end}</div>"
        "</li>"
    )

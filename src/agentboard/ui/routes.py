"""Static routes for the human console (`/ui/`).

Design notes (UI_SPEC section 6):

* Every servable file is read **once at import time** into an in-memory map; requests are answered
  by dict lookup only. There is no filesystem access or path joining at request time, so path
  traversal (`..`, `%2e%2e`, backslashes, NUL, absolute paths, case variants, directories) can only
  miss the map and 404.
* Only the standard library, FastAPI and Starlette are imported. This package must import and
  serve while the rest of the backend is mid-refactor, and the stub API server reuses it.
* The headers below are set by the route itself. The edge middleware must use set-if-absent
  semantics so it never overwrites this CSP (AM-2).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from starlette.responses import Response

STATIC_DIR = Path(__file__).resolve().parent / "static"

# U-5 verbatim, followed by the two Trusted Types directives (stricter, never looser).
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
    "require-trusted-types-for 'script'; trusted-types 'none'"
)

MEDIA_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
}

_BASE_HEADERS: dict[str, str] = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cache-Control": "no-cache",
}

INDEX_NAME = "index.html"


@dataclass(frozen=True, slots=True)
class Asset:
    """One servable file: bytes, media type and strong ETag."""

    body: bytes
    media_type: str
    etag: str


def _make_asset(body: bytes, suffix: str) -> Asset:
    digest = hashlib.sha256(body).hexdigest()[:32]
    return Asset(body=body, media_type=MEDIA_TYPES[suffix], etag=f'"{digest}"')


def build_file_map(root: Path = STATIC_DIR) -> dict[str, Asset]:
    """Walk `root` once and return `{posix_relative_path: Asset}`.

    Included: regular files (not symlinks) that resolve inside `root`, whose path has no
    dot-prefixed component and whose suffix is in `MEDIA_TYPES`.
    """
    files: dict[str, Asset] = {}
    resolved_root = root.resolve()
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if path.is_symlink() or not path.is_file():
            continue
        if not path.resolve().is_relative_to(resolved_root):
            continue
        suffix = path.suffix
        if suffix not in MEDIA_TYPES:
            continue
        files[rel.as_posix()] = _make_asset(path.read_bytes(), suffix)
    return files


_FILES: dict[str, Asset] = build_file_map()
_INDEX: Asset | None = _FILES.pop(INDEX_NAME, None)

router = APIRouter(include_in_schema=False)


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = dict(_BASE_HEADERS)
    if extra:
        headers.update(extra)
    return headers


def _etag_matches(header: str | None, etag: str) -> bool:
    """`If-None-Match` weak comparison: `*`, an exact tag, or a `W/` tag in a comma list."""
    if header is None:
        return False
    for raw in header.split(","):
        candidate = raw.strip()
        if candidate == "*":
            return True
        if candidate.startswith("W/"):
            candidate = candidate[2:]
        if candidate == etag:
            return True
    return False


def _serve(request: Request, asset: Asset) -> Response:
    headers = _headers({"ETag": asset.etag})
    if _etag_matches(request.headers.get("if-none-match"), asset.etag):
        return Response(status_code=304, headers=headers)
    headers["Content-Type"] = asset.media_type
    headers["Content-Length"] = str(len(asset.body))
    if request.method == "HEAD":
        return Response(status_code=200, headers=headers)
    return Response(content=asset.body, status_code=200, headers=headers)


def _not_found() -> HTTPException:
    return HTTPException(404, detail={"code": "not_found", "message": "Not found."})


@router.api_route("/ui", methods=["GET", "HEAD"])
async def ui_redirect() -> Response:
    """Bare `/ui` -> `/ui/` with a fixed Location (never derived from the request)."""
    return Response(status_code=308, headers=_headers({"Location": "/ui/"}))


@router.api_route("/ui/", methods=["GET", "HEAD"])
async def ui_index(request: Request) -> Response:
    if _INDEX is None:  # pragma: no cover - only if the package is broken
        raise _not_found()
    return _serve(request, _INDEX)


@router.api_route("/ui/static/{asset_path:path}", methods=["GET", "HEAD"])
async def ui_static(asset_path: str, request: Request) -> Response:
    asset = _FILES.get(asset_path)
    if asset is None:
        raise _not_found()
    return _serve(request, asset)

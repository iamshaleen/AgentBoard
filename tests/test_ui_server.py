# ruff: noqa: PLR2004, S105  # literal status codes/counts and fake scenario tokens are the point of these tests
"""Server side of the human console (UI_SPEC section 6.4): routes, headers, MIME, caching, 404s.

Uses a bare FastAPI app that only includes `agentboard.ui.router`, so it runs without the rest of
the backend (`uv run pytest --noconftest tests/test_ui_server.py`).
"""

from __future__ import annotations

import importlib.resources
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agentboard.ui import router
from agentboard.ui.routes import CSP, MEDIA_TYPES, STATIC_DIR, build_file_map

EXPECTED_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
    "require-trusted-types-for 'script'; trusted-types 'none'"
)
SECURITY_HEADERS = {
    "content-security-policy": EXPECTED_CSP,
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "x-frame-options": "DENY",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "cache-control": "no-cache",
}


def make_client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app, follow_redirects=False)


@pytest.fixture(scope="module")
def client() -> TestClient:
    return make_client()


def served_files() -> list[str]:
    return sorted(p for p in build_file_map() if p != "index.html")


def test_csp_constant_is_spec_string() -> None:
    assert CSP == EXPECTED_CSP


def test_index_served(client: TestClient) -> None:
    r = client.get("/ui/")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/html; charset=utf-8"
    assert r.text.startswith("<!doctype html>")


def test_redirect_bare_ui(client: TestClient) -> None:
    r = client.get("/ui")
    assert r.status_code == 308
    assert r.headers["location"] == "/ui/"


@pytest.mark.parametrize(
    "path",
    ["/ui", "/ui/", "/ui/static/app.js", "/ui/static/styles.css", "/ui/static/favicon.svg"],
)
def test_security_headers(client: TestClient, path: str) -> None:
    r = client.get(path)
    for name, value in SECURITY_HEADERS.items():
        assert r.headers[name] == value, name
    assert "set-cookie" not in r.headers
    assert "access-control-allow-origin" not in r.headers


def test_security_headers_on_304(client: TestClient) -> None:
    etag = client.get("/ui/").headers["etag"]
    r = client.get("/ui/", headers={"If-None-Match": etag})
    assert r.status_code == 304
    for name, value in SECURITY_HEADERS.items():
        assert r.headers[name] == value, name


def test_cache_and_etag(client: TestClient) -> None:
    r = client.get("/ui/static/app.js")
    etag = r.headers["etag"]
    assert r.headers["cache-control"] == "no-cache"
    assert etag.startswith('"') and not etag.startswith("W/") and len(etag) == 34
    # Stable across two independent app instances.
    assert make_client().get("/ui/static/app.js").headers["etag"] == etag
    hit = client.get("/ui/static/app.js", headers={"If-None-Match": etag})
    assert hit.status_code == 304
    assert hit.content == b""
    weak = client.get("/ui/static/app.js", headers={"If-None-Match": f"W/{etag}"})
    assert weak.status_code == 304
    listed = client.get("/ui/static/app.js", headers={"If-None-Match": f'"nope", {etag}'})
    assert listed.status_code == 304
    star = client.get("/ui/static/app.js", headers={"If-None-Match": "*"})
    assert star.status_code == 304
    miss = client.get("/ui/static/app.js", headers={"If-None-Match": '"other"'})
    assert miss.status_code == 200
    assert miss.content


def test_head_matches_get(client: TestClient) -> None:
    g = client.get("/ui/static/styles.css")
    h = client.head("/ui/static/styles.css")
    assert h.status_code == 200
    assert h.content == b""
    assert h.headers["etag"] == g.headers["etag"]
    assert h.headers["content-type"] == g.headers["content-type"]
    assert h.headers["content-security-policy"] == EXPECTED_CSP
    assert client.head("/ui/").status_code == 200
    assert client.head("/ui").status_code == 308


@pytest.mark.parametrize(
    ("suffix", "media"),
    [
        (".js", "text/javascript; charset=utf-8"),
        (".css", "text/css; charset=utf-8"),
        (".svg", "image/svg+xml"),
    ],
)
def test_mime(client: TestClient, suffix: str, media: str) -> None:
    name = next(p for p in served_files() if p.endswith(suffix))
    r = client.get(f"/ui/static/{name}")
    assert r.status_code == 200
    assert r.headers["content-type"] == media
    assert MEDIA_TYPES[suffix] == media


def test_every_static_file_served(client: TestClient) -> None:
    files = served_files()
    assert "app.js" in files
    assert "lib/format.js" in files
    for rel in files:
        r = client.get(f"/ui/static/{rel}")
        assert r.status_code == 200, rel
        assert r.content == (STATIC_DIR / rel).read_bytes(), rel


@pytest.mark.parametrize(
    "path",
    [
        "/ui/static/package.json",
        "/ui/static/index.html",
        "/ui/static/.hidden",
        "/ui/static/lib",
        "/ui/static/lib/",
        "/ui/static/",
        "/ui/static/nope.js",
        "/ui/nope",
    ],
)
def test_not_served(client: TestClient, path: str) -> None:
    r = client.get(path)
    assert r.status_code == 404


def test_not_found_uses_json_error_shape(client: TestClient) -> None:
    r = client.get("/ui/static/nope.js")
    assert r.status_code == 404
    assert r.json() == {"detail": {"code": "not_found", "message": "Not found."}}


@pytest.mark.parametrize("method", ["post", "put", "delete", "patch"])
def test_methods(client: TestClient, method: str) -> None:
    r = getattr(client, method)("/ui/")
    assert r.status_code == 405
    assert "GET" in r.headers["allow"]


def test_no_auth_needed(client: TestClient) -> None:
    assert client.get("/ui/").status_code == 200
    assert client.get("/ui/", headers={"Authorization": "Bearer nonsense"}).status_code == 200


def test_ui_isolated_imports() -> None:
    code = (
        "import agentboard.ui, sys; "
        "print(sorted(m for m in sys.modules if m.startswith('agentboard')))"
    )
    out = subprocess.run(  # noqa: S603 - fixed argv, test-only
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(__file__).resolve().parent.parent,
    ).stdout.strip()
    assert out == "['agentboard', 'agentboard.ui', 'agentboard.ui.routes']"


def test_package_data() -> None:
    index = importlib.resources.files("agentboard.ui") / "static" / "index.html"
    assert index.is_file()
    assert (importlib.resources.files("agentboard.ui") / "static" / "app.js").is_file()

from __future__ import annotations

import pytest
from starlette.requests import Request

from agents_collective.errors import CollectiveError, Unauthorized
from agents_collective.security.workspace_inputs import read_workspace_security_inputs


def _request(headers: list[tuple[bytes, bytes]], env: str = "dev") -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": headers,
        "query_string": b"",
        "app": type(
            "App",
            (),
            {"state": type("State", (), {"settings": type("Settings", (), {"env": env})()})()},
        )(),
    }
    return Request(scope)


def test_raw_duplicate_and_alias_session_cookies_rejected() -> None:
    token = b"acs_abcdefgh_secret-token"
    with pytest.raises(Unauthorized):
        read_workspace_security_inputs(
            _request([(b"cookie", b"ac_session=" + token + b"; ac_session=" + token)])
        )
    with pytest.raises(Unauthorized):
        read_workspace_security_inputs(
            _request(
                [(b"cookie", b"ac_session=" + token), (b"cookie", b"__Host-ac_session=" + token)]
            )
        )
    with pytest.raises(Unauthorized):
        read_workspace_security_inputs(_request([(b"cookie", b"__Host-ac_session=" + token)]))


def test_repeated_origin_content_type_and_csrf_header_rejected() -> None:
    with pytest.raises(CollectiveError) as origin:
        read_workspace_security_inputs(
            _request([(b"origin", b"http://a.test"), (b"origin", b"http://a.test")])
        )
    assert origin.value.code == "csrf_failed"
    with pytest.raises(CollectiveError) as media:
        read_workspace_security_inputs(
            _request(
                [(b"content-type", b"application/json"), (b"content-type", b"application/json")]
            )
        )
    assert media.value.code == "validation_failed"
    with pytest.raises(CollectiveError) as csrf:
        read_workspace_security_inputs(_request([(b"x-csrf-token", b"")]))
    assert csrf.value.code == "csrf_failed"


@pytest.mark.parametrize("env", ["dev", "prod"])
def test_unrelated_duplicates_and_narrow_media_grammar(env: str) -> None:
    for media in (
        "application/json",
        "application/json;charset=UTF-8",
        " APPLICATION/JSON ; CHARSET = UTF-8 ",
        "application/x-www-form-urlencoded; charset=utf-8",
    ):
        evidence = read_workspace_security_inputs(
            _request(
                [(b"cookie", b"ordinary=x; ordinary=y"), (b"content-type", media.encode())], env
            )
        )
        assert evidence.credential is None and evidence.media_valid
    for media in (
        "application/json; charset=latin1",
        "application/json; charset=utf-8; charset=utf-8",
        "application/json; boundary=x",
        "",
        "text/plain",
    ):
        assert not read_workspace_security_inputs(
            _request([(b"content-type", media.encode())], env)
        ).media_valid

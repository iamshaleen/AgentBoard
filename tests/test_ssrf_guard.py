"""SSRF guard tests (ARCHITECTURE §14.4, §18 A10, R8; PLAN WP-E required tests).

No real network: DNS is a fake resolver, HTTP is `httpx.MockTransport`, and an autouse
fixture makes any real `getaddrinfo`/socket `connect` blow up loudly.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Callable, Sequence
from typing import Any

import httpx
import pytest
from cryptography.fernet import Fernet

from agentboard.config import Settings
from agentboard.errors import DomainError
from agentboard.webhooks import sender, ssrf_guard
from agentboard.webhooks.signer import SIGNATURE_HEADER, verify
from agentboard.webhooks.ssrf_guard import (
    InvalidWebhookUrl,
    UnsafeWebhookUrl,
    WebhookHostUnresolvable,
    address_block_reason,
    validate_webhook_url,
)
from tests.mail_helpers import PROD_MAIL_SETTINGS

SECRET = "whsec_ssrf_test_secret"  # noqa: S105 - test value
BODY = b'{"event":"status.published"}'


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_a: object, **_k: object) -> Any:
        raise AssertionError("real network access attempted in a test")

    monkeypatch.setattr(socket, "getaddrinfo", _boom)
    monkeypatch.setattr(socket.socket, "connect", _boom)


def _settings(**overrides: Any) -> Settings:
    """Production-mode settings (fail-fast rules of DESIGN_ADDENDUM §7.5 satisfied)."""
    values: dict[str, Any] = {
        "env": "prod",
        "api_key_pepper": "p" * 40,
        "allowed_hosts": "agentboard.example.com",
        "webhook_secret_enc_key": [Fernet.generate_key().decode()],
        "api_key_enc_key": [Fernet.generate_key().decode()],
        **{**PROD_MAIL_SETTINGS, "public_base_url": "https://agentboard.example.com"},
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _resolver(*addresses: str) -> Callable[[str, int], Any]:
    async def resolve(_host: str, _port: int) -> Sequence[str]:
        return list(addresses)

    return resolve


def _teredo(server: str, client: str) -> str:
    """Build a Teredo address (2001:0::/32) embedding `server` and (obfuscated) `client`."""
    srv = int(ipaddress.IPv4Address(server))
    cli = int(ipaddress.IPv4Address(client)) ^ 0xFFFFFFFF  # client is stored inverted
    packed = (0x20010000 << 96) | (srv << 64) | (0x8000 << 48) | (0x63BF << 32) | cli
    parsed = ipaddress.IPv6Address(packed).teredo
    assert parsed == (ipaddress.IPv4Address(server), ipaddress.IPv4Address(client))
    return str(ipaddress.IPv6Address(packed))


# ---------------------------------------------------------------------------
# Address policy
# ---------------------------------------------------------------------------

BLOCKED_ADDRESSES = [
    # IPv4: loopback, RFC1918, link-local (+ cloud metadata), unspecified, multicast, reserved
    "127.0.0.1",
    "127.255.255.254",
    "10.0.0.1",
    "172.16.0.1",
    "172.31.255.255",
    "192.168.1.1",
    "169.254.169.254",  # cloud metadata endpoint
    "169.254.1.1",
    "0.0.0.0",  # noqa: S104 - address under test, not a bind
    "0.1.2.3",
    "224.0.0.1",
    "239.255.255.250",
    "240.0.0.1",
    "255.255.255.255",
    "192.0.2.1",  # TEST-NET-1 documentation
    "198.51.100.7",
    "203.0.113.9",
    "198.18.0.1",  # benchmarking
    "192.0.0.1",  # IETF protocol assignments
    # IPv4 CGNAT 100.64.0.0/10 (R8)
    "100.64.0.1",
    "100.100.100.100",
    "100.127.255.254",
    # IPv6: loopback, unspecified, link-local, ULA, multicast, documentation
    "::1",
    "::",
    "fe80::1",
    "fc00::1",
    "fd12:3456:789a::1",
    "ff02::1",
    "2001:db8::1",
    # IPv4-mapped IPv6 private literals (R8)
    "::ffff:10.0.0.1",
    "::ffff:127.0.0.1",
    "::ffff:169.254.169.254",
    "::ffff:192.168.0.1",
    "::ffff:100.64.0.1",
    "::ffff:0a00:0001",
    # 6to4 wrapping private IPv4
    "2002:0a00:0001::1",
    "2002:7f00:0001::",
    "2002:c0a8:0101::1",
    "2002:a9fe:a9fe::1",  # 169.254.169.254
    # NAT64 (R8): well-known prefix and local-use prefix
    "64:ff9b::808:808",
    "64:ff9b::a00:1",
    "64:ff9b:1::1",
    # IPv4-compatible / translated / deprecated site-local: is_global lies on some of these
    "::10.0.0.1",
    "::8.8.8.8",
    "::ffff:0:10.0.0.1",
    "fec0::1",
    # Teredo (any Teredo is refused; private client/server are the dangerous case)
    _teredo("65.54.227.120", "10.0.0.1"),
    _teredo("10.0.0.1", "65.54.227.120"),
    _teredo("65.54.227.120", "8.8.8.8"),
]

ALLOWED_ADDRESSES = [
    "8.8.8.8",
    "1.1.1.1",
    "93.184.216.34",
    "2606:4700:4700::1111",
    "2a00:1450:4001:81b::200e",
]


class TestAddressPolicy:
    @pytest.mark.parametrize("address", BLOCKED_ADDRESSES)
    def test_blocked(self, address: str) -> None:
        assert address_block_reason(address) is not None

    @pytest.mark.parametrize("address", ALLOWED_ADDRESSES)
    def test_public_allowed(self, address: str) -> None:
        assert address_block_reason(address) is None

    def test_reason_tokens_name_the_class_of_block(self) -> None:
        assert address_block_reason("100.64.0.1") == "cgnat_ipv4"
        assert address_block_reason("64:ff9b::808:808") == "nat64"
        assert address_block_reason("::ffff:10.0.0.1") == "ipv4_mapped_private"
        assert address_block_reason("2002:0a00:0001::1") == "6to4_private"
        assert address_block_reason("10.0.0.1") == "private"
        assert address_block_reason("224.0.0.1") == "multicast"

    def test_unparseable_address_is_blocked(self) -> None:
        assert address_block_reason("not-an-ip") == "unparseable_address"
        assert address_block_reason("") == "unparseable_address"

    def test_ipv6_zone_id_is_ignored_then_blocked(self) -> None:
        assert address_block_reason("fe80::1%eth0") is not None

    def test_ipaddress_objects_accepted(self) -> None:
        assert address_block_reason(ipaddress.ip_address("127.0.0.1")) is not None
        assert address_block_reason(ipaddress.ip_address("8.8.8.8")) is None


# ---------------------------------------------------------------------------
# URL policy
# ---------------------------------------------------------------------------


class TestUrlPolicy:
    async def test_public_https_host_allowed_and_addresses_returned(self) -> None:
        target = await validate_webhook_url(
            "https://Hooks.Example.com/agentboard?x=1#frag",
            settings=_settings(),
            resolver=_resolver("93.184.216.34", "2606:4700:4700::1111"),
        )
        assert target.hostname == "hooks.example.com"
        assert target.scheme == "https"
        assert target.port == 443  # noqa: PLR2004
        assert target.request_target == "/agentboard?x=1"
        assert target.url == "https://hooks.example.com/agentboard?x=1"  # fragment dropped
        assert target.addresses == ("93.184.216.34", "2606:4700:4700::1111")

    @pytest.mark.parametrize(
        "url",
        [
            "http://hooks.example.com/x",
            "ftp://hooks.example.com/x",
            "file:///etc/passwd",
            "gopher://hooks.example.com/",
            "javascript:alert(1)",
            "//hooks.example.com/x",
            "hooks.example.com/x",
        ],
    )
    async def test_non_https_schemes_rejected_in_prod(self, url: str) -> None:
        with pytest.raises(InvalidWebhookUrl) as info:
            await validate_webhook_url(url, settings=_settings(), resolver=_resolver("8.8.8.8"))
        assert info.value.code == "invalid_webhook_url"

    async def test_http_only_allowed_in_dev_with_explicit_flag(self) -> None:
        resolver = _resolver("8.8.8.8")
        url = "http://hooks.example.com/x"
        dev_on = Settings(_env_file=None, env="dev", allow_insecure_webhooks=True)
        target = await validate_webhook_url(url, settings=dev_on, resolver=resolver)
        assert target.scheme == "http"
        assert target.port == 80  # noqa: PLR2004
        # dev alone, or the flag alone in prod, is not enough:
        for settings in (
            Settings(_env_file=None, env="dev", allow_insecure_webhooks=False),
            _settings(allow_insecure_webhooks=True),
        ):
            with pytest.raises(InvalidWebhookUrl):
                await validate_webhook_url(url, settings=settings, resolver=resolver)

    @pytest.mark.parametrize("port", [22, 25, 80, 8080, 8443, 6379, 65535])
    async def test_ports_other_than_443_rejected(self, port: int) -> None:
        with pytest.raises(InvalidWebhookUrl) as info:
            await validate_webhook_url(
                f"https://hooks.example.com:{port}/x",
                settings=_settings(),
                resolver=_resolver("8.8.8.8"),
            )
        assert info.value.reason == "port_not_allowed"

    async def test_explicit_443_allowed_and_port_80_dev_only(self) -> None:
        await validate_webhook_url(
            "https://hooks.example.com:443/x", settings=_settings(), resolver=_resolver("8.8.8.8")
        )
        dev = Settings(_env_file=None, env="dev", allow_insecure_webhooks=True)
        await validate_webhook_url(
            "http://hooks.example.com:80/x", settings=dev, resolver=_resolver("8.8.8.8")
        )
        with pytest.raises(InvalidWebhookUrl):
            await validate_webhook_url(
                "http://hooks.example.com:8000/x", settings=dev, resolver=_resolver("8.8.8.8")
            )

    @pytest.mark.parametrize(
        "url",
        [
            "https://user:pass@hooks.example.com/x",
            "https://user@hooks.example.com/x",
            "https://:pw@hooks.example.com/x",
            "https://hooks.example.com@evil.example/x",
            "https://hooks.example.com\\@10.0.0.1/x",
            "https://hooks.example.com/ x",
            "https://hooks.example.com/\nx",
            "https://hooks.example.com/é",
            "https://höoks.example.com/x",
            "https:///path-only",
            "https://",
            "https://exa_mple.com/x",
            "https://-bad.example.com/x",
            "https://hooks.example.com:notaport/x",
            "",
            "https://" + "a" * 2100 + ".example.com/",
            "https://" + ".".join(["a" * 63] * 5) + "/x",
        ],
    )
    async def test_malformed_or_credentialed_urls_rejected(self, url: str) -> None:
        with pytest.raises(InvalidWebhookUrl):
            await validate_webhook_url(url, settings=_settings(), resolver=_resolver("8.8.8.8"))

    async def test_syntax_rejected_before_any_dns_lookup(self) -> None:
        calls: list[str] = []

        async def resolver(host: str, _port: int) -> Sequence[str]:
            calls.append(host)
            return ["8.8.8.8"]

        with pytest.raises(InvalidWebhookUrl):
            await validate_webhook_url(
                "http://hooks.example.com/x", settings=_settings(), resolver=resolver
            )
        assert calls == []


# ---------------------------------------------------------------------------
# Resolution policy
# ---------------------------------------------------------------------------


class TestResolution:
    @pytest.mark.parametrize("address", BLOCKED_ADDRESSES)
    async def test_host_resolving_to_blocked_address_rejected(self, address: str) -> None:
        with pytest.raises(UnsafeWebhookUrl) as info:
            await validate_webhook_url(
                "https://hooks.example.com/x", settings=_settings(), resolver=_resolver(address)
            )
        # Opaque (§6.6): one code, no reason, and the category is not in the public error.
        assert info.value.code == "webhook_url_not_allowed"
        assert info.value.details is None
        assert info.value.reason is None

    async def test_any_bad_record_rejects_the_whole_url(self) -> None:
        for records in (
            ("93.184.216.34", "10.0.0.1"),
            ("10.0.0.1", "93.184.216.34"),
            ("93.184.216.34", "::ffff:10.0.0.1"),
            ("2606:4700:4700::1111", "100.64.0.9"),
            ("8.8.8.8", "64:ff9b::808:808"),
        ):
            with pytest.raises(UnsafeWebhookUrl):
                await validate_webhook_url(
                    "https://hooks.example.com/x",
                    settings=_settings(),
                    resolver=_resolver(*records),
                )

    async def test_error_message_never_discloses_the_resolved_address(self) -> None:
        with pytest.raises(UnsafeWebhookUrl) as info:
            await validate_webhook_url(
                "https://internal.example.com/x",
                settings=_settings(),
                resolver=_resolver("10.20.30.40"),
            )
        assert "10.20.30.40" not in str(info.value)
        assert "10.20.30.40" not in repr(info.value.details)

    async def test_blocked_resolution_is_logged_server_side(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level("DEBUG")
        with pytest.raises(UnsafeWebhookUrl):
            await validate_webhook_url(
                "https://internal.example.com/x",
                settings=_settings(),
                resolver=_resolver("169.254.169.254"),
            )
        record = next(r for r in caplog.records if r.getMessage() == "webhook.ssrf_blocked")
        assert record.host == "internal.example.com"  # type: ignore[attr-defined]
        assert record.category == "link_local"  # type: ignore[attr-defined]  # server-side only

    @pytest.mark.parametrize("host", ["2130706433", "0x7f.1", "127.1", "0177.0.0.1"])
    async def test_numeric_obfuscated_hosts_are_caught_by_the_resolved_address(
        self, host: str
    ) -> None:
        # The OS resolver turns these into 127.0.0.1; the guard judges the *address*.
        with pytest.raises(UnsafeWebhookUrl):
            await validate_webhook_url(
                f"https://{host}/x", settings=_settings(), resolver=_resolver("127.0.0.1")
            )

    async def test_metadata_hostname_resolving_to_link_local_rejected(self) -> None:
        with pytest.raises(UnsafeWebhookUrl):
            await validate_webhook_url(
                "https://metadata.google.internal/computeMetadata/v1/",
                settings=_settings(),
                resolver=_resolver("169.254.169.254"),
            )

    @pytest.mark.parametrize(
        "url",
        [
            "https://127.0.0.1/x",
            "https://[::1]/x",
            "https://169.254.169.254/latest/meta-data/",
            "https://10.0.0.1/x",
            "https://[::ffff:10.0.0.1]/x",
            "https://100.64.0.1/x",
            "https://[64:ff9b::808:808]/x",
            "https://[2002:0a00:0001::1]/x",
        ],
    )
    async def test_ip_literal_hosts_are_validated_without_dns(self, url: str) -> None:
        async def resolver(_h: str, _p: int) -> Sequence[str]:
            raise AssertionError("IP literals must not be resolved")

        with pytest.raises(UnsafeWebhookUrl):
            await validate_webhook_url(url, settings=_settings(), resolver=resolver)

    async def test_public_ip_literal_allowed(self) -> None:
        target = await validate_webhook_url(
            "https://[2606:4700:4700::1111]/x", settings=_settings()
        )
        assert target.addresses == ("2606:4700:4700::1111",)
        assert target.host_header == "[2606:4700:4700::1111]"

    async def test_unresolvable_and_empty_answers_rejected(self) -> None:
        async def failing(_h: str, _p: int) -> Sequence[str]:
            raise socket.gaierror("nope")

        with pytest.raises(WebhookHostUnresolvable):
            await validate_webhook_url(
                "https://hooks.example.com/x", settings=_settings(), resolver=failing
            )
        with pytest.raises(WebhookHostUnresolvable):
            await validate_webhook_url(
                "https://hooks.example.com/x", settings=_settings(), resolver=_resolver()
            )

    async def test_slow_resolver_times_out(self) -> None:
        async def slow(_h: str, _p: int) -> Sequence[str]:
            await asyncio.sleep(30)
            return ["8.8.8.8"]

        settings = _settings(webhook_timeout_seconds=1)
        with pytest.raises(WebhookHostUnresolvable):
            await asyncio.wait_for(
                validate_webhook_url(
                    "https://hooks.example.com/x", settings=settings, resolver=slow
                ),
                timeout=5,
            )

    async def test_default_resolver_is_the_system_resolver_and_is_looked_up_late(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[tuple[str, int]] = []

        async def fake(host: str, port: int) -> list[str]:
            seen.append((host, port))
            return ["93.184.216.34"]

        monkeypatch.setattr(ssrf_guard, "system_resolver", fake)
        await validate_webhook_url("https://hooks.example.com/x", settings=_settings())
        assert seen == [("hooks.example.com", 443)]

    async def test_system_resolver_returns_all_records_deduplicated(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fake_getaddrinfo(
            host: str, port: int, *_a: object, **_kw: object
        ) -> list[tuple[Any, ...]]:
            af4, af6 = socket.AF_INET, socket.AF_INET6
            return [
                (af6, 1, 6, "", ("2606:4700:4700::1111", port, 0, 0)),
                (af4, 1, 6, "", ("93.184.216.34", port)),
                (af4, 1, 6, "", ("93.184.216.34", port)),
                (af4, 1, 6, "", ("10.0.0.1", port)),
            ]

        monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
        assert await ssrf_guard.system_resolver("hooks.example.com", 443) == [
            "2606:4700:4700::1111",
            "93.184.216.34",
            "10.0.0.1",
        ]

    def test_exceptions_expose_code_and_status_code(self) -> None:
        for exc_type in (UnsafeWebhookUrl, InvalidWebhookUrl, WebhookHostUnresolvable):
            assert isinstance(exc_type.code, str)
            assert exc_type.status_code == 422  # noqa: PLR2004
            assert issubclass(exc_type, DomainError)
        # Two public faces (SEC-15): syntactic -> reason; DNS-derived -> opaque, no reason.
        assert InvalidWebhookUrl.code == "invalid_webhook_url"
        assert UnsafeWebhookUrl.code == "webhook_url_not_allowed"
        assert WebhookHostUnresolvable.code == "webhook_url_not_allowed"
        assert issubclass(WebhookHostUnresolvable, UnsafeWebhookUrl)
        assert not issubclass(InvalidWebhookUrl, UnsafeWebhookUrl)
        assert set(ssrf_guard.GUARD_ERRORS) == {UnsafeWebhookUrl, InvalidWebhookUrl}

    async def test_unresolvable_host_has_the_same_opaque_public_error(self) -> None:
        async def failing(_h: str, _p: int) -> Sequence[str]:
            raise socket.gaierror("nope")

        with pytest.raises(UnsafeWebhookUrl) as info:
            await validate_webhook_url(
                "https://hooks.example.com/x", settings=_settings(), resolver=failing
            )
        assert info.value.code == "webhook_url_not_allowed"
        assert info.value.details is None


# ---------------------------------------------------------------------------
# Sending: pinned connect, no redirects, timeouts, size cap, per-attempt guard
# ---------------------------------------------------------------------------


class Recorder:
    """A `MockTransport` handler that records every request it receives."""

    def __init__(self, respond: Callable[[httpx.Request], Any] | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self._respond = respond or (lambda _r: httpx.Response(200))

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        result = self._respond(request)
        if asyncio.iscoroutine(result):
            result = await result
        assert isinstance(result, httpx.Response)
        return result

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def _always(code: int) -> Callable[[httpx.Request], httpx.Response]:
    def respond(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(code)

    return respond


async def _send(
    recorder: Recorder,
    *,
    url: str = "https://hooks.example.com/agentboard",
    addresses: tuple[str, ...] = ("93.184.216.34",),
    settings: Settings | None = None,
) -> sender.SendOutcome:
    return await sender.post_signed(
        url=url,
        secret=SECRET,
        body=BODY,
        delivery_id="delivery-1",
        settings=settings or _settings(),
        resolver=_resolver(*addresses),
        transport=recorder.transport,
    )


class TestPinnedSend:
    async def test_connects_to_the_vetted_ip_with_original_host_and_sni(self) -> None:
        recorder = Recorder()
        outcome = await _send(recorder, addresses=("93.184.216.34",))
        assert outcome == sender.SendOutcome(True, 200, None)
        (request,) = recorder.requests
        # Connection target is the IP literal, never the hostname (no second DNS lookup).
        assert request.url.host == "93.184.216.34"
        assert request.url.scheme == "https"
        assert request.url.path == "/agentboard"
        # ...while Host header and TLS SNI/verification name are the original hostname.
        assert request.headers["Host"] == "hooks.example.com"
        assert request.extensions["sni_hostname"] == "hooks.example.com"

    async def test_ipv6_target_is_bracketed(self) -> None:
        recorder = Recorder()
        await _send(recorder, addresses=("2606:4700:4700::1111",))
        (request,) = recorder.requests
        assert request.url.host == "2606:4700:4700::1111"
        assert request.headers["Host"] == "hooks.example.com"

    async def test_non_default_port_is_carried_in_host_header_in_dev(self) -> None:
        # (port 80 is the only extra port; default-port hosts carry no `:port` suffix)
        dev = Settings(_env_file=None, env="dev", allow_insecure_webhooks=True)
        recorder = Recorder()
        await _send(recorder, url="http://hooks.example.com/x", settings=dev)
        assert recorder.requests[0].headers["Host"] == "hooks.example.com"
        assert "sni_hostname" not in recorder.requests[0].extensions

    async def test_request_is_signed_and_carries_metadata_headers(self) -> None:
        recorder = Recorder()
        await _send(recorder)
        request = recorder.requests[0]
        assert request.method == "POST"
        assert request.content == BODY
        assert verify(SECRET, BODY, request.headers[SIGNATURE_HEADER])
        assert request.headers["X-AgentBoard-Delivery"] == "delivery-1"
        assert request.headers["X-AgentBoard-Event"] == "status.published"
        assert request.headers["Content-Type"] == "application/json"
        assert request.headers["Accept-Encoding"] == "identity"

    async def test_client_is_built_without_redirects_or_env_proxies(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: dict[str, Any] = {}

        class Spy(httpx.AsyncClient):
            def __init__(self, **kwargs: Any) -> None:
                captured.update(kwargs)
                super().__init__(**kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", Spy)
        settings = _settings(webhook_timeout_seconds=7)
        await _send(Recorder(), settings=settings)
        assert captured["follow_redirects"] is False
        assert captured["trust_env"] is False
        timeout = captured["timeout"]
        assert (timeout.connect, timeout.read, timeout.write) == (7.0, 7.0, 7.0)

    @pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
    async def test_redirect_is_a_failed_delivery_and_is_not_followed(self, code: int) -> None:
        recorder = Recorder(
            lambda _r: httpx.Response(code, headers={"Location": "https://10.0.0.1/internal"})
        )
        outcome = await _send(recorder)
        assert outcome.ok is False
        assert outcome.status_code == code
        assert outcome.error == "RedirectNotFollowed"
        assert len(recorder.requests) == 1  # the Location was never requested

    @pytest.mark.parametrize("code", [400, 401, 404, 429, 500, 503])
    async def test_non_2xx_is_a_failed_delivery(self, code: int) -> None:
        outcome = await _send(Recorder(lambda _r: httpx.Response(code)))
        assert (outcome.ok, outcome.status_code, outcome.error) == (False, code, "NonSuccessStatus")

    async def test_any_2xx_is_success(self) -> None:
        for code in (200, 201, 202, 204):
            outcome = await _send(Recorder(_always(code)))
            assert outcome.ok is True

    async def test_response_body_is_never_surfaced(self) -> None:
        recorder = Recorder(lambda _r: httpx.Response(500, text="whsec_leak https://u:p@x/ secret"))
        outcome = await _send(recorder)
        assert outcome.error == "NonSuccessStatus"
        assert "whsec_leak" not in repr(outcome)

    @pytest.mark.filterwarnings("ignore:coroutine method 'aclose':RuntimeWarning")
    async def test_response_size_is_capped_while_reading(self) -> None:
        consumed = 0

        class Endless(httpx.AsyncByteStream):
            async def __aiter__(self) -> Any:
                nonlocal consumed
                for _ in range(10_000):
                    consumed += 1
                    yield b"x" * 16384

        recorder = Recorder(lambda _r: httpx.Response(200, stream=Endless()))
        settings = _settings(webhook_max_response_bytes=65536)
        outcome = await _send(recorder, settings=settings)
        assert outcome.ok is True
        max_chunks = 65536 // 16384 + 1
        assert consumed <= max_chunks, "reader kept consuming past the response-size cap"

    async def test_connect_timeout_falls_through_to_next_validated_address(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.host == "93.184.216.34":
                raise httpx.ConnectTimeout("timed out")
            return httpx.Response(200)

        recorder = Recorder(respond)
        outcome = await _send(recorder, addresses=("93.184.216.34", "2606:4700:4700::1111"))
        assert outcome.ok is True
        assert [r.url.host for r in recorder.requests] == ["93.184.216.34", "2606:4700:4700::1111"]

    async def test_only_validated_addresses_are_ever_tried(self) -> None:
        recorder = Recorder(lambda _r: (_ for _ in ()).throw(httpx.ConnectError("refused")))
        outcome = await _send(recorder, addresses=("93.184.216.34", "1.1.1.1"))
        assert outcome.error == "ConnectError"
        assert {r.url.host for r in recorder.requests} == {"93.184.216.34", "1.1.1.1"}

    async def test_read_timeout_is_reported_by_class_only(self) -> None:
        def respond(_r: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("read timed out for https://user:hunter2@x/")

        outcome = await _send(Recorder(respond))
        assert outcome == sender.SendOutcome(False, None, "ReadTimeout")
        assert "hunter2" not in repr(outcome)

    async def test_overall_deadline_caps_a_stalling_receiver(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sender, "TOTAL_TIMEOUT_MULTIPLIER", 0.05)

        async def stall(_r: httpx.Request) -> httpx.Response:
            await asyncio.sleep(30)
            return httpx.Response(200)

        outcome = await asyncio.wait_for(_send(Recorder(stall)), timeout=5)
        assert outcome == sender.SendOutcome(False, None, "TotalTimeout")


class TestEverySendRunsTheGuard:
    async def test_dns_rebinding_public_at_registration_private_at_send(self) -> None:
        answers = iter([["93.184.216.34"], ["10.0.0.5"]])

        async def rebinding(_h: str, _p: int) -> Sequence[str]:
            return next(answers)

        settings = _settings()
        url = "https://rebind.example.com/x"
        await validate_webhook_url(url, settings=settings, resolver=rebinding)  # registration ok
        recorder = Recorder()
        outcome = await sender.post_signed(
            url=url,
            secret=SECRET,
            body=BODY,
            delivery_id="d",
            settings=settings,
            resolver=rebinding,
            transport=recorder.transport,
        )
        assert outcome.ok is False
        assert outcome.error == "UnsafeWebhookUrl"  # class only; never the category (§6.6)
        assert recorder.requests == []  # nothing was sent anywhere

    @pytest.mark.parametrize("address", BLOCKED_ADDRESSES)
    async def test_no_outbound_request_can_reach_a_non_global_address(self, address: str) -> None:
        recorder = Recorder()
        outcome = await _send(recorder, addresses=(address,))
        assert outcome.ok is False
        assert outcome.error is not None
        assert outcome.error.startswith("UnsafeWebhookUrl")
        assert recorder.requests == []

    async def test_one_bad_record_among_good_ones_blocks_the_send(self) -> None:
        recorder = Recorder()
        outcome = await _send(recorder, addresses=("93.184.216.34", "127.0.0.1"))
        assert outcome.ok is False
        assert recorder.requests == []

    async def test_scheme_and_port_are_rechecked_at_send_time(self) -> None:
        recorder = Recorder()
        for url in ("http://hooks.example.com/x", "https://hooks.example.com:8443/x"):
            outcome = await _send(recorder, url=url)
            assert outcome.ok is False
            assert outcome.error is not None
            assert outcome.error.startswith("InvalidWebhookUrl")
            assert "scheme_not_allowed" in outcome.error or "port_not_allowed" in outcome.error
        assert recorder.requests == []

    async def test_unresolvable_host_is_a_failed_attempt_not_an_exception(self) -> None:
        recorder = Recorder()
        outcome = await _send(recorder, addresses=())
        assert outcome.ok is False
        assert outcome.error == "UnsafeWebhookUrl"  # unresolvable is opaque too (§6.6)
        assert recorder.requests == []

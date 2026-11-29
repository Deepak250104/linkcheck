"""Live pinning test (T09, ADR-004, US-11). The owner runs it by hand on a personal network:
.venv/bin/pytest -q -m network tests/test_trace_live.py
Uses httpx directly: connect to the address, send the name in Host and sni_hostname."""

import asyncio
import socket

import httpx
import pytest

from app.check.trace import StopReason, trace

pytestmark = pytest.mark.network

NAME = "example.com"


def _ipv4(name: str) -> str:
    return socket.getaddrinfo(name, 443, family=socket.AF_INET, type=socket.SOCK_STREAM)[0][4][0]


def _client() -> httpx.Client:
    return httpx.Client(trust_env=False, follow_redirects=False, timeout=5.0)


def test_pinned_address_with_right_sni_verifies_against_the_name() -> None:
    address = _ipv4(NAME)
    with (
        _client() as client,
        client.stream(
            "GET",
            f"https://{address}/",
            headers={"Host": NAME},
            extensions={"sni_hostname": NAME},
        ) as response,
    ):
        assert response.status_code < 500
        ssl_object = response.extensions["network_stream"].get_extra_info("ssl_object")
        names = {value for kind, value in ssl_object.getpeercert()["subjectAltName"]}
        assert NAME in names or f"*.{NAME.split('.', 1)[1]}" in names


def test_pinned_address_with_wrong_sni_fails_verification() -> None:
    address = _ipv4(NAME)
    with _client() as client, pytest.raises(httpx.ConnectError):
        client.get(
            f"https://{address}/",
            headers={"Host": NAME},
            extensions={"sni_hostname": "wrong-name.invalid"},
        )


def test_real_tracer_reaches_a_real_site() -> None:
    result = asyncio.run(trace("https://example.com/"))
    assert result.hops[0].host == NAME
    assert result.hops[0].status is not None
    assert result.stop_reason is not StopReason.BLOCKED


def test_real_tracer_with_a_name_the_certificate_does_not_cover_is_unreachable() -> None:
    address = _ipv4(NAME)
    result = asyncio.run(trace("https://wrong.invalid/", resolver=lambda host, port: [address]))
    assert result.stop_reason is StopReason.UNREACHABLE
    assert [h.status for h in result.hops] == [None]

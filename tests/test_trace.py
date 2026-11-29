"""Redirect tracer of app/check/trace.py (T12; FR-07, FR-16, FR-17, US-13, US-14, ADR-006).
Real sockets against tests/chain_server.py with a relaxed policy built here only; chain logic
that needs https or public addresses uses httpx MockTransport and a fake resolver."""

import gc
import inspect
import shutil
import socket
import ssl
import subprocess
import threading
import time
import warnings
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit

import anyio
import httpx
import pytest
import structlog
from chain_server import chain_server

from app.check.parse import parse_link
from app.check.trace import (
    BLOCKED_MESSAGE,
    CERT_INVALID_MESSAGE,
    PAGE_COMPRESSED,
    PAGE_MAX_BYTES,
    PAGE_NOT_HTML,
    PAGE_OFF,
    PAGE_TOO_SLOW,
    STRICT,
    USER_AGENT,
    AddressPolicy,
    CertInfo,
    StopReason,
    cert_info,
    trace,
)
from app.check.types import InvalidLink
from app.config import CHAIN_TIMEOUT_S, LOOKUP_TIMEOUT_S

pytestmark = pytest.mark.anyio

RELAXED = AddressPolicy(allow_loopback=True, allow_any_port=True)
PUBLIC_A = "93.184.215.14"
PUBLIC_B = "93.184.215.15"
Recorded = list[tuple[str, dict[str, str]]]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def by_name(table: dict[str, list[list[str]]]) -> Callable[[str, int], list[str]]:
    """Fake resolver: each name answers its lists in turn; records every call."""
    queues = {name: list(answers) for name, answers in table.items()}

    def resolve(host: str, port: int) -> list[str]:
        resolve.calls.append(host)
        return queues[host].pop(0)

    resolve.calls = []
    return resolve


def to(base: str, location: str) -> str:
    return f"{base}/to?l={quote(location, safe='')}"


def mock(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def redirect_to(location: str | bytes) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == PUBLIC_A:
            return httpx.Response(302, headers={"Location": location})
        return httpx.Response(200)

    return mock(handler)


# --- real sockets ---------------------------------------------------------------------------


async def test_three_hop_chain_reported_in_order() -> None:
    with chain_server() as base:
        result = await trace(f"{base}/hop1", policy=RELAXED)
    assert [h.url for h in result.hops] == [f"{base}/hop1", f"{base}/hop2", f"{base}/hop3"]
    assert [h.status for h in result.hops] == [302, 302, 200]
    assert all(h.elapsed_ms is not None and h.elapsed_ms >= 0 for h in result.hops)
    assert result.stop_reason is StopReason.COMPLETE
    assert result.message is None
    assert result.final_host == "127.0.0.1"
    assert result.hops[0].headers["location"] == f"{base}/hop2"
    assert result.hops[2].headers["content-type"] == "text/plain"
    assert result.elapsed_ms >= 0


async def test_accepts_a_parsed_link() -> None:
    with chain_server() as base:
        result = await trace(parse_link(f"{base}/hop3"), policy=RELAXED)
    assert [h.status for h in result.hops] == [200]


async def test_relative_location_is_followed() -> None:
    with chain_server() as base:
        result = await trace(f"{base}/relative", policy=RELAXED)
    assert [h.url for h in result.hops] == [f"{base}/relative", f"{base}/hop3"]
    assert result.stop_reason is StopReason.COMPLETE


async def test_set_cookie_on_hop1_is_not_sent_on_hop2() -> None:
    record: Recorded = []
    with chain_server(record) as base:
        await trace(f"{base}/hop1", policy=RELAXED)
    assert [path for path, _ in record] == ["/hop1", "/hop2", "/hop3"]
    assert all("cookie" not in headers for _, headers in record)
    assert all("authorization" not in headers for _, headers in record)


async def test_loop_stops() -> None:
    record: Recorded = []
    with chain_server(record) as base:
        result = await trace(f"{base}/loop", policy=RELAXED)
    assert result.stop_reason is StopReason.LOOP
    assert len(result.hops) == 1
    assert len(record) == 1


async def test_eight_hops_is_fine_and_the_ninth_stops() -> None:
    with chain_server() as base:
        ok = await trace(f"{base}/n/7", policy=RELAXED)
        too_many = await trace(f"{base}/n/8", policy=RELAXED)
    assert ok.stop_reason is StopReason.COMPLETE
    assert len(ok.hops) == 8
    assert ok.hops[-1].status == 200
    assert too_many.stop_reason is StopReason.TOO_MANY_REDIRECTS
    assert len(too_many.hops) == 8
    assert too_many.message


async def test_never_more_than_64_kib_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-006 / ADR-024: a 50 MB body is cut at the cap; a non-page body is not read at all."""
    reads: list[int] = []
    real = httpx.Response.aiter_raw

    async def counting(self: httpx.Response, *args: object, **kwargs: object):  # noqa: ANN202
        async for chunk in real(self, *args, **kwargs):
            reads.append(len(chunk))
            yield chunk

    monkeypatch.setattr(httpx.Response, "aiter_raw", counting)
    with chain_server() as base:
        started = time.monotonic()
        result = await trace(f"{base}/bightml", policy=RELAXED)
        took = time.monotonic() - started
        assert result.page is not None and len(result.page) == PAGE_MAX_BYTES == 65536
        assert sum(reads) < 1024 * 1024
        assert took < 2.0
        reads.clear()
        octet = await trace(f"{base}/big", policy=RELAXED)
    assert octet.page is None and octet.page_skip == PAGE_NOT_HTML
    assert reads == []
    assert octet.stop_reason is StopReason.COMPLETE


async def test_html_page_bytes_are_returned() -> None:
    with chain_server() as base:
        result = await trace(f"{base}/page", policy=RELAXED)
        identity = await trace(f"{base}/page-identity", policy=RELAXED)
    assert result.page is not None and b"<title>Hello</title>" in result.page
    assert result.page_skip is None
    assert identity.page == result.page


async def test_identity_encoding_is_asked_for_on_every_hop() -> None:
    seen: Recorded = []
    with chain_server(seen) as base:
        await trace(f"{base}/hop1", policy=RELAXED)
    assert len(seen) == 3
    assert all(headers["accept-encoding"] == "identity" for _, headers in seen)


async def test_compressed_page_is_not_read() -> None:
    with chain_server() as base:
        result = await trace(f"{base}/page-gz", policy=RELAXED)
    assert result.page is None and result.page_skip == PAGE_COMPRESSED


@pytest.mark.parametrize("path", ["/text", "/pdf", "/hop3"])
async def test_a_final_answer_that_is_not_html_is_not_read(path: str) -> None:
    with chain_server() as base:
        result = await trace(f"{base}{path}", policy=RELAXED)
    assert result.page is None and result.page_skip == PAGE_NOT_HTML


async def test_slow_page_is_cut_at_two_seconds_with_the_partial_bytes() -> None:
    with chain_server() as base:
        started = time.monotonic()
        result = await trace(f"{base}/dribble", policy=RELAXED)
        took = time.monotonic() - started
    assert 1.5 < took < 3.0
    assert result.page is not None and result.page.startswith(b"<p>hi")
    assert result.stop_reason is StopReason.COMPLETE


async def test_page_that_sends_nothing_in_time_is_too_slow() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        async def never() -> AsyncIterator[bytes]:
            await anyio.sleep(30)
            yield b""

        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=never())

    started = time.monotonic()
    result = await trace(
        "https://slow.test/", resolver=by_name({"slow.test": [[PUBLIC_A]]}), transport=mock(handler)
    )
    assert time.monotonic() - started < 3.0
    assert result.page is None and result.page_skip == PAGE_TOO_SLOW
    assert result.stop_reason is StopReason.COMPLETE


async def test_redirect_body_is_never_read(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    real = httpx.Response.aiter_raw

    async def counting(self: httpx.Response, *args: object, **kwargs: object):  # noqa: ANN202
        calls.append(str(self.status_code))
        async for chunk in real(self, *args, **kwargs):
            yield chunk

    monkeypatch.setattr(httpx.Response, "aiter_raw", counting)
    with chain_server() as base:
        result = await trace(f"{base}/redirect-body", policy=RELAXED)
    assert [h.status for h in result.hops] == [302, 200]
    assert calls == ["200"]
    assert result.page is not None


async def test_page_read_off_skips_with_its_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.check.trace.PAGE_READ", False)
    with chain_server() as base:
        result = await trace(f"{base}/page", policy=RELAXED)
    assert result.page is None and result.page_skip == PAGE_OFF


async def test_page_byte_count_is_logged_but_never_the_content() -> None:
    with chain_server() as base, structlog.testing.capture_logs() as logs:
        await trace(f"{base}/page", policy=RELAXED)
    assert any(line.get("page_bytes") for line in logs)
    assert "Hello" not in str(logs)


async def test_silent_hop_ends_at_the_read_timeout_with_a_partial_chain() -> None:
    with chain_server() as base:
        started = time.monotonic()
        result = await trace(to(base, "/stall"), policy=RELAXED, read_timeout=0.5)
        took = time.monotonic() - started
    assert result.stop_reason is StopReason.TIMED_OUT
    assert result.message
    assert [h.status for h in result.hops] == [302, None]
    assert result.hops[1].elapsed_ms is None
    assert 0.4 < took < 2.0


async def test_whole_chain_cap_ends_a_silent_hop() -> None:
    with chain_server() as base:
        started = time.monotonic()
        result = await trace(f"{base}/stall", policy=RELAXED, chain_timeout=0.4)
        took = time.monotonic() - started
    assert result.stop_reason is StopReason.TIMED_OUT
    assert [(h.status, h.elapsed_ms) for h in result.hops] == [(None, None)]
    assert took < 1.5


async def test_header_drip_is_cut_at_the_chain_cap() -> None:
    """A header line every 0.3 s resets a per-read timeout forever; the chain cap must not."""
    with chain_server() as base:
        started = time.monotonic()
        result = await trace(f"{base}/drip", policy=RELAXED, chain_timeout=1.0)
        took = time.monotonic() - started
    assert result.stop_reason is StopReason.TIMED_OUT
    assert [h.status for h in result.hops] == [None]
    assert took < 1.3


async def test_slow_resolver_is_cut_at_the_chain_cap_and_nothing_is_fetched() -> None:
    record: Recorded = []

    def slow(host: str, port: int) -> list[str]:
        time.sleep(1.5)
        return ["127.0.0.1"]

    with chain_server(record) as base:
        port = urlsplit(base).port
        started = time.monotonic()
        result = await trace(
            f"http://slow.test:{port}/hop3", policy=RELAXED, resolver=slow, chain_timeout=0.4
        )
        took = time.monotonic() - started
        time.sleep(1.3)  # let the abandoned lookup finish: still no request may follow
    assert result.stop_reason is StopReason.TIMED_OUT
    assert [(h.host, h.status) for h in result.hops] == [("slow.test", None)]
    assert took < 0.8
    assert record == []


async def test_each_lookup_has_its_own_cap() -> None:
    def slow(host: str, port: int) -> list[str]:
        time.sleep(1.0)
        return [PUBLIC_A]

    started = time.monotonic()
    result = await trace("https://slow.test/", resolver=slow, lookup_timeout=0.3)
    assert result.stop_reason is StopReason.TIMED_OUT
    assert time.monotonic() - started < 0.8


async def test_strict_policy_blocks_the_local_chain_at_hop1_without_connecting() -> None:
    record: Recorded = []
    with chain_server(record) as base:
        on_fixture_port = await trace(f"{base}/hop1")
        on_port_80 = await trace("http://127.0.0.1/hop1")
    for result in (on_fixture_port, on_port_80):
        assert result.stop_reason is StopReason.BLOCKED
        assert result.message == BLOCKED_MESSAGE
        assert len(result.hops) == 1
        assert result.hops[0].status is None
        assert result.hops[0].elapsed_ms is None
        assert result.hops[0].headers == {}
    assert record == []


async def test_redirect_from_public_name_to_private_address_is_blocked_at_that_hop() -> None:
    record: Recorded = []
    with chain_server(record) as base:
        port = urlsplit(base).port
        start = to(f"http://public.test:{port}", f"http://inside.test:{port}/hop3")
        resolver = by_name({"public.test": [["127.0.0.1"]], "inside.test": [["10.0.0.5"]]})
        result = await trace(start, policy=RELAXED, resolver=resolver)
    assert result.stop_reason is StopReason.BLOCKED
    assert result.message == BLOCKED_MESSAGE
    assert [h.host for h in result.hops] == ["public.test", "inside.test"]
    assert [h.status for h in result.hops] == [302, None]
    assert result.final_host == "inside.test"
    # one request only, sent to the validated address with the name in Host
    assert len(record) == 1
    assert record[0][1]["host"] == f"public.test:{port}"
    assert resolver.calls == ["public.test", "inside.test"]


async def test_same_name_is_checked_again_on_the_next_hop() -> None:
    record: Recorded = []
    with chain_server(record) as base:
        port = urlsplit(base).port
        start = to(f"http://flip.test:{port}", f"http://flip.test:{port}/hop3")
        resolver = by_name({"flip.test": [["127.0.0.1"], ["10.0.0.5"]]})
        result = await trace(start, policy=RELAXED, resolver=resolver)
    assert result.stop_reason is StopReason.BLOCKED
    assert [h.status for h in result.hops] == [302, None]
    assert len(record) == 1


async def test_unresolvable_hop_is_unreachable() -> None:
    def no_answer(host: str, port: int) -> list[str]:
        return []

    result = await trace("https://nowhere.test/", resolver=no_answer)
    assert result.stop_reason is StopReason.UNREACHABLE
    assert [(h.status, h.elapsed_ms) for h in result.hops] == [(None, None)]


@pytest.mark.parametrize("start", ["http://☃.net/", f"http://{'a' * 64}.com/"])
async def test_name_that_cannot_be_encoded_is_unreachable_without_resolving(start: str) -> None:
    def must_not_resolve(host: str, port: int) -> list[str]:
        raise AssertionError("resolver called")

    result = await trace(start, resolver=must_not_resolve)
    assert result.stop_reason is StopReason.UNREACHABLE
    assert [h.status for h in result.hops] == [None]


async def test_location_that_cannot_be_encoded_is_unreachable() -> None:
    resolver = by_name({"site.test": [[PUBLIC_A]]})
    result = await trace(
        "https://site.test/", resolver=resolver, transport=redirect_to("http://☃.net/".encode())
    )
    assert result.stop_reason is StopReason.UNREACHABLE
    assert [h.status for h in result.hops] == [302, None]
    assert resolver.calls == ["site.test"]


async def test_unicode_error_from_the_system_resolver_is_unreachable() -> None:
    def raises(host: str, port: int) -> list[str]:
        raise UnicodeError("label too long")

    result = await trace("https://site.test/", resolver=raises)
    assert result.stop_reason is StopReason.UNREACHABLE


@pytest.mark.parametrize(
    "location", ["javascript:alert(1)", "data:text/html,hi", "ftp://example.com/x", "mailto:a@b.c"]
)
async def test_non_http_location_ends_the_chain(location: str) -> None:
    record: Recorded = []
    with chain_server(record) as base:
        result = await trace(to(base, location), policy=RELAXED)
    assert result.stop_reason is StopReason.BAD_LOCATION
    assert result.message
    assert [h.status for h in result.hops] == [302]
    assert len(record) == 1


MALFORMED_BRACKETS = ["http://[::1", "http://[abc]/", "//[", "http://a]b/"]


@pytest.mark.parametrize("location", MALFORMED_BRACKETS)
async def test_malformed_bracket_location_is_bad_location_and_keeps_earlier_hops(
    location: str,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == PUBLIC_A:
            return httpx.Response(302, headers={"Location": "https://two.test/"})
        return httpx.Response(302, headers={"Location": location})

    resolver = by_name({"site.test": [[PUBLIC_A]], "two.test": [[PUBLIC_B]]})
    result = await trace("https://site.test/", resolver=resolver, transport=mock(handler))
    assert result.stop_reason is StopReason.BAD_LOCATION
    assert [(h.host, h.status) for h in result.hops] == [("site.test", 302), ("two.test", 302)]


@pytest.mark.parametrize("start", MALFORMED_BRACKETS)
async def test_malformed_bracket_start_link_never_raises_value_error(start: str) -> None:
    """A bad start link may raise InvalidLink (422); anything else would be a 500."""

    def any_name(host: str, port: int) -> list[str]:
        return [PUBLIC_A]

    try:
        result = await trace(
            start, resolver=any_name, transport=redirect_to("/next"), chain_timeout=2.0
        )
    except InvalidLink:
        return
    assert result.stop_reason in set(StopReason)


async def test_location_over_the_length_limit_is_not_cut_down_and_followed() -> None:
    # cut to 2,048 characters this would be a valid link to a fetchable host
    location = "https://other.test/" + "a" * 2100
    resolver = by_name({"site.test": [[PUBLIC_A]], "other.test": [[PUBLIC_B]]})
    result = await trace("https://site.test/", resolver=resolver, transport=redirect_to(location))
    assert result.stop_reason is StopReason.BAD_LOCATION
    assert [h.status for h in result.hops] == [302]
    assert resolver.calls == ["site.test"]
    assert len(result.hops[0].headers["location"]) <= 2048


async def test_proxy_environment_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    record: Recorded = []
    with chain_server(record) as base:
        result = await trace(f"{base}/hop3", policy=RELAXED)
    assert [h.status for h in result.hops] == [200]
    assert [path for path, _ in record] == ["/hop3"]


async def test_log_lines_carry_hosts_but_never_paths_or_queries(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.logs import configure_logging

    configure_logging()
    try:
        with chain_server() as base:
            await trace(to(base, "/hop3?token=s3cr3t"), policy=RELAXED)
        out = capsys.readouterr().out
    finally:
        structlog.reset_defaults()
    assert "trace_hop" in out
    assert "127.0.0.1" in out
    for fragment in ("/to", "/hop3", "token", "s3cr3t", "?l="):
        assert fragment not in out


# --- chain logic with MockTransport (strict policy, fake public addresses) -------------------


async def test_only_get_is_sent_even_when_the_server_refuses_it() -> None:
    """ADR-006: GET, never HEAD; a 405 is a final answer, not a cue to retry another way."""
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.method)
        return httpx.Response(405)

    result = await trace(
        "https://site.test/", resolver=by_name({"site.test": [[PUBLIC_A]]}), transport=mock(handler)
    )
    assert seen == ["GET"]
    assert [h.status for h in result.hops] == [405]
    assert result.stop_reason is StopReason.COMPLETE


async def test_host_header_carries_the_name_while_the_request_goes_to_the_address() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    result = await trace(
        "https://secure.test/a?b=1",
        resolver=by_name({"secure.test": [[PUBLIC_A]]}),
        transport=mock(handler),
    )
    assert result.stop_reason is StopReason.COMPLETE
    assert seen[0].url.host == PUBLIC_A
    assert seen[0].url.path == "/a"
    assert seen[0].headers["host"] == "secure.test"
    assert seen[0].extensions["sni_hostname"] == "secure.test"
    assert "cookie" not in seen[0].headers
    assert result.hops[0].url == "https://secure.test/a?b=1"


async def test_https_to_http_hop_is_flagged() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == PUBLIC_A:
            return httpx.Response(301, headers={"Location": "http://plain.test/"})
        return httpx.Response(200, headers={"Content-Disposition": "attachment; filename=a.exe"})

    resolver = by_name({"secure.test": [[PUBLIC_A]], "plain.test": [[PUBLIC_B]]})
    result = await trace("https://secure.test/", resolver=resolver, transport=mock(handler))
    assert [h.flags for h in result.hops] == [frozenset(), frozenset({"https_to_http"})]
    assert result.hops[1].headers == {"content-disposition": "attachment; filename=a.exe"}
    assert result.final_host == "plain.test"


async def test_redirect_without_location_stops() -> None:
    result = await trace(
        "https://site.test/",
        resolver=by_name({"site.test": [[PUBLIC_A]]}),
        transport=mock(lambda request: httpx.Response(302)),
    )
    assert result.stop_reason is StopReason.NO_LOCATION
    assert [h.status for h in result.hops] == [302]


async def test_redirect_to_port_8080_is_refused() -> None:
    resolver = by_name({"site.test": [[PUBLIC_A]]})
    result = await trace(
        "https://site.test/", resolver=resolver, transport=redirect_to("http://other.test:8080/")
    )
    assert result.stop_reason is StopReason.BLOCKED
    assert result.message == BLOCKED_MESSAGE
    assert resolver.calls == ["site.test"]


async def test_network_errors_never_raise() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.RemoteProtocolError("bad", request=request)

    result = await trace(
        "https://site.test/", resolver=by_name({"site.test": [[PUBLIC_A]]}), transport=mock(handler)
    )
    assert result.stop_reason is StopReason.UNREACHABLE
    assert [(h.status, h.elapsed_ms) for h in result.hops] == [(None, None)]


async def test_policy_must_be_an_address_policy() -> None:
    with pytest.raises(TypeError):
        await trace("https://site.test/", policy={"allow_loopback": True})  # type: ignore[arg-type]


def test_defaults_are_strict_and_from_config() -> None:
    params = inspect.signature(trace).parameters
    assert inspect.iscoroutinefunction(trace)
    assert params["policy"].default is STRICT
    assert params["chain_timeout"].default == CHAIN_TIMEOUT_S
    assert params["lookup_timeout"].default == LOOKUP_TIMEOUT_S
    assert params["today"].default is None


# --- certificate read (T15; FR-09, US-16, ADR-016) -------------------------------------------
# A throwaway CA and server certificate are made at runtime with the openssl CLI (the
# cryptography package is not installed). The CA is trusted only through a test transport.

TLS_NAME = "tls.test"
CA_ORG = "Linkcheck Test CA Org"


def _openssl(*args: str, cwd: Path) -> None:
    subprocess.run(["openssl", *args], cwd=cwd, check=True, capture_output=True)


@dataclass(frozen=True)
class TLSFiles:
    ca: Path
    cert: Path
    key: Path
    not_before: date


@pytest.fixture(scope="module")
def tls_files(tmp_path_factory: pytest.TempPathFactory) -> TLSFiles:
    if shutil.which("openssl") is None:
        pytest.skip("openssl CLI not found")
    d = tmp_path_factory.mktemp("tls")
    (d / "ca.ext").write_text(
        "basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\n"
        "subjectKeyIdentifier=hash\n"
    )
    (d / "srv.ext").write_text(
        f"basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
        f"extendedKeyUsage=serverAuth\nsubjectAltName=DNS:{TLS_NAME}\n"
        "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n"
    )
    ec = ("-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes")
    _openssl("req", "-new", *ec, "-keyout", "ca.key", "-out", "ca.csr", "-subj",
             f"/O={CA_ORG}/CN=Linkcheck Test Root", cwd=d)  # fmt: skip
    _openssl("x509", "-req", "-in", "ca.csr", "-key", "ca.key", "-out", "ca.pem", "-days", "2",
             "-extfile", "ca.ext", cwd=d)  # fmt: skip
    _openssl("req", "-new", *ec, "-keyout", "srv.key", "-out", "srv.csr", "-subj",
             f"/CN={TLS_NAME}", cwd=d)  # fmt: skip
    _openssl("x509", "-req", "-in", "srv.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-out",
             "srv.pem", "-days", "2", "-extfile", "srv.ext", cwd=d)  # fmt: skip
    out = subprocess.run(
        ["openssl", "x509", "-in", "srv.pem", "-noout", "-startdate"],
        cwd=d,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    stamp = out.strip().removeprefix("notBefore=")
    not_before = datetime.fromtimestamp(ssl.cert_time_to_seconds(stamp), UTC).date()
    return TLSFiles(ca=d / "ca.pem", cert=d / "srv.pem", key=d / "srv.key", not_before=not_before)


class _TLSHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")


class _TLSServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, context: ssl.SSLContext) -> None:
        super().__init__(("127.0.0.1", 0), _TLSHandler)
        self.context = context
        self.accepts = 0

    def get_request(self) -> tuple[socket.socket, object]:
        conn, addr = self.socket.accept()
        self.accepts += 1  # counted before the handshake, so a failed handshake counts too
        conn.settimeout(5)
        return self.context.wrap_socket(conn, server_side=True), addr


@contextmanager
def tls_server(files: TLSFiles) -> Iterator[_TLSServer]:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(files.cert, files.key)
    server = _TLSServer(context)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def trusting(files: TLSFiles) -> httpx.AsyncHTTPTransport:
    """Test only: a verifying transport (CERT_REQUIRED, hostname checked) that trusts the CA."""
    context = ssl.create_default_context(cafile=str(files.ca))
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname
    return httpx.AsyncHTTPTransport(verify=context, trust_env=False, retries=0)


def tls_start(server: _TLSServer) -> str:
    return f"https://{TLS_NAME}:{server.server_address[1]}/"


async def test_verified_certificate_gives_issuer_start_date_and_age(tls_files: TLSFiles) -> None:
    today = tls_files.not_before + timedelta(days=12)
    with tls_server(tls_files) as server:
        result = await trace(
            tls_start(server),
            policy=RELAXED,
            resolver=by_name({TLS_NAME: [["127.0.0.1"]]}),
            transport=trusting(tls_files),
            today=today,
        )
        accepts = server.accepts
    assert result.stop_reason is StopReason.COMPLETE
    assert [h.status for h in result.hops] == [200]
    assert result.certificate == CertInfo(
        issuer=CA_ORG, not_before=tls_files.not_before, age_days=12
    )
    assert result.hops[-1].certificate == result.certificate
    assert accepts == 1  # the certificate came from the hop's own connection


async def test_untrusted_certificate_ends_the_chain_with_cert_invalid(
    tls_files: TLSFiles,
) -> None:
    """The production transport (system trust store) does not trust the throwaway CA."""
    with tls_server(tls_files) as server:
        result = await trace(
            tls_start(server), policy=RELAXED, resolver=by_name({TLS_NAME: [["127.0.0.1"]]})
        )
    assert result.stop_reason is StopReason.CERT_INVALID
    assert result.message == CERT_INVALID_MESSAGE == "The certificate did not verify."
    assert [(h.status, h.elapsed_ms) for h in result.hops] == [(None, None)]
    assert result.certificate is None


async def test_name_mismatch_is_cert_invalid(tls_files: TLSFiles) -> None:
    with tls_server(tls_files) as server:
        port = server.server_address[1]
        result = await trace(
            f"https://other.test:{port}/",
            policy=RELAXED,
            resolver=by_name({"other.test": [["127.0.0.1"]]}),
            transport=trusting(tls_files),
        )
    assert result.stop_reason is StopReason.CERT_INVALID
    assert result.message == CERT_INVALID_MESSAGE


async def test_hop_before_an_invalid_certificate_stays_in_the_result() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == PUBLIC_A:
            return httpx.Response(302, headers={"Location": "https://bad.test/"})
        error = ssl.SSLCertVerificationError(1, "certificate verify failed")
        raise httpx.ConnectError("verify failed", request=request) from error

    resolver = by_name({"site.test": [[PUBLIC_A]], "bad.test": [[PUBLIC_B]]})
    result = await trace("https://site.test/", resolver=resolver, transport=mock(handler))
    assert result.stop_reason is StopReason.CERT_INVALID
    assert [(h.host, h.status) for h in result.hops] == [("site.test", 302), ("bad.test", None)]
    assert result.certificate is None


async def test_other_tls_and_connect_errors_stay_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("handshake", request=request) from ssl.SSLError(1, "bad version")

    result = await trace(
        "https://site.test/", resolver=by_name({"site.test": [[PUBLIC_A]]}), transport=mock(handler)
    )
    assert result.stop_reason is StopReason.UNREACHABLE
    with socket.socket() as probe:  # a port with nothing listening: connection refused
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    refused = await trace(f"http://127.0.0.1:{port}/", policy=RELAXED)
    assert refused.stop_reason is StopReason.UNREACHABLE


@contextmanager
def silent_tls_peer() -> Iterator[tuple[int, threading.Event]]:
    """Accepts one connection, reads the ClientHello and never answers; sets the event on EOF."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    closed = threading.Event()

    def serve() -> None:
        conn, _ = listener.accept()
        with conn:
            conn.settimeout(HANDSHAKE_WATCH_S)
            try:
                while conn.recv(4096):
                    pass
                closed.set()
            except OSError:
                pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield listener.getsockname()[1], closed
    finally:
        listener.close()


HANDSHAKE_WATCH_S = 5.0


async def test_chain_cap_during_tls_handshake_closes_the_socket_without_gc() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with silent_tls_peer() as (port, closed):
            result = await trace(
                f"https://stall.test:{port}/",
                policy=RELAXED,
                resolver=by_name({"stall.test": [["127.0.0.1"]]}),
                chain_timeout=0.6,
            )
            eof_seen = closed.wait(0.5)  # no gc.collect() before this check
        gc.collect()  # only now, so any unclosed-socket warning shows up in `caught`
    assert result.stop_reason is StopReason.TIMED_OUT
    assert [h.status for h in result.hops] == [None]
    assert eof_seen
    assert not [w for w in caught if issubclass(w.category, ResourceWarning)]


async def test_plain_http_last_hop_has_no_certificate() -> None:
    with chain_server() as base:
        result = await trace(f"{base}/hop3", policy=RELAXED)
    assert result.stop_reason is StopReason.COMPLETE
    assert result.certificate is None
    mocked = await trace(
        "https://site.test/",
        resolver=by_name({"site.test": [[PUBLIC_A]]}),
        transport=mock(lambda request: httpx.Response(200)),
    )
    assert mocked.certificate is None


def peercert(issuer: tuple, not_before: str = "Nov  5 00:00:00 2026 GMT") -> dict:
    return {"issuer": issuer, "notBefore": not_before, "subject": ((("commonName", "x"),),)}


def test_issuer_is_the_organization_else_common_name() -> None:
    today = date(2026, 11, 17)
    both = peercert(((("organizationName", "Org Inc"),), (("commonName", "Root CN"),)))
    cn_only = peercert(((("countryName", "US"),), (("commonName", "Root CN"),)))
    assert cert_info(both, today) == CertInfo("Org Inc", date(2026, 11, 5), 12)
    assert cert_info(cn_only, today).issuer == "Root CN"


def test_issuer_text_is_stripped_of_control_characters_and_capped() -> None:
    nasty = "Evil\x00\x1b[31m\u202eCo\u2028r\u2029p\n" + "x" * 300
    info = cert_info(peercert(((("organizationName", nasty),),)), date(2026, 11, 17))
    assert info.issuer.startswith("Evil[31mCorp")
    assert len(info.issuer) == 100
    assert all(ch.isprintable() for ch in info.issuer)


@pytest.mark.parametrize("issuer", [None, "", "\x00\u2028\u202e \n"])
def test_missing_or_blank_issuer_is_none(issuer: str | None) -> None:
    rdns = () if issuer is None else ((("organizationName", issuer),),)
    info = cert_info(peercert(rdns), date(2026, 11, 17))
    assert info is not None
    assert info.issuer is None
    assert info.not_before == date(2026, 11, 5)


def test_missing_or_bad_certificate_data_gives_none_and_future_start_gives_no_age() -> None:
    today = date(2026, 11, 17)
    assert cert_info({}, today) is None
    assert cert_info(None, today) is None
    assert cert_info(peercert(((("commonName", "CA"),),), "not a date"), today) is None
    future = cert_info(peercert(((("commonName", "CA"),),), "Dec  1 00:00:00 2026 GMT"), today)
    assert future is not None and future.age_days is None


async def test_connection_closed_before_any_byte_is_not_called_slow() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        async def broken() -> AsyncIterator[bytes]:
            raise httpx.ReadError("closed")
            yield b""

        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=broken())

    result = await trace(
        "https://cut.test/", resolver=by_name({"cut.test": [[PUBLIC_A]]}), transport=mock(handler)
    )
    assert result.stop_reason is StopReason.COMPLETE
    assert result.page is None and result.page_skip is None


async def test_page_read_stops_before_the_chain_cap_and_keeps_the_final_hop() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await anyio.sleep(0.6)  # headers arrive late in a 1 s chain

        async def never() -> AsyncIterator[bytes]:
            await anyio.sleep(30)
            yield b""

        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=never())

    result = await trace(
        "https://late.test/",
        resolver=by_name({"late.test": [[PUBLIC_A]]}),
        transport=httpx.MockTransport(handler),
        chain_timeout=1.0,
    )
    assert result.stop_reason is StopReason.COMPLETE
    assert result.hops[-1].status == 200 and result.page_skip == PAGE_TOO_SLOW


def test_user_agent_says_the_page_is_read() -> None:
    assert "64 KiB" in USER_AGENT and "headers only" not in USER_AGENT


async def test_tls_error_mid_page_keeps_the_chain_and_the_bytes_so_far() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        async def bad_record() -> AsyncIterator[bytes]:
            yield b"<p>x" * 250
            raise ssl.SSLError("record layer failure")

        return httpx.Response(200, headers={"Content-Type": "text/html"}, content=bad_record())

    result = await trace(
        "https://tls.test/", resolver=by_name({"tls.test": [[PUBLIC_A]]}), transport=mock(handler)
    )
    assert result.stop_reason is StopReason.COMPLETE
    assert [h.status for h in result.hops] == [200] and result.page == b"<p>x" * 250


async def test_tls_error_before_the_answer_is_unreachable_not_raised() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise ssl.SSLError("record layer failure")

    result = await trace(
        "https://tls.test/", resolver=by_name({"tls.test": [[PUBLIC_A]]}), transport=mock(handler)
    )
    assert result.stop_reason is StopReason.UNREACHABLE


async def test_chunk_padding_counts_toward_a_wire_cap() -> None:
    """Padding is thrown away by the HTTP parser, so the 64 KiB page cap alone never ends it."""
    with chain_server() as base, structlog.testing.capture_logs() as logs:
        started = time.monotonic()
        result = await trace(f"{base}/chunk-padding", policy=RELAXED)
        took = time.monotonic() - started
    assert took < 1.0
    assert result.stop_reason is StopReason.COMPLETE and result.page is not None
    assert len(result.page) < 16
    assert any(line.get("event") == "page_read_cut" for line in logs)

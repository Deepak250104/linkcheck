"""Tracer (FR-16, FR-17). Part 1 (T10): the address guard. T12 adds the redirect loop, T15 the
certificate read. The address policy is always a code-level parameter, never request data."""

import ipaddress
import re
import socket
import ssl
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from enum import StrEnum
from functools import partial
from urllib.parse import urljoin, urlsplit

import anyio
import httpx

from app.config import (
    ALLOWED_PORTS,
    CHAIN_TIMEOUT_S,
    CONNECT_TIMEOUT_S,
    LOOKUP_TIMEOUT_S,
    MAX_HOPS,
    MAX_LINK_LENGTH,
    PAGE_READ,
    READ_TIMEOUT_S,
)
from app.logs import get_logger

from .parse import parse_link
from .types import InvalidLink, ParsedLink

BLOCKED_MESSAGE = "This link points to a private or reserved address, so it was not fetched."

Resolver = Callable[[str, int], list[str]]

# inet_aton accepts decimal, octal and hex parts in 1 to 4 pieces; any host made only of such
# parts is an address form, never a name (no top-level domain is numeric).
_NUMERIC_PART = re.compile(r"^(0x[0-9a-f]*|[0-9]+)$", re.IGNORECASE)

# is_global is True for these on Python 3.14, but they must never be fetched.
_EXTRA_BLOCKED = (
    ipaddress.IPv4Network("224.0.0.0/4"),  # multicast, incl. 233.252.0.0/24
    ipaddress.IPv4Network("192.88.99.0/24"),  # deprecated 6to4 relay anycast
    ipaddress.IPv4Network("192.0.0.0/24"),  # IETF protocol assignments, incl. .9 and .10
)
_LOOPBACK = ipaddress.IPv4Network("127.0.0.0/8")


class BlockedAddress(Exception):
    """One fixed sentence for every blocked address or port (FR-17)."""

    def __init__(self) -> None:
        super().__init__(BLOCKED_MESSAGE)


class HostUnreachable(Exception):
    """The name gave no IPv4 answer; the chain reports it as not reached."""


@dataclass(frozen=True)
class AddressPolicy:
    """Strict by default. Only tests build a relaxed one, for the local chain server."""

    allow_loopback: bool = False
    allow_any_port: bool = False


STRICT = AddressPolicy()


@dataclass(frozen=True)
class Pinned:
    """Connect to `address`; send `host` in Host and sni_hostname. Never resolve again."""

    host: str
    address: str
    port: int


def _check_policy(policy: object) -> None:
    if not isinstance(policy, AddressPolicy):
        raise TypeError("policy must be an AddressPolicy")


def is_public(address: str, *, policy: AddressPolicy = STRICT) -> bool:
    """True only for a canonical IPv4 address the policy allows. IPv6 is never public (ADR-005),
    which also covers IPv4-mapped ::ffff:0:0/96 and NAT64 64:ff9b::/96."""
    _check_policy(policy)
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError:
        return False
    if policy.allow_loopback and ip in _LOOPBACK:
        return True
    if any(ip in net for net in _EXTRA_BLOCKED):
        return False
    return ip.is_global


def _is_address_form(host: str) -> bool:
    if ":" in host or "[" in host or "]" in host:
        return True
    parts = host.removesuffix(".").split(".")
    return all(_NUMERIC_PART.match(part) for part in parts)


def system_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, family=socket.AF_INET, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


def resolve_public(
    host: str, port: int, *, policy: AddressPolicy = STRICT, resolver: Resolver = system_resolver
) -> Pinned:
    """Resolve once, require every answer to be public, pin the first one.

    Raises BlockedAddress for a disallowed port, an address-form host that is not a public
    canonical IPv4 address, or any non-public answer; HostUnreachable when there is no answer.
    """
    _check_policy(policy)
    if not policy.allow_any_port and port not in ALLOWED_PORTS:
        raise BlockedAddress()
    if _is_address_form(host):
        if not is_public(host, policy=policy):
            raise BlockedAddress()
        return Pinned(host=host, address=host, port=port)
    try:
        answers = resolver(host, port)
    except OSError as exc:
        raise HostUnreachable(host) from exc
    if not answers:
        raise HostUnreachable(host)
    if not all(is_public(answer, policy=policy) for answer in answers):
        raise BlockedAddress()
    return Pinned(host=host, address=answers[0], port=port)


# --- Part 2 (T12): the redirect loop. Redirects are never followed by httpx; the loop is ours.

_log = get_logger(__name__)
USER_AGENT = "linkcheck/1 (link checker; reads headers and at most 64 KiB of the final page)"
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_KEPT_HEADERS = ("location", "content-type", "content-disposition")
_DEFAULT_PORTS = {"http": 80, "https": 443}


class StopReason(StrEnum):
    COMPLETE = "complete"
    BLOCKED = "blocked"
    UNREACHABLE = "unreachable"
    TIMED_OUT = "timed_out"
    TOO_MANY_REDIRECTS = "too_many_redirects"
    LOOP = "loop"
    BAD_LOCATION = "bad_location"
    NO_LOCATION = "no_location"
    CERT_INVALID = "cert_invalid"


CERT_INVALID_MESSAGE = "The certificate did not verify."

# --- Phase 2 (ADR-024): at most PAGE_MAX_BYTES of the final HTML page, raw, never decompressed.

PAGE_MAX_BYTES = 65536
PAGE_MAX_S = 2.0
PAGE_MAX_WIRE_BYTES = 4 * PAGE_MAX_BYTES  # chunk sizes and extensions included
PAGE_COMPRESSED = "The page was sent compressed, so it was not read."
PAGE_NOT_HTML = "The final address is not a web page (HTML), so it was not read."
PAGE_TOO_SLOW = "The page did not arrive in time, so it was not read."
PAGE_OFF = "Reading pages is turned off on this server, so the page was not read."

STOP_MESSAGES: dict[StopReason, str | None] = {
    StopReason.COMPLETE: None,
    StopReason.BLOCKED: BLOCKED_MESSAGE,
    StopReason.UNREACHABLE: "The site could not be reached, so the chain stopped there.",
    StopReason.TIMED_OUT: "The site took too long to answer (timed out), so the chain stopped.",
    StopReason.TOO_MANY_REDIRECTS: (
        f"The link redirected more than {MAX_HOPS} times (too many redirects), so it stopped."
    ),
    StopReason.LOOP: "The link redirects in a loop, so the chain stopped.",
    StopReason.BAD_LOCATION: "A redirect pointed to something that is not a web link.",
    StopReason.NO_LOCATION: "A redirect gave no address to go to, so the chain stopped.",
    StopReason.CERT_INVALID: CERT_INVALID_MESSAGE,
}

# --- Part 3 (T15): the certificate read, from the hop's own TLS connection (FR-09, ADR-016).

ISSUER_MAX_CHARS = 100


@dataclass(frozen=True)
class CertInfo:
    """Shown, never scored. `issuer` is None when the certificate names none (or only
    unprintable text); `age_days` is None when the start date is after `today`."""

    issuer: str | None
    not_before: date
    age_days: int | None


def _clean(text: str) -> str:
    # Cc and Cf: control characters and invisible format characters such as bidi overrides;
    # Zl and Zp: the line and paragraph separators U+2028 and U+2029.
    drop = ("Cc", "Cf", "Zl", "Zp")
    kept = "".join(ch for ch in text if unicodedata.category(ch) not in drop)
    return kept.strip()[:ISSUER_MAX_CHARS]


def cert_info(peercert: object, today: date) -> CertInfo | None:
    """Issuer organization (else common name) and start date from `SSLObject.getpeercert()`.
    Only a verified connection returns a non-empty dict; anything unexpected gives None."""
    if not isinstance(peercert, dict) or not peercert:
        return None
    try:
        names = {key: value for rdn in peercert.get("issuer", ()) for key, value in rdn}
        stamp = ssl.cert_time_to_seconds(peercert["notBefore"])
    except KeyError, TypeError, ValueError:
        return None
    issuer = _clean(str(names.get("organizationName") or names.get("commonName") or "")) or None
    not_before = datetime.fromtimestamp(stamp, UTC).date()
    age = (today - not_before).days
    return CertInfo(issuer=issuer, not_before=not_before, age_days=age if age >= 0 else None)


def _peer_cert(response: httpx.Response, today: date) -> CertInfo | None:
    """Read from the stream this response came on: no second connection. Plain http and
    MockTransport have no ssl_object, so None."""
    stream = response.extensions.get("network_stream")
    ssl_object = stream.get_extra_info("ssl_object") if stream is not None else None
    if ssl_object is None:
        return None
    return cert_info(ssl_object.getpeercert(), today)


def _is_cert_verification_error(exc: BaseException) -> bool:
    """httpcore and httpx wrap the ssl error in ConnectError; walk the cause chain."""
    seen: BaseException | None = exc
    for _ in range(10):
        if seen is None:
            return False
        if isinstance(seen, ssl.SSLCertVerificationError):
            return True
        seen = seen.__cause__ or seen.__context__
    return False


@dataclass(frozen=True)
class Hop:
    """One hop. `status` and `elapsed_ms` are None when the hop was blocked or not fetched.
    `headers` holds only the lower-cased `_KEPT_HEADERS`, for later checks; never the body.
    `certificate` is set only for a fetched https hop."""

    url: str  # display only
    host: str
    status: int | None
    elapsed_ms: int | None
    headers: dict[str, str] = field(default_factory=dict)
    flags: frozenset[str] = frozenset()
    certificate: CertInfo | None = None


@dataclass(frozen=True)
class TraceResult:
    """`certificate` is the last hop's, None when that hop was plain http or not fetched."""

    hops: list[Hop]
    final_host: str | None
    stop_reason: StopReason
    message: str | None
    elapsed_ms: int
    certificate: CertInfo | None = None
    page: bytes | None = None
    page_skip: str | None = None


class _Stop(Exception):
    def __init__(self, reason: StopReason) -> None:
        super().__init__(reason)
        self.reason = reason


def _display_url(link: ParsedLink) -> str:
    port = "" if _DEFAULT_PORTS[link.scheme] == link.port else f":{link.port}"
    return f"{link.scheme}://{link.host_ascii}{port}{link.path_and_query}"


def _host_header(link: ParsedLink) -> str:
    if _DEFAULT_PORTS[link.scheme] == link.port:
        return link.host_ascii
    return f"{link.host_ascii}:{link.port}"


def _next_link(current_url: str, location: str | None) -> ParsedLink:
    if location is None:
        raise _Stop(StopReason.NO_LOCATION)
    try:  # urljoin and urlsplit raise ValueError for broken brackets such as "http://[::1"
        target = urljoin(current_url, location.strip())
        scheme = urlsplit(target).scheme.lower()
    except ValueError:
        raise _Stop(StopReason.BAD_LOCATION) from None
    if scheme not in _DEFAULT_PORTS:
        raise _Stop(StopReason.BAD_LOCATION)
    try:
        return parse_link(target)
    except InvalidLink:
        raise _Stop(StopReason.BAD_LOCATION) from None


async def _resolve(
    link: ParsedLink, policy: AddressPolicy, resolver: Resolver, lookup_timeout: float
) -> Pinned:
    """The guard, in a worker thread so the chain cap can abandon a stuck lookup."""
    if link.idna_error or not link.host_ascii.isascii():
        raise HostUnreachable(link.host_ascii)
    call = partial(resolve_public, link.host_ascii, link.port, policy=policy, resolver=resolver)
    with anyio.fail_after(lookup_timeout):
        try:
            return await anyio.to_thread.run_sync(call, abandon_on_cancel=True)
        except (OSError, UnicodeError) as exc:
            raise HostUnreachable(link.host_ascii) from exc


def _cap_wire(response: httpx.Response) -> None:
    """End the read after PAGE_MAX_WIRE_BYTES off the socket. The page cap counts only body
    bytes, so chunk-extension padding (dropped by the HTTP parser) could otherwise keep the
    parser busy for the whole read time. ponytail: wraps httpcore 1.0's `network_stream`
    (pinned in requirements.txt); recheck on an httpcore upgrade, test_chunk_padding fails."""
    stream = response.extensions.get("network_stream")
    if stream is None:  # a test transport has no socket
        return
    real_read = stream.read
    wire = 0

    async def counted(max_bytes: int, timeout: float | None = None) -> bytes:
        nonlocal wire
        got = await real_read(max_bytes, timeout)
        wire += len(got)
        if wire > PAGE_MAX_WIRE_BYTES:
            raise httpx.ReadError("page wire cap")
        return got

    stream.read = counted


async def _read_page(response: httpx.Response, budget: float) -> tuple[bytes | None, str | None]:
    """Raw bytes of a 200 HTML body up to PAGE_MAX_BYTES or `budget` seconds. Returns
    (page, skip reason); partial bytes are kept when time or the connection runs out."""
    if not PAGE_READ:
        return None, PAGE_OFF
    media = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if media != "text/html":
        return None, PAGE_NOT_HTML
    if response.headers.get("content-encoding", "identity").strip().lower() != "identity":
        return None, PAGE_COMPRESSED
    _cap_wire(response)
    data = bytearray()
    timed_out = False
    try:
        with anyio.move_on_after(max(budget, 0)) as scope:
            async for chunk in response.aiter_raw():
                data += chunk[: PAGE_MAX_BYTES - len(data)]
                if len(data) >= PAGE_MAX_BYTES:
                    break
        timed_out = scope.cancelled_caught
    except httpx.TimeoutException:
        timed_out = True
    except (httpx.HTTPError, OSError) as exc:  # broke mid-body (ssl.SSLError is unmapped)
        _log.info("page_read_cut", error=type(exc).__name__, page_bytes=len(data))
    if data:
        return bytes(data), None
    return None, PAGE_TOO_SLOW if timed_out else None


async def _fetch(
    link: ParsedLink,
    pinned: Pinned,
    timeout: httpx.Timeout,
    transport: httpx.AsyncBaseTransport | None,
    today: date,
    deadline: float,
) -> tuple[int, dict[str, str], int, str | None, CertInfo | None, bytes | None, str | None]:
    """One GET to the pinned address. Returns (status, kept headers, elapsed ms, full Location,
    certificate of this connection, page bytes, page skip reason). Only a 200 body is read.

    Talks to the transport directly, not through httpx.AsyncClient: the client parses Location
    itself (even with follow_redirects off) and owns cookies, auth and environment proxies;
    none of that runs here. A fresh transport per hop, so no pooled connection (or its SNI)
    crosses hops. trust_env=False also ignores SSL_CERT_FILE and similar variables."""
    url = f"{link.scheme}://{pinned.address}:{pinned.port}{link.path_and_query}"
    request = httpx.Request(
        "GET",
        url,
        headers={
            "Host": _host_header(link),
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "identity",
        },
        extensions={"sni_hostname": pinned.host, "timeout": timeout.as_dict()},
    )
    hop_transport = transport or httpx.AsyncHTTPTransport(
        trust_env=False,
        retries=0,
        limits=httpx.Limits(max_connections=1, max_keepalive_connections=0),
    )
    async with hop_transport:
        started = time.perf_counter()
        response = await hop_transport.handle_async_request(request)
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        certificate = _peer_cert(response, today)  # before close, while the stream is open
        page, page_skip = None, None
        if response.status_code == 200:  # a 200 always ends the walk, so this is the final hop
            budget = min(PAGE_MAX_S, deadline - time.monotonic() - _DEADLINE_MARGIN_S)
            page, page_skip = await _read_page(response, budget)
        # Closing an unread stream drops the connection: redirect bodies are never read (ADR-006).
        await response.aclose()
    kept = {
        name: response.headers[name][:MAX_LINK_LENGTH]
        for name in _KEPT_HEADERS
        if name in response.headers
    }
    location = response.headers.get("location")
    return response.status_code, kept, elapsed_ms, location, certificate, page, page_skip


_DEADLINE_MARGIN_S = 0.1
_MIN_TIMEOUT_S = 0.05


def _within_deadline(timeout: httpx.Timeout, deadline: float) -> httpx.Timeout:
    """Clamp connect and read to the time left on the chain, so httpcore's own timeout fires
    first and closes the socket. Cancellation by fail_after (the backstop) is not an
    Exception, so httpcore would leave a half-open TLS socket for the garbage collector."""
    left = max(_MIN_TIMEOUT_S, deadline - time.monotonic() - _DEADLINE_MARGIN_S)
    return httpx.Timeout(
        connect=min(timeout.connect, left),
        read=min(timeout.read, left),
        write=min(timeout.write, left),
        pool=min(timeout.pool, left),
    )


async def _walk(
    link: ParsedLink,
    hops: list[Hop],
    *,
    policy: AddressPolicy,
    resolver: Resolver,
    transport: httpx.AsyncBaseTransport | None,
    timeout: httpx.Timeout,
    lookup_timeout: float,
    today: date,
    deadline: float,
    page_out: list[tuple[bytes | None, str | None]],
) -> StopReason:
    """Fill `hops` in place. Each hop is appended unfetched first, so a cancelled hop stays
    in the list with null status and elapsed time."""
    seen: set[str] = set()
    previous_scheme: str | None = None
    while True:
        url = _display_url(link)
        if url in seen:
            return StopReason.LOOP
        if len(hops) == MAX_HOPS:
            return StopReason.TOO_MANY_REDIRECTS
        seen.add(url)
        downgrade = previous_scheme == "https" and link.scheme == "http"
        previous_scheme = link.scheme
        flags = frozenset({"https_to_http"} if downgrade else ())
        hops.append(Hop(url=url, host=link.host_ascii, status=None, elapsed_ms=None, flags=flags))
        try:
            pinned = await _resolve(link, policy, resolver, lookup_timeout)
            hop_timeout = _within_deadline(timeout, deadline)
            fetched = await _fetch(link, pinned, hop_timeout, transport, today, deadline)
        except BlockedAddress:
            return StopReason.BLOCKED
        except HostUnreachable:
            return StopReason.UNREACHABLE
        except httpx.TimeoutException:
            return StopReason.TIMED_OUT
        except httpx.ConnectError as exc:
            if _is_cert_verification_error(exc):
                _log.info("trace_cert_invalid", host=link.host_ascii)
                return StopReason.CERT_INVALID
            return StopReason.UNREACHABLE
        except httpx.HTTPError, httpx.InvalidURL:
            return StopReason.UNREACHABLE
        except TimeoutError:
            raise  # the lookup cap in _resolve: trace() reports it as timed out
        except OSError:  # an error httpcore passes through unmapped, such as ssl.SSLError
            return StopReason.UNREACHABLE
        status, headers, elapsed_ms, location, certificate, page, page_skip = fetched
        hops[-1] = replace(
            hops[-1],
            status=status,
            elapsed_ms=elapsed_ms,
            headers=headers,
            certificate=certificate,
        )
        _log.info(
            "trace_hop",
            host=link.host_ascii,
            status=status,
            elapsed_ms=elapsed_ms,
            page_bytes=len(page) if page else 0,
        )
        page_out[:] = [(page, page_skip)]
        if status not in _REDIRECTS:
            return StopReason.COMPLETE
        try:
            link = _next_link(url, location)
        except _Stop as stop:
            return stop.reason


async def trace(
    link: ParsedLink | str,
    *,
    policy: AddressPolicy = STRICT,
    resolver: Resolver = system_resolver,
    transport: httpx.AsyncBaseTransport | None = None,
    connect_timeout: float = CONNECT_TIMEOUT_S,
    read_timeout: float = READ_TIMEOUT_S,
    lookup_timeout: float = LOOKUP_TIMEOUT_S,
    chain_timeout: float = CHAIN_TIMEOUT_S,
    today: date | None = None,
) -> TraceResult:
    """Walk the redirect chain by hand, re-running the address guard at every hop.

    `chain_timeout` is one wall-clock deadline over every lookup, connect, TLS handshake and
    header read. Raises InvalidLink only for a bad starting link and TypeError for a bad
    policy; every network problem ends the chain with a StopReason and the hops so far.
    `transport` exists for tests only (MockTransport, or a verifying transport that trusts a
    test CA). `today` (UTC date for the certificate age) is injected by tests only.
    """
    _check_policy(policy)
    today = today or datetime.now(UTC).date()
    start = parse_link(link) if isinstance(link, str) else link
    timeout = httpx.Timeout(
        connect=connect_timeout, read=read_timeout, write=read_timeout, pool=connect_timeout
    )
    started = time.monotonic()
    hops: list[Hop] = []
    page_out: list[tuple[bytes | None, str | None]] = [(None, None)]
    try:
        with anyio.fail_after(chain_timeout):
            reason = await _walk(
                start,
                hops,
                policy=policy,
                resolver=resolver,
                transport=transport,
                timeout=timeout,
                lookup_timeout=lookup_timeout,
                today=today,
                deadline=started + chain_timeout,
                page_out=page_out,
            )
    except TimeoutError:
        reason = StopReason.TIMED_OUT
    result = TraceResult(
        hops=hops,
        final_host=hops[-1].host if hops else None,
        stop_reason=reason,
        message=STOP_MESSAGES[reason],
        elapsed_ms=round((time.monotonic() - started) * 1000),
        certificate=hops[-1].certificate if hops else None,
        page=page_out[0][0] if reason is StopReason.COMPLETE else None,
        page_skip=page_out[0][1] if reason is StopReason.COMPLETE else None,
    )
    _log.info(
        "trace_done",
        host=result.final_host,
        stop_reason=str(reason),
        hops=len(hops),
        elapsed_ms=result.elapsed_ms,
        cert_issuer=result.certificate.issuer if result.certificate else None,
    )
    return result

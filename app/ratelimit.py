"""In-memory guards for the public route (FR-18, ADR-002, ADR-011). One instance only."""

import ipaddress
import math
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from app.config import (
    MAX_CONCURRENT_CHECKS,
    PER_CLIENT_CONCURRENT,
    PER_CLIENT_PER_MINUTE,
    SERVICE_PER_MINUTE,
    trusted_client_header,
)

WINDOW_S = 60.0
# An entry is created only when the service count admits it, so the table is bounded by that cap.
MAX_CLIENTS = SERVICE_PER_MINUTE
UNKNOWN_CLIENT = "unknown"
CONCURRENT_RETRY_AFTER_S = 1
_MAX_ADDRESS_CHARS = 45  # longest textual IPv6 address


class RateLimited(Exception):
    def __init__(self, cap: str, retry_after: int) -> None:
        super().__init__(f"{cap} limit reached")
        self.cap = cap
        self.retry_after = retry_after


def _normalise(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip(" \t")
    if len(value) > _MAX_ADDRESS_CHARS:
        return None
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        # A subscriber holds a /56 to /64; keying on single addresses or one /64 lets it rotate.
        return str(ipaddress.IPv6Network((int(address), 56), strict=False))
    return str(address)


def client_address(header_value: str | None, socket_address: str | None) -> str:
    """Key for the per-client count. The header counts only when one is configured and the socket
    peer is a non-global (proxy) hop; otherwise the socket address is used. A malformed header is
    ignored; no usable address fails closed into one shared bucket."""
    socket_key = _normalise(socket_address)
    if trusted_client_header() and _is_proxy_hop(socket_address):
        return _normalise(header_value) or socket_key or UNKNOWN_CLIENT
    return socket_key or UNKNOWN_CLIENT


def _is_proxy_hop(peer: str | None) -> bool:
    if not peer:
        return False
    try:
        address = ipaddress.ip_address(peer.strip(" \t"))
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return not address.is_global


class RateLimiter:
    # ponytail: fixed one-minute window (up to 2x burst across a boundary); sliding log if abused.
    def __init__(
        self,
        per_client: int = PER_CLIENT_PER_MINUTE,
        service: int = SERVICE_PER_MINUTE,
        max_concurrent: int = MAX_CONCURRENT_CHECKS,
        per_client_concurrent: int = PER_CLIENT_CONCURRENT,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._per_client = per_client
        self._service = service
        self._max_concurrent = max_concurrent
        self._per_client_concurrent = per_client_concurrent
        self._clock = clock
        self._lock = threading.Lock()
        self._window_start = clock()
        self._service_count = 0
        self._clients: dict[str, int] = {}
        self._running = 0
        self._client_running: dict[str, int] = {}

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @property
    def running(self) -> int:
        return self._running

    def _admit(self, client: str) -> None:
        with self._lock:
            now = self._clock()
            if now - self._window_start >= WINDOW_S:
                self._window_start = now
                self._service_count = 0
                self._clients = {}
            retry_after = max(1, math.ceil(self._window_start + WINDOW_S - now))
            count = self._clients.get(client, 0)
            if count >= self._per_client:
                raise RateLimited("client", retry_after)
            if self._client_running.get(client, 0) >= self._per_client_concurrent:
                raise RateLimited("client_concurrent", CONCURRENT_RETRY_AFTER_S)
            if self._service_count >= self._service:
                raise RateLimited("service", retry_after)
            if self._running >= self._max_concurrent:
                raise RateLimited("concurrent", CONCURRENT_RETRY_AFTER_S)
            self._clients[client] = count + 1
            self._client_running[client] = self._client_running.get(client, 0) + 1
            self._service_count += 1
            self._running += 1

    def _release(self, client: str) -> None:
        with self._lock:
            self._running -= 1
            left = self._client_running.get(client, 0) - 1
            if left > 0:
                self._client_running[client] = left
            else:
                self._client_running.pop(client, None)

    @contextmanager
    def acquire(self, client: str) -> Iterator[None]:
        """Admit one check or raise RateLimited; nothing queues. The running slot is held until
        the block exits, exception or not."""
        self._admit(client)
        try:
            yield
        finally:
            self._release(client)

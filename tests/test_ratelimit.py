import asyncio
import threading

import pytest

from app.config import (
    MAX_CONCURRENT_CHECKS,
    PER_CLIENT_CONCURRENT,
    PER_CLIENT_PER_MINUTE,
    SERVICE_PER_MINUTE,
    trusted_client_header,
)
from app.ratelimit import (
    CONCURRENT_RETRY_AFTER_S,
    MAX_CLIENTS,
    RateLimited,
    RateLimiter,
    client_address,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _admit(limiter: RateLimiter, client: str) -> None:
    with limiter.acquire(client):
        pass


def _refused(limiter: RateLimiter, client: str) -> RateLimited:
    with pytest.raises(RateLimited) as caught, limiter.acquire(client):
        pass
    return caught.value


def test_limits_come_from_config() -> None:
    assert (PER_CLIENT_PER_MINUTE, SERVICE_PER_MINUTE, MAX_CONCURRENT_CHECKS) == (10, 60, 10)
    assert MAX_CLIENTS == SERVICE_PER_MINUTE
    assert PER_CLIENT_CONCURRENT == 2


def test_eleventh_check_from_one_client_refused_with_retry_after() -> None:
    clock = FakeClock()
    limiter = RateLimiter(clock=clock)
    for _ in range(PER_CLIENT_PER_MINUTE):
        _admit(limiter, "203.0.113.1")
    clock.now += 15
    refused = _refused(limiter, "203.0.113.1")
    assert refused.cap == "client"
    assert refused.retry_after == 45


def test_client_over_its_limit_does_not_use_service_slots() -> None:
    limiter = RateLimiter(clock=FakeClock())
    for _ in range(PER_CLIENT_PER_MINUTE):
        _admit(limiter, "203.0.113.1")
    for _ in range(100):
        _refused(limiter, "203.0.113.1")
    for i in range(SERVICE_PER_MINUTE - PER_CLIENT_PER_MINUTE):
        _admit(limiter, f"198.51.100.{i}")


def test_sixty_first_service_check_refused_with_retry_after() -> None:
    clock = FakeClock()
    limiter = RateLimiter(clock=clock)
    for i in range(SERVICE_PER_MINUTE):
        _admit(limiter, f"198.51.100.{i}")
    clock.now += 59.5
    refused = _refused(limiter, "203.0.113.200")
    assert refused.cap == "service"
    assert refused.retry_after == 1


def test_eleventh_running_check_refused_with_retry_after() -> None:
    limiter = RateLimiter(clock=FakeClock())
    held = [limiter.acquire(f"198.51.100.{i}") for i in range(MAX_CONCURRENT_CHECKS)]
    for slot in held:
        slot.__enter__()
    refused = _refused(limiter, "203.0.113.1")
    assert refused.cap == "concurrent"
    assert refused.retry_after == CONCURRENT_RETRY_AFTER_S
    held[0].__exit__(None, None, None)
    _admit(limiter, "203.0.113.1")
    for slot in held[1:]:
        slot.__exit__(None, None, None)


def test_slot_released_after_exception() -> None:
    limiter = RateLimiter(clock=FakeClock())
    for i in range(MAX_CONCURRENT_CHECKS):
        with pytest.raises(RuntimeError), limiter.acquire(f"198.51.100.{i}"):
            raise RuntimeError("check blew up")
    assert limiter.running == 0
    _admit(limiter, "203.0.113.1")


def test_window_rolls_over_and_table_is_dropped() -> None:
    clock = FakeClock()
    limiter = RateLimiter(clock=clock)
    for i in range(SERVICE_PER_MINUTE):
        _admit(limiter, f"198.51.100.{i}")
    _refused(limiter, "198.51.100.0")
    clock.now += 60
    _admit(limiter, "198.51.100.0")
    assert limiter.client_count == 1


def test_table_never_exceeds_sixty_clients() -> None:
    limiter = RateLimiter(clock=FakeClock())
    for i in range(500):
        try:
            _admit(limiter, f"10.0.{i // 256}.{i % 256}")
        except RateLimited:
            pass
        assert limiter.client_count <= MAX_CLIENTS
    assert limiter.client_count == MAX_CLIENTS


def test_flood_of_new_addresses_cannot_reset_one_clients_count() -> None:
    clock = FakeClock()
    limiter = RateLimiter(clock=clock)
    for _ in range(PER_CLIENT_PER_MINUTE):
        _admit(limiter, "203.0.113.1")
    for i in range(1000):
        try:
            _admit(limiter, f"10.1.{i // 256}.{i % 256}")
        except RateLimited:
            pass
    clock.now += 30
    assert _refused(limiter, "203.0.113.1").cap == "client"


def test_concurrent_refusal_is_not_counted() -> None:
    limiter = RateLimiter(clock=FakeClock())
    held = [limiter.acquire(f"198.51.100.{i}") for i in range(MAX_CONCURRENT_CHECKS)]
    for slot in held:
        slot.__enter__()
    for _ in range(PER_CLIENT_PER_MINUTE + 5):
        _refused(limiter, "203.0.113.1")
    for slot in held:
        slot.__exit__(None, None, None)
    _admit(limiter, "203.0.113.1")


def test_thread_safety_admits_exactly_the_service_cap() -> None:
    limiter = RateLimiter(clock=FakeClock(), max_concurrent=1000)
    admitted: list[int] = []
    refused: list[int] = []
    lock = threading.Lock()
    start = threading.Barrier(40)

    def worker(n: int) -> None:
        start.wait()
        for k in range(5):
            try:
                _admit(limiter, f"10.2.{n}.{k}")
                outcome = admitted
            except RateLimited:
                outcome = refused
            with lock:
                outcome.append(1)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(admitted) == SERVICE_PER_MINUTE
    assert len(refused) == 200 - SERVICE_PER_MINUTE
    assert limiter.client_count == SERVICE_PER_MINUTE
    assert limiter.running == 0


def test_client_concurrent_cap_is_per_client() -> None:
    limiter = RateLimiter(clock=FakeClock())
    held = [limiter.acquire("203.0.113.1") for _ in range(PER_CLIENT_CONCURRENT)]
    for slot in held:
        slot.__enter__()
    refused = _refused(limiter, "203.0.113.1")
    assert refused.cap == "client_concurrent"
    assert refused.retry_after == CONCURRENT_RETRY_AFTER_S
    _admit(limiter, "203.0.113.2")
    held[0].__exit__(None, None, None)
    _admit(limiter, "203.0.113.1")
    held[1].__exit__(None, None, None)


def test_check_order_client_window_before_client_concurrent() -> None:
    limiter = RateLimiter(per_client=2, per_client_concurrent=2, clock=FakeClock())
    held = [limiter.acquire("203.0.113.1") for _ in range(2)]
    for slot in held:
        slot.__enter__()
    assert _refused(limiter, "203.0.113.1").cap == "client"
    for slot in held:
        slot.__exit__(None, None, None)


def test_table_bound_uses_the_instance_service_cap() -> None:
    limiter = RateLimiter(per_client=5, service=3, clock=FakeClock())
    for i in range(20):
        try:
            _admit(limiter, f"10.0.0.{i}")
        except RateLimited:
            pass
        assert limiter.client_count <= 3
    assert limiter.client_count == 3


def test_cancelled_task_releases_its_slot() -> None:
    limiter = RateLimiter(clock=FakeClock())

    async def scenario() -> None:
        entered = asyncio.Event()

        async def holder() -> None:
            with limiter.acquire("203.0.113.1"):
                entered.set()
                await asyncio.sleep(60)

        task = asyncio.create_task(holder())
        await entered.wait()
        assert limiter.running == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert limiter.running == 0


# Client address


@pytest.fixture
def header_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRUSTED_CLIENT_HEADER", " CF-Connecting-IP ")


@pytest.fixture(autouse=True)
def header_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRUSTED_CLIENT_HEADER", raising=False)


def test_trusted_header_setting_is_stripped_and_empty_means_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert trusted_client_header() is None
    monkeypatch.setenv("TRUSTED_CLIENT_HEADER", "  ")
    assert trusted_client_header() is None
    monkeypatch.setenv("TRUSTED_CLIENT_HEADER", " CF-Connecting-IP ")
    assert trusted_client_header() == "CF-Connecting-IP"


def test_header_ignored_when_setting_off() -> None:
    assert client_address("203.0.113.9", "10.0.0.2") == "10.0.0.2"
    assert client_address("203.0.113.9", "192.0.2.7") == "192.0.2.7"


@pytest.mark.usefixtures("header_on")
def test_header_ignored_when_peer_is_global() -> None:
    assert client_address("203.0.113.9", "1.1.1.1") == "1.1.1.1"
    assert client_address("203.0.113.9", "8.8.8.8") == "8.8.8.8"


@pytest.mark.usefixtures("header_on")
def test_header_used_when_setting_on_and_peer_is_private() -> None:
    assert client_address("8.8.4.4", "10.0.0.2") == "8.8.4.4"
    assert client_address("8.8.4.4", "127.0.0.1") == "8.8.4.4"
    assert client_address("  8.8.4.4\t", "10.0.0.2") == "8.8.4.4"


@pytest.mark.usefixtures("header_on")
def test_forged_header_from_global_peer_cannot_burn_another_bucket() -> None:
    limiter = RateLimiter(clock=FakeClock())
    victim = client_address("8.8.4.4", "10.0.0.2")
    for _ in range(PER_CLIENT_PER_MINUTE):
        _admit(limiter, client_address("8.8.4.4", "8.8.8.8"))
    _admit(limiter, victim)


def test_many_header_values_from_one_socket_share_one_bucket() -> None:
    limiter = RateLimiter(clock=FakeClock())
    for i in range(PER_CLIENT_PER_MINUTE):
        _admit(limiter, client_address(f"8.8.{i}.1", "8.8.8.8"))
    for i in range(100):
        key = client_address(f"9.9.{i}.1", "8.8.8.8")
        assert key == "8.8.8.8"
        assert _refused(limiter, key).cap == "client"


@pytest.mark.usefixtures("header_on")
def test_missing_header_falls_back_to_socket_address() -> None:
    assert client_address(None, "192.0.2.7") == "192.0.2.7"
    assert client_address("", "192.0.2.7") == "192.0.2.7"


@pytest.mark.usefixtures("header_on")
@pytest.mark.parametrize(
    "header",
    [
        "203.0.113.9, 198.51.100.1",
        "203.0.113.9,198.51.100.1",
        "203.0.113.9 198.51.100.1",
        "not-an-ip",
        "203.0.113.9:443",
        "[2001:db8::1]",
        "1" * 100_000,
        "203.0.113.9\x00",
        "0x7f.1",
        "2130706433",
    ],
)
def test_malformed_header_ignored(header: str) -> None:
    assert client_address(header, "10.0.0.2") == "10.0.0.2"


def test_ipv6_keyed_on_its_56_network() -> None:
    a = client_address(None, "2001:db8:1:200::1")
    b = client_address(None, "2001:DB8:1:2ff:ffff:ffff:ffff:ffff")
    assert a == b == "2001:db8:1:200::/56"
    assert client_address(None, "2001:db8:1:300::1") != a


def test_ipv4_mapped_ipv6_is_keyed_as_ipv4() -> None:
    assert client_address(None, "::ffff:203.0.113.9") == "203.0.113.9"


@pytest.mark.usefixtures("header_on")
def test_bad_or_missing_socket_address_fails_closed_to_one_bucket() -> None:
    assert client_address(None, None) == client_address("junk", "testclient") == "unknown"
    assert client_address("8.8.4.4", "testclient") == "unknown"

"""Address guard of app/check/trace.py (FR-16, FR-17, FR-26, ADR-005, ADR-018). No network."""

import dataclasses
import inspect
import socket
from collections.abc import Callable

import pytest

from app.check import trace
from app.check.trace import (
    BLOCKED_MESSAGE,
    STRICT,
    AddressPolicy,
    BlockedAddress,
    HostUnreachable,
    Pinned,
    is_public,
    resolve_public,
)

PUBLIC = "93.184.215.14"
SENTENCE = "This link points to a private or reserved address, so it was not fetched."


def fake_resolver(*answers: list[str]) -> Callable[[str, int], list[str]]:
    """Answer each call with the next list; records every call."""
    queue = list(answers)

    def resolve(host: str, port: int) -> list[str]:
        resolve.calls.append((host, port))
        return queue.pop(0)

    resolve.calls = []
    return resolve


def must_not_resolve(host: str, port: int) -> list[str]:
    raise AssertionError(f"resolver called for {host}")


# Address literals typed as the host: rejected without asking the resolver.
LITERAL_HOSTS = [
    "127.0.0.1",
    "10.0.0.5",
    "172.16.0.1",
    "192.168.1.1",
    "169.254.169.254",
    "169.254.0.1",
    "0.0.0.0",
    "0.1.2.3",
    "100.64.0.1",
    "100.127.255.255",
    "224.0.0.1",
    "239.255.255.250",
    "233.252.0.1",
    "255.255.255.255",
    "240.0.0.1",
    "192.0.2.1",
    "198.51.100.1",
    "203.0.113.1",
    "198.18.0.1",
    "192.0.0.1",
    "192.0.0.9",
    "192.0.0.10",
    "2130706433",
    "0177.0.0.1",
    "0x7f.0.0.1",
    "0x7f.1",
    "0x7f000001",
    "127.1",
    "127.0.1",
    "017700000001",
    "::1",
    "[::1]",
    "::ffff:127.0.0.1",
    "[::ffff:127.0.0.1]",
    "64:ff9b::7f00:1",
    "64:ff9b::808:808",
    "2606:4700::1",
    "8.8.8.010",
]


@pytest.mark.parametrize("host", LITERAL_HOSTS)
def test_address_literal_hosts_are_blocked(host: str) -> None:
    with pytest.raises(BlockedAddress) as err:
        resolve_public(host, 443, resolver=must_not_resolve)
    assert str(err.value) == SENTENCE


# Answers a resolver may give for an ordinary name.
BAD_ANSWERS = [
    ["127.0.0.1"],
    ["10.0.0.5"],
    ["169.254.169.254"],
    ["100.64.0.1"],
    ["0.0.0.0"],
    ["224.0.0.251"],
    ["255.255.255.255"],
    ["192.0.2.1"],
    ["::1"],
    ["::ffff:127.0.0.1"],
    ["64:ff9b::808:808"],
    ["2606:4700::1"],
    [PUBLIC, "10.0.0.5"],
    ["10.0.0.5", PUBLIC],
    [PUBLIC, "::1"],
    [PUBLIC, "not-an-address"],
]


@pytest.mark.parametrize("answers", BAD_ANSWERS)
def test_name_with_any_bad_answer_is_blocked(answers: list[str]) -> None:
    with pytest.raises(BlockedAddress) as err:
        resolve_public("example.com", 443, resolver=fake_resolver(answers))
    assert str(err.value) == SENTENCE


def test_blocked_sentence_is_the_fixed_one() -> None:
    assert BLOCKED_MESSAGE == SENTENCE
    assert str(BlockedAddress()) == SENTENCE


@pytest.mark.parametrize("port", [0, 22, 8080, 8443, 3000, 65535])
def test_other_ports_are_blocked_before_resolving(port: int) -> None:
    with pytest.raises(BlockedAddress):
        resolve_public("example.com", port, resolver=must_not_resolve)


@pytest.mark.parametrize("port", [80, 443])
def test_public_name_returns_pinned_address(port: int) -> None:
    resolver = fake_resolver([PUBLIC, "1.1.1.1"])
    pinned = resolve_public("example.com", port, resolver=resolver)
    assert pinned == Pinned(host="example.com", address=PUBLIC, port=port)
    assert resolver.calls == [("example.com", port)]


def test_public_address_literal_is_pinned_without_resolving() -> None:
    pinned = resolve_public("8.8.8.8", 443, resolver=must_not_resolve)
    assert pinned == Pinned(host="8.8.8.8", address="8.8.8.8", port=443)


def test_resolver_switch_uses_first_validated_answer_only() -> None:
    resolver = fake_resolver([PUBLIC], ["127.0.0.1"])
    pinned = resolve_public("rebind.example", 443, resolver=resolver)
    assert pinned.address == PUBLIC
    assert pinned.host == "rebind.example"
    assert len(resolver.calls) == 1


def test_no_answers_is_unreachable_not_blocked() -> None:
    with pytest.raises(HostUnreachable):
        resolve_public("example.com", 443, resolver=fake_resolver([]))


def test_resolver_failure_is_unreachable() -> None:
    def failing(host: str, port: int) -> list[str]:
        raise socket.gaierror("no such name")

    with pytest.raises(HostUnreachable):
        resolve_public("nope.example", 443, resolver=failing)


def test_system_resolver_asks_for_ipv4_only(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = {}

    def fake_getaddrinfo(host, port, family=0, type=0, *args, **kwargs):
        seen.update(host=host, port=port, family=family)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC, port))]

    monkeypatch.setattr(trace.socket, "getaddrinfo", fake_getaddrinfo)
    assert trace.system_resolver("example.com", 443) == [PUBLIC]
    assert seen == {"host": "example.com", "port": 443, "family": socket.AF_INET}


@pytest.mark.parametrize("address", ["8.8.8.8", "1.1.1.1", PUBLIC])
def test_is_public_accepts_global_ipv4(address: str) -> None:
    assert is_public(address)


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "224.0.0.1", "233.252.0.1", "100.64.0.1", "::ffff:8.8.8.8", "64:ff9b::808:808"],
)
def test_is_public_rejects(address: str) -> None:
    assert not is_public(address)


def test_strict_is_the_default_policy() -> None:
    for func in (is_public, resolve_public):
        param = inspect.signature(func).parameters["policy"]
        assert param.default is STRICT
        assert param.kind is inspect.Parameter.KEYWORD_ONLY
    assert STRICT == AddressPolicy()
    assert not STRICT.allow_loopback
    assert not STRICT.allow_any_port


def test_policy_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        STRICT.allow_loopback = True  # type: ignore[misc]


@pytest.mark.parametrize("policy", [{"allow_loopback": True}, "relaxed", True, None])
def test_policy_must_be_an_address_policy_object(policy: object) -> None:
    resolver = fake_resolver(["127.0.0.1"])
    with pytest.raises(TypeError):
        resolve_public("localhost", 443, policy=policy, resolver=resolver)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        is_public("127.0.0.1", policy=policy)  # type: ignore[arg-type]
    assert resolver.calls == []


def test_relaxed_policy_allows_loopback_on_any_port_only() -> None:
    relaxed = AddressPolicy(allow_loopback=True, allow_any_port=True)
    pinned = resolve_public("127.0.0.1", 54321, policy=relaxed, resolver=must_not_resolve)
    assert pinned.address == "127.0.0.1"
    for host in ["10.0.0.5", "169.254.169.254", "::1", "0.0.0.0", "2130706433"]:
        with pytest.raises(BlockedAddress):
            resolve_public(host, 54321, policy=relaxed, resolver=must_not_resolve)


def test_module_defines_no_relaxed_policy() -> None:
    policies = [v for v in vars(trace).values() if isinstance(v, AddressPolicy)]
    assert policies == [STRICT]

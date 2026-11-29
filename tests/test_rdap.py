"""Domain age lookup (PRD FR-08, US-15). MockTransport only: no live network."""

import asyncio
from datetime import date

import httpx
import pytest
import structlog

from app.check import rdap
from app.check.rdap import domain_age

TODAY = date(2026, 11, 17)
FULL_LINK = "https://evil.example.com/login?token=secret123"


@pytest.fixture(autouse=True)
def fresh_cache():
    rdap.clear_cache()
    yield
    rdap.clear_cache()


def rdap_body(registered: str | None) -> dict:
    events = [{"eventAction": "last changed", "eventDate": "2026-01-01T00:00:00Z"}]
    if registered:
        events.append({"eventAction": "registration", "eventDate": registered})
    return {"events": events}


def run(handler, domain: str = "example.com"):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def go():
        async with client:
            return await domain_age(domain, client=client, today=TODAY)

    return asyncio.run(go())


def answer(registered: str | None):
    return lambda request: httpx.Response(200, json=rdap_body(registered))


def test_recent_registration_is_flagged_medium_with_days():
    result = run(answer("2026-11-13T10:00:00Z"))
    assert result.status == "flagged"
    assert result.age_days == 4
    assert result.registered == date(2026, 11, 13)
    assert result.finding.check_id == "domain_age"
    assert result.finding.strength == "medium"
    assert result.finding.text == "This domain was registered 4 days ago, on 13 November 2026."
    assert result.reason is None


def test_old_domain_is_nothing_found():
    result = run(answer("1997-09-15T04:00:00Z"))
    assert result.status == "nothing_found"
    assert result.registered == date(1997, 9, 15)
    assert result.age_days > 365 * 28
    assert result.finding is None


@pytest.mark.parametrize(
    ("registered", "status", "days"),
    [("2026-10-19", "flagged", 29), ("2026-10-18", "nothing_found", 30)],
)
def test_boundary_at_thirty_days(registered, status, days):
    result = run(answer(registered + "T00:00:00Z"))
    assert (result.status, result.age_days) == (status, days)


def test_one_day_is_singular():
    assert run(answer("2026-11-16T00:00:00Z")).finding.text == (
        "This domain was registered 1 day ago, on 16 November 2026."
    )


@pytest.mark.parametrize("code", [404, 429, 500])
def test_http_errors_are_not_run(code):
    result = run(lambda request: httpx.Response(code))
    assert result.status == "not_run"
    assert result.age_days is None and result.finding is None
    assert result.reason


def test_timeout_is_not_run():
    def boom(request):
        raise httpx.ReadTimeout("slow", request=request)

    result = run(boom)
    assert result.status == "not_run"
    assert "too long" in result.reason


def test_network_error_is_not_run():
    def boom(request):
        raise httpx.ConnectError("down", request=request)

    assert run(boom).status == "not_run"


@pytest.mark.parametrize("content", [b"not json", b"[1, 2]", b'{"events": "x"}'])
def test_malformed_json_is_not_run(content):
    assert run(lambda request: httpx.Response(200, content=content)).status == "not_run"


def test_missing_registration_event_is_not_run():
    result = run(answer(None))
    assert result.status == "not_run"
    assert result.reason


def test_bad_date_is_not_run():
    assert run(answer("yesterday")).status == "not_run"


def test_request_carries_only_the_registrable_domain():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=rdap_body("2001-01-01T00:00:00Z"))

    run(handler, "example.com")
    assert [str(r.url) for r in seen] == ["https://rdap.org/domain/example.com"]
    assert "secret123" not in str(seen[0].url) and "evil" not in str(seen[0].url)
    assert not seen[0].content


def test_full_link_never_reaches_the_logs(capsys):
    from app.logs import configure_logging

    configure_logging()
    try:
        run(answer("2026-11-13T00:00:00Z"), "example.com")
        out = capsys.readouterr().out
    finally:
        structlog.reset_defaults()  # drop the captured stdout so later tests can log
    assert "example.com" in out
    assert "secret123" not in out and FULL_LINK not in out


def test_redirect_to_registry_is_followed():
    def handler(request):
        if request.url.host == "rdap.org":
            return httpx.Response(
                302, headers={"location": "https://rdap.verisign.com/com/v1/domain/example.com"}
            )
        assert request.url.host == "rdap.verisign.com"
        return httpx.Response(200, json=rdap_body("2026-11-13T00:00:00Z"))

    assert run(handler).status == "flagged"


def test_redirect_to_http_is_refused():
    calls = []

    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(
            302, headers={"location": "http://rdap.verisign.com/domain/example.com"}
        )

    result = run(handler)
    assert result.status == "not_run"
    assert calls == ["rdap.org"]


def test_redirect_loop_stops_after_three_hops():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(302, headers={"location": "https://rdap.org/domain/example.com"})

    assert run(handler).status == "not_run"
    assert len(calls) == 4  # first request plus three redirects


def test_ip_literal_host_is_not_run_without_a_request():
    def handler(request):
        raise AssertionError("no request expected")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def go():
        async with client:
            return await domain_age(None, client=client, today=TODAY)

    result = asyncio.run(go())
    assert result.status == "not_run"
    assert result.reason


def counting(registered="2026-11-13T00:00:00Z", code=200):
    calls: list[str] = []

    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(code, json=rdap_body(registered))

    return handler, calls


def test_second_call_for_same_domain_makes_no_request():
    handler, calls = counting()
    assert run(handler).status == "flagged"
    again = run(handler)
    assert len(calls) == 1
    assert again.status == "flagged" and again.age_days == 4


def test_cache_expires_after_24_hours(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(rdap, "_clock", lambda: now[0])
    handler, calls = counting()
    run(handler)
    now[0] += 24 * 3600 - 1
    run(handler)
    assert len(calls) == 1
    now[0] += 2
    run(handler)
    assert len(calls) == 2


def test_failures_are_not_cached():
    run(lambda request: httpx.Response(429))
    handler, calls = counting()
    assert run(handler).status == "flagged"
    assert len(calls) == 1


def test_cache_evicts_oldest_at_10000_entries():
    handler, calls = counting("1999-01-01T00:00:00Z")
    for i in range(10_001):
        run(handler, f"d{i}.com")
    calls.clear()
    run(handler, "d1.com")  # still cached
    assert calls == []
    run(handler, "d0.com")  # the oldest was evicted
    assert len(calls) == 1


@pytest.mark.parametrize(
    "location",
    [
        "https://127.0.0.1/domain/example.com",
        "https://[::1]/domain/example.com",
        "https://localhost/domain/example.com",
        "https://intranet/domain/example.com",
    ],
)
def test_redirect_to_unsafe_host_is_refused(location):
    calls = []

    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(302, headers={"location": location})

    result = run(handler)
    assert result.status == "not_run" and result.reason
    assert calls == ["rdap.org"]

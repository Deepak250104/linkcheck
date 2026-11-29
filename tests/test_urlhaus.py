"""URLhaus blocklist lookup (PRD FR-10, US-17). MockTransport only: no live network."""

import asyncio

import httpx
import pytest
import structlog

from app.check.urlhaus import blocklist_lookup

FAKE_KEY = "test-key-not-real-0123456789abcdef"
FULL_LINK = "https://evil.example.com/login?token=secret123"


@pytest.fixture(autouse=True)
def with_key(monkeypatch):
    monkeypatch.setenv("URLHAUS_AUTH_KEY", FAKE_KEY)


def run(handler, host: str = "evil.example.com", link: str | None = FULL_LINK):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def go():
        async with client:
            return await blocklist_lookup(link, host, client=client)

    return asyncio.run(go())


def answer(status: int = 200, **body):
    return lambda request: httpx.Response(status, json=body)


def test_listed_host_is_flagged_strong():
    result = run(answer(query_status="ok", url_count="3", urls=[{"url_status": "offline"}]))
    assert result.status == "flagged"
    assert result.finding.check_id == "blocklist"
    assert result.finding.strength == "strong"
    assert result.finding.text == "Listed on the URLhaus blocklist."
    assert result.reason is None


def test_online_or_offline_entries_both_count():
    result = run(answer(query_status="ok", url_count=1, urls=[{"url_status": "online"}]))
    assert result.status == "flagged"


def test_ok_with_zero_urls_is_nothing_found():
    assert run(answer(query_status="ok", url_count="0", urls=[])).status == "nothing_found"


@pytest.mark.parametrize("status", ["no_results", "invalid_host"])
def test_not_listed_answers_are_nothing_found(status):
    result = run(answer(query_status=status))
    assert result.status == "nothing_found"
    assert result.finding is None and result.reason is None


def test_no_key_makes_no_request(monkeypatch):
    monkeypatch.delenv("URLHAUS_AUTH_KEY")
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"query_status": "no_results"})

    result = run(handler)
    assert calls == []
    assert result.status == "not_run"
    assert result.reason == "Blocklist lookup is not set up on this server."


def test_only_host_and_auth_key_are_sent():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"query_status": "no_results"})

    run(handler)
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == "https://urlhaus-api.abuse.ch/v1/host/"
    assert request.headers["auth-key"] == FAKE_KEY
    assert request.content == b"host=evil.example.com"
    assert "secret123" not in str(request.url) + request.content.decode()
    assert not request.headers.get("cookie") and not request.headers.get("authorization")


def test_unauthorised_hides_the_key_everywhere(capsys):
    from app.logs import configure_logging

    configure_logging()
    try:
        result = run(lambda request: httpx.Response(401, text=f"bad key {FAKE_KEY}"))
        out = capsys.readouterr().out
    finally:
        structlog.reset_defaults()
    assert result.status == "not_run"
    assert result.finding is None
    assert FAKE_KEY not in (result.reason or "")
    assert FAKE_KEY not in out and "secret123" not in out and FULL_LINK not in out
    assert "evil.example.com" in out


@pytest.mark.parametrize("code", [403, 429, 500, 503])
def test_http_errors_are_not_run(code):
    result = run(lambda request: httpx.Response(code))
    assert result.status == "not_run"
    assert result.reason and FAKE_KEY not in result.reason


def test_timeout_is_not_run():
    def handler(request):
        raise httpx.ReadTimeout(f"timed out {FAKE_KEY}", request=request)

    result = run(handler)
    assert result.status == "not_run"
    assert "too long" in result.reason and FAKE_KEY not in result.reason


def test_connection_error_is_not_run():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    assert run(handler).status == "not_run"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>not json</html>"),
        httpx.Response(200, json=["not", "a", "dict"]),
        httpx.Response(200, json={"query_status": "http_post_expected"}),
        httpx.Response(200, json={"query_status": "ok", "url_count": "many"}),
        httpx.Response(200, json={}),
    ],
)
def test_odd_answers_are_not_run(response):
    result = run(lambda request: response)
    assert result.status == "not_run"
    assert result.finding is None and result.reason

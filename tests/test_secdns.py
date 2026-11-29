"""Cloudflare security DNS lookup (PRD FR-35, ADR-023). MockTransport only: no live network."""

import asyncio
import json

import httpx
import pytest
import structlog

from app.check.secdns import security_dns_lookup

HOST = "phishing.testcategory.com"
BLOCKED = {
    "Status": 0,
    "Answer": [{"name": HOST, "type": 1, "TTL": 60, "data": "0.0.0.0"}],
    "Comment": ["EDE(16): Censored"],
}
NORMAL = {"Status": 0, "Answer": [{"name": HOST, "type": 1, "TTL": 60, "data": "93.184.216.34"}]}
FAILED = "The security DNS lookup failed, so it was not checked."


def run(handler, host: str = HOST):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def go():
        async with client:
            return await security_dns_lookup(client, host)

    return asyncio.run(go())


def answer(body, status: int = 200):
    return lambda request: httpx.Response(status, json=body)


def test_blocked_answer_is_flagged_strong():
    result = run(answer(BLOCKED))
    assert result.status == "flagged"
    assert result.finding.check_id == "security_dns"
    assert result.finding.strength == "strong"
    assert result.finding.text == (
        "Cloudflare's security DNS blocks this site as dangerous (malware or phishing)."
    )
    assert result.reason is None


def test_normal_answer_is_nothing_found():
    result = run(answer(NORMAL))
    assert result.status == "nothing_found"
    assert result.finding is None and result.reason is None


def test_zero_address_without_comment_is_nothing_found():
    body = {"Status": 0, "Answer": BLOCKED["Answer"]}
    assert run(answer(body)).status == "nothing_found"


def test_comment_without_zero_address_is_nothing_found():
    body = {**NORMAL, "Comment": ["EDE(16): Censored"]}
    assert run(answer(body)).status == "nothing_found"


def test_status_3_is_nothing_found():
    assert run(answer({"Status": 3})).status == "nothing_found"


def test_http_500_is_not_run():
    result = run(lambda request: httpx.Response(500))
    assert result.status == "not_run" and result.reason == FAILED
    assert result.finding is None


@pytest.mark.parametrize("body", [b"[1, 2]", b"{}", b'{"Status": 0, "Answer": "x"}'])
def test_unreadable_shape_is_not_run(body):
    result = run(lambda request: httpx.Response(200, content=body))
    assert result.status == "not_run" and result.reason == FAILED


def test_invalid_json_is_not_run():
    result = run(lambda request: httpx.Response(200, content=b"not json"))
    assert result.status == "not_run" and result.reason == FAILED


def test_timeout_is_not_run():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    result = run(handler)
    assert result.status == "not_run"
    assert "did not answer in time" in result.reason


def test_connection_error_is_not_run():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    result = run(handler)
    assert result.status == "not_run" and result.reason == FAILED


@pytest.mark.parametrize("host", ["", "a" * 254])
def test_bad_host_makes_no_request(host):
    def handler(request):
        raise AssertionError("no request expected")

    assert run(handler, host).status == "not_run"


def test_request_shape_is_exact():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=NORMAL)

    run(handler)
    (request,) = seen
    assert request.method == "GET"
    assert request.url.scheme == "https" and request.url.host == "security.cloudflare-dns.com"
    assert request.url.path == "/dns-query"
    assert dict(request.url.params) == {"name": HOST, "type": "A"}
    assert request.headers["accept"] == "application/dns-json"
    assert not request.headers.get("cookie") and not request.headers.get("authorization")


def test_log_has_host_only(capsys):
    from app.logs import configure_logging

    configure_logging()
    try:
        run(answer(BLOCKED))
        out = capsys.readouterr().out
    finally:
        structlog.reset_defaults()
    # The module only ever receives a host, so the real guard is the line's shape: no extra field
    # (url, query, answer data) can carry more than the host.
    lines = [json.loads(line) for line in out.splitlines() if '"security_dns"' in line]
    assert len(lines) == 1
    assert lines[0]["host"] == HOST and lines[0]["status"] == "flagged"
    assert set(lines[0]) <= {"event", "host", "status", "error", "level", "timestamp", "request_id"}


@pytest.mark.parametrize("status", [1, 2, 5, True])
def test_resolver_error_status_is_not_run_not_a_clean_answer(status):
    result = run(answer({"Status": status}))
    assert (result.status, result.reason) == ("not_run", FAILED)

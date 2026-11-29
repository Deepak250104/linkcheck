"""The API (T19): TestClient only, every network piece is an injected fake.

Fakes are injected by replacing `app.main.check_link` with a wrapper around the real service; the
request can never choose them."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import main
from app.check import service
from app.check.rdap import AgeResult
from app.check.trace import STOP_MESSAGES, CertInfo, Hop, StopReason, TraceResult
from app.check.urlhaus import BlocklistResult
from app.logs import configure_logging
from app.ratelimit import RateLimiter

IDS = [
    "parse",
    "skeleton",
    "pairs",
    "typo",
    "mixed_scripts",
    "brand_position",
    "redirects",
    "domain_age",
    "certificate",
    "blocklist",
    "risky_action",
    "shared_hosting",
    "download",
    "nested_link",
    "security_dns",
    "page",
]
STATUSES = {"flagged", "nothing_found", "not_run", "info"}
HEADERS = {
    "content-security-policy": "default-src 'self'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "strict-transport-security": "max-age=31536000",
}
CERT = CertInfo(issuer="Let's Encrypt", not_before=date(2026, 11, 1), age_days=16)
LINK = "https://goodsite.com/"  # a neutral host: the typed host may contain letters we do not own


def hop(host: str, status: int | None = 200, **kw) -> Hop:
    return Hop(
        url=f"https://{host}/",
        host=host,
        status=status,
        elapsed_ms=None if status is None else 50,
        **kw,
    )


class Fakes:
    def __init__(self, hops=None, stop=StopReason.COMPLETE, trace_error=None):
        self.hops, self.stop, self.trace_error = hops, stop, trace_error

    async def trace(self, parsed):
        if self.trace_error:
            raise self.trace_error
        hops = self.hops or [hop(parsed.host_ascii, certificate=CERT)]
        return TraceResult(
            hops=hops,
            final_host=hops[-1].host,
            stop_reason=self.stop,
            message=STOP_MESSAGES[self.stop],
            elapsed_ms=100,
            certificate=CERT,
        )

    async def age(self, registrable, **_kw):
        return AgeResult("nothing_found", 4000, date(2015, 1, 1))

    async def block(self, url, host, **_kw):
        return BlocklistResult("nothing_found")

    async def secdns(self, client, host, **_kw):
        return BlocklistResult("nothing_found")


@pytest.fixture
def fakes(monkeypatch):
    f = Fakes()
    real = service.check_link

    async def fake_check(raw, follow=True):
        return await real(
            raw, follow, trace_fn=f.trace, age_fn=f.age, blocklist_fn=f.block, secdns_fn=f.secdns
        )

    monkeypatch.setattr(main, "check_link", fake_check)
    return f


@pytest.fixture(autouse=True)
def fresh_limiter(monkeypatch):
    monkeypatch.setattr(main, "limiter", RateLimiter())
    monkeypatch.delenv("TRUSTED_CLIENT_HEADER", raising=False)
    monkeypatch.delenv("URLHAUS_AUTH_KEY", raising=False)
    configure_logging()


@pytest.fixture
def client():
    with TestClient(main.app) as c:  # entering the block runs the lifespan (lists load)
        yield c


def post(client, link=LINK, **extra):
    return client.post("/api/check", json={"link": link, **extra})


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def assert_headers(response):
    for name, expected in HEADERS.items():
        assert response.headers.get(name) == expected, name


def test_200_shape(client, fakes):
    r = post(client)
    assert r.status_code == 200
    body = r.json()
    for key in (
        "request_id",
        "verdict",
        "hops",
        "final_host",
        "registrable_domain",
        "reasons",
        "facts",
        "not_checked",
        "checks",
        "duration_ms",
    ):
        assert key in body
    assert [c["id"] for c in body["checks"]] == IDS
    assert {c["status"] for c in body["checks"]} <= STATUSES
    assert {"domain_age_days", "cert_age_days"} <= body["facts"].keys()
    assert isinstance(body["duration_ms"], int)
    for h in body["hops"]:
        assert {"status", "elapsed_ms", "flags"} <= h.keys()
    assert body["request_id"]
    assert {"kind", "host", "registrable_domain", "sentence", "mono"} <= body["destination"].keys()
    assert body["destination"]["mono"] in body["destination"]["sentence"]
    assert r.headers["cache-control"] == "no-store"


def test_blocked_hop_has_null_status_and_elapsed(client, fakes):
    fakes.hops = [hop("goodsite.com"), hop("10.0.0.1", None)]
    fakes.stop = StopReason.BLOCKED
    last = post(client).json()["hops"][-1]
    assert last["status"] is None and last["elapsed_ms"] is None


@pytest.mark.parametrize(
    "link",
    ["ftp://goodsite.com/", "javascript:alert(1)", "https:///path", "https://", ""],
)
def test_422_for_bad_links(client, fakes, link):
    r = post(client, link)
    assert r.status_code == 422
    assert isinstance(r.json()["message"], str) and r.json()["message"]
    assert_headers(r)


def test_length_boundary(client, fakes):
    base = "https://goodsite.com/"
    assert post(client, base + "a" * (2048 - len(base))).status_code == 200
    too_long = post(client, base + "a" * (2049 - len(base)))
    assert too_long.status_code == 422 and too_long.json()["message"]


@pytest.mark.parametrize(
    "payload",
    [{"link": LINK, "extra": 1}, {"link": 5}, {}, {"link": LINK, "follow": "maybe"}, [1]],
)
def test_pydantic_failures_become_message_422(client, fakes, payload):
    r = client.post("/api/check", json=payload)
    assert r.status_code == 422
    assert set(r.json()) == {"message"} and isinstance(r.json()["message"], str)
    assert_headers(r)


def test_invalid_json_body_is_422(client, fakes):
    r = client.post("/api/check", content=b"{nope", headers={"content-type": "application/json"})
    assert r.status_code == 422 and "message" in r.json()


def test_eleventh_check_is_429_with_retry_after(client, fakes):
    for _ in range(10):
        assert post(client).status_code == 200
    r = post(client)
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) >= 1
    assert r.json()["message"]
    assert "safe" not in r.text.lower()
    assert_headers(r)
    assert r.headers["cache-control"] == "no-store"


def test_not_checked_never_empty(client, fakes):
    assert post(client).json()["not_checked"]
    assert post(client, follow=False).json()["not_checked"]


def test_the_word_safe_is_never_ours(client, fakes):
    # The typed host can contain those letters, so a neutral host is used: every string left in
    # the response (labels, reasons, details, not_checked) is ours.
    bodies = [post(client).json(), post(client, follow=False).json()]
    fakes.hops, fakes.stop = [hop("goodsite.com"), hop("10.0.0.1", None)], StopReason.BLOCKED
    bodies.append(post(client).json())
    fakes.trace_error = RuntimeError("down")
    bodies.append(post(client).json())
    for body in bodies:
        assert all("safe" not in s.lower() for s in strings(body))


def test_network_failure_is_200_never_500(client, fakes):
    fakes.trace_error = OSError("network is down")
    r = post(client)
    assert r.status_code == 200
    body = r.json()
    assert body["not_checked"]
    assert {c["id"]: c for c in body["checks"]}["redirects"]["status"] == "not_run"


def test_unexpected_error_is_a_plain_500_logged_once(client, monkeypatch, capsys):
    async def boom(raw, follow=True):
        raise RuntimeError("secret detail goodsite.com/private?token=abc")

    monkeypatch.setattr(main, "check_link", boom)
    r = post(client)
    assert r.status_code == 500
    assert set(r.json()) == {"message"}
    assert "secret detail" not in r.text and "RuntimeError" not in r.text
    assert_headers(r)
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines() if x.startswith("{")]
    errors = [x for x in lines if x.get("level") == "error"]
    assert len(errors) == 1 and errors[0]["request_id"]


def test_log_line_has_host_but_no_path_or_query(client, fakes, capsys):
    r = post(client, "https://goodsite.com/secretpath/deeper?token=abc123&x=1")
    assert r.status_code == 200
    out = capsys.readouterr().out
    lines = [json.loads(x) for x in out.splitlines() if x.startswith("{")]
    done = [x for x in lines if x.get("event") == "check_done"]
    assert len(done) == 1
    assert done[0]["host"] == "goodsite.com" and done[0]["request_id"] == r.json()["request_id"]
    for leaked in ("secretpath", "deeper", "token", "abc123"):
        assert leaked not in out


def test_request_id_is_cleared_between_requests(client, fakes):
    a, b = post(client).json()["request_id"], post(client).json()["request_id"]
    assert a and b and a != b


def test_healthz_ok_once_lists_loaded(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert_headers(r)


def test_healthz_503_when_lists_fail_to_load(monkeypatch):
    def broken():
        raise OSError("missing data file")

    monkeypatch.setattr(main, "load_lists", broken)
    with TestClient(main.app) as c:  # the app still starts
        r = c.get("/healthz")
    assert r.status_code == 503 and r.json() == {"ok": False}
    assert_headers(r)


def test_app_starts_without_urlhaus_key(monkeypatch):
    monkeypatch.delenv("URLHAUS_AUTH_KEY", raising=False)
    with TestClient(main.app) as c:
        assert c.get("/healthz").status_code == 200


def test_page_and_static_files(client):
    page = client.get("/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert_headers(page)
    for path in ("/static/style.css", "/static/app.js", "/static/favicon.svg"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert_headers(r)
    missing = client.get("/static/nope.css")
    assert missing.status_code == 404
    assert_headers(missing)


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_docs_routes_are_off(client, path):
    r = client.get(path)
    assert r.status_code == 404
    assert_headers(r)


def test_no_cors_headers(client, fakes):
    r = client.post("/api/check", json={"link": LINK}, headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_forged_header_does_not_change_the_bucket_when_none_is_trusted(fakes):
    with TestClient(main.app) as c:
        for i in range(10):
            r = c.post(
                "/api/check", json={"link": LINK}, headers={"CF-Connecting-IP": f"8.8.8.{i}"}
            )
            assert r.status_code == 200
        r = c.post("/api/check", json={"link": LINK}, headers={"CF-Connecting-IP": "8.8.4.4"})
        assert r.status_code == 429  # the TestClient peer is "testclient": one shared bucket


def test_trusted_header_separates_clients_behind_a_proxy(monkeypatch, fakes):
    monkeypatch.setenv("TRUSTED_CLIENT_HEADER", "CF-Connecting-IP")
    with TestClient(main.app, client=("10.0.0.1", 5000)) as c:  # a private proxy hop
        for _ in range(10):
            assert (
                c.post(
                    "/api/check", json={"link": LINK}, headers={"CF-Connecting-IP": "8.8.8.8"}
                ).status_code
                == 200
            )
        full = c.post("/api/check", json={"link": LINK}, headers={"CF-Connecting-IP": "8.8.8.8"})
        other = c.post("/api/check", json={"link": LINK}, headers={"CF-Connecting-IP": "8.8.4.4"})
    assert full.status_code == 429 and other.status_code == 200


def test_trusted_header_ignored_when_the_peer_is_public(monkeypatch, fakes):
    monkeypatch.setenv("TRUSTED_CLIENT_HEADER", "CF-Connecting-IP")
    with TestClient(main.app, client=("1.1.1.1", 5000)) as c:
        codes = [
            c.post(
                "/api/check", json={"link": LINK}, headers={"CF-Connecting-IP": f"8.8.8.{i}"}
            ).status_code
            for i in range(11)
        ]
    assert codes[-1] == 429


def test_lone_surrogate_gets_422_not_500(client, fakes):
    r = client.post(
        "/api/check",
        content=b'{"link":"http://goodsite.com/\\ud800","follow":false}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 422
    assert_headers(r)


def test_huge_body_is_refused_before_it_is_read(client, fakes):
    r = client.post(
        "/api/check",
        content=b'{"link":"' + b"a" * 100_000 + b'"}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413
    assert isinstance(r.json()["message"], str)
    assert_headers(r)


def test_long_link_field_is_422_even_below_the_body_cap(client, fakes):
    assert post(client, "https://goodsite.com/" + "a" * 3000).status_code == 422

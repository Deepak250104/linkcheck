import http.client
from urllib.parse import urlparse

from chain_server import chain_server


def _get(base: str, path: str) -> http.client.HTTPResponse:
    conn = http.client.HTTPConnection(urlparse(base).netloc, timeout=5)
    conn.request("GET", path)
    return conn.getresponse()


def test_chain_ends_with_200_and_hop1_sets_cookie() -> None:
    with chain_server() as base:
        assert _get(base, "/hop3").status == 200
        first = _get(base, "/hop1")
        assert first.status == 302
        assert first.getheader("Set-Cookie")
        assert first.getheader("Location") == f"{base}/hop2"

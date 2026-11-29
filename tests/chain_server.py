"""Local fixture server for the real-socket tracer tests. Binds 127.0.0.1 only."""

import gzip
import select
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

BIG_BYTES = 50 * 1024 * 1024
CHUNK = b"x" * 65536
HANG_SECONDS = 30.0
HTML = b"<html><head><title>Hello</title></head><body>hi</body></html>"
# path -> (content type, content encoding or None, body)
PAGES: dict[str, tuple[str, str | None, bytes]] = {
    "/page": ("text/html; charset=utf-8", None, HTML),
    "/page-identity": ("text/html", "identity", HTML),
    "/page-gz": ("text/html", "gzip", gzip.compress(HTML)),
    "/text": ("text/plain", None, b"plain words"),
    "/pdf": ("application/pdf", None, b"%PDF-1.4"),
}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:  # keep test output quiet
        pass

    def _base(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def _redirect(self, location: str, cookie: bool = False) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        if cookie:
            self.send_header("Set-Cookie", "session=abc123; Path=/")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        path = self.path
        recorded = getattr(self.server, "recorded", None)
        if recorded is not None:
            recorded.append((path, {k.lower(): v for k, v in self.headers.items()}))
        if path.startswith("/to?"):
            self._redirect(parse_qs(urlsplit(path).query)["l"][0])
        elif path.startswith("/n/"):
            left = int(path[3:])
            if left > 0:
                self._redirect(f"/n/{left - 1}")
            else:
                self._ok()
        elif path == "/stall":
            self._stall()
        elif path == "/hop1":
            self._redirect(f"{self._base()}/hop2", cookie=True)
        elif path == "/hop2":
            self._redirect(f"{self._base()}/hop3")
        elif path == "/relative":
            self._redirect("/hop3")
        elif path == "/loop":
            self._redirect(f"{self._base()}/loop")
        elif path == "/big":
            self._big()
        elif path == "/drip":
            self._drip()
        elif path == "/hop3":
            self._ok()
        elif path in PAGES:
            self._page(*PAGES[path])
        elif path == "/bightml":
            self._big("text/html")
        elif path == "/dribble":
            self._dribble()
        elif path == "/chunk-padding":
            self._chunk_padding()
        elif path == "/redirect-body":
            self._redirect_with_body(f"{self._base()}/page")
        else:
            self.send_error(404)

    def _ok(self) -> None:
        body = b"end of chain"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _wait_for_client_to_leave(self) -> None:
        deadline = time.monotonic() + HANG_SECONDS
        while time.monotonic() < deadline:
            # a readable socket with no pending request means EOF: the client left
            readable, _, _ = select.select([self.connection], [], [], 0.2)
            if readable:
                break
        self.close_connection = True

    def _stall(self) -> None:
        """Send nothing at all, not even a status line."""
        self._wait_for_client_to_leave()

    def _page(self, content_type: str, encoding: str | None, body: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        if encoding:
            self.send_header("Content-Encoding", encoding)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _chunk_padding(self) -> None:
        """Chunked HTML where every page byte carries 60 KB of chunk-extension padding."""
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        piece = b"1;" + b"e" * 60_000 + b"\r\nx\r\n"
        deadline = time.monotonic() + 5
        try:
            while time.monotonic() < deadline:
                self.wfile.write(piece)
        except OSError:  # client left: expected
            pass
        self.close_connection = True

    def _dribble(self) -> None:
        """An HTML page that arrives five bytes every 0.3 s and never ends."""
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", "100000")
        self.end_headers()
        deadline = time.monotonic() + HANG_SECONDS
        try:
            while time.monotonic() < deadline:
                self.wfile.write(b"<p>hi")
                self.wfile.flush()
                time.sleep(0.3)
        except OSError:  # client left: expected
            pass
        self.close_connection = True

    def _redirect_with_body(self, location: str) -> None:
        body = b"r" * 4096
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _big(self, content_type: str = "application/octet-stream") -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(BIG_BYTES))
        self.end_headers()
        sent = 0
        try:
            while sent < BIG_BYTES:
                part = CHUNK[: BIG_BYTES - sent]
                self.wfile.write(part)
                sent += len(part)
        except OSError:  # client closed early: expected when the body is never read
            self.close_connection = True

    def _drip(self) -> None:
        """A status line, then one header line every 0.3 s, never finishing the headers."""
        deadline = time.monotonic() + HANG_SECONDS
        try:
            self.wfile.write(b"HTTP/1.1 200 OK\r\n")
            while time.monotonic() < deadline:
                self.wfile.write(b"X-Drip: 1\r\n")
                time.sleep(0.3)
        except OSError:  # client left: expected
            self.close_connection = True
        self.close_connection = True


@contextmanager
def chain_server(record: list[tuple[str, dict[str, str]]] | None = None) -> Iterator[str]:
    """Start the fixture on an OS-chosen port; yield the base URL; stop on exit.
    `record`, when given, collects (path, lower-cased request headers) for every request."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.recorded = record
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()

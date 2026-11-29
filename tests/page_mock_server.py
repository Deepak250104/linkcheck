"""Mock for the page (T20): serves app/static and answers POST /api/check from tests/page_fixtures.

Local only (127.0.0.1). Pick the answer with a keyword in the link: scam, careful, clean, xss,
invalid (422), limit (429, Retry-After 12), boom (500), slow (clean after 12 s: wake line).
Run: .venv/bin/python tests/page_mock_server.py [port]   (default 8765)
"""

import json
import sys
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
FIXTURES = ROOT / "tests" / "page_fixtures"
FILES = {
    "scam": "likely_scam.json",
    "careful": "be_careful.json",
    "clean": "no_warning_signs.json",
    "xss": "xss_text.json",
    "slow": "no_warning_signs.json",
}
HEADERS = {
    "Content-Security-Policy": "default-src 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def end_headers(self) -> None:
        for name, value in HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def translate_path(self, path: str) -> str:
        return super().translate_path(path.removeprefix("/static"))

    def log_message(self, format: str, *args) -> None:  # never log the typed link
        return

    def _send_json(self, status: int, body: dict, extra: dict | None = None) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        if self.path != "/api/check":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        length = min(int(self.headers.get("Content-Length") or 0), 8192)
        try:
            link = str(json.loads(self.rfile.read(length)).get("link", "")).lower()
        except ValueError, AttributeError:
            self._send_json(422, {"message": "This does not look like a web link."})
            return
        if "invalid" in link:
            msg = "This does not look like a web link. Links must start with http or https."
            self._send_json(422, {"message": msg})
        elif "limit" in link:
            msg = "You are checking links too fast."
            self._send_json(429, {"message": msg}, {"Retry-After": "12"})
        elif "boom" in link:
            self._send_json(500, {"message": "boom"})
        else:
            key = next((k for k in FILES if k in link), "clean")
            if key == "slow":
                time.sleep(12)
            self._send_json(200, json.loads((FIXTURES / FILES[key]).read_text()))


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.serve_forever()

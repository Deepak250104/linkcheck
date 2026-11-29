"""Static page read (ADR-024): pure facts from at most 64 KiB of HTML. No I/O, never raises."""

import re
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlparse

from app.logs import get_logger

TITLE_MAX = 120
_log = get_logger("page")

RUN_DIALOG_WORDS = (
    "win+r",
    "win + r",
    "windows key + r",
    "windows+r",
    "windows + r",
    "⊞ + r",
    "⊞+r",
    "run dialog",
    "run box",
    "win+x",
    "win + x",
    "windows+x",
    "windows + x",
    "windows key + x",
)
PASTE_WORDS = ("ctrl+v", "ctrl + v", "paste")
SHELL_WORDS = ("powershell", "mshta", "cmd.exe", "cmd /c")
HUMAN_CHECK_WORDS = (
    "verify you are human",
    "i am not a robot",
    "i'm not a robot",
    "verification steps",
)
# A lure's script writes its shell command to the clipboard; a help page copies nothing, and
# an article's copy button copies text from the page, not a command held in the script.
CLIPBOARD_WORDS = ("clipboard", "execcommand")

# Browsers honour "5; url=x", "0;x", "0, 'x'" and "0 url=x". Matched from the start of the
# stripped, capped content with an open-ended last group, so a long attribute cannot make it
# backtrack (the old leading "\s*[\d.]*\s*" was quadratic on 60 KB of spaces).
_REFRESH_URL = re.compile(r"^[\d.]*(?:\s*[;,]\s*|\s+)(?:url\s*=\s*)?['\"]?([^'\"]+)", re.IGNORECASE)
_REFRESH_MAX = 2048


@dataclass(frozen=True)
class PageFacts:
    title: str | None
    password: bool
    form_hosts: tuple[str, ...]
    refresh: str | None
    clickfix: bool


EMPTY_PAGE = PageFacts(None, False, (), None, False)


def _http_url(value: str) -> tuple[str, str] | None:
    """(url, lowercased host) when value is an absolute http(s) URL, else None."""
    url = value.strip()
    if url.startswith("//"):  # scheme-relative: the browser keeps the page's scheme
        url = "https:" + url
    try:
        parts = urlparse(url)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    if any(c.isspace() or unicodedata.category(c).startswith("C") for c in host):
        return None  # the host is shown on the card: hidden characters could spoof it
    return url, host.lower()


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.title_seen = False
        self.in_title = False
        self.svg_depth = 0
        self.password = False
        self.form_hosts: list[str] = []
        self.refresh: str | None = None
        self.text: list[str] = []  # visible text only
        self.script: list[str] = []
        self.raw_tag: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "svg":
            self.svg_depth += 1
        elif tag == "title" and not self.title_seen and not self.svg_depth:
            self.title_seen = self.in_title = True
        elif tag == "input" and a.get("type", "").strip().lower() == "password":
            self.password = True
        elif tag in ("script", "style"):
            self.raw_tag = tag
        elif tag == "meta" and a.get("http-equiv", "").strip().lower() == "refresh":
            match = _REFRESH_URL.match(a.get("content", "")[:_REFRESH_MAX].strip())
            if match and self.refresh is None and _http_url(match.group(1)):
                self.refresh = _http_url(match.group(1))[0]  # type: ignore[index]
        action = a.get("action", "") if tag == "form" else a.get("formaction", "")
        found = _http_url(action) if tag in ("form", "button", "input") else None
        if found and found[1] not in self.form_hosts:
            self.form_hosts.append(found[1])

    def handle_endtag(self, tag: str) -> None:
        if tag == "svg" and self.svg_depth:
            self.svg_depth -= 1
        elif tag == "title":
            self.in_title = False
        if tag == self.raw_tag:
            self.raw_tag = None

    def handle_data(self, data: str) -> None:
        if self.raw_tag == "script":
            self.script.append(data)
        elif self.raw_tag != "style":
            self.text.append(data)
        if self.in_title:
            self.title_parts.append(data)


def _clean_title(parts: list[str]) -> str | None:
    kept = "".join(c for c in " ".join(parts) if not unicodedata.category(c).startswith("C"))
    title = " ".join(kept.split()).replace('"', "'")  # the card quotes the title
    if not title:
        return None
    return title if len(title) <= TITLE_MAX else title[: TITLE_MAX - 1] + "…"


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(w in text for w in words)


def _clickfix(text: str, script: str) -> bool:
    """The whole lure: visible text with a fake human check, the Run box or Terminal and a
    paste step, and a script holding both a clipboard write and a shell command. Each part
    alone is common on honest pages."""
    text, script = (" ".join(t.lower().split()) for t in (text, script))
    if not (_has(text, HUMAN_CHECK_WORDS) and _has(text, RUN_DIALOG_WORDS)):
        return False
    return _has(text, PASTE_WORDS) and _has(script, CLIPBOARD_WORDS) and _has(script, SHELL_WORDS)


def read_page(data: bytes) -> PageFacts:
    try:
        html = data.decode("utf-8", errors="replace").replace("\x00", "")
        parser = _Collector()
        try:
            parser.feed(html)
            parser.close()
        except Exception as exc:  # noqa: BLE001 - hostile input: keep what was gathered
            _log.warning("page_parse_stopped", error=type(exc).__name__)
        return PageFacts(
            _clean_title(parser.title_parts),
            parser.password,
            tuple(parser.form_hosts),
            parser.refresh,
            _clickfix("".join(parser.text), "".join(parser.script)),
        )
    except Exception:  # noqa: BLE001 - read_page never raises
        return EMPTY_PAGE

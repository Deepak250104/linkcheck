import json
from dataclasses import dataclass, field

import pytest
import structlog

from app.check.link_signals import (
    download,
    link_signals,
    nested_link,
    risky_action,
    shared_hosting,
)
from app.check.parse import parse_link
from app.logs import bind_request_id, clear_request_id, configure_logging


@dataclass
class FakeHop:
    headers: dict[str, str] = field(default_factory=dict)
    host: str = "example.com"
    url: str = "https://example.com/"


class FakeBrands:
    """Stand-in for app.check.brands, injected through the `brands` parameter."""

    def shared_hosts(self) -> set[str]:
        return {"abused.test"}

    def brand_for_token(self, token: str) -> str | None:
        return token if token in {"paypal", "microsoft"} else None

    def official_domains(self, brand: str) -> set[str]:
        return {"paypal": {"paypal.com"}, "microsoft": {"microsoft.com", "live.com"}}.get(
            brand, set()
        )

    def main_site(self, brand: str) -> str | None:
        return {"paypal": "paypal.com", "microsoft": "microsoft.com"}.get(brand)

    def well_known_names(self) -> set[str]:
        return {"paypal", "microsoft"}


@pytest.fixture(autouse=True)
def _logs():
    configure_logging()
    clear_request_id()
    bind_request_id("rid-test")
    yield
    clear_request_id()
    structlog.reset_defaults()  # drop the captured stdout so later tests can log


D = "https://discord.com/oauth2/authorize"
MS = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
GO = "https://accounts.google.com/o/oauth2/v2/auth"
GH = "https://github.com/login/oauth/authorize"

RISKY_FLAG = [
    (D + "?client_id=1&response_type=code&scope=identify%20guilds.join", "guilds.join"),
    (D + "?client_id=1&scope=identify+email", "email"),
    (D + "?client_id=1&scope=webhook.incoming", "webhook.incoming"),
    (D + "?client_id=1&scope=bot&permissions=8", "administrator"),
    (D + "?client_id=1&scope=bot%20applications.commands&permissions=2056", "administrator"),
    (D + "?client_id=1&response_type=token&scope=identify", "token"),
    ("https://microsoft.com/devicelogin", "device"),
    ("https://www.google.com/device", "device"),
    ("https://google.com/device", "device"),
    ("https://github.com/login/device", "device"),
    (MS + "?client_id=1&scope=openid%20offline_access", "offline_access"),
    (MS + "?client_id=1&scope=https%3A%2F%2Fgraph.microsoft.com%2Fmail.read", "mail.read"),
    (GO + "?client_id=1&scope=https%3A%2F%2Fmail.google.com%2F", "mail.google.com"),
    (GO + "?client_id=1&scope=https://www.googleapis.com/auth/drive", "auth/drive"),
    (GH + "?client_id=1&scope=repo%20user", "repo"),
    (GH + "?client_id=1&scope=delete_repo", "delete_repo"),
]


@pytest.mark.parametrize(("link", "word"), RISKY_FLAG)
def test_risky_action_flags(link: str, word: str) -> None:
    f = risky_action(parse_link(link))
    assert f is not None
    assert (f.check_id, f.strength) == ("risky_action", "medium")
    assert word in f.text.lower()


RISKY_NO = [
    "https://discord.com/channels/123/456",
    "https://discord.com/",
    "https://github.com/octocat/hello-world",
    D + "?client_id=1&scope=identify",
    D + "?client_id=1&scope=identify%20guilds",
    D + "?client_id=1&scope=bot&permissions=1",
    D + "?client_id=1",
    GH + "?client_id=1",
    GH + "?client_id=1&scope=read:org",
    GO + "?client_id=1&scope=openid%20email",
    MS + "?client_id=1&scope=openid",
    "https://discord.com/ra/abc123",  # unverified QR login pattern: not shipped
    "https://discord.com/api/oauth2/authorize?scope=guilds.join",  # unverified path
    "https://aka.ms/devicelogin",  # unverified alias
    "https://login.microsoftonline.com/common/oauth2/deviceauth",  # unverified
    "https://discord.com.evil.example/oauth2/authorize?scope=guilds.join",
    "https://example.com/device",
]


@pytest.mark.parametrize("link", RISKY_NO)
def test_risky_action_quiet(link: str) -> None:
    assert risky_action(parse_link(link)) is None


def test_discord_text_names_scopes() -> None:
    f = risky_action(parse_link(D + "?client_id=1&scope=identify%20guilds.join%20email"))
    assert f is not None
    assert "guilds.join" in f.text and "email" in f.text


@pytest.mark.parametrize(
    ("link", "strength", "word"),
    [
        ("https://x.pages.dev", "note", "pages.dev"),
        ("https://a.b.workers.dev/x", "note", "workers.dev"),
        ("https://abc.trycloudflare.com", "note", "trycloudflare.com"),
        ("https://abc.r2.dev", "note", "r2.dev"),
        ("https://octocat.github.io/hello/", "note", "github.io"),
        ("https://paypal-login.pages.dev", "medium", "official site is paypal"),
        ("https://www.paypal.com.vercel.app", "medium", "official site is paypal"),
    ],
)
def test_shared_hosting_flags(link: str, strength: str, word: str) -> None:
    f = shared_hosting(parse_link(link))
    assert f is not None
    assert (f.check_id, f.strength) == ("shared_hosting", strength)
    assert word in f.text


@pytest.mark.parametrize(
    "link",
    ["https://example.com", "https://www.paypal.com", "https://pages.dev", "https://1.2.3.4/"],
)
def test_shared_hosting_quiet(link: str) -> None:
    assert shared_hosting(parse_link(link)) is None


def test_shared_hosting_accepts_host_string() -> None:
    f = shared_hosting("x.pages.dev")
    assert f is not None and f.strength == "note"


def test_shared_hosts_list_behaves_like_private_suffix() -> None:
    b = FakeBrands()
    f = shared_hosting(parse_link("https://thing.abused.test"), brands=b)
    assert f is not None and f.strength == "note"
    f = shared_hosting(parse_link("https://microsoft-help.abused.test"), brands=b)
    assert f is not None and f.strength == "medium"


@pytest.mark.parametrize(
    "link",
    [
        "https://example.com/setup.exe",
        "https://example.com/files/a.pdf.exe",
        "https://example.com/a.scr?x=1",
        "https://example.com/a.msi",
        "https://example.com/a.BAT",
        "https://example.com/a.apk",
        "https://example.com/a.js",
        "https://example.com/a.jar",
        "https://example.com/a.exe%20",
        "https://example.com/a.exe.",
    ],
)
def test_download_path_flags(link: str) -> None:
    f = download(parse_link(link))
    assert f is not None
    assert (f.check_id, f.strength) == ("download", "medium")


def test_double_extension_text_says_disguised() -> None:
    f = download(parse_link("https://example.com/invoice.pdf.exe"))
    assert f is not None and "pdf" in f.text


@pytest.mark.parametrize(
    "link",
    [
        "https://example.com/a.pdf",
        "https://example.com/",
        "https://example.com/exe",
        "https://example.com/a?file=b.exe",  # query is not the path
        "https://example.com/readme.txt",
        "https://exe.example.com/",
    ],
)
def test_download_path_quiet(link: str) -> None:
    assert download(parse_link(link)) is None


@pytest.mark.parametrize(
    "headers",
    [
        {"content-disposition": 'attachment; filename="a.bin"'},
        {"content-disposition": "Attachment"},
        {"content-type": "application/octet-stream"},
        {"content-type": "application/x-msdownload; charset=binary"},
    ],
)
def test_download_hop_flags(headers: dict[str, str]) -> None:
    f = download(parse_link("https://example.com/get"), [FakeHop(), FakeHop(headers)])
    assert f is not None and f.strength == "medium"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"content-disposition": "inline"},
        {"content-type": "text/html; charset=utf-8"},
        {"content-type": "application/pdf"},
    ],
)
def test_download_hop_quiet(headers: dict[str, str]) -> None:
    assert download(parse_link("https://example.com/get"), [FakeHop(headers)]) is None


INNER = "https%3A%2F%2Fpaypa1.com%2Fsecret%2Fpath%3Ftoken%3Dabc123"


@pytest.mark.parametrize(
    "link",
    [
        "https://a.example/r?u=" + INNER,
        "https://a.example/r?url=https://paypa1.com/login",
        "https://a.example/out?x=1&redirect=https%3A%2F%2Fpaypa1.com",
        "https://a.example/go?next=HTTPS://paypa1.com/",
        "https://a.example/go?whatever=http%3A%2F%2Fpaypa1.com",
    ],
)
def test_nested_link_flags(link: str) -> None:
    f = nested_link(parse_link(link))
    assert f is not None
    assert (f.check_id, f.strength) == ("nested_link", "note")
    assert "paypa1.com" in f.text
    assert "secret" not in f.text and "abc123" not in f.text and "/" not in f.text.split("(")[0]


@pytest.mark.parametrize(
    "link",
    [
        "https://a.example/r?u=https%3A%2F%2Fwww.paypal.com%2Fsignin",  # official domain
        "https://a.example/r?u=https%3A%2F%2Flogin.live.com",  # official (live.com)
        "https://a.example/r?u=https%3A%2F%2Fa.example%2Fother",  # same registrable domain
        "https://a.example/r?u=%2Fhome",  # relative
        "https://a.example/r?u=ftp%3A%2F%2Fpaypa1.com",
        "https://a.example/r?u=not+a+link",
        "https://a.example/r?u=https%3A%2F%2F",  # unparsable inner
        "https://a.example/r",
        "https://a.example/r?u=",
    ],
)
def test_nested_link_quiet(link: str) -> None:
    assert nested_link(parse_link(link)) is None


def test_nested_link_uses_injected_brands_for_official() -> None:
    link = parse_link("https://a.example/r?u=https%3A%2F%2Flive.com%2Fx")
    assert nested_link(link, brands=FakeBrands()) is None


def test_nested_link_logs_inner_host_only(capsys) -> None:
    capsys.readouterr()
    nested_link(parse_link("https://a.example/r?u=" + INNER))
    out = capsys.readouterr().out
    assert "paypa1.com" in out and "rid-test" in out
    for leak in ("secret", "abc123", "token", "/path"):
        assert leak not in out
    for line in out.splitlines():
        assert json.loads(line)["request_id"] == "rid-test"


def test_nothing_is_fetched(monkeypatch) -> None:
    import socket

    def boom(*a, **k):
        raise AssertionError("network touched")

    monkeypatch.setattr(socket, "getaddrinfo", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    link_signals(parse_link("https://a.example/r?u=" + INNER + "&p=" + INNER))


def test_link_signals_runs_all_four_in_order() -> None:
    link = parse_link("https://paypal-login.pages.dev/a.exe?u=" + INNER)
    ids = [f.check_id for f in link_signals(link)]
    assert ids == ["shared_hosting", "download", "nested_link"]
    link = parse_link(D + "?client_id=1&scope=guilds.join&u=" + INNER)
    assert [f.check_id for f in link_signals(link)] == ["risky_action", "nested_link"]


def test_link_signals_quiet_for_plain_link() -> None:
    assert link_signals(parse_link("https://www.paypal.com/signin")) == []


def test_one_failing_check_does_not_raise(monkeypatch, capsys) -> None:
    import app.check.link_signals as mod

    def boom(parsed, *a, **k):
        raise RuntimeError("bad https://secret.example/private?x=1")

    monkeypatch.setattr(mod, "shared_hosting", boom)
    capsys.readouterr()
    found = link_signals(parse_link("https://example.com/a.exe"))
    assert [f.check_id for f in found] == ["download"]
    out = capsys.readouterr().out
    assert out.count("link_signal_failed") == 1
    assert "private" not in out and "x=1" not in out


def test_no_finding_says_safe() -> None:
    links = [link for link, _ in RISKY_FLAG] + [
        "https://paypal-login.pages.dev/invoice.pdf.exe?u=" + INNER,
        "https://x.pages.dev",
    ]
    for link in links:
        for f in link_signals(
            parse_link(link), [FakeHop({"content-type": "application/octet-stream"})]
        ):
            assert "safe" not in f.text.lower()

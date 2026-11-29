"""destination (FR-36): one sentence about where the link ends. Pure function, no network."""

import pytest

from app.check.destination import destination
from app.check.parse import parse_link
from app.check.trace import STOP_MESSAGES, Hop, StopReason, TraceResult
from app.check.types import Finding


def trace_to(*urls: str, stop: StopReason = StopReason.COMPLETE) -> TraceResult:
    hops = [Hop(url=u, host=u.split("/")[2], status=200, elapsed_ms=1) for u in urls]
    return TraceResult(hops, hops[-1].host, stop, STOP_MESSAGES[stop], 1)


def dest(link: str, *urls: str, follow: bool = True, findings=(), result="auto"):
    parsed = parse_link(link)
    if result == "auto":
        result = trace_to(*(urls or (link,))) if follow else None
    final = result.final_host if result and result.final_host else parsed.host_ascii
    return destination(parsed, result, follow, list(findings), final)


def test_not_followed():
    d = dest("https://example.com/a", follow=False)
    assert d.kind == "not_followed"
    assert d.sentence == "Not followed, so where it ends is unknown."
    assert d.mono is None and d.host == "example.com"


def test_stopped_uses_trace_message():
    result = trace_to("https://example.com/", stop=StopReason.BLOCKED)
    d = dest("https://example.com/", result=result)
    assert d.kind == "stopped"
    assert d.sentence == STOP_MESSAGES[StopReason.BLOCKED]


def test_stopped_when_trace_raised():
    d = dest("https://example.com/", result=None)
    assert d.kind == "stopped"
    assert d.sentence == "The link could not be followed, so where it ends is unknown."


def test_download_with_file_name_from_final_url():
    f = Finding("download", "medium", "x")
    d = dest(
        "https://bit.ly/x",
        "https://bit.ly/x",
        "https://cdn.example.net/a/invoice.exe?t=1#h",
        findings=[f],
    )
    assert d.kind == "download"
    assert d.sentence == "Starts a file download: invoice.exe"
    assert d.mono == "invoice.exe"


def test_download_file_name_falls_back_to_typed_url_and_caps_at_80():
    f = Finding("download", "medium", "x")
    name = "a" * 100 + ".exe"
    d = dest(f"https://example.com/{name}", "https://example.com/", findings=[f])
    assert d.mono == "…" + name[-79:] and len(d.mono) == 80


def test_download_without_file_name():
    f = Finding("download", "medium", "x")
    d = dest("https://example.com/get", findings=[f])
    assert d.sentence == "Starts a file download instead of showing a page."
    assert d.mono is None


def test_risky_device_page():
    f = Finding("risky_action", "medium", "x")
    d = dest("https://microsoft.com/devicelogin", findings=[f])
    assert d.kind == "risky_action"
    assert d.sentence == (
        "Opens a Microsoft device sign-in page, where a code you type signs someone else in."
    )
    assert d.mono is None


def test_risky_consent_page():
    f = Finding("risky_action", "medium", "x")
    link = "https://accounts.google.com/o/oauth2/v2/auth?scope=https://mail.google.com/&client_id=1"
    d = dest(link, findings=[f])
    assert d.sentence == "Opens a Google page that asks you to give an app access to your account."


def test_free_hosting():
    d = dest("https://abc.pages.dev/x")
    assert d.kind == "free_hosting"
    assert d.sentence == ("Ends on abc.pages.dev, a free hosting site where anyone can publish.")
    assert d.mono == "abc.pages.dev"


def test_official_site_after_a_short_link():
    d = dest("https://bit.ly/x", "https://bit.ly/x", "https://www.paypal.com/signin")
    assert d.kind == "official_site"
    assert d.sentence == "Ends at paypal.com, listed as PayPal's official site."
    assert d.mono == "paypal.com" and d.registrable_domain == "paypal.com"


def test_different_site():
    d = dest("https://bit.ly/x", "https://bit.ly/x", "https://login-rnicrosoft.com/a")
    assert d.kind == "different_site"
    assert d.sentence == (
        "Sends you on to login-rnicrosoft.com, a different site from the link you were given."
    )
    assert d.mono == "login-rnicrosoft.com"


def test_ip_literal_final_host_is_different_site_with_the_ip():
    d = dest("https://bit.ly/x", "https://bit.ly/x", "http://93.184.216.34/")
    assert d.kind == "different_site"
    assert d.mono == "93.184.216.34" and d.registrable_domain is None


def test_same_site():
    d = dest("https://example.com/a", "https://example.com/a", "https://www.example.com/b")
    assert d.kind == "same_site"
    assert d.sentence == "Ends at example.com, the same site as the link you were given."
    assert d.mono == "example.com"


def test_free_hosting_beats_different_site():
    d = dest("https://bit.ly/x", "https://bit.ly/x", "https://abc.pages.dev/")
    assert d.kind == "free_hosting"


def test_download_beats_everything_below_it():
    f = Finding("download", "medium", "x")
    r = Finding("risky_action", "medium", "x")
    d = dest("https://abc.pages.dev/setup.exe", findings=[r, f])
    assert d.kind == "download"


def test_risky_beats_free_hosting():
    f = Finding("risky_action", "medium", "x")
    d = dest("https://github.com/login/device", "https://abc.pages.dev/", findings=[f])
    assert d.kind == "risky_action"


def test_stopped_beats_download():
    f = Finding("download", "medium", "x")
    result = trace_to("https://example.com/a.exe", stop=StopReason.UNREACHABLE)
    assert dest("https://example.com/a.exe", findings=[f], result=result).kind == "stopped"


def test_not_followed_beats_download():
    f = Finding("download", "medium", "x")
    assert dest("https://example.com/a.exe", follow=False, findings=[f]).kind == "not_followed"


@pytest.mark.parametrize(
    "link", ["https://example.com/", "https://abc.pages.dev/", "https://paypal.com/"]
)
def test_no_sentence_says_safe(link):
    assert "safe" not in dest(link).sentence.lower()


DOWNLOAD = Finding("download", "medium", "x")


@pytest.mark.parametrize(
    ("path", "shown"),
    [
        ("/%E2%80%AEfdp.exe", "fdp.exe"),  # a right-to-left override would show "exe.pdf"
        ("/invoice⁦txt⁩.exe", "invoicetxt.exe"),
        ("/a%0Ab%00.exe", "ab.exe"),
        ("/report.exe%20%20", "report.exe"),
    ],
)
def test_file_name_drops_invisible_and_control_characters(path, shown):
    d = dest(f"https://example.com{path}", "https://example.com/", findings=[DOWNLOAD])
    assert (d.mono, d.sentence) == (shown, f"Starts a file download: {shown}")


def test_a_long_file_name_keeps_its_real_ending():
    name = "invoice.pdf" + "_" * 100 + ".exe"
    d = dest(f"https://example.com/{name}", "https://example.com/", findings=[DOWNLOAD])
    assert d.mono.endswith(".exe") and d.mono.startswith("…") and len(d.mono) == 80


@pytest.mark.parametrize("path", ["/..", "/a.", "/.", "/%E2%80%AE"])
def test_no_real_file_name_gives_the_plain_download_sentence(path):
    d = dest(f"https://example.com{path}", "https://example.com/", findings=[DOWNLOAD])
    assert (d.mono, d.sentence) == (None, "Starts a file download instead of showing a page.")


def test_typed_program_name_wins_over_the_final_script_name():
    d = dest(
        "https://example.com/x.exe",
        "https://example.com/x.exe",
        "https://cdn.example.net/dl.php",
        findings=[DOWNLOAD],
    )
    assert d.mono == "x.exe"


def test_official_site_typed_directly():
    d = dest("https://paypal.com/signin")
    assert d.kind == "official_site"
    assert d.sentence == "Ends at paypal.com, listed as PayPal's official site."
    assert d.mono == "paypal.com"


@pytest.mark.parametrize(
    ("link", "provider"),
    [
        ("https://github.com/login/device", "GitHub"),
        ("https://microsoft.com/devicelogin", "Microsoft"),
    ],
)
def test_risky_page_beats_official_site(link, provider):
    d = dest(link, findings=[Finding("risky_action", "medium", "x")])
    assert d.kind == "risky_action" and provider in d.sentence


@pytest.mark.parametrize(
    ("link", "urls", "findings"),
    [
        ("https://example.com/", (), ()),
        ("https://bit.ly/x", ("https://bit.ly/x", "https://abc.pages.dev/"), ()),
        ("https://bit.ly/x", ("https://bit.ly/x", "https://paypal.com/"), ()),
        ("https://bit.ly/x", ("https://bit.ly/x", "https://login-rnicrosoft.com/"), ()),
        ("https://bit.ly/x", ("https://bit.ly/x", "https://203.0.113.9/"), ()),
        ("https://example.com/a.exe", (), (DOWNLOAD,)),
    ],
)
def test_mono_is_always_part_of_the_sentence(link, urls, findings):
    d = dest(link, *urls, findings=findings)
    assert d.mono and d.mono in d.sentence


def test_screen_comes_from_the_page_facts():
    from app.check.page import PageFacts

    parsed = parse_link("https://example.com/")
    result = trace_to("https://example.com/")
    page = PageFacts("Hi", True, (), None, False)
    d = destination(parsed, result, True, [], "example.com", page)
    assert d.screen == "The page is titled “Hi” and asks for a password."
    assert destination(parsed, result, True, [], "example.com").screen is None

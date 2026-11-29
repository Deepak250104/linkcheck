"""parse_link cases (TESTING section 3, parse; US-01, FR-01, FR-14)."""

import pytest

from app.check.parse import parse_link
from app.check.types import InvalidLink


@pytest.mark.parametrize(
    "link",
    [
        "ftp://example.com/file",
        "javascript:alert(1)",
        "JavaScript:alert(1)",
        "mailto:a@example.com",
        "data:text/html,hi",
        "file:///etc/passwd",
        "",
        "   ",
        "http://",
        "https://[",
        "https://[::1",
        "https://[::1]x",
        "https://[zzzz]/",
        "https:///path",
        "https://a.example:99999/",
        "https://a.example:abc/",
        "https://a.example:0/",
        "https://exa mple.com/",
        "https://a.example:1:2/",
    ],
)
def test_rejected(link: str) -> None:
    with pytest.raises(InvalidLink) as err:
        parse_link(link)
    assert str(err.value)


def test_length_cap() -> None:
    ok = "https://a.example/" + "x" * (2048 - len("https://a.example/"))
    assert len(ok) == 2048
    assert parse_link(ok).host_ascii == "a.example"
    with pytest.raises(InvalidLink):
        parse_link(ok + "x")


def test_plain_https() -> None:
    p = parse_link("https://Example.com/a/b?q=1#frag")
    assert (p.scheme, p.host_ascii, p.host_unicode, p.port) == (
        "https",
        "example.com",
        "example.com",
        443,
    )
    assert p.path_and_query == "/a/b?q=1"
    assert not (p.has_credentials or p.is_ip_literal or p.assumed_scheme or p.idna_error)


def test_http_default_port_and_empty_path() -> None:
    p = parse_link("http://example.com")
    assert (p.scheme, p.port, p.path_and_query) == ("http", 80, "/")


def test_no_scheme_assumes_https() -> None:
    p = parse_link("bit.ly/x")
    assert (p.scheme, p.host_ascii, p.path_and_query, p.assumed_scheme) == (
        "https",
        "bit.ly",
        "/x",
        True,
    )
    assert parse_link("//bit.ly/x").assumed_scheme


def test_no_scheme_with_port() -> None:
    p = parse_link("example.com:8080/x")
    assert (p.host_ascii, p.port, p.assumed_scheme) == ("example.com", 8080, True)


def test_explicit_scheme_not_assumed() -> None:
    assert not parse_link("http://a.example").assumed_scheme


def test_upper_case_host() -> None:
    assert parse_link("HTTPS://MICROSOFT.COM/Path").host_ascii == "microsoft.com"
    assert parse_link("HTTPS://MICROSOFT.COM/Path").path_and_query == "/Path"


def test_trailing_dot() -> None:
    assert parse_link("https://example.com./x").host_ascii == "example.com"


@pytest.mark.parametrize(
    "link",
    ["<https://a.example>", "  <https://a.example>  ", '"https://a.example"', "https://a.example."],
)
def test_chat_punctuation(link: str) -> None:
    assert parse_link(link).host_ascii == "a.example"


def test_zero_width_removed() -> None:
    p = parse_link("https://exa​mple.com/⁠x")
    assert p.host_ascii == "example.com"
    assert p.path_and_query == "/x"


def test_credentials_flagged() -> None:
    p = parse_link("https://microsoft.com@evil.example")
    assert p.host_ascii == "evil.example"
    assert p.has_credentials
    assert parse_link("https://user:pw@evil.example:8443/").port == 8443


def test_backslash_does_not_hide_host() -> None:
    assert parse_link("https://evil.example\\@microsoft.com/").host_ascii == "evil.example"


@pytest.mark.parametrize(
    "link, host",
    [
        ("http://127.0.0.1/", "127.0.0.1"),
        ("http://[::1]/", "::1"),
        ("http://[::1]:8080/", "::1"),
        ("http://2130706433/", "2130706433"),
        ("http://0x7f.1/", "0x7f.1"),
        ("http://0x7f000001/", "0x7f000001"),
        ("http://0177.0.0.1/", "0177.0.0.1"),
        ("http://127.1/", "127.1"),
        ("http://0/", "0"),
        ("http://[::ffff:127.0.0.1]/", "::ffff:127.0.0.1"),
        ("http://999.1.1.1/", "999.1.1.1"),
    ],
)
def test_address_hosts_flagged(link: str, host: str) -> None:
    p = parse_link(link)
    assert p.is_ip_literal
    assert p.host_ascii == host
    assert not p.idna_error


def test_ipv6_port_parsed() -> None:
    assert parse_link("http://[::1]:8080/").port == 8080


def test_names_are_not_addresses() -> None:
    for host in ("example.com", "1password.com", "0x.example", "a1.example"):
        assert not parse_link(f"https://{host}/").is_ip_literal


def test_idna_unicode_host() -> None:
    p = parse_link("https://bücher.example/")
    assert p.host_ascii == "xn--bcher-kva.example"
    assert p.host_unicode == "bücher.example"
    p = parse_link("https://xn--bcher-kva.example/")
    assert p.host_unicode == "bücher.example"
    assert not p.idna_error


def test_idna_cyrillic_lookalike() -> None:
    p = parse_link("https://micrоsoft.com/")
    assert p.host_ascii.startswith("xn--")
    assert p.host_unicode == "micrоsoft.com"


def test_bad_xn_label_flagged_not_crash() -> None:
    p = parse_link("https://xn--a.example/")
    assert p.idna_error
    assert p.host_ascii == "xn--a.example"
    assert p.host_unicode == "xn--a.example"
    assert parse_link("https://xn--/").idna_error


def test_very_long_host_flagged_not_crash() -> None:
    p = parse_link("https://" + "a" * 1500 + ".example/")
    assert p.idna_error
    assert parse_link("https://" + "é" * 1500 + ".example/").idna_error


def test_underscore_host_ok() -> None:
    p = parse_link("https://my_site.example/")
    assert p.host_ascii == "my_site.example"
    assert not p.idna_error


@pytest.mark.parametrize(
    "link", ["http://" + "." * 5, "http://..", "https://@", "https://:80/", "​​", "<>", "https://[]/"]
)
def test_odd_inputs_never_crash(link: str) -> None:
    try:
        parse_link(link)
    except InvalidLink:
        pass


@pytest.mark.parametrize(
    "link",
    [
        "http://x.com/\ud800",
        "http://\ud800x.com/",
        "https://x.com/?q=\udfff",
        "http://.com",
        "https://.example.com/",
    ],
)
def test_lone_surrogate_and_leading_dot_are_rejected(link: str) -> None:
    with pytest.raises(InvalidLink):
        parse_link(link)

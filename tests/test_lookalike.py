import time
from pathlib import Path

import pytest

from app.check.lookalike import damerau_levenshtein, name_signals
from app.check.parse import parse_link

DATA = Path(__file__).resolve().parent.parent / "data" / "confusables.txt"
pytestmark = pytest.mark.skipif(
    not DATA.exists(), reason="data/confusables.txt missing: run scripts/fetch_data.py"
)

_OFFICIAL = {
    "microsoft": {"microsoft.com", "microsoftonline.com", "live.com"},
    "paypal": {"paypal.com"},
    "google": {"google.com", "google.co.uk"},
    "apple": {"apple.com", "icloud.com"},
    "amazon": {"amazon.com"},
    "facebook": {"facebook.com"},
    "netflix": {"netflix.com"},
    "dropbox": {"dropbox.com"},
}
_EXTRA_KNOWN = {"wikipedia", "yahoo", "ebay"}
_OFFICIAL["wikipedia"] = {"wikipedia.org"}


class FakeBrands:
    """Small stand-in for app.check.brands, injected through the `brands` parameter."""

    def well_known_names(self) -> set[str]:
        return set(_OFFICIAL) | _EXTRA_KNOWN

    def official_domains(self, brand: str) -> set[str]:
        return set(_OFFICIAL.get(brand.lower(), ()))

    def main_site(self, brand: str) -> str | None:
        official = _OFFICIAL.get(brand.lower(), set())
        return min(official, key=lambda d: (d.split(".")[0] != brand.lower(), d), default=None)

    def brand_for_token(self, token: str) -> str | None:
        return token.lower() if token.lower() in _OFFICIAL else None

    def shorteners(self) -> set[str]:
        return {"bit.ly"}


BRANDS = FakeBrands()


def run(link: str):
    p = parse_link(link)
    return name_signals(p.host_unicode, p.host_ascii, p.path_and_query, BRANDS)


def test_damerau_levenshtein() -> None:
    assert damerau_levenshtein("google", "google", 1) == 0
    assert damerau_levenshtein("google", "googel", 1) == 1  # swapped neighbours: one edit
    assert damerau_levenshtein("google", "goggle", 1) == 1
    assert damerau_levenshtein("google", "gogle", 1) == 1
    assert damerau_levenshtein("google", "gaagle", 1) == 2  # over the bound: bound + 1


# The five spec rows (TESTING section 3)
@pytest.mark.parametrize(
    ("link", "strength", "brand"),
    [
        ("rnicrosoft.com", "strong", "microsoft"),
        ("micrоsoft.com", "strong", "microsoft"),  # Cyrillic о
        ("paypa1.com", "strong", "paypal"),
        ("g00gle.com", "strong", "google"),
        ("vvikipedia.org", "strong", "wikipedia"),
    ],
)
def test_spec_rows(link: str, strength: str, brand: str) -> None:
    found = run(link)
    assert any(f.strength == strength and brand in f.text for f in found), found


# (link, strongest expected strength, brand named in the text)
MUST_FLAG = [
    ("rnicrosoft.com", "strong", "microsoft"),
    ("rnicr0soft.com", "strong", "microsoft"),
    ("micrоsoft.com", "strong", "microsoft"),
    ("аpple.com", "strong", "apple"),  # Cyrillic а
    ("αpple.com", "strong", "apple"),  # Greek alpha
    ("xn--pple-43d.com", "strong", "apple"),  # punycode of Cyrillic аpple
    ("paypa1.com", "strong", "paypal"),
    ("g00gle.com", "strong", "google"),
    ("amaz0n.com", "strong", "amazon"),
    ("faceb00k.com", "strong", "facebook"),
    ("netf1ix.com", "strong", "netflix"),
    ("vvikipedia.org", "strong", "wikipedia"),
    ("clropbox.com", "strong", "dropbox"),
    ("paypal.com.evil.example", "medium", "paypal"),
    ("microsoft.com.verify-account.xyz", "medium", "microsoft"),
    ("login.paypal.com.secure-pay.example", "medium", "paypal"),
    ("secure.paypal-login.example", "medium", "paypal"),
    ("microsoft-support.example", "medium", "microsoft"),
    ("evil.example/paypal/login", "medium", "paypal"),
    ("gogole.com", "medium", "google"),
    ("googel.com", "medium", "google"),
    ("goggle.com", "medium", "google"),
    ("gooogle.com", "medium", "google"),
    ("paypa.com", "medium", "paypal"),
    ("gооd-site.example", "medium", "alphabets"),  # Latin g,d with Cyrillic о
]


@pytest.mark.parametrize(("link", "strength", "word"), MUST_FLAG)
def test_must_flag(link: str, strength: str, word: str) -> None:
    found = run("https://" + link)
    assert found, link
    assert any(f.strength == strength and word in f.text for f in found), found
    assert not any(f.strength == "strong" for f in found) or strength == "strong"


MUST_NOT_FLAG = [
    "accounts.google.com",
    "mail.google.co.uk",
    "google.co.uk",
    "google.com",
    "microsoftonline.com",
    "login.microsoftonline.com",
    "www.paypal.com",
    "apple.com",
    "www.icloud.com",
    "wikipedia.org",
    "en.wikipedia.org",
    "example.com",
    "bakery-shop.example",
    "pay.com",  # short name
    "ape.com",  # short name
    "yahoo.com",
    "yahho.com",  # one typo of a 5-letter name: not caught (FR-04)
    "yaho.com",
    "mornings.example",
    "evil.example/about/us",
]


@pytest.mark.parametrize("link", MUST_NOT_FLAG)
def test_must_not_flag(link: str) -> None:
    assert run("https://" + link) == []


@pytest.mark.parametrize("link", ["http://192.168.1.1/paypal", "http://[::1]/", "http://8.8.8.8"])
def test_ip_literal_has_no_findings(link: str) -> None:
    assert run(link) == []


def test_official_domain_never_fires_even_with_brand_subdomain() -> None:
    assert run("https://paypal.paypal.com/microsoft/login") == []


def test_cyrillic_apple_reports_both_reasons() -> None:
    ids = {f.check_id for f in run("https://аpple.com")}
    assert "mixed_scripts" in ids
    assert {"same_look", "letter_pairs"} & ids


def test_mixed_scripts_without_brand_is_medium_only() -> None:
    found = run("https://gооd-site.example")
    assert [(f.check_id, f.strength) for f in found] == [("mixed_scripts", "medium")]


def test_neighbour_swap_five_vs_six_letters() -> None:
    assert run("https://googel.com")  # google: 6 letters
    assert run("https://yahoo.com") == []
    assert run("https://yaohoo.com") == []  # yahoo: 5 letters, not typo-checked


@pytest.mark.parametrize(
    ("link", "check_id", "strength", "brand"),
    [
        ("rnicrosoft-login.com", "same_look", "strong", "microsoft"),
        ("paypa1-secure.com", "same_look", "strong", "paypal"),
        ("g00gle-support.com", "same_look", "strong", "google"),
        ("micros0ft-account-verify.net", "same_look", "strong", "microsoft"),
        ("secure-googel.com", "typo", "medium", "google"),
    ],
)
def test_lookalike_part_of_hyphenated_name(
    link: str, check_id: str, strength: str, brand: str
) -> None:
    found = run("https://" + link)
    assert any(
        f.check_id == check_id and f.strength == strength and brand in f.text for f in found
    ), found
    part = link.split(".")[0].split("-")
    assert any(any(p in f.text for p in part) for f in found)


def test_hyphen_part_finding_names_the_part() -> None:
    texts = [f.text for f in run("https://rnicrosoft-login.com")]
    assert (
        "The name part rnicrosoft reads as microsoft, but the official site is microsoft.com."
        in texts
    )


def test_hyphenated_plain_words_do_not_fire() -> None:
    assert run("https://bakery-shop-online.example") == []
    assert run("https://my-yahho-blog.example") == []  # 5-letter brand: below typo threshold


def test_no_finding_says_safe() -> None:
    for link, *_ in MUST_FLAG:
        for f in run("https://" + link):
            assert "safe" not in f.text.lower()


def test_text_matches_copy_table() -> None:
    texts = [f.text for f in run("https://rnicrosoft.com")]
    assert (
        "The name rnicrosoft reads as microsoft, but the official site is microsoft.com." in texts
    )
    texts = [f.text for f in run("https://microsoft-support.example")]
    assert (
        "The brand name microsoft appears in microsoft-support.example, "
        "but the official site is microsoft.com." in texts
    )


@pytest.mark.parametrize("label", ["a" * 63, "rn" * 31 + "x", "0" * 63, "аb" * 31 + "c"])
def test_long_labels_finish_fast(label: str) -> None:
    start = time.perf_counter()
    run(f"https://{label}.{label}.example.com/" + "paypal/" * 200)
    assert time.perf_counter() - start < 0.5


@pytest.mark.parametrize(
    ("link", "site"),
    [
        ("https://amaz0n.com", "amazon.com"),
        ("https://paypa1.com", "paypal.com"),
        ("https://ebay-login.example", "ebay.com"),
    ],
)
def test_reason_names_the_first_listed_official_site_with_real_brand_data(
    link: str, site: str
) -> None:
    p = parse_link(link)
    found = name_signals(p.host_unicode, p.host_ascii, p.path_and_query)
    assert any(f"the official site is {site}." in f.text for f in found), found


@pytest.mark.parametrize(
    "link",
    [
        "https://example.com/blog/target-audience",
        "https://example.com/wise",
        "https://example.com/chase/ups",
        "https://example.com/how-to-book/booking-steam-visa",
    ],
)
def test_common_english_words_in_a_path_do_not_fire(link: str) -> None:
    p = parse_link(link)
    assert name_signals(p.host_unicode, p.host_ascii, p.path_and_query) == []


def test_distinctive_brand_in_a_path_still_fires_with_real_brand_data() -> None:
    p = parse_link("https://evil.example/paypal/login")
    found = name_signals(p.host_unicode, p.host_ascii, p.path_and_query)
    assert any(f.check_id == "brand_wrong_place" for f in found)


@pytest.mark.parametrize(
    ("host", "evidence"),
    [
        ("microsogt.com", "microsogt has g where microsoft has f"),
        ("gooogle.com", "gooogle has an extra o compared with google"),
        ("gogle.com", "gogle is missing the letter o compared with google"),
        ("googel.com", "the letters e and l are swapped compared with google"),
    ],
)
def test_typo_reason_names_the_differing_letters(host: str, evidence: str) -> None:
    texts = [f.text for f in run(f"https://{host}") if f.check_id == "typo"]
    assert texts and all(f"({evidence})" in t for t in texts), texts


def test_mixed_scripts_reason_names_the_odd_letter_and_alphabet() -> None:
    found = [f for f in run("https://аpple.com") if f.check_id == "mixed_scripts"]
    assert found and "(Cyrillic and Latin: the а is Cyrillic)" in found[0].text


@pytest.mark.parametrize("host", ["google.lk", "paypal.com.br", "target.xyz", "chase.xyz"])
def test_wrong_ending_on_a_country_ending_or_everyday_word_is_only_a_note(host: str) -> None:
    found = name_signals(host, host)  # real brand data
    assert [f.strength for f in found if f.check_id == "wrong_ending"] == ["note"], found
    assert not [f for f in found if f.strength in {"medium", "strong"}], found


def test_wrong_ending_on_a_generic_ending_is_medium() -> None:
    found = [f for f in name_signals("paypal.xyz", "paypal.xyz") if f.check_id == "wrong_ending"]
    assert [f.strength for f in found] == ["medium"]


@pytest.mark.parametrize("host", ["wise.github.io", "paypal.vercel.app", "stripe.github.io"])
def test_wrong_ending_skips_free_hosting_names(host: str) -> None:
    # shared_hosting already reports these; a second brand finding would stack into "scam"
    assert not [f for f in name_signals(host, host) if f.check_id == "wrong_ending"]


@pytest.mark.parametrize("host", ["google.tk", "google.me", "google.ws"])
def test_wrong_ending_on_any_country_ending_stays_a_note(host: str) -> None:
    # Brands own many country sites outside Tranco's top 10k (google.tk is rank 11,447); treating
    # .co/.io/.tk as generic added 6 held-out false alarms and caught no extra squats.
    found = [f for f in name_signals(host, host) if f.check_id == "wrong_ending"]
    assert [f.strength for f in found] == ["note"], found

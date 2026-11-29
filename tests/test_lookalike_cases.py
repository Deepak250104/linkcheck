"""Fixed lookalike case tables (ADR-018, FR-26, TESTING section 3), run against the real brand and
data files. Must-flag rows, must-not-flag rows, and known misses that stay `xfail(strict=True)`:
a miss that starts to be caught fails the suite and moves to the flagged table on purpose.
Rows are synthetic text; nothing is fetched."""

from pathlib import Path

import pytest

from app.check import brands
from app.check.lookalike import name_signals
from app.check.parse import parse_link
from app.check.psl import registrable_domain
from app.check.types import Finding

DATA = Path(__file__).resolve().parent.parent / "data"
_NEEDED = ("confusables.txt", "public_suffix_list.dat", "tranco_top20000.csv")
_MISSING = [name for name in _NEEDED if not (DATA / name).exists()]
pytestmark = pytest.mark.skipif(
    bool(_MISSING), reason=f"data files missing ({', '.join(_MISSING)}): run scripts/fetch_data.py"
)


def run(host: str) -> list[Finding]:
    link = parse_link(f"https://{host}/")
    return name_signals(link.host_unicode, link.host_ascii)


def flagged(host: str, brand: str) -> bool:
    return any(f.strength in {"medium", "strong"} and brand in f.text for f in run(host))


# (host, brand named in the reason). The first five are the spec rows (also in test_skeleton.py).
MUST_FLAG = [
    # spec rows
    ("rnicrosoft.com", "microsoft"),
    ("micrоsoft.com", "microsoft"),  # Cyrillic о
    ("paypa1.com", "paypal"),
    ("g00gle.com", "google"),
    ("vvikipedia.org", "wikipedia"),
    # same-look letters, pairs, digits, other alphabets
    ("rnicr0soft.com", "microsoft"),
    ("rnastercard.com", "mastercard"),
    ("paytrn.com", "paytm"),
    ("clropbox.com", "dropbox"),
    ("amaz0n.com", "amazon"),
    ("faceb00k.com", "facebook"),
    ("netf1ix.com", "netflix"),
    ("rob1ox.com", "roblox"),
    ("v1sa.com", "visa"),
    ("аpple.com", "apple"),  # Cyrillic а
    ("αpple.com", "apple"),  # Greek alpha
    ("gооgle.com", "google"),  # Cyrillic о twice
    ("раураl.com", "paypal"),  # Cyrillic р а у а
    ("xn--pple-43d.com", "apple"),  # punycode of Cyrillic аpple
    ("xn--pypal-4ve.com", "paypal"),  # punycode of paypаl
    # one letter away (names of 6 letters or more)
    ("gogle.com", "google"),
    ("googel.com", "google"),
    ("gooogle.com", "google"),
    ("microsft.com", "microsoft"),
    ("amazom.com", "amazon"),
    ("faceboook.com", "facebook"),
    ("linkedn.com", "linkedin"),
    ("netflx.com", "netflix"),
    ("paypall.com", "paypal"),
    ("spotfy.com", "spotify"),
    ("instagrm.com", "instagram"),
    ("shopfy.com", "shopify"),
    ("walmrat.com", "walmart"),
    ("dropbxo.com", "dropbox"),
    ("gthub.com", "github"),
    ("coinbse.com", "coinbase"),
    ("binace.com", "binance"),
    ("metamsk.com", "metamask"),
    ("whatsap.com", "whatsapp"),
    ("telegam.com", "telegram"),
    ("tikok.com", "tiktok"),
    ("discrod.com", "discord"),
    ("cloudflar.com", "cloudflare"),
    ("docusing.com", "docusign"),
    ("salesforc.com", "salesforce"),
    ("hdfcbnak.com", "hdfcbank"),
    ("icicbank.com", "icicibank"),
    ("wellsfarg.com", "wellsfargo"),
    ("bankofamerca.com", "bankofamerica"),
    ("capitalon.com", "capitalone"),
    ("mcafe.com", "mcafee"),
    ("godadyy.com", "godaddy"),
    # hyphen inside the name
    ("pay-pal.com", "paypal"),
    ("go-ogle.com", "google"),
    ("face-book.com", "facebook"),
    ("micro-soft.com", "microsoft"),
    # lookalike part inside a hyphenated name
    ("rnicrosoft-login.com", "microsoft"),
    ("paypa1-secure.com", "paypal"),
    ("g00gle-support.com", "google"),
    ("micros0ft-account-verify.net", "microsoft"),
    ("secure-googel.com", "google"),
    # brand as a subdomain of another site
    ("paypal.account-verify.com", "paypal"),
    ("google.secure-login.net", "google"),
    ("apple.id-check.org", "apple"),
    ("microsoft.com.verify-user.net", "microsoft"),
    ("amazon.order-help.com", "amazon"),
    ("netflix.billing-update.info", "netflix"),
    # brand plus a keyword
    ("paypal-login.com", "paypal"),
    ("google-secure.com", "google"),
    ("apple-support.com", "apple"),
    ("chase-secure.com", "chase"),
    ("usps-tracking.com", "usps"),
    ("fedex-delivery.net", "fedex"),
    ("netflix-billing.com", "netflix"),
    ("coinbase-wallet.com", "coinbase"),
    ("metamask-verify.io", "metamask"),
    ("sbi-netbanking.com", "sbi"),
    ("uber-login.com", "uber"),
    ("amazon-login.com", "amazon"),
    # wrong ending: the brand name under another ending (FR-33)
    ("paypal.xyz", "paypal"),
    ("google.xyz", "google"),
    ("netflix.top", "netflix"),
    ("apple.net", "apple"),
    ("amazon.org", "amazon"),
]

# Official or popular legitimate names: no medium or strong signal.
MUST_NOT_FLAG = [
    "accounts.google.com",
    "google.co.uk",
    "microsoftonline.com",
    "mail.google.com",
    "docs.google.com",
    "www.apple.com",
    "icloud.com",
    "login.microsoftonline.com",
    "outlook.com",
    "office365.com",
    "bing.com",
    "live.com",
    "signin.ebay.com",
    "www.paypal.com",
    "smile.amazon.com",
    "amazon.co.uk",
    "www.netflix.com",
    "secure.chase.com",
    "bankofamerica.com",
    "wise.com",
    "cash.app",
    "zoom.us",
    "proton.me",
    "youtu.be",
    "steampowered.com",
    "github.com",
    "gist.github.com",
    "en.wikipedia.org",
    "e-zpassny.com",
    "nhai.gov.in",
    "example.com",
    "bbc.co.uk",
    "nytimes.com",
    "stackoverflow.com",
    "mozilla.org",
    "python.org",
    "openai.com",
    "wordpress.com",
    "medium.com",
    "notion.so",
    "figma.com",
    "vercel.com",
    # false alarms of the first review: real service names, established domains (FR-32)
    "google-analytics.com",
    "cloudflare-dns.com",
    "media-amazon.com",
    "apple-dns.net",
    # typo-lookalikes of a brand that are real sites
    "carmax.com",
    "clover.com",
    "amazon.de",
    "amazon.in",
]

# What the name checks cannot catch by design or by the thresholds (listed in the README limits).
KNOWN_MISSES = [
    ("adbe.com", "missing letter in a 5-letter brand: below the typo threshold of 6"),
    ("appl.com", "missing letter in a 5-letter brand: below the typo threshold of 6"),
    ("chasse.com", "extra letter in a 5-letter brand: below the typo threshold of 6"),
    ("ubr.com", "3-letter name: below the minimum name length of 4"),
    ("ap-ple.com", "hyphen inside a 5-letter brand: below the typo threshold of 6"),
    ("pa-ytm.com", "hyphen inside a 5-letter brand: below the typo threshold of 6"),
    ("ub-er.com", "hyphen inside a 4-letter brand: below the typo threshold of 6"),
    ("eay.com", "missing letter in a 4-letter brand: below the typo threshold of 6"),
    ("paple.com", "swapped neighbours in a 5-letter brand: below the typo threshold of 6"),
    ("ebbay.com", "repeated letter in a 4-letter brand: below the typo threshold of 6"),
    ("acobe.com", "keyboard neighbour in a 5-letter brand: below the typo threshold of 6"),
]


@pytest.mark.parametrize(("host", "brand"), MUST_FLAG)
def test_must_flag(host: str, brand: str) -> None:
    assert flagged(host, brand), run(host)


@pytest.mark.parametrize("host", MUST_NOT_FLAG)
def test_must_not_flag(host: str) -> None:
    assert not [f for f in run(host) if f.strength in {"medium", "strong"}], run(host)


@pytest.mark.parametrize(
    ("host", "reason"),
    [pytest.param(h, r, marks=pytest.mark.xfail(strict=True, reason=r)) for h, r in KNOWN_MISSES],
)
def test_known_misses(host: str, reason: str) -> None:
    assert any(f.strength in {"medium", "strong"} for f in run(host))


def test_no_must_flag_host_is_an_established_domain() -> None:
    established = brands.established_domains()
    for host, _ in MUST_FLAG:
        assert registrable_domain(parse_link(f"https://{host}/").host_ascii) not in established, (
            host
        )


def test_wrong_ending_text() -> None:
    texts = [f.text for f in run("paypal.xyz") if f.check_id == "wrong_ending"]
    assert texts == [
        "The name paypal belongs to PayPal, but this domain ends in .xyz. "
        "PayPal's official site is paypal.com."
    ]
    assert [f.strength for f in run("paypal.xyz") if f.check_id == "wrong_ending"] == ["medium"]

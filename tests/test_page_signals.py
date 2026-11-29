"""page_signals: findings and the screen sentence from PageFacts (FR-31, ADR-024). Pure."""

import pytest

from app.check.page import EMPTY_PAGE, PageFacts
from app.check.page_signals import page_signals, refresh_link, screen_sentence


class FakeBrands:
    def __init__(self, established=frozenset()):
        self._established = established

    def brand_for_token(self, token):
        return {"paypal": "PayPal", "wise": "Wise"}.get(token.lower())

    def brand_for_domain(self, domain):
        return "PayPal" if domain == "paypal.com" else None

    def main_site(self, brand):
        return "paypal.com" if brand == "PayPal" else None

    def established_domains(self):
        return self._established


def facts(**kw) -> PageFacts:
    return PageFacts(**{**EMPTY_PAGE.__dict__, **kw})


def ids(found):
    return {f.check_id: f for f in found}


def run(page, reg="evil-site.xyz", brands=None):
    return page_signals(page, reg, brands or FakeBrands())


def test_clickfix_is_strong():
    f = ids(run(facts(clickfix=True)))["page_clickfix"]
    assert f.strength == "strong" and f.about == "evil-site.xyz"
    assert f.text.startswith("This page tells you to open the Windows Run box")


def test_brand_in_title_is_medium_and_names_official_site():
    f = ids(run(facts(title="Sign in to PayPal")))["page_brand"]
    assert f.strength == "medium"
    assert f.text == (
        "The page title “Sign in to PayPal” names PayPal, but evil-site.xyz is not "
        "PayPal's official site (paypal.com)."
    )


def test_title_without_brand_or_without_title_has_no_brand_finding():
    assert not run(facts(title="My cat photos"))
    assert not run(facts(title=None))


def test_everyday_word_brand_in_title_says_nothing():
    assert not run(facts(title="Wise choices for your money"))


def test_password_alone_is_a_note():
    f = ids(run(facts(password=True)))["page_password"]
    assert f.strength == "note" and f.text == "This page asks for a password."


def test_form_to_another_site_is_note_without_password_medium_with():
    page = facts(form_hosts=("pay.other-site.com",))
    f = ids(run(page))["page_form"]
    assert f.strength == "note"
    assert (
        f.text == "A form on this page sends what you type to pay.other-site.com, a different site."
    )
    assert (
        ids(run(facts(form_hosts=("pay.other-site.com",), password=True)))["page_form"].strength
        == "medium"
    )


def test_form_to_the_same_site_is_ignored():
    assert not run(facts(form_hosts=("login.evil-site.xyz",)))


@pytest.mark.parametrize("reg", ["paypal.com", "bigsite.com"])
def test_official_and_established_domains_get_no_page_finding(reg):
    page = facts(clickfix=True, title="PayPal", password=True, form_hosts=("x.other.com",))
    assert run(page, reg, FakeBrands(frozenset({"bigsite.com"}))) == []


def test_refresh_link_parses_other_site_and_ignores_same_or_trusted():
    assert refresh_link(facts(refresh="https://go.other.com/a?b=1"), "evil-site.xyz", FakeBrands())
    assert (
        refresh_link(facts(refresh="https://evil-site.xyz/x"), "evil-site.xyz", FakeBrands())
        is None
    )
    assert refresh_link(facts(refresh="https://other.com/"), "paypal.com", FakeBrands()) is None
    assert refresh_link(facts(refresh="https://[bad"), "evil-site.xyz", FakeBrands()) is None
    assert refresh_link(EMPTY_PAGE, "evil-site.xyz", FakeBrands()) is None


@pytest.mark.parametrize(
    ("page", "sentence"),
    [
        (
            facts(clickfix=True, title="X", password=True),
            "The page tells you to paste a command into Windows.",
        ),
        (facts(title="Hi", password=True), "The page is titled “Hi” and asks for a password."),
        (facts(title="Hi"), "The page is titled “Hi”."),
        (facts(password=True), "The page asks for a password."),
        (EMPTY_PAGE, None),
        (None, None),
    ],
)
def test_screen_sentence(page, sentence):
    assert screen_sentence(page) == sentence


def test_no_text_says_safe():
    page = facts(clickfix=True, title="PayPal", password=True, form_hosts=("a.other.com",))
    for f in run(page):
        assert "safe" not in f.text.lower()


def test_ip_final_host_names_the_address_and_ignores_a_form_to_itself():
    page = facts(title="PayPal login", password=True, form_hosts=("1.2.3.4",))
    found = ids(run(page, reg="1.2.3.4"))
    assert "None" not in found["page_brand"].text and "1.2.3.4" in found["page_brand"].text
    assert found["page_brand"].about == "1.2.3.4"
    assert "page_form" not in found


def test_screen_never_says_clickfix_on_a_trusted_site():
    page = facts(clickfix=True, title="Run box help")
    brands = FakeBrands(established=frozenset({"wikipedia.org"}))
    assert screen_sentence(page, "wikipedia.org", brands) == "The page is titled “Run box help”."
    assert screen_sentence(page, "evil-site.xyz", brands) == (
        "The page tells you to paste a command into Windows."
    )

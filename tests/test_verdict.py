"""Verdict rule (PRD FR-11, US-09, FR-22; ARCHITECTURE Signal/CheckResult)."""

import re

import pytest

from app.check import verdict as verdict_module
from app.check.types import Finding
from app.check.verdict import LABELS, combine, stack

STRONG = Finding("skeleton", "strong", "The name imitates microsoft.com.")
MEDIUM = Finding("domain_age", "medium", "The domain was registered 3 days ago.")
MEDIUM_2 = Finding("download", "medium", "The link downloads a file.")
NOTE = Finding("certificate", "note", "Certificate issued by Let's Encrypt.")
SCRIPT_LINE = (
    "This checker does not run page scripts, so a redirect made by a script can be missed."
)


@pytest.mark.parametrize(
    ("findings", "level", "label"),
    [
        ([STRONG], "likely_scam", "Likely a scam"),
        ([MEDIUM], "be_careful", "Be careful"),
        ([], "no_warning_signs", "No warning signs found"),
        ([STRONG, MEDIUM], "likely_scam", "Likely a scam"),
        ([MEDIUM, STRONG], "likely_scam", "Likely a scam"),
        ([MEDIUM, MEDIUM_2], "be_careful", "Be careful"),  # a rule, not a score (FR-11)
        ([NOTE], "no_warning_signs", "No warning signs found"),
        ([NOTE, MEDIUM], "be_careful", "Be careful"),
    ],
)
def test_levels_and_labels(findings, level, label):
    v = combine(findings, [SCRIPT_LINE])
    assert (v.level, v.label) == (level, label)


def test_reasons_strongest_first_then_notes_stable():
    other_strong = Finding("pairs", "strong", "Two letters look like one.")
    found = [NOTE, MEDIUM, other_strong, STRONG, MEDIUM_2]
    v = combine(found, [])
    assert list(v.reasons) == [other_strong, STRONG, MEDIUM, MEDIUM_2, NOTE]


def test_reasons_deduplicated_by_text():
    dup = Finding("typo", "strong", STRONG.text)
    v = combine([STRONG, dup, MEDIUM, MEDIUM], [])
    assert list(v.reasons) == [STRONG, MEDIUM]


def test_not_checked_passed_through_with_no_findings():
    lines = [
        SCRIPT_LINE,
        "The link was not followed, so its redirects and certificate were not checked.",
    ]
    v = combine([], lines)
    assert v.label == "No warning signs found"
    assert v.reasons == ()
    assert list(v.not_checked) == lines


def test_inputs_not_mutated():
    found, lines = [MEDIUM, STRONG], [SCRIPT_LINE]
    combine(found, lines)
    assert found == [MEDIUM, STRONG]
    assert lines == [SCRIPT_LINE]


def test_no_label_or_default_string_says_safe():
    word = re.compile(r"\bsafe\b", re.IGNORECASE)
    strings = list(LABELS.values())
    strings += [v for v in vars(verdict_module).values() if isinstance(v, str)]
    strings += [c for c in (verdict_module.__doc__ or "").split("\n")]
    for level in ("likely_scam", "be_careful", "no_warning_signs"):
        strings.append(LABELS[level])
    assert not [s for s in strings if word.search(s)]
    for found in ([], [MEDIUM], [STRONG]):
        v = combine(found, [])
        assert not word.search(v.label)


def _f(check_id: str, strength: str, about: str | None = "paypal.xyz") -> Finding:
    return Finding(check_id, strength, f"{check_id} text.", about)


@pytest.mark.parametrize(
    ("brand", "context"),
    [
        (_f("typo", "medium"), _f("domain_age", "medium")),
        (_f("brand_wrong_place", "medium"), _f("domain_age", "medium")),
        (_f("wrong_ending", "medium"), _f("domain_age", "medium")),
        (_f("wrong_ending", "medium"), _f("shared_hosting", "note")),
        (_f("typo", "medium"), _f("shared_hosting", "medium")),
        (_f("shared_hosting", "medium"), _f("domain_age", "medium")),
    ],
)
def test_stack_brand_plus_context_about_the_same_domain(brand: Finding, context: Finding) -> None:
    got = stack([brand, context])
    assert got is not None
    assert (got.check_id, got.strength, got.about) == ("combined", "strong", "paypal.xyz")
    assert brand.text not in got.text and context.text not in got.text  # short, no repeats
    assert "paypal.xyz" in got.text and "typical of a scam page" in got.text
    phrase = "newly registered" if context.check_id == "domain_age" else "free hosting"
    assert phrase in got.text
    assert combine([brand, context, got], []).level == "likely_scam"


def test_stack_is_none_for_the_same_check_twice() -> None:
    assert stack([_f("typo", "medium"), _f("typo", "medium")]) is None
    assert stack([_f("shared_hosting", "medium")]) is None


def test_stack_is_none_for_different_domains() -> None:
    assert stack([_f("typo", "medium"), _f("domain_age", "medium", "other.com")]) is None
    assert stack([_f("typo", "medium", None), _f("domain_age", "medium", None)]) is None


def test_stack_is_none_for_a_note_alone_or_a_weak_age() -> None:
    assert stack([_f("shared_hosting", "note")]) is None
    assert stack([_f("typo", "medium"), _f("domain_age", "note")]) is None
    assert stack([_f("domain_age", "medium")]) is None


def test_stack_counts_a_wrong_ending_note_as_a_brand_signal() -> None:
    got = stack([_f("wrong_ending", "note"), _f("domain_age", "medium")])
    assert got is not None and got.strength == "strong"


def test_page_brand_and_password_stack_into_a_combined_reason():
    brand = Finding("page_brand", "medium", "The page title names PayPal.", "evil.xyz")
    pw = Finding("page_password", "note", "This page asks for a password.", "evil.xyz")
    combined = stack([brand, pw])
    assert combined and combined.strength == "strong"
    assert "and it asks for a password" in combined.text


def test_typo_and_password_stack_but_password_alone_does_not():
    typo = Finding("typo", "medium", "Looks like paypal.", "paypa1.com")
    pw = Finding("page_password", "note", "This page asks for a password.", "paypa1.com")
    assert stack([typo, pw]) is not None
    assert stack([pw]) is None

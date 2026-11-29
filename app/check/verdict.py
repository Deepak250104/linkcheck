"""Verdict rule (PRD FR-11): a rule, not a score. Pure function, no I/O."""

from dataclasses import dataclass

from app.check.types import Finding

LABELS = {
    "likely_scam": "Likely a scam",
    "be_careful": "Be careful",
    "no_warning_signs": "No warning signs found",
}

# Strongest first; `note` is listed after the scored signals and never raises the level.
_ORDER = {"strong": 0, "medium": 1, "note": 2}


_BRAND_CHECKS = {"typo", "brand_wrong_place", "wrong_ending", "page_brand"}


def _names_a_brand(f: Finding) -> bool:
    # shared_hosting is medium only when it found a brand name in the host
    return f.check_id in _BRAND_CHECKS or (
        f.check_id == "shared_hosting" and f.strength == "medium"
    )


def _is_context(f: Finding) -> bool:
    return (f.check_id == "domain_age" and f.strength == "medium") or f.check_id in (
        "shared_hosting",
        "page_password",
    )


def stack(findings: list[Finding]) -> Finding | None:
    """FR-11: a brand finding and a context finding from different checks about the same domain
    give one strong `combined` finding. Not a score: it only looks for that one pair."""
    for brand in filter(_names_a_brand, findings):
        for context in filter(_is_context, findings):
            if brand.about and brand.about == context.about and brand.check_id != context.check_id:
                what = {
                    "domain_age": "is a newly registered domain",
                    "page_password": "asks for a password",
                }.get(context.check_id, "sits on a free hosting service")
                return Finding(
                    "combined",
                    "strong",
                    f"Two signs point at {brand.about}: it uses a brand name it does not own, "
                    f"and it {what}. Together these are typical of a scam page.",
                    brand.about,
                )
    return None


@dataclass(frozen=True)
class Verdict:
    label: str
    level: str
    reasons: tuple[Finding, ...]
    not_checked: tuple[str, ...]


def combine(findings: list[Finding], not_checked: list[str]) -> Verdict:
    strengths = {f.strength for f in findings}
    if "strong" in strengths:
        level = "likely_scam"
    elif "medium" in strengths:
        level = "be_careful"
    else:
        level = "no_warning_signs"

    # sorted() is stable, so equal strengths keep the order the checks ran in.
    ordered = sorted(findings, key=lambda f: _ORDER.get(f.strength, len(_ORDER)))
    seen: set[str] = set()
    reasons: list[Finding] = []
    for f in ordered:
        if f.text not in seen:
            seen.add(f.text)
            reasons.append(f)
    return Verdict(LABELS[level], level, tuple(reasons), tuple(not_checked))

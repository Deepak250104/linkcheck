"""Name checks 2 to 6 (FR-02..FR-06): lookalike shape, letter pairs, typos, mixed alphabets,
brand in the wrong place. Pure functions over names; nothing is fetched or logged here."""

import re
import unicodedata
from collections import Counter
from functools import cache
from types import ModuleType
from typing import Protocol

from app.check import brands as _real_brands
from app.check.psl import is_private_suffix, public_suffix, registrable_domain
from app.check.skeleton import skeleton
from app.check.types import Finding

MIN_NAME = 4  # shorter names are too ambiguous for shape and pair checks
MIN_TYPO_BRAND = 6  # FR-04: typo check only against well-known names of 6 letters or more
MAX_LABEL = 64  # a label is at most 63 characters; longer input skips the name checks

_PAIRS = (("rn", "m"), ("vv", "w"), ("cl", "d"))
_DIGIT_TABLES = (str.maketrans("0134578", "oleastb"), str.maketrans("1", "i"))
_SCRIPTS = {"LATIN", "CYRILLIC", "GREEK"}
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
# Brand names that are also everyday words. In a path they say nothing (example.com/wise,
# /target-audience), so only the host position counts for them. ponytail: hand-picked, from the
# second review's false-alarm list; extend when another everyday word shows up.
_COMMON_WORDS = frozenset(
    "target wise chase booking steam ups visa citi ledger slack phantom proton uber zoom".split()
)


class BrandData(Protocol):
    def well_known_names(self) -> set[str]: ...
    def official_domains(self, brand: str) -> set[str]: ...
    def main_site(self, brand: str) -> str | None: ...
    def brand_for_token(self, token: str) -> str | None: ...
    def shorteners(self) -> set[str]: ...


def _no_domains() -> frozenset[str]:
    return frozenset()


def damerau_levenshtein(a: str, b: str, bound: int) -> int:
    """Edit distance (insert, delete, substitute, swap neighbours). Returns bound + 1 when over."""
    if abs(len(a) - len(b)) > bound:
        return bound + 1
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            best = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                best = min(best, prev2[j - 2] + 1)
            cur.append(best)
        if min(cur) > bound:
            return bound + 1
        prev2, prev = prev, cur
    return min(prev[-1], bound + 1)


@cache
def _skeleton_index(names: frozenset[str]) -> dict[str, tuple[str, ...]]:
    index: dict[str, list[str]] = {}
    for name in sorted(names):
        index.setdefault(skeleton(name), []).append(name)
    return {k: tuple(v) for k, v in index.items()}


# 24 variants at most: each pair rule on or off, digits left alone or read as letters
def _pair_variants(name: str) -> set[str]:
    out: set[str] = set()
    for mask in range(1 << len(_PAIRS)):
        v = name
        for i, (a, b) in enumerate(_PAIRS):
            if mask >> i & 1:
                v = v.replace(a, b)
        for table in (None, *_DIGIT_TABLES):
            out.add(v.translate(table) if table else v)
    out.discard(name)
    return out


def _site(brands: BrandData, known: str) -> str | None:
    return brands.main_site(brands.brand_for_token(known) or known)


def _official(brands: BrandData, known: str, domain: str) -> bool:
    return domain in brands.official_domains(brands.brand_for_token(known) or known)


def _but(brands: BrandData, known: str) -> str:
    site = _site(brands, known)
    return f"but the official site is {site}." if site else "but that is a different site."


def _script_letters(label: str) -> list[tuple[str, str]]:
    """(letter, alphabet) for each letter in a script we track."""
    pairs = ((ch, unicodedata.name(ch, "").split(" ", 1)[0]) for ch in label if ch.isalpha())
    return [(ch, script) for ch, script in pairs if script in _SCRIPTS]


def _scripts(label: str) -> set[str]:
    return {script for _, script in _script_letters(label)}


def _odd_letter(label: str) -> tuple[str, str]:
    """One letter from the least-used alphabet in the label, with that alphabet's name."""
    letters = _script_letters(label)
    counts = Counter(script for _, script in letters)
    ch, script = min(letters, key=lambda p: (counts[p[1]], letters.index(p)))
    return ch, script.capitalize()


def _difference(cand: str, known: str) -> str:
    """Plain words for the one edit between a name and the known name (edit distance 1)."""
    if len(cand) == len(known):
        at = [i for i, (a, b) in enumerate(zip(cand, known, strict=True)) if a != b]
        if len(at) == 1:
            return f"{cand} has {cand[at[0]]} where {known} has {known[at[0]]}"
        return f"the letters {cand[at[0]]} and {cand[at[0] + 1]} are swapped compared with {known}"
    longer, shorter = (cand, known) if len(cand) > len(known) else (known, cand)
    i = next((i for i, ch in enumerate(shorter) if longer[i] != ch), len(shorter))
    if longer is cand:
        return f"{cand} has an extra {cand[i]} compared with {known}"
    return f"{cand} is missing the letter {known[i]} compared with {known}"


def name_signals(
    host_unicode: str,
    host_ascii: str,
    path: str = "",
    brands: BrandData | ModuleType | None = None,
) -> list[Finding]:
    """Checks 2 to 6 for one host (and its path). An address or bare suffix gives []."""
    data: BrandData = brands or _real_brands  # type: ignore[assignment]
    reg = registrable_domain(host_ascii)
    suffix = public_suffix(host_ascii)
    if reg is None or suffix is None:
        return []
    ascii_labels, labels = host_ascii.split("."), host_unicode.lower().split(".")
    if len(labels) != len(ascii_labels):
        labels = ascii_labels
    name_at = len(labels) - suffix.count(".") - 2
    name, subdomains = labels[name_at], labels[:name_at]
    display = ".".join(labels[name_at:])
    found: list[Finding] = []
    seen: set[str] = set()  # one reason per brand from checks 2 to 4
    known_names = frozenset(data.well_known_names())
    if any(_official(data, k, reg) for k in known_names):
        return []  # an official domain of any brand never fires (accounts.google.com)
    if reg in getattr(data, "established_domains", _no_domains)():
        return []  # FR-32: a top-10,000 site is not a lookalike of anything
    typo_pool = frozenset(getattr(data, "typo_names", data.well_known_names)())
    shape_hits = False

    index = _skeleton_index(known_names)

    def shape_checks(cand: str, what: str) -> None:
        nonlocal shape_hits
        if not MIN_NAME <= len(cand) <= MAX_LABEL or cand in known_names:
            return
        for known in index.get(skeleton(cand), ()):
            if known not in seen and not _official(data, known, reg):
                seen.add(known)
                shape_hits = shape_hits or cand == name
                found.append(
                    Finding(
                        "same_look",
                        "strong",
                        f"The {what} {cand} reads as {known}, {_but(data, known)}",
                    )
                )
        for variant in sorted(_pair_variants(cand)):
            for known in ({variant} & known_names) | set(index.get(skeleton(variant), ())):
                if known not in seen and known != cand and not _official(data, known, reg):
                    seen.add(known)
                    found.append(
                        Finding(
                            "letter_pairs",
                            "strong",
                            f"The {what} {cand} reads as {known}, {_but(data, known)}",
                        )
                    )
        for known in sorted(known_names):
            if (
                len(known) >= MIN_TYPO_BRAND
                and known in typo_pool
                and known not in seen
                and (cand == name or data.brand_for_token(known))  # parts: curated brands only
                and damerau_levenshtein(cand, known, 1) == 1
                and not _official(data, known, reg)
            ):
                seen.add(known)
                found.append(
                    Finding(
                        "typo",
                        "medium",
                        f"The {what} {cand} is one letter away from {known} "
                        f"({_difference(cand, known)}), {_but(data, known)}",
                    )
                )

    shape_checks(name, "name")
    if len(name) <= MAX_LABEL:
        # a hyphen can hide a lookalike (rnicrosoft-login): check each part as well
        for part in dict.fromkeys(name.split("-")):
            if part != name:
                shape_checks(part, "name part")

    for label in labels:
        scripts = _scripts(label)
        if len(scripts) > 1 and len(label) <= MAX_LABEL:
            joined = " and ".join(s.capitalize() for s in sorted(scripts))
            strength = "strong" if shape_hits and label == name else "medium"
            odd, odd_script = _odd_letter(label)
            found.append(
                Finding(
                    "mixed_scripts",
                    strength,
                    f"The name {label} mixes letters from different alphabets ({joined}: the {odd} "
                    f"is {odd_script}), which is a common way to imitate another name.",
                )
            )
            break

    placed: set[str] = set()

    def wrong_place(token: str, strength: str, where: str) -> None:
        known = data.brand_for_token(token)
        if known is None or token in placed or _official(data, token, reg):
            return
        placed.add(token)
        found.append(
            Finding(
                "brand_wrong_place",
                strength,
                f"The brand name {token} appears in {where}, {_but(data, token)}",
            )
        )

    for label in subdomains:
        for token in label.split("-"):
            wrong_place(token, "medium", display_host(subdomains, display))
    if "-" in name:
        for token in name.split("-"):
            if token != name:
                wrong_place(token, "medium", display_host(subdomains, display))
    for token in _NON_ALNUM.split(path.split("?", 1)[0].lower()):
        if token not in _COMMON_WORDS:
            wrong_place(token, "medium", "the path of this link")
    # On a free hosting suffix shared_hosting already reports the brand (wise.github.io).
    if not is_private_suffix(host_ascii) and (brand := data.brand_for_token(name)):
        site = data.main_site(brand)
        tail = f" {brand}'s official site is {site}." if site else ""
        # A country ending or an everyday word is often a real local site or another business:
        # a note on its own, still a brand signal when stacked with a new domain (ADR-022).
        weak = len(suffix.rsplit(".", 1)[-1]) == 2 or name in _COMMON_WORDS
        found.append(
            Finding(
                "wrong_ending",
                "note" if weak else "medium",
                f"The name {name} belongs to {brand}, but this domain ends in .{suffix}.{tail}",
            )
        )
    return found


def display_host(subdomains: list[str], rest: str) -> str:
    return ".".join([*subdomains, rest])

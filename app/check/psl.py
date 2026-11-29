"""Public Suffix List lookups (ADR-001): own loader, no suffix-list package."""

import ipaddress
from dataclasses import dataclass
from functools import cache
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "public_suffix_list.dat"


@dataclass(frozen=True)
class SuffixList:
    """Rule sets; each maps a rule (without `*.` or `!`) to is_private."""

    normal: dict[str, bool]
    wildcard: dict[str, bool]  # key is the part after `*.`
    exception: dict[str, bool]  # key is the part after `!`


def _punycode(rule: str) -> str:
    return ".".join(
        label if label.isascii() else "xn--" + label.encode("punycode").decode("ascii")
        for label in rule.split(".")
    )


def load_suffix_list(path: Path) -> SuffixList:
    normal: dict[str, bool] = {}
    wildcard: dict[str, bool] = {}
    exception: dict[str, bool] = {}
    private = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line == "// ===BEGIN PRIVATE DOMAINS===":
            private = True
        elif line == "// ===END PRIVATE DOMAINS===":
            private = False
        if not line or line.startswith("//"):
            continue
        rule = line.split()[0].lower()
        for form in {rule, _punycode(rule)}:  # hosts may arrive as xn-- labels
            if form.startswith("!"):
                exception[form[1:]] = private
            elif form.startswith("*."):
                wildcard[form[2:]] = private
            else:
                normal[form] = private
    return SuffixList(normal, wildcard, exception)


@cache
def _default() -> SuffixList:
    return load_suffix_list(DEFAULT_PATH)


def load_default() -> None:
    """Read the suffix list now (start-up), so the first check does not pay for it."""
    _default()


def _labels(host: str | None) -> list[str] | None:
    """Labels of a usable hostname, or None for empty, dotted-edge or address input."""
    if not host or host.startswith(".") or host.endswith("."):
        return None
    host = host.lower()
    if ":" in host or "[" in host:
        return None
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    labels = host.split(".")
    if "" in labels or labels[-1].isdigit():  # no TLD is all digits; "1.2.3" is an address form
        return None
    return labels


def _match(labels: list[str], rules: SuffixList) -> tuple[int, bool]:
    """Index where the public suffix starts, and whether its rule is in the private section."""
    n = len(labels)
    for i in range(n):  # exception rules beat every other rule
        if (rest := ".".join(labels[i:])) in rules.exception:
            return i + 1, rules.exception[rest]
    for i in range(n):  # smallest i is the longest suffix, so the prevailing rule
        suffix = ".".join(labels[i:])
        if suffix in rules.normal:
            return i, rules.normal[suffix]
        parent = ".".join(labels[i + 1 :])
        if i + 1 < n and parent in rules.wildcard:
            return i, rules.wildcard[parent]
    return n - 1, False  # default rule `*`


def public_suffix(host: str | None, rules: SuffixList | None = None) -> str | None:
    labels = _labels(host)
    if labels is None:
        return None
    index, _ = _match(labels, rules or _default())
    return ".".join(labels[index:])


def registrable_domain(host: str | None, rules: SuffixList | None = None) -> str | None:
    labels = _labels(host)
    if labels is None:
        return None
    index, _ = _match(labels, rules or _default())
    if index == 0:
        return None
    return ".".join(labels[index - 1 :])


def is_private_suffix(host: str | None, rules: SuffixList | None = None) -> bool:
    """True when the matched suffix is in the PRIVATE section (shared hosting)."""
    labels = _labels(host)
    if labels is None:
        return False
    return _match(labels, rules or _default())[1]

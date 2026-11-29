"""Findings and the screen sentence from what the page said (PRD FR-31, ADR-024). Pure, no I/O.
No finding at all when the final site is a brand's official domain or an established one."""

import re
from types import ModuleType
from typing import Any

from app.check import brands as _real_brands
from app.check.lookalike import _COMMON_WORDS
from app.check.page import PageFacts
from app.check.parse import parse_link
from app.check.psl import registrable_domain
from app.check.types import Finding, ParsedLink

_WORDS = re.compile(r"[a-z0-9]+")


def _trusted(reg: str | None, data: Any) -> bool:
    return reg is not None and (
        data.brand_for_domain(reg) is not None or reg in data.established_domains()
    )


def page_signals(
    page: PageFacts, reg: str | None, brands: ModuleType | Any | None = None
) -> list[Finding]:
    """`reg` is the final registrable domain, or the final host when it has none (an address).
    Strength rules are in TASK.md "Item 8 plan"."""
    data = brands or _real_brands
    if _trusted(reg, data):
        return []
    found: list[Finding] = []
    if page.clickfix:
        found.append(
            Finding(
                "page_clickfix",
                "strong",
                "This page tells you to open the Windows Run box and paste a command. Real "
                "sites never ask for this; it is a common way to install malware.",
                reg,
            )
        )
    if page.title:
        for word in _WORDS.findall(page.title.lower()):
            if word in _COMMON_WORDS or not (brand := data.brand_for_token(word)):
                continue
            site = data.main_site(brand)
            where = f" ({site})" if site else ""
            found.append(
                Finding(
                    "page_brand",
                    "medium",
                    f"The page title “{page.title}” names {brand}, but {reg} is not "
                    f"{brand}'s official site{where}.",
                    reg,
                )
            )
            break
    if page.password:
        found.append(Finding("page_password", "note", "This page asks for a password.", reg))
    other = next((h for h in page.form_hosts if (registrable_domain(h) or h) != reg), None)
    if other:
        found.append(
            Finding(
                "page_form",
                "medium" if page.password else "note",
                f"A form on this page sends what you type to {other}, a different site.",
                reg,
            )
        )
    return found


def refresh_link(
    page: PageFacts, reg: str | None, brands: ModuleType | Any | None = None
) -> ParsedLink | None:
    """The meta-refresh target when it leads to another site; parsed, never fetched."""
    if not page.refresh or _trusted(reg, brands or _real_brands):
        return None
    try:
        link = parse_link(page.refresh)
    except ValueError:
        return None
    return link if (registrable_domain(link.host_ascii) or link.host_ascii) != reg else None


def screen_sentence(
    page: PageFacts | None, reg: str | None = None, brands: ModuleType | Any | None = None
) -> str | None:
    """What the page shows. On a trusted site the ClickFix words are a help page, not a lure,
    and saying otherwise would contradict a verdict with no warning."""
    if page is None:
        return None
    if page.clickfix and not _trusted(reg, brands or _real_brands):
        return "The page tells you to paste a command into Windows."
    if page.title:
        return f"The page is titled “{page.title}”" + (
            " and asks for a password." if page.password else "."
        )
    return "The page asks for a password." if page.password else None

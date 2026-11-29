"""The destination line (PRD FR-36): one plain sentence about where the link ends.
Pure function over what the check already knows; nothing is fetched and no finding text is read."""

import ipaddress
import unicodedata
from collections.abc import Sequence
from urllib.parse import unquote, urlsplit

from app.check import brands
from app.check.link_signals import _shared_suffix, download, risky_page
from app.check.page import PageFacts
from app.check.page_signals import screen_sentence
from app.check.psl import registrable_domain
from app.check.trace import StopReason, TraceResult
from app.check.types import Finding, ParsedLink
from app.schemas import Destination

MAX_FILE_NAME = 80


def _file_name(path: str) -> str | None:
    raw = unquote(path).rsplit("/", 1)[-1]
    # Control and format characters (bidi overrides, zero-width) can make "fdp.exe" display as
    # "exe.pdf" on the card: show the name without them.
    name = "".join(ch for ch in raw if unicodedata.category(ch)[0] != "C").strip()
    stem, _, ext = name.rpartition(".")
    if not stem.strip(".") or not ext:
        return None  # a bare word like "get", or "..", is no file name
    # Keep the end: the real extension is the part the visitor needs to see.
    return name if len(name) <= MAX_FILE_NAME else "…" + name[1 - MAX_FILE_NAME :]


def _download(parsed: ParsedLink, result: TraceResult | None) -> tuple[str, str | None]:
    typed = _file_name(parsed.path_and_query.partition("?")[0])
    if typed and download(parsed) is not None:
        name: str | None = typed  # the typed link's own program name raised the warning
    else:
        final_path = urlsplit(result.hops[-1].url).path if result and result.hops else ""
        name = _file_name(final_path) or typed
    if name is None:
        return "Starts a file download instead of showing a page.", None
    return f"Starts a file download: {name}", name


def _is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def destination(
    parsed: ParsedLink,
    result: TraceResult | None,
    follow: bool,
    findings: Sequence[Finding],
    final: str,
    page: PageFacts | None = None,
) -> Destination:
    """First match wins: not followed, stopped, download, risky page, free hosting, official
    site, different site, same site."""
    reg = registrable_domain(final)

    def made(kind: str, sentence: str, mono: str | None = None) -> Destination:
        return Destination(
            kind=kind,
            host=final,
            registrable_domain=reg,
            sentence=sentence,
            mono=mono,
            screen=screen_sentence(page, reg or final),
        )  # type: ignore[arg-type]

    if not follow:
        return made("not_followed", "Not followed, so where it ends is unknown.")
    if result is None:
        return made("stopped", "The link could not be followed, so where it ends is unknown.")
    if result.stop_reason is not StopReason.COMPLETE and result.message:
        return made("stopped", result.message)
    ids = {f.check_id for f in findings}
    if "download" in ids:
        sentence, name = _download(parsed, result)
        return made("download", sentence, name)
    if "risky_action" in ids:
        provider, device = risky_page(parsed)
        if device:
            return made(
                "risky_action",
                f"Opens a {provider} device sign-in page, where a code you type signs someone "
                "else in.",
            )
        return made(
            "risky_action",
            f"Opens a {provider} page that asks you to give an app access to your account.",
        )
    if not _is_address(final) and _shared_suffix(final, brands) is not None:  # type: ignore[arg-type]
        return made(
            "free_hosting",
            f"Ends on {final}, a free hosting site where anyone can publish.",
            final,
        )
    shown = reg or final
    if reg and (brand := brands.brand_for_domain(reg)):
        return made("official_site", f"Ends at {reg}, listed as {brand}'s official site.", reg)
    if reg != registrable_domain(parsed.host_ascii) or reg is None and final != parsed.host_ascii:
        return made(
            "different_site",
            f"Sends you on to {shown}, a different site from the link you were given.",
            shown,
        )
    return made("same_site", f"Ends at {shown}, the same site as the link you were given.", shown)

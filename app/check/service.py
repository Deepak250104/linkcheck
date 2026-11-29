"""check_link: one whole check, from the typed link to the card (PRD FR-12, FR-13, FR-15, FR-24;
ARCHITECTURE Flow A, ADR-007, ADR-016). Business logic lives here; the route stays thin.

Network lookups run for the typed host and the final host only (ADR-007). `trace` is called with
the parsed link and nothing else: no request-reachable value may reach the address policy.
The `*_fn` parameters exist for tests only; routes never pass them.
Logs carry hosts and check ids, never the path, query or full link."""

import asyncio
import ipaddress
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import date
from typing import Any
from urllib.parse import parse_qsl

import anyio
import idna
import structlog

from app.check import brands
from app.check.destination import destination
from app.check.link_signals import link_signals, shared_hosting
from app.check.lookalike import name_signals
from app.check.page import PageFacts, read_page
from app.check.page_signals import page_signals, refresh_link
from app.check.parse import parse_link
from app.check.psl import registrable_domain
from app.check.rdap import AgeResult, date_text, domain_age
from app.check.secdns import security_dns_lookup
from app.check.trace import Hop, StopReason, TraceResult, trace
from app.check.types import Finding, ParsedLink
from app.check.urlhaus import BlocklistResult, blocklist_lookup
from app.check.verdict import combine, stack
from app.config import LOOKUP_TIMEOUT_S
from app.logs import get_logger
from app.schemas import CheckItem, CheckResult, Facts, HopOut, Reason

log = get_logger("service")

SCRIPT_LINE = (
    "This checker does not run page scripts, so a redirect made by a script can be missed."
)
NO_PAGE = "The final address did not send a page to read."
NOT_FOLLOWED = "The link was not followed, so its redirects and certificate were not checked."
SHORT_LINK_NOTE = "Short link service"

LABELS = {
    "parse": "Link format",
    "skeleton": "Same-look letters",
    "pairs": "Letter pairs (rn, vv)",
    "typo": "Typos",
    "mixed_scripts": "Mixed alphabets",
    "brand_position": "Brand in the wrong place",
    "redirects": "Redirects",
    "domain_age": "Domain age",
    "certificate": "Certificate",
    "blocklist": "Blocklist",
    "risky_action": "Risky action on a real site",
    "shared_hosting": "Free hosting or tunnel",
    "download": "File download",
    "nested_link": "Link inside the link",
    "security_dns": "Security DNS (Cloudflare)",
    "page": "Page read",
}
_FINDING_TO_CHECK = {
    "same_look": "skeleton",
    "letter_pairs": "pairs",
    "brand_wrong_place": "brand_position",
    "wrong_ending": "brand_position",
    **dict.fromkeys(("page_clickfix", "page_brand", "page_password", "page_form"), "page"),
}
_LOOKUPS = {"domain_age": "domain age", "blocklist": "blocklist", "security_dns": "security DNS"}
_NAME_CHECKS = ("skeleton", "pairs", "typo", "mixed_scripts", "brand_position")
_LINK_CHECKS = ("risky_action", "shared_hosting", "download", "nested_link")

TraceFn = Callable[[ParsedLink], Awaitable[TraceResult]]
AgeFn = Callable[..., Awaitable[AgeResult]]
BlocklistFn = Callable[..., Awaitable[BlocklistResult]]


def _failed(step: str, host: str, exc: Exception) -> None:
    log.warning("check_step_failed", step=step, host=host, error=type(exc).__name__)


def _unicode(host: str) -> str:
    if host.isascii() and "xn--" not in host:
        return host
    try:
        return idna.decode(host)
    except idna.IDNAError, UnicodeError:
        return host


def _is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _about(finding: Finding, where: str, domain: str | None = None) -> Finding:
    """Say which host a finding is about in the text, and set the domain stacking compares."""
    return replace(finding, text=f"{finding.text} This is about {where}.", about=domain)


def _tag(findings: list[Finding], host: str) -> list[Finding]:
    domain = registrable_domain(host)
    return [replace(f, about=domain) for f in findings]


def _parse_findings(parsed: ParsedLink) -> list[Finding]:
    found: list[Finding] = []
    if parsed.has_credentials:
        found.append(
            Finding(
                "parse",
                "medium",
                "This link has a name and password in front of the site name (before the @). "
                "The real site is the part after the @, and the first part is often used to "
                "imitate another name.",
            )
        )
    if parsed.is_ip_literal:
        found.append(
            Finding(
                "parse",
                "medium",
                "This link uses a number address instead of a site name, which real sites "
                "rarely do.",
            )
        )
    if parsed.idna_error:
        found.append(
            Finding(
                "parse",
                "medium",
                "Part of the site name is not a valid web name, which can hide where the "
                "link goes.",
            )
        )
    return found


def _inner_links(parsed: ParsedLink) -> list[ParsedLink]:
    """Absolute http(s) values in the query, parsed and never fetched (FR-30, depth 1)."""
    outer = registrable_domain(parsed.host_ascii)
    inner: list[ParsedLink] = []
    for _, value in parse_qsl(parsed.path_and_query.partition("?")[2], keep_blank_values=True):
        if not value.lower().startswith(("http://", "https://")):
            continue
        try:
            link = parse_link(value)
        except ValueError:
            continue
        reg = registrable_domain(link.host_ascii)
        if reg is not None and reg != outer:
            inner.append(link)
    return inner


def _hop_out(hop: Hop, shorteners: set[str]) -> HopOut:
    reg = registrable_domain(hop.host)
    shown = _unicode(hop.host)
    return HopOut(
        url=hop.url,
        host=hop.host,
        status=hop.status,
        elapsed_ms=hop.elapsed_ms,
        flags=sorted(hop.flags),
        registrable_domain=reg,
        host_unicode=shown if shown != hop.host else None,
        note=SHORT_LINK_NOTE if hop.host in shorteners or reg in shorteners else None,
        real_name=hop.host if shown != hop.host else None,
    )


def _typed_hop(parsed: ParsedLink, shorteners: set[str]) -> HopOut:
    port = (
        "" if (parsed.scheme, parsed.port) in (("http", 80), ("https", 443)) else f":{parsed.port}"
    )
    url = f"{parsed.scheme}://{parsed.host_ascii}{port}{parsed.path_and_query}"
    return _hop_out(Hop(url=url, host=parsed.host_ascii, status=None, elapsed_ms=None), shorteners)


async def _guarded(step: str, host: str, call: Callable[[], Awaitable[Any]]) -> Any:
    """Result of `call`, or None when it failed (logged once, host and exception class only)."""
    try:
        with anyio.fail_after(LOOKUP_TIMEOUT_S + 1):
            return await call()
    except Exception as exc:  # noqa: BLE001 - one failed lookup must not break the card
        _failed(step, host, exc)
        return None


def _date_or_none(day: date | None) -> str | None:
    return day.isoformat() if day else None


async def check_link(
    raw: str,
    follow: bool = True,
    *,
    trace_fn: TraceFn | None = None,
    age_fn: AgeFn | None = None,
    blocklist_fn: BlocklistFn | None = None,
    secdns_fn: BlocklistFn | None = None,
) -> CheckResult:
    """Run every check and build the card. Raises InvalidLink for bad input; every network
    problem becomes a `not_run` item and a line in `not_checked`, never an exception."""
    started = time.monotonic()
    parsed = parse_link(raw)
    host = parsed.host_ascii
    findings: list[Finding] = []
    not_checked = [SCRIPT_LINE]
    status: dict[str, str] = {check_id: "nothing_found" for check_id in LABELS}
    detail: dict[str, str] = {}

    def skip(check_ids: tuple[str, ...] | list[str], reason: str) -> None:
        for check_id in check_ids:
            status[check_id], detail[check_id] = "not_run", reason
        if reason not in not_checked:
            not_checked.append(reason)

    # 1 to 6: parse and name checks on the typed host.
    findings += _parse_findings(parsed)
    if parsed.is_ip_literal:
        skip(
            _NAME_CHECKS, "The link uses an address, not a name, so the name checks did not apply."
        )
    else:
        try:
            findings += _tag(name_signals(parsed.host_unicode, host, parsed.path_and_query), host)
        except Exception as exc:  # noqa: BLE001
            _failed("name_checks", host, exc)
            skip(_NAME_CHECKS, "The name checks failed unexpectedly, so they were not run.")

    # 7 and 9: the chain and the certificate.
    result: TraceResult | None = None
    if not follow:
        skip(("redirects", "certificate", "page"), NOT_FOLLOWED)
    else:
        try:
            result = await (trace_fn or trace)(parsed)
        except Exception as exc:  # noqa: BLE001
            _failed("trace", host, exc)
            skip(
                ("redirects", "certificate", "page"),
                "The link could not be followed, so its redirects and certificate were not "
                "checked.",
            )
    hops: list[Hop] = result.hops if result else []
    cert = None
    page: PageFacts | None = None
    if result:
        if result.stop_reason is StopReason.COMPLETE:
            cert = result.certificate
            if result.page is not None:
                page = read_page(result.page)
            else:
                skip(("page",), result.page_skip or NO_PAGE)
        elif result.message:
            skip(("redirects", "page"), result.message)
        if cert is None:
            if result.stop_reason is not StopReason.COMPLETE and result.message:
                skip(("certificate",), result.message)
            elif hops and hops[-1].url.lower().startswith("http://"):
                skip(
                    ("certificate",), "The last address uses plain http, so it has no certificate."
                )
            else:
                skip(("certificate",), "The certificate could not be read, so it was not checked.")
        else:
            status["certificate"] = "info"
            detail["certificate"] = (
                f"Issued by {cert.issuer or 'an unnamed issuer'} on {date_text(cert.not_before)}."
            )

    # 11 to 14: link-only checks, with the hop headers for `download`.
    try:
        findings += [
            _tag([f], host)[0] if f.check_id == "shared_hosting" else f
            for f in link_signals(parsed, hops)
        ]
    except Exception as exc:  # noqa: BLE001
        _failed("link_signals", host, exc)
        skip(_LINK_CHECKS, "The link-only checks failed unexpectedly, so they were not run.")

    # New registrable domains in the chain, and the inner link: name checks about them.
    seen = {registrable_domain(host)}
    for hop in hops:
        reg = registrable_domain(hop.host)
        if reg is None or reg in seen:
            continue
        seen.add(reg)
        try:
            found = name_signals(_unicode(hop.host), hop.host)
            extra = shared_hosting(hop.host)
        except Exception as exc:  # noqa: BLE001
            _failed("name_checks", hop.host, exc)
            continue
        where = f"{hop.host}, which the link leads to"
        findings += [_about(f, where, reg) for f in [*found, *([extra] if extra else [])]]
    final = result.final_host if result and result.final_host else host
    final_reg = registrable_domain(final) or final  # an address has no registrable domain
    links = [
        (i, f"the link inside this link, which goes to {i.host_ascii}")
        for i in _inner_links(parsed)
    ]
    if page and (go := refresh_link(page, final_reg)):
        links.append((go, f"the page's automatic refresh, which goes to {go.host_ascii}"))
    if page:
        findings += page_signals(page, final_reg)
    for inner, where in links:
        try:
            found = name_signals(inner.host_unicode, inner.host_ascii, inner.path_and_query)
            extra = shared_hosting(inner)
        except Exception as exc:  # noqa: BLE001
            _failed("inner_checks", inner.host_ascii, exc)
            continue
        inner_reg = registrable_domain(inner.host_ascii)
        findings += [_about(f, where, inner_reg) for f in [*found, *([extra] if extra else [])]]

    # 8, 10 and 15: lookups for the typed host and the final host only, at the same time.
    targets = [host] if final == host else [host, final]
    age_call, block_call = age_fn or domain_age, blocklist_fn or blocklist_lookup
    dns_call = secdns_fn or security_dns_lookup
    jobs: list[tuple[str, str, Awaitable[Any]]] = []  # (kind, label, guarded lookup)
    pairs: dict[str, list[tuple[str, Any]]] = {kind: [] for kind in _LOOKUPS}
    for t in targets:
        reg = registrable_domain(t)
        is_address = parsed.is_ip_literal if t == host else _is_address(t)
        if is_address or reg is None:
            for check_id, what in _LOOKUPS.items():
                reason = (
                    f"The link uses an address, not a domain name, so the {what} was not checked."
                )
                pairs[check_id].append((t, AgeResult("not_run", reason=reason)))
            continue
        if all(label != reg for kind, label, _ in jobs if kind == "domain_age"):
            jobs.append(("domain_age", reg, _guarded("domain_age", t, lambda r=reg: age_call(r))))
        jobs.append(("blocklist", t, _guarded("blocklist", t, lambda h=t: block_call(None, h))))
        jobs.append(("security_dns", t, _guarded("security_dns", t, lambda h=t: dns_call(None, h))))
    answers = await asyncio.gather(*(job for _, _, job in jobs))
    for (kind, label, _), answer in zip(jobs, answers, strict=True):
        unavailable = AgeResult(
            "not_run",
            reason=f"The {_LOOKUPS[kind]} lookup failed, so it was not checked.",
        )
        pairs[kind].append((label, answer or unavailable))
    age_pairs, block_pairs = pairs["domain_age"], pairs["blocklist"]
    for check_id, found_pairs in pairs.items():
        failed = [(label, r.reason) for label, r in found_pairs if r.status == "not_run"]
        multi = len(found_pairs) > 1
        # Every host failing the same way needs no host labels (a missing key, a down service).
        same = len(failed) == len(found_pairs) and len({why for _, why in failed}) == 1
        labelled = multi and not same
        reasons = [f"{label}: {why}" if labelled else why for label, why in failed][
            : 1 if same else None
        ]
        for label, r in found_pairs:
            if r.status == "flagged" and r.finding:
                domain = registrable_domain(label)
                findings.append(
                    _about(r.finding, label, domain) if multi else replace(r.finding, about=domain)
                )
        if reasons and all(r.status == "not_run" for _, r in found_pairs):
            skip((check_id,), " ".join(reasons))  # one line: the row's detail, also in not_checked
            continue
        for reason in reasons:
            if reason not in not_checked:
                not_checked.append(reason)

    # Facts: the final host's answers win, then the typed host's.
    age_domain, age_known = next(
        ((d, r) for d, r in reversed(age_pairs) if r.age_days is not None), (None, None)
    )
    block_states = [r.status for _, r in block_pairs]
    facts = Facts(
        registered_on=_date_or_none(age_known.registered) if age_known else None,
        age_days=age_known.age_days if age_known else None,
        domain_age_days=age_known.age_days if age_known else None,
        cert_issuer=(cert.issuer or None) if cert else None,
        cert_not_before=_date_or_none(cert.not_before) if cert else None,
        cert_age_days=cert.age_days if cert else None,
        blocklist=(
            True
            if "flagged" in block_states
            else False
            if "nothing_found" in block_states
            else None
        ),
    )

    # Flagged items come from the findings (check ids mapped to item ids).
    for f in findings:
        check_id = _FINDING_TO_CHECK.get(f.check_id, f.check_id)
        if f.strength == "note" and (f.check_id == "wrong_ending" or check_id == "page"):
            continue  # a note on its own is context, not a warning (ADR-022)
        if check_id in status:
            if status[check_id] != "flagged":
                detail[check_id] = f.text
            status[check_id] = "flagged"

    if combined := stack(findings):
        findings.append(combined)
    verdict = combine(findings, not_checked)
    reasons_out = [Reason(strength=r.strength, text=r.text) for r in verdict.reasons]
    age_flagged = any(r.check_id == "domain_age" and r.about == age_domain for r in verdict.reasons)
    if age_known and age_known.registered and not age_flagged:  # the reason carries the date
        reasons_out.append(
            Reason(strength="note", text=f"Registered on {date_text(age_known.registered)}.")
        )
    if cert:
        who = f" by {cert.issuer}" if cert.issuer else ""
        reasons_out.append(
            Reason(
                strength="note", text=f"Certificate issued{who} on {date_text(cert.not_before)}."
            )
        )
    if facts.blocklist is False:
        reasons_out.append(Reason(strength="note", text="Not listed on the URLhaus blocklist."))

    shorteners = brands.shorteners()
    hops_out = [_hop_out(h, shorteners) for h in hops] or [_typed_hop(parsed, shorteners)]
    dest = destination(parsed, result, follow, findings, final, page)
    duration_ms = round((time.monotonic() - started) * 1000)
    fired = [c for c in LABELS if status[c] == "flagged"]
    log.info(
        "check_done",
        host=host,
        verdict=verdict.level,
        signals=fired,
        duration_ms=duration_ms,
        follow=follow,
        destination=dest.kind,
        page_read=page is not None,
    )
    return CheckResult(
        request_id=structlog.contextvars.get_contextvars().get("request_id"),
        verdict=verdict.level,
        hops=hops_out,
        final_host=final,
        registrable_domain=registrable_domain(final),
        reasons=reasons_out,
        facts=facts,
        checks=[
            CheckItem(id=c, label=LABELS[c], status=status[c], detail=detail.get(c, ""))
            for c in LABELS
        ],
        duration_ms=duration_ms,
        not_checked=list(verdict.not_checked),
        destination=dest,
    )

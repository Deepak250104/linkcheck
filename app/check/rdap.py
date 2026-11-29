"""Check 8, domain age from the RDAP registration date (PRD FR-08, US-15).

Only the registrable domain is sent, never the link. Any failure returns `not_run` with a
plain-words reason; nothing here raises. Nothing is cached (owner's T13 brief overrides the
plan's cache lines).
"""

import ipaddress
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

import httpx

from app.check.types import Finding
from app.config import LOOKUP_TIMEOUT_S
from app.logs import get_logger

RDAP_URL = "https://rdap.org/domain/"
MAX_REDIRECTS = 3
NEW_DOMAIN_DAYS = 30  # PRD FR-08: under 30 days is a medium signal

CACHE_TTL_S = 24 * 3600
CACHE_MAX = 10_000

log = get_logger(__name__)

# registrable domain -> (stored at, registration date). Only successful answers are kept;
# the age is recomputed per call. Insertion order is the eviction order. ponytail: lost on
# restart, per process; upgrade is a shared cache if more than one worker is ever run.
_cache: OrderedDict[str, tuple[float, date]] = OrderedDict()
_clock = time.monotonic  # tests replace this


def clear_cache() -> None:
    _cache.clear()


def _cached(domain: str) -> date | None:
    entry = _cache.get(domain)
    if entry is None:
        return None
    if _clock() - entry[0] >= CACHE_TTL_S:
        del _cache[domain]
        return None
    return entry[1]


def _store(domain: str, registered: date) -> None:
    _cache.pop(domain, None)
    _cache[domain] = (_clock(), registered)
    while len(_cache) > CACHE_MAX:
        _cache.popitem(last=False)


def _unsafe_host(host: str) -> bool:
    host = host.strip("[]").lower()
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return host == "localhost" or "." not in host
    return True


@dataclass(frozen=True)
class AgeResult:
    status: Literal["flagged", "nothing_found", "not_run"]
    age_days: int | None = None
    registered: date | None = None
    finding: Finding | None = None
    reason: str | None = None


def _not_run(reason: str) -> AgeResult:
    return AgeResult("not_run", reason=reason)


async def _fetch(client: httpx.AsyncClient, domain: str) -> httpx.Response:
    # Redirects are followed by hand, not by httpx: rdap.org is a fixed trusted endpoint that
    # redirects to the registry's own RDAP server, so redirects are allowed here only, at most
    # 3, and https only. The tracer's rule (never follow redirects) is for visitor links.
    url = RDAP_URL + domain
    for _ in range(MAX_REDIRECTS + 1):
        response = await client.get(url, follow_redirects=False, timeout=LOOKUP_TIMEOUT_S)
        if not response.is_redirect:
            return response
        target = response.next_request.url if response.next_request else None
        if target is None or target.scheme != "https" or _unsafe_host(target.host):
            raise ValueError("redirect refused")
        url = str(target)
    raise ValueError("too many redirects")


def _registration_date(data: object) -> date | None:
    events = data.get("events") if isinstance(data, dict) else None
    if not isinstance(events, list):
        return None
    for event in events:
        if isinstance(event, dict) and event.get("eventAction") == "registration":
            try:
                return datetime.fromisoformat(str(event.get("eventDate"))).date()
            except ValueError:
                return None
    return None


async def _lookup(client: httpx.AsyncClient, domain: str, today: date) -> AgeResult:
    try:
        response = await _fetch(client, domain)
    except httpx.TimeoutException:
        return _not_run("The registry took too long to answer, so the domain age is unknown.")
    except httpx.HTTPError, ValueError:
        return _not_run("The registry could not be reached, so the domain age is unknown.")
    if response.status_code == 404:
        return _not_run("The registry has no record of this domain, so the domain age is unknown.")
    if response.status_code == 429:
        return _not_run(
            "The registry is limiting requests right now, so the domain age is unknown."
        )
    if response.status_code != 200:
        return _not_run("The registry gave an unexpected answer, so the domain age is unknown.")
    try:
        registered = _registration_date(response.json())
    except ValueError:
        registered = None
    if registered is None:
        return _not_run(
            "The registry answer had no registration date, so the domain age is unknown."
        )

    _store(domain, registered)
    return _from_date(registered, today)


def date_text(day: date) -> str:
    return f"{day.day} {day:%B} {day.year}"


def _from_date(registered: date, today: date) -> AgeResult:
    age_days = max(0, (today - registered).days)
    if age_days >= NEW_DOMAIN_DAYS:
        return AgeResult("nothing_found", age_days, registered)
    unit = "day" if age_days == 1 else "days"
    finding = Finding(
        "domain_age",
        "medium",
        f"This domain was registered {age_days} {unit} ago, on {date_text(registered)}.",
    )
    return AgeResult("flagged", age_days, registered, finding)


async def domain_age(
    registrable: str | None,
    *,
    client: httpx.AsyncClient | None = None,
    today: date | None = None,
) -> AgeResult:
    """Look up the registration date of `registrable`; `None` (IP literal) is not looked up."""
    if registrable is None:
        result = _not_run(
            "The link uses an address, not a domain name, so the domain age is unknown."
        )
        log.info("domain_age", host=None, status=result.status)
        return result
    today = today or date.today()
    if (cached := _cached(registrable)) is not None:
        result = _from_date(cached, today)
        log.info("domain_age", host=registrable, status=result.status, cached=True)
        return result
    own = client is None
    http = client or httpx.AsyncClient()
    try:
        result = await _lookup(http, registrable, today)
    finally:
        if own:
            await http.aclose()
    log.info("domain_age", host=registrable, status=result.status, age_days=result.age_days)
    return result

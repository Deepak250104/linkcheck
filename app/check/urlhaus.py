"""Check 10, blocklist: URLhaus host lookup (PRD FR-10, US-17).

Only the host is sent (form field `host`), never the link; the Auth-Key goes in its header
only. Any failure returns `not_run` with a plain-words reason; nothing here raises, and no
reason, finding or log line carries the key.
"""

from dataclasses import dataclass
from typing import Literal

import httpx

from app.check.types import Finding
from app.config import LOOKUP_TIMEOUT_S, urlhaus_auth_key
from app.logs import get_logger

URLHAUS_HOST_URL = "https://urlhaus-api.abuse.ch/v1/host/"

log = get_logger(__name__)


@dataclass(frozen=True)
class BlocklistResult:
    status: Literal["flagged", "nothing_found", "not_run"]
    finding: Finding | None = None
    reason: str | None = None


def _not_run(reason: str) -> BlocklistResult:
    return BlocklistResult("not_run", reason=reason)


def _listed(data: dict) -> bool | None:
    """True or False for an `ok` answer; None when the count is unreadable."""
    try:
        count = int(data.get("url_count"))
    except TypeError, ValueError:
        return None
    return count > 0


def _interpret(response: httpx.Response) -> BlocklistResult:
    if response.status_code in (401, 403):
        return _not_run("The blocklist refused the request, so it was not checked.")
    if response.status_code == 429:
        return _not_run("The blocklist is limiting requests right now, so it was not checked.")
    if response.status_code != 200:
        return _not_run("The blocklist gave an unexpected answer, so it was not checked.")
    try:
        data = response.json()
    except ValueError:
        data = None
    status = data.get("query_status") if isinstance(data, dict) else None
    if status in ("no_results", "invalid_host"):
        return BlocklistResult("nothing_found")
    if status == "ok" and (listed := _listed(data)) is not None:
        if not listed:
            return BlocklistResult("nothing_found")
        return BlocklistResult(
            "flagged", Finding("blocklist", "strong", "Listed on the URLhaus blocklist.")
        )
    return _not_run("The blocklist gave an unexpected answer, so it was not checked.")


async def blocklist_lookup(
    url_for_lookup: str | None,
    host: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> BlocklistResult:
    """Look `host` up on URLhaus. `url_for_lookup` is accepted for the caller's convenience
    and deliberately unused: the host lookup needs only the host (SECURITY logging rules)."""
    key = urlhaus_auth_key()
    if key is None:
        result = _not_run("Blocklist lookup is not set up on this server.")
        log.info("blocklist", host=host, status=result.status, skipped="no_key")
        return result
    own = client is None
    http = client or httpx.AsyncClient()
    try:
        response = await http.post(
            URLHAUS_HOST_URL,
            data={"host": host},
            headers={"Auth-Key": key},
            follow_redirects=False,
            timeout=LOOKUP_TIMEOUT_S,
        )
        result = _interpret(response)
    except httpx.TimeoutException:
        result = _not_run("The blocklist took too long to answer, so it was not checked.")
    except httpx.HTTPError:
        result = _not_run("The blocklist could not be reached, so it was not checked.")
    finally:
        if own:
            await http.aclose()
    log.info("blocklist", host=host, status=result.status)
    return result

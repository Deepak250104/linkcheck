"""Check 15, security DNS: Cloudflare's malware/phishing-blocking resolver (PRD FR-35, ADR-023).

One DNS-over-HTTPS GET with only the host as the `name` param; never the link. A blocked name
answers 0.0.0.0 plus an "EDE(" comment. Any failure returns `not_run`; nothing here raises.
"""

import httpx

from app.check.types import Finding
from app.check.urlhaus import BlocklistResult
from app.config import SECDNS_TIMEOUT_S
from app.logs import get_logger

SECDNS_URL = "https://security.cloudflare-dns.com/dns-query"
FAILED = "The security DNS lookup failed, so it was not checked."
TIMED_OUT = "The security DNS lookup did not answer in time, so it was not checked."
FINDING = Finding(
    "security_dns",
    "strong",
    "Cloudflare's security DNS blocks this site as dangerous (malware or phishing).",
)

log = get_logger(__name__)


def _not_run(reason: str = FAILED) -> BlocklistResult:
    return BlocklistResult("not_run", reason=reason)


def _interpret(response: httpx.Response) -> BlocklistResult:
    if response.status_code != 200:
        return _not_run()
    try:
        data = response.json()
    except ValueError:
        return _not_run()
    status = data.get("Status") if isinstance(data, dict) else None
    if type(status) is not int or status not in (0, 3):
        return _not_run()  # SERVFAIL, REFUSED and the rest say nothing about the host
    if status == 3:
        return BlocklistResult("nothing_found")  # NXDOMAIN: the name does not exist
    answers = data.get("Answer") or []
    comments = data.get("Comment") or []
    if not isinstance(answers, list) or not isinstance(comments, list):
        return _not_run()
    zeroed = any(
        isinstance(a, dict) and a.get("type") == 1 and a.get("data") == "0.0.0.0" for a in answers
    )
    censored = any(isinstance(c, str) and c.startswith("EDE(") for c in comments)
    if zeroed and censored:
        return BlocklistResult("flagged", FINDING)
    return BlocklistResult("nothing_found")


async def security_dns_lookup(client: httpx.AsyncClient | None, host: str) -> BlocklistResult:
    """Ask Cloudflare's security resolver about `host`. Same call shape as `blocklist_lookup`."""
    if not host or len(host) > 253:
        result = _not_run()
        log.info("security_dns", host=host[:253], status=result.status, error="bad_host")
        return result
    own = client is None
    http = client or httpx.AsyncClient(
        trust_env=False, timeout=SECDNS_TIMEOUT_S, follow_redirects=False
    )
    error = None
    try:
        response = await http.get(
            SECDNS_URL,
            params={"name": host, "type": "A"},
            headers={"Accept": "application/dns-json"},
        )
        result = _interpret(response)
    except httpx.TimeoutException as exc:
        result, error = _not_run(TIMED_OUT), type(exc).__name__
    except httpx.HTTPError as exc:
        result, error = _not_run(), type(exc).__name__
    finally:
        if own:
            await http.aclose()
    log.info("security_dns", host=host, status=result.status, **({"error": error} if error else {}))
    return result

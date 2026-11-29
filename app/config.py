"""Limits and timeouts in one place (PRD FR-16, FR-18). The key's environment read lands in T14."""

import os

MAX_LINK_LENGTH = 2048

# Public route guards (FR-18, ADR-011)
PER_CLIENT_PER_MINUTE = 10
SERVICE_PER_MINUTE = 60
MAX_CONCURRENT_CHECKS = 10
PER_CLIENT_CONCURRENT = 2

# Tracer (FR-16)
MAX_HOPS = 8
CHAIN_TIMEOUT_S = 10.0
CONNECT_TIMEOUT_S = 3.0
READ_TIMEOUT_S = 3.0
ALLOWED_PORTS = frozenset({80, 443})
# Static page read (FR-31, ADR-024): on unless the server turns it off.
PAGE_READ = (os.environ.get("PAGE_READ") or "").strip().lower() not in {"0", "false", "no", "off"}

# RDAP and URLhaus lookups (ARCHITECTURE latency budget)
LOOKUP_TIMEOUT_S = 3.0
SECDNS_TIMEOUT_S = 2.0


def urlhaus_auth_key() -> str | None:
    """The only secret; read here so no other module touches the environment."""
    return os.environ.get("URLHAUS_AUTH_KEY") or None


def trusted_client_header() -> str | None:
    """Proxy header carrying the client address; unset means trust none (SECURITY 3)."""
    return (os.environ.get("TRUSTED_CLIENT_HEADER") or "").strip() or None

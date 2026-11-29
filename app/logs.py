"""structlog JSON lines to stdout, with request_id on every line.

Fails closed on the full link (SECURITY logging rules): link-like keys are dropped and any
URL inside a value is cut down to its host. The Auth-Key is replaced wherever it appears.
"""

import re
import sys
import uuid
from typing import Any

import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars, merge_contextvars

from app.config import urlhaus_auth_key

FORBIDDEN_KEYS = frozenset({"url", "link", "raw", "path", "query", "location"})
REDACTED = "[redacted]"

_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*://[^\s/?#\"'<>]*[^\s]*")


def _host_only(match: re.Match[str]) -> str:
    authority = match.group(0).split("://", 1)[1]
    authority = re.split(r"[/?#]", authority, maxsplit=1)[0].rsplit("@", 1)[-1]
    if authority.startswith("["):
        return authority.split("]", 1)[0] + "]"
    return authority.split(":", 1)[0]


def _scrub(value: Any, key: str | None) -> Any:
    if isinstance(value, str):
        if secret := urlhaus_auth_key():
            value = value.replace(secret, REDACTED)
        return _URL.sub(_host_only, value)
    if isinstance(value, dict):
        return {k: _scrub(v, k) for k, v in value.items() if str(k).lower() not in FORBIDDEN_KEYS}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_scrub(v, key) for v in value]
    return value


def scrub_processor(_logger: Any, _method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """Drop link-like keys, reduce URLs to hosts, redact the Auth-Key."""
    return _scrub(event_dict, None)


class _CurrentStdout:
    """Writes to whatever `sys.stdout` is at write time, so a replaced or closed capture stream
    (tests, uvicorn) is never held onto by a logger that was configured earlier."""

    def write(self, text: str) -> int:
        return sys.stdout.write(text)

    def flush(self) -> None:
        sys.stdout.flush()


def configure_logging() -> None:
    """Set up JSON-to-stdout logging; safe to call repeatedly (replaces, never stacks)."""
    structlog.configure(
        processors=[
            merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            scrub_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(0),
        logger_factory=structlog.PrintLoggerFactory(file=_CurrentStdout()),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str | None = None) -> Any:
    return structlog.get_logger(name)


def bind_request_id(request_id: str | None = None) -> str:
    """Bind a request id (new uuid4 hex unless given) to every line in this context."""
    rid = request_id or uuid.uuid4().hex
    bind_contextvars(request_id=rid)
    return rid


def clear_request_id() -> None:
    clear_contextvars()

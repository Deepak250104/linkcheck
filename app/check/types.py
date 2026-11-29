"""Shared plain dataclasses (ARCHITECTURE section 3). Other tasks add their types here."""

from dataclasses import dataclass


class InvalidLink(ValueError):
    """Bad input. The message is plain words; the route returns it as a 422."""


@dataclass(frozen=True)
class ParsedLink:
    scheme: str
    host_ascii: str
    host_unicode: str
    port: int
    path_and_query: str
    has_credentials: bool
    is_ip_literal: bool
    assumed_scheme: bool
    # Not in the architecture table: a bad xn-- label is flagged, not rejected (US-01(6)).
    idna_error: bool = False


@dataclass(frozen=True)
class Finding:
    """One reason from a check. `strength` is `strong`, `medium` or `note`; `text` is the
    plain-word sentence the visitor reads. (ARCHITECTURE calls this a Signal with `check`.)"""

    check_id: str
    strength: str
    text: str
    about: str | None = None  # registrable domain the finding concerns; stacking needs it (FR-11)

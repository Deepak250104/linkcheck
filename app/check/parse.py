"""One link parser for name checks and the tracer (FR-01, FR-14). No network, no logging."""

import ipaddress
import re

import idna

from app.config import MAX_LINK_LENGTH

from .types import InvalidLink, ParsedLink

_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿"))
_SCHEME = re.compile(r"^([a-z][a-z0-9+.-]*):", re.IGNORECASE)
_PORT_AFTER_HOST = re.compile(r"^[^/?#\\]*:\d+([/?#\\]|$)")
_BAD_HOST_CHARS = re.compile(r"[\s\x00-\x1f\x7f<>\"'\\^`{|}%]")
_NUMERIC_PART = re.compile(r"^(0x[0-9a-f]+|[0-9]+)$")
_DEFAULT_PORTS = {"http": 80, "https": 443}


def _clean(raw: str) -> str:
    text = raw.translate(_ZERO_WIDTH).strip()
    # Chat punctuation around a pasted link (FR-14).
    text = text.strip("<>\"'").strip()
    return text.rstrip(".,;!?").strip("<>\"'")


def _split_scheme(text: str) -> tuple[str, str, bool]:
    """Return (scheme, rest, assumed). Raises InvalidLink for anything but http and https."""
    if text.startswith("//"):
        return "https", text[2:], True
    match = _SCHEME.match(text)
    if match and not _PORT_AFTER_HOST.match(text):
        scheme = match.group(1).lower()
        if scheme not in _DEFAULT_PORTS:
            raise InvalidLink("Only http and https links can be checked.")
        rest = text[match.end() :]
        if not rest.startswith("//"):
            raise InvalidLink("That does not look like a web link.")
        return scheme, rest[2:], False
    return "https", text, True


def _is_ipv4_form(host: str) -> bool:
    """inet_aton-style forms (decimal, 0x hex, octal, 1 to 4 parts), parsed without any lookup."""
    parts = host.split(".")
    return 1 <= len(parts) <= 4 and all(_NUMERIC_PART.match(p) for p in parts)


def _split_hostport(authority: str) -> tuple[str, str]:
    if authority.startswith("["):
        end = authority.find("]")
        if end == -1:
            raise InvalidLink("That link has an unfinished address in brackets.")
        rest = authority[end + 1 :]
        if rest and not rest.startswith(":"):
            raise InvalidLink("That link has text after the bracketed address.")
        return authority[: end + 1], rest[1:]
    host, sep, port = authority.rpartition(":")
    if not sep:
        return authority, ""
    if ":" in host:
        raise InvalidLink("That link has too many colons in the address.")
    return host, port


def _parse_port(text: str, scheme: str) -> int:
    if not text:
        return _DEFAULT_PORTS[scheme]
    if not (text.isascii() and text.isdigit()):
        raise InvalidLink("The port in that link is not a number.")
    port = int(text)
    if not 1 <= port <= 65535:
        raise InvalidLink("The port in that link is out of range.")
    return port


def _names(host: str) -> tuple[str, str, bool]:
    """Return (host_ascii, host_unicode, idna_error). A bad label is flagged, never raised."""
    labels = host.split(".")
    too_long = len(host) > 253 or any(len(label) > 63 for label in labels)
    if host.isascii() and not any(label.startswith("xn--") for label in labels):
        return host, host, too_long
    try:
        ascii_host = idna.encode(host, uts46=True, transitional=False).decode("ascii")
        unicode_host = idna.decode(ascii_host)
    except idna.IDNAError, UnicodeError:
        return host, host, True
    return ascii_host, unicode_host, too_long or len(ascii_host) > 253


def parse_link(raw: str) -> ParsedLink:
    """Clean and validate a pasted link. Raises InvalidLink with a plain-word message."""
    if len(raw) > MAX_LINK_LENGTH:
        raise InvalidLink("That link is too long to check (over 2,048 characters).")
    try:
        raw.encode("utf-8")  # a lone surrogate (JSON escape ud800) breaks the response
    except UnicodeEncodeError:
        raise InvalidLink("That link has characters that are not allowed.") from None
    text = _clean(raw)
    if not text:
        raise InvalidLink("Paste a link to check.")

    scheme, rest, assumed = _split_scheme(text)
    end = next((i for i, c in enumerate(rest) if c in "/\\?#"), len(rest))
    authority, tail = rest[:end], rest[end:]
    _, at, hostport = authority.rpartition("@")
    has_credentials = bool(at)

    host_text, port_text = _split_hostport(hostport)
    port = _parse_port(port_text, scheme)
    path_and_query = tail.replace("\\", "/", 1).split("#", 1)[0]
    if not path_and_query.startswith("/"):
        path_and_query = "/" + path_and_query

    if host_text.startswith("["):
        try:
            address = ipaddress.IPv6Address(host_text[1:-1].split("%", 1)[0])
        except ValueError:
            raise InvalidLink("That link has an address in brackets that is not valid.") from None
        return ParsedLink(
            scheme, str(address), str(address), port, path_and_query, has_credentials, True, assumed
        )

    host = host_text.rstrip(".").lower()
    if not host:
        raise InvalidLink("That link has no site name in it.")
    if _BAD_HOST_CHARS.search(host) or ".." in host or host.startswith("."):
        raise InvalidLink("The site name in that link has characters that are not allowed.")
    if _is_ipv4_form(host):
        return ParsedLink(scheme, host, host, port, path_and_query, has_credentials, True, assumed)

    host_ascii, host_unicode, idna_error = _names(host)
    return ParsedLink(
        scheme,
        host_ascii,
        host_unicode,
        port,
        path_and_query,
        has_credentials,
        False,
        assumed,
        idna_error,
    )

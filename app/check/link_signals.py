"""Link-only checks 11 to 14 (FR-27..FR-30, ADR-019): risky_action, shared_hosting, download,
nested_link. Pure functions over the parsed link (and, for download, hop headers); nothing is
fetched. Only patterns verified in docs/research/risky-action-patterns.md ship: the Discord QR
login (`discord.com/ra/...`) and other unverified shapes are deliberately absent.
Logs carry hosts only, never a path or query."""

import re
from collections.abc import Sequence
from types import ModuleType
from typing import Protocol
from urllib.parse import parse_qsl, unquote

from app.check import brands as _real_brands
from app.check.parse import parse_link
from app.check.psl import is_private_suffix, public_suffix, registrable_domain
from app.check.types import Finding, InvalidLink, ParsedLink
from app.logs import get_logger

log = get_logger("link_signals")


class BrandData(Protocol):
    def shared_hosts(self) -> set[str]: ...
    def brand_for_token(self, token: str) -> str | None: ...
    def official_domains(self, brand: str) -> set[str]: ...
    def main_site(self, brand: str) -> str | None: ...
    def well_known_names(self) -> set[str]: ...


class HasHeaders(Protocol):
    headers: dict[str, str]


def _split(parsed: ParsedLink) -> tuple[str, dict[str, list[str]]]:
    path, _, query = parsed.path_and_query.partition("?")
    params: dict[str, list[str]] = {}
    for key, value in parse_qsl(query, keep_blank_values=True):
        params.setdefault(key, []).append(value)
    return path.rstrip("/").lower() or "/", params


def _scopes(params: dict[str, list[str]]) -> list[str]:
    return [s for value in params.get("scope", []) for s in value.split()]


# --- check 11: risky_action -------------------------------------------------------------

_DISCORD_SCOPES = {
    "guilds.join": "add you to servers",
    "gdm.join": "add you to group chats",
    "webhook.incoming": "get a webhook that can post in a channel",
    "messages.read": "read messages",
    "relationships.read": "see your friends list",
    "dm_channels.read": "see your direct message list",
    "email": "see your email address",
    "connections": "see your linked accounts",
}
_ADMIN_BIT = 8  # Discord ADMINISTRATOR permission, 1 << 3

_DEVICE_PAGES = {
    ("microsoft.com", "/devicelogin"): "Microsoft",
    ("www.google.com", "/device"): "Google",
    ("google.com", "/device"): "Google",
    ("github.com", "/login/device"): "GitHub",
}

_MS_PATH = re.compile(r"^/[^/]+/oauth2/v2\.0/authorize$")
_GOOGLE_RISKY = ("https://mail.google.com/", "https://www.googleapis.com/auth/gmail.")
_GOOGLE_DRIVE = "https://www.googleapis.com/auth/drive"
_GITHUB_SCOPES = frozenset(
    "repo admin:org delete_repo workflow admin:public_key admin:repo_hook write:packages "
    "codespace user user:email gist".split()
)


def _consent(provider: str, found: list[str]) -> Finding:
    shown = ", ".join(found)
    return Finding(
        "risky_action",
        "medium",
        f"This is a real {provider} link that asks you to give an app access to your account "
        f"({shown}). Approving it gives that app the access it asks for.",
    )


def _discord(params: dict[str, list[str]]) -> Finding | None:
    scopes = _scopes(params)
    reasons = [f"{s} (lets the app {_DISCORD_SCOPES[s]})" for s in scopes if s in _DISCORD_SCOPES]
    reasons += [f"{s} (controls your Discord app)" for s in scopes if s.startswith("rpc")]
    if "bot" in scopes:
        try:
            admin = any(int(p) & _ADMIN_BIT for p in params.get("permissions", []))
        except ValueError:
            admin = False
        if admin:
            reasons.append("bot with Administrator permission (full control of a server)")
    if "token" in params.get("response_type", []):
        reasons.append("response_type token (hands the app a sign-in token)")
    if not reasons:
        return None
    return Finding(
        "risky_action",
        "medium",
        "This is a real Discord link that asks you to let an app into your account or server. "
        f"Approving it lets the app: {'; '.join(reasons)}.",
    )


_RISKY_HOSTS = {
    "login.microsoftonline.com": "Microsoft",
    "accounts.google.com": "Google",
    "github.com": "GitHub",
    "discord.com": "Discord",
    "www.discord.com": "Discord",
}


def risky_page(parsed: ParsedLink) -> tuple[str, bool]:
    """(provider, is_device_page) of a link `risky_action` flagged (destination line)."""
    if provider := _DEVICE_PAGES.get((parsed.host_ascii, _split(parsed)[0])):
        return provider, True
    return _RISKY_HOSTS.get(parsed.host_ascii, "A real"), False


def risky_action(parsed: ParsedLink) -> Finding | None:
    host = parsed.host_ascii
    path, params = _split(parsed)
    if provider := _DEVICE_PAGES.get((host, path)):
        return Finding(
            "risky_action",
            "medium",
            f"This is a real {provider} device sign-in page. If someone else gave you the code "
            "to type here, approving it signs them in to your account.",
        )
    if host in ("discord.com", "www.discord.com") and path == "/oauth2/authorize":
        return _discord(params)
    scopes = _scopes(params)
    if host == "login.microsoftonline.com" and _MS_PATH.match(path):
        found = [
            s
            for s in scopes
            if s == "offline_access" or s.lower().startswith("https://graph.microsoft.com/")
        ]
        return _consent("Microsoft", found) if found else None
    if host == "accounts.google.com" and path == "/o/oauth2/v2/auth":
        found = [s for s in scopes if s.startswith(_GOOGLE_RISKY) or s == _GOOGLE_DRIVE]
        return _consent("Google", found) if found else None
    if host == "github.com" and path == "/login/oauth/authorize":
        found = [s for s in scopes if s in _GITHUB_SCOPES]
        return _consent("GitHub", found) if found else None
    return None


# --- check 12: shared_hosting -----------------------------------------------------------


def _shared_suffix(host: str, data: BrandData) -> str | None:
    listed = [s for s in data.shared_hosts() if host.endswith("." + s)]
    if listed:
        return max(listed, key=len)
    if is_private_suffix(host):
        suffix = public_suffix(host)
        if suffix and host != suffix:
            return suffix
    return None


def shared_hosting(
    parsed: ParsedLink | str, brands: BrandData | ModuleType | None = None
) -> Finding | None:
    data: BrandData = brands or _real_brands  # type: ignore[assignment]
    host = parsed if isinstance(parsed, str) else parsed.host_ascii
    if not isinstance(parsed, str) and parsed.is_ip_literal:
        return None
    suffix = _shared_suffix(host, data)
    if suffix is None:
        return None
    text = f"This link is on {suffix}, a free hosting or tunnel service where anyone can publish."
    prefix = host[: -len(suffix) - 1]
    for token in re.split(r"[.\-_]", prefix):
        if brand := data.brand_for_token(token):
            site = data.main_site(brand)
            if site:
                return Finding(
                    "shared_hosting",
                    "medium",
                    f"{text} The brand name {token} appears in {host}, but the official site "
                    f"is {site}.",
                )
    return Finding("shared_hosting", "note", text)


# --- check 13: download -----------------------------------------------------------------

# FR-29 names the kinds, not the list: programs, scripts, installers, disk images.
_DANGEROUS_EXT = frozenset(
    "exe scr msi msix bat cmd apk js jse vbs vbe wsf ps1 hta lnk jar dmg iso img pkg".split()
)
_DOC_EXT = frozenset("pdf doc docx xls xlsx ppt pptx txt rtf jpg jpeg png gif zip".split())
_DOWNLOAD_TYPES = frozenset(
    {
        "application/octet-stream",
        "application/x-msdownload",
        "application/x-msdos-program",
        "application/vnd.microsoft.portable-executable",
        "application/x-dosexec",
        "application/x-executable",
        "application/vnd.android.package-archive",
        "application/java-archive",
        "application/x-apple-diskimage",
    }
)


def _extensions(parsed: ParsedLink) -> list[str]:
    name = unquote(parsed.path_and_query.partition("?")[0]).rsplit("/", 1)[-1]
    return name.lower().rstrip(". ").split(".")[1:]


def download(parsed: ParsedLink, hops: Sequence[HasHeaders] = ()) -> Finding | None:
    exts = _extensions(parsed)
    if exts and exts[-1] in _DANGEROUS_EXT:
        if len(exts) > 1 and exts[-2] in _DOC_EXT:
            return Finding(
                "download",
                "medium",
                f"This link looks like a {exts[-2]} file but ends in .{exts[-1]}, "
                "which is a program. Opening it could run it on your device.",
            )
        return Finding(
            "download",
            "medium",
            f"This link leads to a .{exts[-1]} file, which is a program, script or installer. "
            "Opening it could run it on your device.",
        )
    for hop in hops:
        headers = hop.headers
        kind = headers.get("content-type", "").split(";")[0].strip().lower()
        if "attachment" in headers.get("content-disposition", "").lower() or (
            kind in _DOWNLOAD_TYPES
        ):
            return Finding(
                "download",
                "medium",
                "This link starts a file download instead of showing a page. "
                "Only open a file if you expected it.",
            )
    return None


# --- check 14: nested_link --------------------------------------------------------------

_HTTP = re.compile(r"^https?://", re.IGNORECASE)


def _official(data: BrandData, domain: str) -> bool:
    for name in data.well_known_names():
        brand = data.brand_for_token(name)
        if brand and domain in data.official_domains(brand):
            return True
    return False


def nested_link(parsed: ParsedLink, brands: BrandData | ModuleType | None = None) -> Finding | None:
    """A query value that is an absolute http(s) link after one round of percent-decoding.
    The inner link is parsed, never fetched. (ParsedLink drops the fragment, so only the
    query is read.)"""
    data: BrandData = brands or _real_brands  # type: ignore[assignment]
    outer = registrable_domain(parsed.host_ascii)
    for _, values in _split(parsed)[1].items():
        for value in values:
            if not _HTTP.match(value):
                continue
            try:
                inner = parse_link(value)
            except InvalidLink:
                continue
            reg = registrable_domain(inner.host_ascii)
            if reg is not None and (reg == outer or _official(data, reg)):
                continue
            log.info("nested_link_found", host=parsed.host_ascii, inner_host=inner.host_ascii)
            return Finding(
                "nested_link",
                "note",
                f"This link carries another link inside it that goes to {inner.host_ascii}.",
            )
    return None


# --- all four -----------------------------------------------------------------------------


def link_signals(parsed: ParsedLink, hops: Sequence[HasHeaders] = ()) -> list[Finding]:
    """Checks 11 to 14 in order. A check that raises gives nothing and is logged once."""
    found: list[Finding] = []
    runs = (
        ("risky_action", lambda: risky_action(parsed)),
        ("shared_hosting", lambda: shared_hosting(parsed)),
        ("download", lambda: download(parsed, hops)),
        ("nested_link", lambda: nested_link(parsed)),
    )
    for name, run in runs:
        try:
            finding = run()
        except Exception as exc:  # noqa: BLE001 - one bad input must not break the card
            log.warning(
                "link_signal_failed", check=name, host=parsed.host_ascii, error=type(exc).__name__
            )
            continue
        if finding:
            log.info("link_signal", check=name, host=parsed.host_ascii, strength=finding.strength)
            found.append(finding)
    return found

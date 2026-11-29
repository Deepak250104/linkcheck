"""Request and response models for POST /api/check (PRD FR-13, FR-24; ARCHITECTURE ADR-016)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CheckId = Literal[
    "parse",
    "skeleton",
    "pairs",
    "typo",
    "mixed_scripts",
    "brand_position",
    "redirects",
    "domain_age",
    "certificate",
    "blocklist",
    "risky_action",
    "shared_hosting",
    "download",
    "nested_link",
    "security_dns",
    "page",
]


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    link: str = Field(max_length=4096)  # above 2,048 so parse_link's own message wins
    follow: bool = True


class Reason(BaseModel):
    strength: Literal["strong", "medium", "note"]
    text: str


class HopOut(BaseModel):
    url: str
    host: str
    status: int | None
    elapsed_ms: int | None
    flags: list[str]
    registrable_domain: str | None = None
    host_unicode: str | None = None  # only when it differs from `host`
    note: str | None = None
    real_name: str | None = None  # the encoded (xn--) name actually used, for look-alike hosts


class Facts(BaseModel):
    registered_on: str | None = None
    age_days: int | None = None
    domain_age_days: int | None = None
    cert_issuer: str | None = None
    cert_not_before: str | None = None
    cert_age_days: int | None = None
    blocklist: bool | None = None


class CheckItem(BaseModel):
    id: CheckId
    label: str
    status: Literal["flagged", "nothing_found", "not_run", "info"]
    detail: str = ""


class Destination(BaseModel):
    kind: Literal[
        "not_followed",
        "stopped",
        "download",
        "risky_action",
        "free_hosting",
        "official_site",
        "different_site",
        "same_site",
    ]
    host: str | None
    registrable_domain: str | None
    sentence: str
    mono: str | None = None  # exact substring of `sentence` the page shows in bold monospace
    screen: str | None = None  # what the final page showed (FR-31); None when nothing is known


class CheckResult(BaseModel):
    request_id: str | None = None
    verdict: Literal["likely_scam", "be_careful", "no_warning_signs"]
    hops: list[HopOut]
    final_host: str | None
    registrable_domain: str | None
    reasons: list[Reason]
    facts: Facts
    checks: list[CheckItem]
    duration_ms: int
    not_checked: list[str]
    destination: Destination | None = None  # FR-36, additive

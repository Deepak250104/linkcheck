"""Brand, shortener and shared-host data (ADR-019) plus the well-known name set."""

import csv
import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app.check.psl import registrable_domain

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
BRANDS_PATH = DATA_DIR / "brands.json"
TRANCO_PATH = DATA_DIR / "tranco_top20000.csv"
TRANCO_LIMIT = 5000  # same-look and letter-pair checks
TYPO_LIMIT = 1000  # typo check: curated brands plus this many Tranco names
ESTABLISHED_LIMIT = 10000  # FR-32: exact domains of these ranks never fire

_DOMAIN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
_BRAND_FIELDS = ("name", "token", "group", "domains")


class BrandDataError(ValueError):
    """brands.json is missing a key or holds a malformed value."""


@dataclass(frozen=True)
class _Data:
    by_name: dict[str, set[str]]  # lowercased brand name -> official domains
    main: dict[str, str]  # lowercased brand name -> first listed domain (the one to name)
    display: dict[str, str]  # lowercased token -> brand name
    shorteners: frozenset[str]
    shared_hosts: frozenset[str]


def _check_domain(value: object, where: str) -> str:
    if not isinstance(value, str) or not _DOMAIN.match(value):
        raise BrandDataError(f"{where}: bad domain {value!r}")
    return value


def _parse(raw: object, path: Path) -> _Data:
    if not isinstance(raw, dict):
        raise BrandDataError(f"{path}: top level must be an object")
    for key in ("brands", "shorteners", "shared_hosts"):
        if not isinstance(raw.get(key), list):
            raise BrandDataError(f"{path}: missing or non-list key {key!r}")
    by_name: dict[str, set[str]] = {}
    main: dict[str, str] = {}
    display: dict[str, str] = {}
    for i, brand in enumerate(raw["brands"]):
        for field in _BRAND_FIELDS:
            if not isinstance(brand, dict) or not brand.get(field):
                raise BrandDataError(f"{path}: brand #{i} missing field {field!r}")
        name, token = brand["name"], brand["token"]
        by_name[name.lower()] = {_check_domain(d, f"brand {name}") for d in brand["domains"]}
        main[name.lower()] = brand["domains"][0]
        display[token.lower()] = name
    return _Data(
        by_name,
        main,
        display,
        frozenset(_check_domain(d, "shorteners") for d in raw["shorteners"]),
        frozenset(_check_domain(d, "shared_hosts") for d in raw["shared_hosts"]),
    )


@cache
def _load(path: Path = BRANDS_PATH) -> _Data:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BrandDataError(f"{path}: cannot read brand data ({exc})") from exc
    return _parse(raw, path)


def _data(path: Path | str | None) -> _Data:
    return _load(Path(path) if path else BRANDS_PATH)


@cache
def _tranco_labels(path: Path, limit: int) -> frozenset[str]:
    labels: set[str] = set()
    with path.open(newline="", encoding="utf-8") as fh:
        for rank, row in enumerate(csv.reader(fh)):
            if rank >= limit:
                break
            if len(row) >= 2 and (domain := registrable_domain(row[1].strip())):
                labels.add(domain.split(".")[0])
    return frozenset(labels)


@cache
def _tranco_domains(path: Path, limit: int) -> frozenset[str]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = [row for _, row in zip(range(limit), csv.reader(fh), strict=False) if len(row) >= 2]
    return frozenset(d for row in rows if (d := registrable_domain(row[1].strip())))


def established_domains(tranco_path: Path | str | None = None) -> frozenset[str]:
    """Exact registrable domains of Tranco ranks 1-10,000 (empty without the file)."""
    tranco = Path(tranco_path) if tranco_path else TRANCO_PATH
    return _tranco_domains(tranco, ESTABLISHED_LIMIT) if tranco.exists() else frozenset()


def typo_names(path: Path | str | None = None, tranco_path: Path | str | None = None) -> set[str]:
    """Names the typo check compares against: curated brand tokens plus the Tranco top 1,000."""
    return well_known_names(path, tranco_path, TYPO_LIMIT)


def well_known_names(
    path: Path | str | None = None,
    tranco_path: Path | str | None = None,
    limit: int = TRANCO_LIMIT,
) -> set[str]:
    """Brand tokens plus first labels of the top Tranco domains (Tranco optional)."""
    names = set(_data(path).display)
    tranco = Path(tranco_path) if tranco_path else TRANCO_PATH
    if tranco.exists():
        names |= _tranco_labels(tranco, limit)
    return names


def official_domains(brand: str, path: Path | str | None = None) -> set[str]:
    return set(_data(path).by_name.get(brand.lower(), ()))


def main_site(brand: str, path: Path | str | None = None) -> str | None:
    """The domain to name as "the official site": the first one listed in brands.json."""
    return _data(path).main.get(brand.lower())


def shorteners(path: Path | str | None = None) -> set[str]:
    return set(_data(path).shorteners)


def shared_hosts(path: Path | str | None = None) -> set[str]:
    return set(_data(path).shared_hosts)


def brand_for_token(token: str, path: Path | str | None = None) -> str | None:
    return _data(path).display.get(token.lower())


def brand_for_domain(domain: str, path: Path | str | None = None) -> str | None:
    """The brand whose official domains contain `domain` (about 90 brands, so a plain scan)."""
    data = _data(path)
    return next((n for n in set(data.display.values()) if domain in data.by_name[n.lower()]), None)

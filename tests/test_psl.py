"""Public Suffix List loader cases (TESTING section 3, psl; ADR-001, FR-01)."""

import re
from pathlib import Path

import pytest

from app.check import psl

DATA = Path(__file__).resolve().parent.parent / "data"
LIST_FILE = DATA / "public_suffix_list.dat"
VECTORS_FILE = DATA / "test_psl.txt"

needs_list = pytest.mark.skipif(
    not LIST_FILE.exists(), reason=f"{LIST_FILE.name} missing: run scripts/fetch_data.py"
)
needs_vectors = pytest.mark.skipif(
    not VECTORS_FILE.exists(), reason=f"{VECTORS_FILE.name} missing: run scripts/fetch_data.py"
)

_ROW = re.compile(r"^checkPublicSuffix\((null|'[^']*'),\s*(null|'[^']*')\);")


def _vectors() -> list[tuple[str | None, str | None]]:
    if not VECTORS_FILE.exists():
        return []
    rows = []
    for line in VECTORS_FILE.read_text(encoding="utf-8").splitlines():
        m = _ROW.match(line)
        if m:
            rows.append(tuple(None if g == "null" else g[1:-1] for g in m.groups()))
    return rows


VECTORS = _vectors()


@needs_vectors
def test_vector_file_parsed() -> None:
    assert len(VECTORS) == len(
        [x for x in VECTORS_FILE.read_text(encoding="utf-8").splitlines() if x.startswith("check")]
    )


@needs_list
@needs_vectors
@pytest.mark.parametrize(("host", "expected"), VECTORS)
def test_official_vectors(host: str | None, expected: str | None) -> None:
    assert psl.registrable_domain(host) == expected


@needs_list
def test_subdomain_gives_registrable() -> None:
    assert psl.registrable_domain("login.example.co.uk") == "example.co.uk"


@needs_list
@pytest.mark.parametrize(
    "host", ["co.uk", "com", "github.io", "127.0.0.1", "1.2.3", "::1", "[::1]"]
)
def test_suffix_or_address_gives_none(host: str) -> None:
    assert psl.registrable_domain(host) is None


@needs_list
@pytest.mark.parametrize("host", ["example.com.", "a..example.com", "", "."])
def test_trailing_dot_and_empty_labels_give_none(host: str) -> None:
    assert psl.registrable_domain(host) is None
    assert psl.public_suffix(host) is None


@needs_list
def test_public_suffix_values() -> None:
    assert psl.public_suffix("login.example.co.uk") == "co.uk"
    assert psl.public_suffix("co.uk") == "co.uk"
    assert psl.public_suffix("a.foo.ck") == "foo.ck"  # wildcard *.ck
    assert psl.public_suffix("www.ck") == "ck"  # exception !www.ck


@needs_list
def test_unknown_tld_uses_default_rule() -> None:
    assert psl.public_suffix("a.b.nosuchtld") == "nosuchtld"
    assert psl.registrable_domain("a.b.nosuchtld") == "b.nosuchtld"
    assert psl.is_private_suffix("a.b.nosuchtld") is False


@needs_list
@pytest.mark.parametrize("host", ["foo.workers.dev", "x.github.io", "y.pages.dev"])
def test_private_section(host: str) -> None:
    assert psl.is_private_suffix(host) is True


@needs_list
@pytest.mark.parametrize("host", ["example.co.uk", "example.com", "co.uk"])
def test_icann_section(host: str) -> None:
    assert psl.is_private_suffix(host) is False


@needs_list
def test_private_flag_false_for_non_hosts() -> None:
    assert psl.is_private_suffix("127.0.0.1") is False
    assert psl.is_private_suffix("example.com.") is False


def test_loader_reads_fixture(tmp_path: Path) -> None:
    f = tmp_path / "psl.dat"
    f.write_text(
        "// ===BEGIN ICANN DOMAINS===\nzz\n*.kw\n!www.kw\n"
        "// ===END ICANN DOMAINS===\n// ===BEGIN PRIVATE DOMAINS===\nhost.zz\n"
        "// ===END PRIVATE DOMAINS===\n",
        encoding="utf-8",
    )
    rules = psl.load_suffix_list(f)
    assert psl.registrable_domain("a.b.host.zz", rules) == "b.host.zz"
    assert psl.is_private_suffix("a.b.host.zz", rules) is True
    assert psl.is_private_suffix("a.b.zz", rules) is False
    assert psl.registrable_domain("a.www.kw", rules) == "www.kw"
    assert psl.registrable_domain("www.kw", rules) == "www.kw"
    assert psl.registrable_domain("kw", rules) is None

import hashlib
import importlib.util
import re
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "fetch_data.py"
spec = importlib.util.spec_from_file_location("fetch_data", SCRIPT)
fetch_data = importlib.util.module_from_spec(spec)
sys.modules["fetch_data"] = fetch_data
spec.loader.exec_module(fetch_data)


def make_source(tmp_path: Path, body: bytes, sha: str | None = None):
    origin = tmp_path / "origin.txt"
    origin.write_bytes(body)
    sha = sha or hashlib.sha256(body).hexdigest()
    return fetch_data.Source("out.txt", origin.as_uri(), sha)


def test_matching_hash_installs_file(tmp_path):
    dest = tmp_path / "data"
    src = make_source(tmp_path, b"hello")
    assert fetch_data.fetch_all([src], dest, timeout=5) == 0
    assert (dest / "out.txt").read_bytes() == b"hello"
    assert [p.name for p in dest.iterdir()] == ["out.txt"]


def test_changed_checksum_exits_nonzero_and_keeps_nothing(tmp_path, capsys):
    dest = tmp_path / "data"
    src = make_source(tmp_path, b"hello", sha="0" * 64)
    assert fetch_data.fetch_all([src], dest, timeout=5) != 0
    assert "out.txt" in capsys.readouterr().err
    assert list(dest.iterdir()) == []  # no bad file, no temp file left


def test_mismatch_does_not_overwrite_existing_good_file(tmp_path):
    dest = tmp_path / "data"
    dest.mkdir()
    (dest / "out.txt").write_bytes(b"stale")
    src = make_source(tmp_path, b"hello", sha="0" * 64)
    assert fetch_data.fetch_all([src], dest, timeout=5) != 0
    assert (dest / "out.txt").read_bytes() == b"stale"


def test_existing_file_with_right_hash_is_not_downloaded(tmp_path):
    dest = tmp_path / "data"
    dest.mkdir()
    (dest / "out.txt").write_bytes(b"hello")
    sha = hashlib.sha256(b"hello").hexdigest()
    src = fetch_data.Source("out.txt", (tmp_path / "missing").as_uri(), sha)
    assert fetch_data.fetch_all([src], dest, timeout=5) == 0


def test_existing_file_with_wrong_hash_is_replaced(tmp_path):
    dest = tmp_path / "data"
    dest.mkdir()
    (dest / "out.txt").write_bytes(b"old")
    src = make_source(tmp_path, b"hello")
    assert fetch_data.fetch_all([src], dest, timeout=5) == 0
    assert (dest / "out.txt").read_bytes() == b"hello"


def test_unreachable_source_exits_nonzero(tmp_path):
    src = fetch_data.Source("out.txt", (tmp_path / "nope").as_uri(), "0" * 64)
    assert fetch_data.fetch_all([src], tmp_path / "data", timeout=5) != 0


def test_four_targets_with_pinned_hashes():
    names = {s.filename for s in fetch_data.SOURCES}
    assert names == {
        "confusables.txt",
        "public_suffix_list.dat",
        "test_psl.txt",
        "tranco_top20000.csv",
    }
    for s in fetch_data.SOURCES:
        assert re.fullmatch(r"[0-9a-f]{64}", s.sha256), s.filename
        assert s.url.startswith("https://"), s.filename


def test_tranco_url_is_pinned_to_a_list_id():
    tranco = next(s for s in fetch_data.SOURCES if s.filename == "tranco_top20000.csv")
    assert f"/download/{fetch_data.TRANCO_LIST_ID}/20000" in tranco.url


@pytest.mark.parametrize("filename", ["public_suffix_list.dat", "test_psl.txt"])
def test_psl_urls_are_pinned_to_a_commit(filename):
    # publicsuffix.org and the repo's main branch change weekly, which broke a fresh clone's build
    source = next(s for s in fetch_data.SOURCES if s.filename == filename)
    assert source.url.startswith(
        f"https://raw.githubusercontent.com/publicsuffix/list/{fetch_data.PSL_COMMIT}/"
    )
    assert re.fullmatch(r"[0-9a-f]{40}", fetch_data.PSL_COMMIT)


@pytest.mark.parametrize("name", ["TRANCO_LIST_ID", "CONFUSABLES_VERSION", "PSL_COMMIT"])
def test_versions_recorded(name):
    assert getattr(fetch_data, name)

import time
from pathlib import Path

import pytest

from app.check.skeleton import load_confusables, skeleton

DATA = Path(__file__).resolve().parent.parent / "data" / "confusables.txt"
needs_data = pytest.mark.skipif(
    not DATA.exists(), reason="data/confusables.txt missing: run scripts/fetch_data.py"
)


def test_loader_reads_small_fixture(tmp_path: Path) -> None:
    f = tmp_path / "c.txt"
    f.write_text(
        "# comment\n\n0031 ;\t006C ;\tMA\t# ( 1 → l ) ONE\n006D ;\t0072 006E ;\tMA\t# m\n",
        encoding="utf-8",
    )
    table = load_confusables(f)
    assert table == {"1": "l", "m": "rn"}
    assert skeleton("PAYPA1", table) == "paypal"


@needs_data
@pytest.mark.parametrize(
    ("fake", "brand"),
    [
        ("rnicrosoft", "microsoft"),
        ("micrоsoft", "microsoft"),  # Cyrillic о
        ("paypa1", "paypal"),
        ("g00gle", "google"),
    ],
)
def test_spec_rows_match(fake: str, brand: str) -> None:
    assert fake != brand
    assert skeleton(fake) == skeleton(brand)


@needs_data
def test_vvikipedia_does_not_match_on_skeleton_alone() -> None:
    assert skeleton("vvikipedia") != skeleton("wikipedia")


@needs_data
def test_cyrillic_and_greek_homoglyphs() -> None:
    assert skeleton("аpple") == skeleton("apple")  # Cyrillic а
    assert skeleton("gοοgle") == skeleton("google")  # Greek omicron


@needs_data
def test_case_folded_last() -> None:
    assert skeleton("GOOGLE") == skeleton("google")
    assert skeleton("G00GLE") == skeleton("google")


@needs_data
@pytest.mark.parametrize("text", ["rnicrosoft", "paypa1", "аpple", "g00gle", "", "a\U0001d41ab"])
def test_idempotent(text: str) -> None:
    assert skeleton(skeleton(text)) == skeleton(text)


@needs_data
def test_unrelated_names_do_not_collide() -> None:
    assert skeleton("google") != skeleton("gogle")
    assert skeleton("amazon") != skeleton("apple")


@needs_data
def test_empty_string() -> None:
    assert skeleton("") == ""


@needs_data
def test_non_bmp_characters() -> None:
    assert skeleton("\U0001d41a") == "a"  # mathematical bold a
    assert skeleton("\U0001f600x") == "\U0001f600x"  # emoji passes through


@needs_data
def test_long_input_is_fast() -> None:
    text = "rnicrоsoft1" * 1000
    start = time.perf_counter()
    result = skeleton(text)
    assert time.perf_counter() - start < 1.0
    assert len(result) >= 10_000

"""Fixture checks for the evaluation scripts (TESTING section 3, T23). Offline; no data files."""

import json
from pathlib import Path

import pytest

from app.check.types import Finding
from scripts import eval_names, make_lookalikes
from scripts.make_lookalikes import TECHNIQUES, generate

BRANDS = ["google", "paypal", "microsoft", "netflix", "walmart"]


def _flag(strength: str = "medium") -> list[Finding]:
    return [Finding("typo", strength, "fixture")]


def test_every_technique_is_counted() -> None:
    items = generate(BRANDS)
    assert len(TECHNIQUES) == 14
    assert {i.technique for i in items} == set(TECHNIQUES)
    counts = eval_names.catch_rates(items, lambda host: [])
    assert set(counts) == set(TECHNIQUES)
    assert sum(total for total, _ in counts.values()) == len(items)
    assert all(caught == 0 for _, caught in counts.values())


def test_catch_rate_counts_medium_and_strong_only() -> None:
    items = generate(["paypal"])

    def check(host: str) -> list[Finding]:
        return [Finding("note", "note", "n")] if host.startswith("paypal-") else _flag()

    counts = eval_names.catch_rates(items, check)
    keyword_total, keyword_caught = counts["brand_keyword"]
    assert keyword_total > 0 and keyword_caught == 0
    total, caught = counts["wrong_ending"]
    assert caught == total


def test_same_input_gives_identical_lookalikes() -> None:
    assert generate(BRANDS) == generate(list(BRANDS))
    hosts = [i.host for i in generate(BRANDS)]
    assert len(hosts) == len(set(hosts))


def test_generated_hosts_are_text_labelled_with_their_brand() -> None:
    for item in generate(BRANDS):
        assert item.brand in BRANDS
        assert item.host != item.brand
        assert " " not in item.host and "/" not in item.host


def test_cli_writes_dated_json(tmp_path: Path) -> None:
    out = make_lookalikes.write_json(generate(["paypal"]), tmp_path, "2026-11-23")
    assert out.name == "lookalikes-2026-11-23.json"
    rows = json.loads(out.read_text(encoding="utf-8"))
    assert {"host", "technique", "brand"} <= set(rows[0])


def test_rank_bands_reported_separately() -> None:
    rows = [
        (1, "a.com"),
        (2, "bad1.com"),
        (3, "c.com"),
        (4, "bad2.com"),
        (5, "bad3.com"),
        (6, "f.com"),
    ]

    def check(host: str) -> list[Finding]:
        return _flag("strong") if host.startswith("bad") else []

    first, second = eval_names.evaluate_ranks(rows, check, edges=(3,))
    assert (first.label, first.total, first.flagged) == ("ranks 1-3", 3, ["bad1.com"])
    assert (second.label, second.total, second.flagged) == (
        "ranks 4-6",
        3,
        ["bad2.com", "bad3.com"],
    )
    assert first.rate == pytest.approx(1 / 3)
    assert second.rate == pytest.approx(2 / 3)


def test_read_tranco_ranks(tmp_path: Path) -> None:
    f = tmp_path / "t.csv"
    f.write_text("1,google.com\n2,facebook.com\n\n", encoding="utf-8")
    assert eval_names.read_tranco(f) == [(1, "google.com"), (2, "facebook.com")]


def test_missing_snapshot_skips_gracefully(tmp_path: Path) -> None:
    lines = eval_names.snapshot_sections([tmp_path / "nope.txt"], lambda h: [], None)
    assert len(lines) == 1
    assert "skipped" in lines[0] and "nope.txt" in lines[0]


def test_snapshot_reports_host_only_and_date_from_name(tmp_path: Path) -> None:
    f = tmp_path / "openphish-2026-11-20.txt"
    f.write_text(
        "https://evil-paypa1.example/secret/path?token=abc123\nnot a link at all ###\n"
        "http://fine.example/\n",
        encoding="utf-8",
    )

    def check(host: str) -> list[Finding]:
        return _flag() if "evil" in host else []

    text = "\n".join(eval_names.snapshot_sections([f], check, None))
    assert "2026-11-20" in text
    assert "evil-paypa1.example" in text
    assert "secret" not in text and "abc123" not in text and "https://" not in text


def test_snapshot_date_override(tmp_path: Path) -> None:
    f = tmp_path / "list.txt"
    f.write_text("http://x.example/\n", encoding="utf-8")
    text = "\n".join(eval_names.snapshot_sections([f], lambda h: [], "2026-11-23"))
    assert "2026-11-23" in text


def test_default_bands_put_the_held_out_band_first_in_the_report(tmp_path: Path) -> None:
    tranco = tmp_path / "t.csv"
    tranco.write_text("".join(f"{r},site{r}.com\n" for r in range(1, 20001)), encoding="utf-8")
    bands = eval_names.evaluate_ranks(eval_names.read_tranco(tranco), lambda h: [])
    assert [b.label for b in bands] == [
        "ranks 1-5,000",
        "ranks 5,001-10,000",
        "ranks 10,001-20,000",
    ]
    lines = eval_names.build_report([], lambda h: [], tranco, [], "2026-11-29")
    bands_at = [i for i, line in enumerate(lines) if line.startswith("ranks ")]
    assert lines[bands_at[0]].startswith("ranks 10,001-20,000:")
    assert all("(for reference)" in lines[i] for i in bands_at[1:])

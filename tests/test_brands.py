import json
from pathlib import Path

import pytest

from app.check import brands

TRANCO = Path(__file__).parent.parent / "data" / "tranco_top20000.csv"
needs_tranco = pytest.mark.skipif(
    not TRANCO.exists(), reason="Tranco file missing: run scripts/fetch_data.py"
)


def _write(tmp_path, data):
    path = tmp_path / "brands.json"
    path.write_text(json.dumps(data))
    return path


GOOD = {
    "brands": [{"name": "Acme Co", "token": "acme", "group": "general", "domains": ["acme.com"]}],
    "shorteners": ["bit.ly"],
    "shared_hosts": ["workers.dev"],
}


def test_data_loads_and_every_brand_has_official_domain():
    assert brands.official_domains("Google")
    for name in brands._load().by_name:
        assert brands.official_domains(name)


def test_official_domains_is_set_and_case_insensitive():
    result = brands.official_domains("PAYPAL")
    assert isinstance(result, set)
    assert "paypal.com" in result
    assert brands.official_domains("no such brand") == set()


def test_shorteners_include_required():
    assert {"bit.ly", "t.co", "tinyurl.com"} <= brands.shorteners()


def test_shared_hosts_is_nonempty_set():
    assert "workers.dev" in brands.shared_hosts()


def test_brand_for_token():
    assert brands.brand_for_token("paypal") == "PayPal"
    assert brands.brand_for_token("PayPal") == "PayPal"
    assert brands.brand_for_token("zzzznope") is None


def test_well_known_names_has_brand_tokens_without_tranco(tmp_path):
    names = brands.well_known_names(tranco_path=tmp_path / "missing.csv")
    assert {"microsoft", "paypal", "discord", "steam", "chase", "sbi"} <= names


@needs_tranco
def test_well_known_names_adds_tranco_first_labels():
    names = brands.well_known_names()
    assert {"microsoft", "paypal", "google", "wikipedia"} <= names


def test_tranco_limit_and_psl_rule(tmp_path):
    csv = tmp_path / "t.csv"
    csv.write_text("1,example.com\n2,www.bbc.co.uk\n3,late.org\n")
    path = _write(tmp_path, GOOD)
    names = brands.well_known_names(path, csv, limit=2)
    assert names == {"acme", "example", "bbc"}


def test_missing_key_raises_clear_error(tmp_path):
    bad = {k: v for k, v in GOOD.items() if k != "shorteners"}
    with pytest.raises(brands.BrandDataError, match="shorteners"):
        brands.shorteners(_write(tmp_path, bad))


def test_brand_missing_field_raises(tmp_path):
    bad = {**GOOD, "brands": [{"name": "X", "token": "x", "group": "g"}]}
    with pytest.raises(brands.BrandDataError, match="domains"):
        brands.official_domains("X", _write(tmp_path, bad))


def test_bad_domain_raises_at_load(tmp_path):
    bad = {**GOOD, "shorteners": ["not a domain"]}
    with pytest.raises(brands.BrandDataError, match="not a domain"):
        brands.shorteners(_write(tmp_path, bad))
    bad = {**GOOD, "brands": [{**GOOD["brands"][0], "domains": ["Bad_Domain"]}]}
    with pytest.raises(brands.BrandDataError, match="Bad_Domain"):
        brands.brand_for_token("acme", _write(tmp_path, bad))


@pytest.mark.parametrize(
    ("brand", "site"),
    [
        ("Amazon", "amazon.com"),
        ("PayPal", "paypal.com"),
        ("eBay", "ebay.com"),
        ("DHL", "dhl.com"),
        ("Discord", "discord.com"),
        ("Binance", "binance.com"),
        ("Telegram", "telegram.org"),
        ("microsoft", "microsoft.com"),
    ],
)
def test_main_site_is_the_first_listed_domain(brand: str, site: str) -> None:
    assert brands.main_site(brand) == site


def test_main_site_unknown_brand_is_none() -> None:
    assert brands.main_site("no such brand") is None


def test_established_domains_are_exact_registrable_domains_within_limit(tmp_path):
    csv = tmp_path / "t.csv"
    rows = [f"{i},site{i}.com" for i in range(1, brands.ESTABLISHED_LIMIT + 1)]
    csv.write_text("\n".join(["1,www.bbc.co.uk", *rows[1:], "99999,late.org"]) + "\n")
    domains = brands.established_domains(csv)
    assert "bbc.co.uk" in domains and "site2.com" in domains
    assert "late.org" not in domains


def test_established_domains_empty_without_file(tmp_path):
    assert brands.established_domains(tmp_path / "missing.csv") == frozenset()


def test_typo_names_use_only_top_thousand(tmp_path):
    csv = tmp_path / "t.csv"
    rows = [f"{i},site{i}.com" for i in range(1, brands.TYPO_LIMIT + 2)]
    csv.write_text("\n".join(rows) + "\n")
    names = brands.typo_names(tranco_path=csv)
    assert "site1" in names and f"site{brands.TYPO_LIMIT}" in names
    assert f"site{brands.TYPO_LIMIT + 1}" not in names

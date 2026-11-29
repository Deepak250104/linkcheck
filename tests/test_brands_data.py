import json
import re
from pathlib import Path

DATA = json.loads((Path(__file__).parent.parent / "data" / "brands.json").read_text())
DOMAIN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


def test_loads_with_enough_brands():
    assert len(DATA["brands"]) >= 85


def test_every_brand_has_official_domain():
    for brand in DATA["brands"]:
        assert brand["token"] == brand["token"].lower() and brand["token"]
        assert brand["domains"], brand["name"]


def test_names_unique():
    names = [b["name"] for b in DATA["brands"]]
    assert len(names) == len(set(names))


def test_domains_well_formed():
    everything = [d for b in DATA["brands"] for d in b["domains"]]
    everything += DATA["shorteners"] + DATA["shared_hosts"]
    for d in everything:
        assert DOMAIN.match(d), d


def test_shorteners_hold_required():
    assert {"bit.ly", "t.co", "tinyurl.com"} <= set(DATA["shorteners"])


def test_shared_hosts_nonempty_and_disjoint_from_brands():
    assert DATA["shared_hosts"]
    official = {d for b in DATA["brands"] for d in b["domains"]}
    assert not official & set(DATA["shared_hosts"])

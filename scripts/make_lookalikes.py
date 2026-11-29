"""Generate synthetic lookalike host names for every brand (ADR-018, FR-26).

Deterministic: no randomness, no clock in `generate`. Hosts are plain text; nothing is resolved
or fetched. The CLI writes a dated JSON file under eval_out/ (git-ignored).
"""

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRANDS_PATH = ROOT / "data" / "brands.json"
OUT_DIR = ROOT / "eval_out"

TECHNIQUES = (
    "homoglyph",
    "rn_for_m",
    "vv_for_w",
    "digit_swap",
    "missing_letter",
    "extra_letter",
    "swapped_neighbours",
    "repeated_letter",
    "keyboard_neighbour",
    "hyphenation",
    "brand_subdomain",
    "brand_keyword",
    "wrong_ending",
    "punycode",
)

# Cyrillic letters that look like Latin ones
_HOMOGLYPHS = {
    "a": "а",
    "c": "с",
    "e": "е",
    "i": "і",
    "o": "о",
    "p": "р",
    "x": "х",
    "y": "у",
}
_DIGITS = {"l": "1", "o": "0", "i": "1"}
_QWERTY = (
    "qwertyuiop",
    "asdfghjkl",
    "zxcvbnm",
)
_KEYWORDS = ("login", "secure")
_ENDINGS = ("xyz", "top")
_FILLER_DOMAIN = "account-verify.com"  # synthetic; not a real destination


@dataclass(frozen=True)
class Lookalike:
    host: str
    technique: str
    brand: str


def _neighbours(ch: str) -> list[str]:
    for r, row in enumerate(_QWERTY):
        if ch in row:
            i = row.index(ch)
            near = [row[j] for j in (i - 1, i + 1) if 0 <= j < len(row)]
            for other in (r - 1, r + 1):
                if 0 <= other < len(_QWERTY):
                    near += [_QWERTY[other][j] for j in (i - 1, i) if 0 <= j < len(_QWERTY[other])]
            return sorted(near)
    return []


def _spots(n: int) -> list[int]:
    """Up to three positions: start (after the first letter), middle, end."""
    return sorted({1, n // 2, n - 1} - {0}) if n > 1 else []


def _replace_at(name: str, i: int, text: str) -> str:
    return name[:i] + text + name[i + 1 :]


def _variants(name: str, technique: str) -> list[str]:
    """Label variants for one technique (before the .com / ending is added)."""
    n = len(name)
    out: list[str] = []
    if technique == "homoglyph":
        spots = [i for i, c in enumerate(name) if c in _HOMOGLYPHS]
        out = [_replace_at(name, i, _HOMOGLYPHS[name[i]]) for i in spots[:1]]
    elif technique == "punycode":
        spots = [i for i, c in enumerate(name) if c in _HOMOGLYPHS]
        out = [_replace_at(name, i, _HOMOGLYPHS[name[i]]) for i in spots[-1:]]
    elif technique == "rn_for_m":
        out = [name.replace("m", "rn", 1)] if "m" in name else []
    elif technique == "vv_for_w":
        out = [name.replace("w", "vv", 1)] if "w" in name else []
    elif technique == "digit_swap":
        out = [name.replace(c, d, 1) for c, d in _DIGITS.items() if c in name]
    elif technique == "missing_letter":
        out = [name[:i] + name[i + 1 :] for i in _spots(n)]
    elif technique == "extra_letter":
        out = [name[:i] + "x" + name[i:] for i in _spots(n)]
    elif technique == "swapped_neighbours":
        out = [name[: i - 1] + name[i] + name[i - 1] + name[i + 1 :] for i in _spots(n) if i < n]
    elif technique == "repeated_letter":
        out = [name[: i + 1] + name[i] + name[i + 1 :] for i in (1, n - 1) if n > 1]
    elif technique == "keyboard_neighbour":
        for i in _spots(n):
            near = _neighbours(name[i])
            if near:
                out.append(_replace_at(name, i, near[0]))
    elif technique == "hyphenation":
        out = [name[:i] + "-" + name[i:] for i in (n // 2,) if n > 3]
    return [v for v in dict.fromkeys(out) if v != name and len(v) > 1]


def _encode(label: str) -> str:
    return label.encode("idna").decode("ascii")


def _hosts(name: str, technique: str) -> list[str]:
    if technique == "brand_subdomain":
        return [f"{name}.{_FILLER_DOMAIN}"]
    if technique == "brand_keyword":
        return [f"{name}-{k}.com" for k in _KEYWORDS]
    if technique == "wrong_ending":
        return [f"{name}.{tld}" for tld in _ENDINGS]
    labels = _variants(name, technique)
    if technique == "punycode":
        return [f"{_encode(v)}.com" for v in labels]
    return [f"{v}.com" for v in labels]


def generate(brands: list[str]) -> list[Lookalike]:
    """Lookalike hosts for each brand token, in a fixed order, without duplicates."""
    seen: set[str] = set()
    out: list[Lookalike] = []
    for brand in sorted(set(brands)):
        for technique in TECHNIQUES:
            for host in _hosts(brand, technique):
                if host not in seen and host != f"{brand}.com":
                    seen.add(host)
                    out.append(Lookalike(host, technique, brand))
    return out


def load_tokens(path: Path = BRANDS_PATH) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [b["token"] for b in data["brands"]]


def write_json(items: list[Lookalike], out_dir: Path, day: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"lookalikes-{day}.json"
    rows = [asdict(i) for i in items]
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brands", type=Path, default=BRANDS_PATH)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--date", default=date.today().isoformat(), help="date in the file name")
    args = parser.parse_args()
    items = generate(load_tokens(args.brands))
    path = write_json(items, args.out_dir, args.date)
    per = {t: sum(1 for i in items if i.technique == t) for t in TECHNIQUES}
    print(f"{len(items)} lookalikes for {len({i.brand for i in items})} brands -> {path}")
    for technique, count in per.items():
        print(f"  {technique:<20}{count:>6}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

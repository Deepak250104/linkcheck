"""UTS #39 skeleton over data/confusables.txt (check 2, FR-02)."""

import unicodedata
from functools import cache
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "confusables.txt"


def load_confusables(path: Path) -> dict[str, str]:
    """Map each source character to its prototype string."""
    table: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        source, target, *_ = (part.strip() for part in line.split(";"))
        table["".join(chr(int(cp, 16)) for cp in source.split())] = "".join(
            chr(int(cp, 16)) for cp in target.split()
        )
    return table


@cache
def _default_table() -> dict[str, str]:
    return load_confusables(DEFAULT_PATH)


def load_default() -> None:
    """Read the confusables table now (start-up), so the first check does not pay for it."""
    _default_table()


def skeleton(text: str, table: dict[str, str] | None = None) -> str:
    """NFD, map through the confusables table, NFD again, lower-case last.

    Case is folded last so the table's `0 -> O` and `I -> l` land on `o` and `l`.
    No extra folds: the table already holds `m -> rn`, `1 -> l`, `0 -> O`; `w` has
    no `vv` entry, so `vvikipedia` stays apart from `wikipedia` (pair list, T07).
    """
    if table is None:
        table = _default_table()
    decomposed = unicodedata.normalize("NFD", text)
    mapped = "".join(table.get(ch, ch) for ch in decomposed)
    return unicodedata.normalize("NFD", mapped).lower()

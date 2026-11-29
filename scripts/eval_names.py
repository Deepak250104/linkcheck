"""Measure the name checks (ADR-018, FR-26): catch rate on generated lookalikes, false alarms
on held-out Tranco ranks 10,001-20,000 (ranks 1-10,000 are in the established-domain skip list, so
they are shown for reference only), and optional offline phishing snapshots.

Offline only: reads local files, fetches nothing. From a snapshot only the host name is read and
reported, never the full link. Numbers are reported as measured; there is no pass mark.
"""

import argparse
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # lets `python scripts/eval_names.py` import app/ and scripts/

from app.check.lookalike import name_signals  # noqa: E402
from app.check.parse import InvalidLink, parse_link  # noqa: E402
from app.check.types import Finding  # noqa: E402
from scripts.make_lookalikes import TECHNIQUES, Lookalike, generate, load_tokens  # noqa: E402

TRANCO_PATH = ROOT / "data" / "tranco_top20000.csv"
OUT_DIR = ROOT / "eval_out"
EDGES = (5000, 10000)  # the band after the last edge is held out from the skip list
FLAGGED = {"medium", "strong"}
MAX_LISTED = 300  # flagged hosts listed per set in the report

Check = Callable[[str], list[Finding]]
_DATE_IN_NAME = re.compile(r"(\d{4})-?(\d{2})-?(\d{2})")


@dataclass(frozen=True)
class Band:
    label: str
    total: int
    flagged: list[str]

    @property
    def rate(self) -> float:
        return len(self.flagged) / self.total if self.total else 0.0


def check_host(host: str) -> list[Finding]:
    """Name checks for one host through the same parser the service uses. [] when invalid."""
    try:
        link = parse_link(f"https://{host}/")
    except InvalidLink:
        return []
    return name_signals(link.host_unicode, link.host_ascii)


def is_flagged(findings: list[Finding]) -> bool:
    return any(f.strength in FLAGGED for f in findings)


def catch_rates(items: list[Lookalike], check: Check) -> dict[str, tuple[int, int]]:
    """technique -> (generated, caught); every technique is present, even with zero rows."""
    counts = {t: [0, 0] for t in TECHNIQUES}
    for item in items:
        counts[item.technique][0] += 1
        counts[item.technique][1] += is_flagged(check(item.host))
    return {t: (total, caught) for t, (total, caught) in counts.items()}


def read_tranco(path: Path) -> list[tuple[int, str]]:
    rows: list[tuple[int, str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        rank, _, host = line.partition(",")
        if rank.strip().isdigit() and host.strip():
            rows.append((int(rank), host.strip().lower()))
    return rows


def evaluate_ranks(
    rows: list[tuple[int, str]], check: Check, edges: tuple[int, ...] = EDGES
) -> list[Band]:
    """One band per edge, then the rest: ranks 1..e1, e1+1..e2, ..., e_last+1..end."""
    top = max((r for r, _ in rows), default=edges[-1])
    bounds = [0, *edges, max(top, edges[-1] + 1)]
    bands: list[Band] = []
    for lo, hi in zip(bounds, bounds[1:], strict=False):
        hosts = [h for r, h in rows if lo < r <= hi]
        bands.append(
            Band(f"ranks {lo + 1:,}-{hi:,}", len(hosts), [h for h in hosts if is_flagged(check(h))])
        )
    return bands


def snapshot_hosts(path: Path) -> list[str]:
    """Host names only, from lines that are links or bare domains; the rest is dropped."""
    hosts: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        try:
            hosts.append(parse_link(text).host_unicode)
        except InvalidLink:
            continue
    return hosts


def snapshot_date(path: Path, override: str | None) -> str:
    if override:
        return override
    m = _DATE_IN_NAME.search(path.name)
    return f"{m[1]}-{m[2]}-{m[3]}" if m else "unknown date"


def snapshot_sections(paths: list[Path], check: Check, override: str | None) -> list[str]:
    lines: list[str] = []
    for path in paths:
        if not path.is_file():
            lines.append(f"{path.name}: skipped, file not found (download it first)")
            continue
        hosts = snapshot_hosts(path)
        flagged = sorted({h for h in hosts if is_flagged(check(h))})
        rate = len(flagged) / len(hosts) if hosts else 0.0
        lines.append(
            f"{path.name} ({snapshot_date(path, override)}): {len(hosts)} hosts, "
            f"{len(flagged)} flagged ({rate:.1%})"
        )
        lines += [f"  {h}" for h in flagged[:MAX_LISTED]]
    return lines


def build_report(
    items: list[Lookalike],
    check: Check,
    tranco: Path,
    snapshots: list[Path],
    date_override: str | None,
) -> list[str]:
    lines = [
        "Lookalike catch rate (flagged medium or strong)",
        f"{'technique':<22}{'made':>6}{'caught':>8}{'rate':>8}",
    ]
    total = caught_all = 0
    for technique, (n, caught) in catch_rates(items, check).items():
        lines.append(f"{technique:<22}{n:>6}{caught:>8}{(caught / n if n else 0):>8.1%}")
        total, caught_all = total + n, caught_all + caught
    lines.append(
        f"{'all':<22}{total:>6}{caught_all:>8}{(caught_all / total if total else 0):>8.1%}"
    )
    lines += ["", "Legitimate names: Tranco (false alarm = flagged medium or strong)"]
    if tranco.is_file():
        *reference, held_out = evaluate_ranks(read_tranco(tranco), check)
        lines.append("Held-out (not in the skip list): the false-alarm figure")
        for band, note in [(held_out, ""), *((b, " (for reference)") for b in reference)]:
            lines.append(
                f"{band.label}{note}: {band.total} names, "
                f"{len(band.flagged)} flagged ({band.rate:.2%})"
            )
            lines += [f"  {h}" for h in band.flagged[:MAX_LISTED]]
    else:
        lines.append(f"skipped: {tranco.name} not found, run scripts/fetch_data.py")
    if snapshots:
        lines += ["", "Phishing snapshots (host names only, name checks only)"]
        lines += snapshot_sections(snapshots, check, date_override)
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", nargs="*", type=Path, help="offline phishing list files")
    parser.add_argument("--tranco", type=Path, default=TRANCO_PATH)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--date", help="date for snapshots whose file name has none")
    args = parser.parse_args()
    lines = build_report(
        generate(load_tokens()), check_host, args.tranco, args.snapshots, args.date
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out = args.out_dir / f"eval-names-{date.today().isoformat()}.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    shown = next((i for i, line in enumerate(lines) if line.startswith("Legitimate")), len(lines))
    print("\n".join(lines[:shown]))
    print("\n".join(line for line in lines[shown:] if not line.startswith("  ")))
    print(f"\nfull report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

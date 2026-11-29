"""Measure check speed (PRD section 2, ADR-012, T24): median and 95th percentile of
`check_link()` over legitimate sites, follow on and name-only, reported separately.

In-process, not through the API (TESTING open question 10): the API limiter would be measured
instead. One discarded warm-up check runs first so the cold start and the first-call data
loading are excluded. Numbers are a measurement only: PASS/over is printed, nothing is
enforced and the exit code is 0.

`--live` makes real network calls (DNS, the chain, RDAP, URLhaus): run it by hand on a personal
network, never an employer network, and never against the deployed service. `--dry-run N` uses
instant fakes and touches no network. Only host names are printed or stored, never full links.
"""

import argparse
import asyncio
import json
import math
import sys
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # lets `python scripts/eval_speed.py` import app/

from app.check.parse import InvalidLink, parse_link  # noqa: E402
from app.check.rdap import AgeResult  # noqa: E402
from app.check.service import NOT_FOLLOWED, SCRIPT_LINE, check_link  # noqa: E402
from app.check.trace import STOP_MESSAGES, Hop, StopReason, TraceResult, trace  # noqa: E402
from app.check.types import ParsedLink  # noqa: E402
from app.check.urlhaus import BlocklistResult  # noqa: E402

SITES_PATH = ROOT / "data" / "tranco_top20000.csv"
OUT_DIR = ROOT / "eval_out"
TARGETS_MS = {True: 5000, False: 1000}  # p95 targets, follow on / name-only (ADR-012)
LIVE_NOTICE = "live mode: run on a personal network, not an employer network"

CheckFn = Callable[[str, bool], Awaitable[Any]]
_last_stop: dict[str, str | None] = {"reason": None}  # set by the live trace wrapper


@dataclass(frozen=True)
class Sample:
    host: str
    follow: bool
    duration_ms: int | None  # from the result; None when the check raised
    wall_ms: float
    partial: bool
    stop_reason: str | None
    not_checked: list[str]
    error: str | None = None


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile: the value at rank ceil(p/100 * n) of the sorted values, so the
    result is always one of the measured values. ValueError on no values or p outside (0, 100]."""
    if not values:
        raise ValueError("no values: nothing was measured")
    if not 0 < p <= 100:
        raise ValueError("p must be in (0, 100]")
    ordered = sorted(values)
    return ordered[math.ceil(p / 100 * len(ordered)) - 1]


def median(values: list[float]) -> float:
    """Middle value; the mean of the two middle values when the count is even."""
    if not values:
        raise ValueError("no values: nothing was measured")
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def read_sites(path: Path, count: int) -> list[str]:
    """First `count` valid links from a file of hosts or links (a Tranco `rank,host` line works);
    lines that fail parse_link are skipped."""
    links: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        rank, sep, rest = text.partition(",")
        if sep and rank.strip().isdigit():
            text = rest.strip()
        try:
            parse_link(text if "://" in text else f"https://{text}/")
        except InvalidLink:
            continue
        links.append(text if "://" in text else f"https://{text}/")
        if len(links) == count:
            break
    return links


def host_of(link: str) -> str:
    return parse_link(link).host_unicode


async def live_check(link: str, follow: bool) -> Any:
    """The real service: real DNS, chain, RDAP and URLhaus. Only reached through --live."""

    async def recording_trace(parsed: ParsedLink) -> TraceResult:
        result = await trace(parsed)
        _last_stop["reason"] = result.stop_reason.value
        return result

    _last_stop["reason"] = None
    return await check_link(link, follow, trace_fn=recording_trace)


async def dry_check(link: str, follow: bool) -> Any:
    """Instant, deterministic fakes for the four lookups; every 4th host stops early."""
    host = parse_link(link).host_ascii
    stop = StopReason.UNREACHABLE if sum(map(ord, host)) % 4 == 0 else StopReason.COMPLETE

    async def fake_trace(parsed: ParsedLink) -> TraceResult:
        await asyncio.sleep(0)
        _last_stop["reason"] = stop.value
        hops = [Hop(url=f"https://{host}/", host=host, status=200, elapsed_ms=1)]
        return TraceResult(hops, host, stop, STOP_MESSAGES.get(stop), 1)

    async def fake_age(*_: Any, **__: Any) -> AgeResult:
        await asyncio.sleep(0)
        return AgeResult("nothing_found", age_days=4000)

    async def fake_blocklist(*_: Any, **__: Any) -> BlocklistResult:
        await asyncio.sleep(0)
        return BlocklistResult("nothing_found")

    _last_stop["reason"] = None
    return await check_link(
        link,
        follow,
        trace_fn=fake_trace,
        age_fn=fake_age,
        blocklist_fn=fake_blocklist,
        secdns_fn=fake_blocklist,
    )


def _lines_not_run(result: Any) -> list[str]:
    """not_checked lines that mean a lookup failed; the two always-present notes are dropped."""
    return [line for line in result.not_checked if line not in (SCRIPT_LINE, NOT_FOLLOWED)]


async def _measure(link: str, follow: bool, check: CheckFn) -> Sample:
    host = host_of(link)
    _last_stop["reason"] = None
    started = time.perf_counter()
    try:
        result = await check(link, follow)
    except Exception as exc:  # noqa: BLE001 - an error is counted, the run goes on
        wall = (time.perf_counter() - started) * 1000
        return Sample(host, follow, None, wall, False, None, [], type(exc).__name__)
    wall = (time.perf_counter() - started) * 1000
    lines = _lines_not_run(result)
    partial = any(c.status == "not_run" and c.detail != NOT_FOLLOWED for c in result.checks)
    return Sample(host, follow, result.duration_ms, wall, partial, _last_stop["reason"], lines)


def run_eval(links: list[str], check: CheckFn, interval: float) -> list[Sample]:
    """One discarded warm-up check, then every link with follow on, then every link name-only,
    one check per `interval` seconds, sequentially. Returns the measured samples only."""

    async def go() -> list[Sample]:
        await _measure(links[0], True, check)  # warm-up: cold start and data loading
        samples: list[Sample] = []
        for follow in (True, False):
            for link in links:
                sample = await _measure(link, follow, check)
                samples.append(sample)
                await asyncio.sleep(max(0.0, interval - sample.wall_ms / 1000))
        return samples

    return asyncio.run(go())


def summarize(samples: list[Sample], follow: bool) -> dict[str, Any]:
    mine = [s for s in samples if s.follow == follow]
    ms = [float(s.duration_ms) for s in mine if s.duration_ms is not None]
    target = TARGETS_MS[follow]
    out: dict[str, Any] = {
        "count": len(mine),
        "errors": sum(s.error is not None for s in mine),
        "partial": sum(s.partial for s in mine),
        "stop_reasons": dict(Counter(s.stop_reason for s in mine if s.stop_reason)),
        "not_checked_lines": dict(Counter(line for s in mine for line in s.not_checked)),
        "target_ms": target,
        "median_ms": None,
        "p95_ms": None,
        "result": "no data",
    }
    if ms:
        out["median_ms"], out["p95_ms"] = median(ms), percentile(ms, 95)
        out["result"] = "PASS" if out["p95_ms"] <= target else "over"
    return out


def build_report(summaries: dict[str, dict[str, Any]], mode: str, day: str) -> list[str]:
    lines = [f"Check speed, {day} ({mode}); warm-up check discarded; measurement only", ""]
    for label, s in summaries.items():
        lines.append(f"{label}: {s['count']} checks")
        if s["p95_ms"] is not None:
            lines.append(f"  median {s['median_ms']:.0f} ms, p95 {s['p95_ms']:.0f} ms")
        lines.append(f"  target p95 at most {s['target_ms']} ms: {s['result']}")
        lines.append(f"  partial results: {s['partial']}, errors: {s['errors']}")
        for key, name in (("stop_reasons", "stop reason"), ("not_checked_lines", "not checked")):
            for item, n in sorted(s[key].items()):
                lines.append(f"  {name} x{n}: {item}")
        lines.append("")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sites", type=Path, default=SITES_PATH, help="hosts or links, one a line")
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--interval", type=float, default=1.0, help="seconds between checks")
    parser.add_argument("--live", action="store_true", help="real network calls, personal network")
    parser.add_argument("--dry-run", type=int, metavar="N", help="N checks with instant fakes")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    if not args.live and args.dry_run is None:
        parser.error(f"pass --live to measure for real ({LIVE_NOTICE}) or --dry-run N for fakes")
    if args.interval < 0:
        parser.error("--interval must be 0 or more")
    if not args.sites.is_file():
        parser.error(f"sites file not found: {args.sites.name}")

    dry = args.dry_run is not None
    if dry:
        check: CheckFn = dry_check
    else:
        print(LIVE_NOTICE)
        check = live_check
    links = read_sites(args.sites, args.dry_run if dry else args.count)
    if not links:
        parser.error("no valid sites in the sites file")

    samples = run_eval(links, check, args.interval)
    day, mode = date.today().isoformat(), "dry-run" if dry else "live"
    summaries = {"follow on": summarize(samples, True), "name-only": summarize(samples, False)}
    lines = build_report(summaries, mode, day)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    txt = args.out_dir / f"eval-speed-{day}.txt"
    txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
    data = {
        "date": day,
        "mode": mode,
        "follow_on": summaries["follow on"],
        "name_only": summaries["name-only"],
        "samples": [asdict(s) for s in samples],
    }
    txt.with_suffix(".json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"full report: {txt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

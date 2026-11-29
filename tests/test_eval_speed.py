"""Fixture checks for scripts/eval_speed.py (T24). Offline: fakes only, never a network call."""

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import eval_speed


def test_percentile_nearest_rank_on_20_values() -> None:
    values = [float(v) for v in range(20, 0, -1)]  # unsorted on purpose: 20..1
    assert eval_speed.percentile(values, 95) == 19.0  # rank ceil(0.95 * 20) = 19
    assert eval_speed.percentile(values, 100) == 20.0
    assert eval_speed.percentile(values, 50) == 10.0


def test_percentile_and_median_single_value() -> None:
    assert eval_speed.percentile([42.0], 95) == 42.0
    assert eval_speed.median([42.0]) == 42.0


def test_median_even_and_odd() -> None:
    assert eval_speed.median([3.0, 1.0, 2.0]) == 2.0
    assert eval_speed.median([4.0, 1.0, 2.0, 3.0]) == 2.5


def test_empty_values_raise_clear_error() -> None:
    with pytest.raises(ValueError, match="no values"):
        eval_speed.percentile([], 95)
    with pytest.raises(ValueError, match="no values"):
        eval_speed.median([])


def test_warm_up_is_excluded_from_measured_values() -> None:
    calls: list[tuple[str, bool]] = []

    async def fake_check(link: str, follow: bool) -> SimpleNamespace:
        calls.append((link, follow))
        # the first call (the warm-up) is the slow one: 9999 ms
        ms = 9999 if len(calls) == 1 else 10 * len(calls)
        return SimpleNamespace(duration_ms=ms, checks=[], not_checked=[])

    samples = eval_speed.run_eval(["a.com", "b.com"], fake_check, interval=0.0)
    assert len(calls) == 1 + 2 + 2  # warm-up, follow pass, name-only pass
    assert [s.duration_ms for s in samples if s.follow] == [20, 30]
    assert all(s.duration_ms != 9999 for s in samples)
    assert [s.follow for s in samples] == [True, True, False, False]


def _sites_file(tmp_path: Path, n: int = 25) -> Path:
    path = tmp_path / "sites.txt"
    lines = ["# comment", "not a link %%%"] + [f"site{i}.com" for i in range(n)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_dry_run_writes_dated_report_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    code = eval_speed.main(
        ["--dry-run", "20", "--interval", "0", "--sites", str(_sites_file(tmp_path)),
         "--out-dir", str(out)]
    )  # fmt: skip
    assert code == 0
    day = date.today().isoformat()
    report = (out / f"eval-speed-{day}.txt").read_text(encoding="utf-8")
    data = json.loads((out / f"eval-speed-{day}.json").read_text(encoding="utf-8"))
    for text in (report, capsys.readouterr().out):
        assert "follow on" in text and "name-only" in text
        assert "median" in text and "p95" in text
        assert "https://" not in text
    assert data["follow_on"]["count"] == 20 and data["name_only"]["count"] == 20
    assert data["follow_on"]["target_ms"] == 5000 and data["name_only"]["target_ms"] == 1000
    assert data["mode"] == "dry-run"
    assert {s["follow"] for s in data["samples"]} == {True, False}
    assert all("/" not in s["host"] for s in data["samples"])


def test_dry_run_counts_partial_results_and_errors(tmp_path: Path) -> None:
    out = tmp_path / "out"
    eval_speed.main(
        ["--dry-run", "21", "--interval", "0", "--sites", str(_sites_file(tmp_path)),
         "--out-dir", str(out)]
    )  # fmt: skip
    data = json.loads((out / f"eval-speed-{date.today().isoformat()}.json").read_text("utf-8"))
    assert data["follow_on"]["partial"] > 0  # the fake trace stops early on some hosts
    assert data["name_only"]["partial"] == 0  # not following is by design, not partial
    assert data["follow_on"]["errors"] == 0
    assert data["follow_on"]["stop_reasons"]


def test_refuses_without_live_or_dry_run(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        eval_speed.main([])
    assert exc.value.code == 2
    assert "--live" in capsys.readouterr().err


def test_live_flag_prints_personal_network_notice(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    async def fake_check(link: str, follow: bool) -> SimpleNamespace:
        return SimpleNamespace(duration_ms=1, checks=[], not_checked=[])

    monkeypatch.setattr(eval_speed, "live_check", fake_check)  # no network in tests
    eval_speed.main(
        ["--live", "--count", "2", "--interval", "0", "--sites", str(_sites_file(tmp_path)),
         "--out-dir", str(tmp_path / "o")]
    )  # fmt: skip
    assert "run on a personal network, not an employer network" in capsys.readouterr().out

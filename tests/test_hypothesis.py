"""Tests for independent H1 and H2 hypothesis evaluation on fixture CSVs."""

from __future__ import annotations

from pathlib import Path

from tayyar.metrics import RunSummary, evaluate_hypotheses, load_summary_csv, write_summaries_csv


def _fixture_row(policy: str, seed: int, wait_all: float, wait_b: float) -> RunSummary:
    return RunSummary(
        policy=policy,
        seed=seed,
        measured_ticks=3300,
        mean_wait_s=wait_all,
        mean_trip_time_s=wait_all + 24.0,
        throughput_per_hour=2500.0,
        mean_total_queue=20.0,
        completed_cars=2200,
        cars_left_queued=8,
        cars_left_in_transit=4,
        switches_total=300,
        mean_wait_a_s=wait_all + 2.0,
        mean_wait_b_s=wait_b,
        mean_wait_cross_s=wait_all - 1.0,
        completed_a=1500,
        completed_b=400,
        completed_cross=300,
    )


def test_h1_pass_and_h2_fail_reported_independently(tmp_path: Path) -> None:
    # Fixture where cooperative reduces overall wait vs fixed/local (H1 pass)
    # but increases Corridor B wait by +15% > 5% tolerance (H2 fail).
    rows: list[RunSummary] = []
    for s in range(20):
        rows.append(_fixture_row("fixed", s, 40.0 + (s % 3), 20.0))
        rows.append(_fixture_row("local", s, 32.0 + (s % 3), 20.0))
        rows.append(_fixture_row("cooperative", s, 26.0 + (s % 3), 23.0))

    csv_path = tmp_path / "fixture_summary.csv"
    write_summaries_csv(str(csv_path), rows)
    loaded = load_summary_csv(str(csv_path))

    report = evaluate_hypotheses(loaded, h2_tolerance_pct=5.0)
    assert report["h1_pass_vs_fixed"] is True
    assert report["h1_pass_vs_local"] is True
    assert report["h2_pass_vs_fixed"] is False
    assert report["h2_pass_vs_local"] is False


def test_h1_and_h2_both_pass_when_within_tolerance(tmp_path: Path) -> None:
    rows: list[RunSummary] = []
    for s in range(20):
        rows.append(_fixture_row("fixed", s, 40.0 + (s % 2), 20.0))
        rows.append(_fixture_row("local", s, 32.0 + (s % 2), 20.0))
        rows.append(_fixture_row("cooperative", s, 25.0 + (s % 2), 20.5))  # +2.5% <= +5.0%

    csv_path = tmp_path / "fixture_pass.csv"
    write_summaries_csv(str(csv_path), rows)
    report = evaluate_hypotheses(load_summary_csv(str(csv_path)), h2_tolerance_pct=5.0)

    assert report["h1_pass_vs_fixed"] is True
    assert report["h1_pass_vs_local"] is True
    assert report["h2_pass_vs_fixed"] is True
    assert report["h2_pass_vs_local"] is True

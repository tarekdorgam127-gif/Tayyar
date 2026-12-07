"""Tests for 20-seed aggregation, sample SD, and t=2.093 confidence intervals."""

from __future__ import annotations

import math

import pytest

from tayyar.metrics import RunSummary, compute_aggregate, evaluate_hypotheses


def _row(policy: str, seed: int, wait: float, wait_b: float) -> RunSummary:
    return RunSummary(
        policy=policy,
        seed=seed,
        measured_ticks=3300,
        mean_wait_s=wait,
        mean_trip_time_s=wait + 20.0,
        throughput_per_hour=2000.0,
        mean_total_queue=30.0,
        completed_cars=1800,
        cars_left_queued=10,
        cars_left_in_transit=5,
        switches_total=200,
        mean_wait_a_s=wait + 5.0,
        mean_wait_b_s=wait_b,
        mean_wait_cross_s=wait - 2.0,
        completed_a=1200,
        completed_b=300,
        completed_cross=300,
    )


def test_compute_aggregate_20_seeds_t_2093() -> None:
    vals = [10.0 + (i % 5) for i in range(20)]  # mean = 12.0, 4 repeats of [10,11,12,13,14]
    agg = compute_aggregate(vals)

    expected_mean = 12.0
    expected_sd = math.sqrt(sum((x - expected_mean) ** 2 for x in vals) / 19.0)
    expected_half = 2.093 * expected_sd / math.sqrt(20.0)

    assert agg.n == 20
    assert agg.mean == pytest.approx(expected_mean, abs=1e-9)
    assert agg.sd == pytest.approx(expected_sd, abs=1e-9)
    assert agg.ci_half == pytest.approx(expected_half, abs=1e-9)
    assert agg.ci_low == pytest.approx(expected_mean - expected_half, abs=1e-9)
    assert agg.ci_high == pytest.approx(expected_mean + expected_half, abs=1e-9)


def test_evaluate_hypotheses_aggregates_match_to_1e_9() -> None:
    rows: list[RunSummary] = []
    for s in range(20):
        rows.append(_row("fixed", s, 40.0 + (s % 4), 15.0 + (s % 3)))
        rows.append(_row("local", s, 30.0 + (s % 4), 14.0 + (s % 3)))
        rows.append(_row("cooperative", s, 25.0 + (s % 4), 14.5 + (s % 3)))

    report = evaluate_hypotheses(rows, h2_tolerance_pct=5.0)
    coop_wait = report["policies"]["cooperative"]["mean_wait_s"]
    direct = compute_aggregate([25.0 + (s % 4) for s in range(20)])

    assert coop_wait["mean"] == pytest.approx(direct.mean, abs=1e-9)
    assert coop_wait["ci_low"] == pytest.approx(direct.ci_low, abs=1e-9)
    assert coop_wait["ci_high"] == pytest.approx(direct.ci_high, abs=1e-9)

"""Tests for hand-computed metrics, warm-up window, zero-completion, and CSV output."""

from __future__ import annotations

import csv
import math
from pathlib import Path

import pytest

from tayyar.metrics import MassBalanceError, MetricsRecorder
from tayyar.network import Route
from tayyar.simulator import Car


def _car(
    car_id: int,
    entered: int,
    exited: int | None,
    stopped: int,
    origin: str,
    dest: str,
) -> Car:
    return Car(
        id=car_id,
        route=Route(origin=origin, destination=dest, links=(origin, dest)),
        entered_tick=entered,
        exited_tick=exited,
        stopped_ticks=stopped,
        state="EXITED" if exited is not None else "QUEUED",
        link=dest if exited is not None else origin,
        remaining=0,
        next_index=2,
    )


def test_known_inputs_warmup_and_buckets(tmp_path: Path) -> None:
    rec = MetricsRecorder("cooperative", seed=3, warmup_ticks=10, ticks=20)

    # Excluded: exited at warmup_ticks - 1 (9)
    c0 = _car(0, 2, 9, 2, "L:W0-I00", "L:I01-E0")
    # Included: exited at warmup_ticks (10), wait=4, trip=7, bucket A
    c1 = _car(1, 3, 10, 4, "L:W0-I00", "L:I01-E0")
    # Included: exited at 15, wait=6, trip=10, bucket B
    c2 = _car(2, 5, 15, 6, "L:W1-I10", "L:I11-E1")
    # Left queued at tick 19: bucket cross
    c3 = _car(3, 18, None, 2, "L:N0-I00", "L:I10-S0")

    # Simulate ticks 8..19 keeping N_entered == N_exited + N_queued + N_in_transit at every tick:
    # At tick 8: c0, c1, c2 entered (c0, c1, c2 still active in transit/queued -> 3 entered, 0 exited)
    for c in (c0, c1, c2):
        rec.record_arrival(c)
    rec.record_tick(8, {"I00:E": 1}, {"I00": "GREEN_NS"}, 2)

    # At tick 9: c0 exits (before warmup) -> transition GREEN_NS -> ALL_RED_AFTER_NS is at tick 9 (< warmup)
    rec.record_exit(c0)
    rec.record_tick(9, {"I00:E": 1}, {"I00": "ALL_RED_AFTER_NS"}, 1)

    # At tick 10: c1 exits (at warmup_ticks); c2 is queued (3 - 2 = 1)
    rec.record_exit(c1)
    rec.record_tick(10, {"I00:E": 1}, {"I00": "GREEN_EW"}, 0)

    for t in range(11, 18):
        if t == 15:
            rec.record_exit(c2)
        state = "ALL_RED_AFTER_EW" if t == 15 else "GREEN_EW"
        q = 1 if t < 15 else 0
        rec.record_tick(t, {"I00:E": q}, {"I00": state}, 0)

    # At tick 18 & 19: c3 arrives and stays queued
    rec.record_arrival(c3)
    rec.record_tick(18, {"I00:E": 1}, {"I00": "GREEN_EW"}, 0)
    rec.record_tick(19, {"I00:E": 1}, {"I00": "GREEN_EW"}, 0)

    s = rec.summary()
    assert s.measured_ticks == 10
    assert s.completed_cars == 2
    assert s.mean_wait_s == pytest.approx(5.0)
    assert s.mean_trip_time_s == pytest.approx(8.5)
    assert s.throughput_per_hour == pytest.approx(2 * 3600.0 / 10.0)
    assert s.switches_total == 1
    assert s.cars_left_queued == 1
    assert s.cars_left_in_transit == 0
    assert s.mean_wait_a_s == pytest.approx(4.0)
    assert s.mean_wait_b_s == pytest.approx(6.0)
    assert math.isnan(s.mean_wait_cross_s)
    assert (s.completed_a, s.completed_b, s.completed_cross) == (1, 1, 0)

    rec.write_summary(str(tmp_path / "summary.csv"))
    rec.write_cars(str(tmp_path / "cars.csv"))
    rec.write_queues(str(tmp_path / "queues.csv"))
    rec.write_trace(str(tmp_path / "trace.csv"))

    rows = list(csv.DictReader((tmp_path / "summary.csv").open(encoding="utf-8")))
    assert len(rows) == 1
    assert rows[0]["mean_wait_s"] == "5.000000"
    assert rows[0]["mean_wait_cross_s"] == ""

    car_rows = list(csv.DictReader((tmp_path / "cars.csv").open(encoding="utf-8")))
    assert len(car_rows) == 4
    assert car_rows[3]["exited_tick"] == ""
    assert car_rows[3]["exit_link"] == ""
    assert car_rows[3]["completed"] == "0"


def test_zero_completed_cars_and_mass_balance_violation(tmp_path: Path) -> None:
    rec = MetricsRecorder("fixed", seed=0, warmup_ticks=0, ticks=5)
    for t in range(5):
        rec.record_tick(t, {"I00:E": 0}, {"I00": "GREEN_NS"}, 0)

    s = rec.summary()
    assert s.completed_cars == 0
    assert math.isnan(s.mean_wait_s)
    assert s.throughput_per_hour == 0.0

    rec.write_summary(str(tmp_path / "summary.csv"))
    rows = list(csv.DictReader((tmp_path / "summary.csv").open(encoding="utf-8")))
    assert rows[0]["mean_wait_s"] == ""
    assert rows[0]["throughput_per_hour"] == "0.000000"

    rec_bad = MetricsRecorder("fixed", seed=0, warmup_ticks=0, ticks=5)
    rec_bad.record_arrival(object())
    with pytest.raises(MassBalanceError, match="tick 0"):
        rec_bad.record_tick(0, {"I00:E": 0}, {"I00": "GREEN_NS"}, 0)

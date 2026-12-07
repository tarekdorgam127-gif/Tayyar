"""Metrics recording, mass-balance verification, CSV output, and aggregation."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

CORRIDOR_A_ENTRY = frozenset({"L:W0-I00", "L:E0-I01"})
CORRIDOR_B_ENTRY = frozenset({"L:W1-I10", "L:E1-I11"})

SUMMARY_HEADER = [
    "policy",
    "seed",
    "measured_ticks",
    "mean_wait_s",
    "mean_trip_time_s",
    "throughput_per_hour",
    "mean_total_queue",
    "completed_cars",
    "cars_left_queued",
    "cars_left_in_transit",
    "switches_total",
    "mean_wait_a_s",
    "mean_wait_b_s",
    "mean_wait_cross_s",
    "completed_a",
    "completed_b",
    "completed_cross",
]
CARS_HEADER = [
    "policy",
    "seed",
    "car_id",
    "entered_tick",
    "exited_tick",
    "stopped_ticks",
    "entry_link",
    "exit_link",
    "completed",
]
QUEUES_HEADER = ["policy", "seed", "tick", "intersection", "approach", "queue_len"]
TRACE_HEADER = [
    "policy",
    "seed",
    "tick",
    "intersection",
    "state",
    "state_remaining",
    "queue_total",
    "n_transit",
]
POSITIONS_HEADER = ["policy", "seed", "tick", "car_id", "link", "remaining", "state"]


class MassBalanceError(RuntimeError):
    """Raised when N_entered != N_exited + N_queued + N_in_transit at step 7."""


@dataclass(frozen=True)
class CarRecord:
    car_id: int
    entered_tick: int
    exited_tick: int | None
    stopped_ticks: int
    entry_link: str
    exit_link: str | None
    completed: bool


@dataclass(frozen=True)
class RunSummary:
    policy: str
    seed: int
    measured_ticks: int
    mean_wait_s: float
    mean_trip_time_s: float
    throughput_per_hour: float
    mean_total_queue: float
    completed_cars: int
    cars_left_queued: int
    cars_left_in_transit: int
    switches_total: int
    mean_wait_a_s: float
    mean_wait_b_s: float
    mean_wait_cross_s: float
    completed_a: int
    completed_b: int
    completed_cross: int


def _bucket_for_entry(entry_link: str) -> str:
    if entry_link in CORRIDOR_A_ENTRY:
        return "A"
    if entry_link in CORRIDOR_B_ENTRY:
        return "B"
    return "cross"


def _mean_or_nan(values: list[float]) -> float:
    if not values:
        return math.nan
    return sum(values) / len(values)


def format_float(value: float) -> str:
    if math.isnan(value):
        return ""
    return f"{value:.6f}"


def summary_to_row(s: RunSummary) -> list[Any]:
    return [
        s.policy,
        s.seed,
        s.measured_ticks,
        format_float(s.mean_wait_s),
        format_float(s.mean_trip_time_s),
        format_float(s.throughput_per_hour),
        format_float(s.mean_total_queue),
        s.completed_cars,
        s.cars_left_queued,
        s.cars_left_in_transit,
        s.switches_total,
        format_float(s.mean_wait_a_s),
        format_float(s.mean_wait_b_s),
        format_float(s.mean_wait_cross_s),
        s.completed_a,
        s.completed_b,
        s.completed_cross,
    ]


def write_summaries_csv(path: str, summaries: Iterable[RunSummary]) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(SUMMARY_HEADER)
        for s in summaries:
            writer.writerow(summary_to_row(s))


class MetricsRecorder:
    """Collects per-vehicle and per-tick metrics, CSV outputs, and mass-balance checks."""

    def __init__(
        self,
        policy: str,
        seed: int,
        warmup_ticks: int,
        ticks: int,
        *,
        trace_vehicles: bool = False,
    ) -> None:
        self.policy = policy
        self.seed = seed
        self.warmup_ticks = warmup_ticks
        self.ticks = ticks
        self.trace_vehicles = trace_vehicles

        self._cars: list[Any] = []
        self._n_entered = 0
        self._n_exited = 0
        self._measured_queue_sum = 0
        self._measured_tick_count = 0
        self._switches_total = 0
        self._prev_states: dict[str, str] | None = None
        self._final_queues: dict[str, int] = {}
        self._final_tick = -1
        self._last_n_transit = 0
        self._trace_rows: list[tuple[Any, ...]] = []
        self._position_rows: list[tuple[Any, ...]] = []
        self.mass_balance_ok = True

    def record_arrival(self, car: Any) -> None:
        self._cars.append(car)
        self._n_entered += 1

    def record_exit(self, car: Any) -> None:
        _ = car
        self._n_exited += 1

    def record_tick(
        self,
        tick: int,
        queues: dict[str, int],
        states: dict[str, str],
        n_transit: int,
        *,
        state_remaining: dict[str, int] | None = None,
        live_cars: Iterable[Any] = (),
    ) -> None:
        total_queued = sum(queues.values())
        if self._n_entered != self._n_exited + total_queued + n_transit:
            self.mass_balance_ok = False
            raise MassBalanceError(
                f"Mass balance violated at tick {tick}: "
                f"entered={self._n_entered} != exited={self._n_exited} + "
                f"queued={total_queued} + in_transit={n_transit}"
            )

        if self.warmup_ticks <= tick < self.ticks:
            self._measured_queue_sum += total_queued
            self._measured_tick_count += 1
            if self._prev_states is not None:
                for inter in sorted(states.keys()):
                    prev_s = self._prev_states.get(inter, "")
                    cur_s = states[inter]
                    if prev_s.startswith("GREEN_") and cur_s.startswith("ALL_RED_"):
                        self._switches_total += 1

        self._prev_states = dict(states)
        self._final_queues = dict(queues)
        self._final_tick = tick
        self._last_n_transit = n_transit

        rem_map = state_remaining or {}
        for inter in sorted(states.keys()):
            q_total = sum(
                q for ap_id, q in queues.items() if ap_id.startswith(f"{inter}:")
            )
            self._trace_rows.append(
                (
                    self.policy,
                    self.seed,
                    tick,
                    inter,
                    states[inter],
                    rem_map.get(inter, 0),
                    q_total,
                    n_transit,
                )
            )

        if self.trace_vehicles:
            for car in sorted(live_cars, key=lambda c: c.id):
                if car.state != "EXITED":
                    self._position_rows.append(
                        (
                            self.policy,
                            self.seed,
                            tick,
                            car.id,
                            car.link,
                            car.remaining,
                            car.state,
                        )
                    )

    def car_records(self) -> tuple[CarRecord, ...]:
        records: list[CarRecord] = []
        for car in sorted(self._cars, key=lambda c: c.id):
            exited = car.exited_tick is not None
            exit_link = car.route.destination if exited else None
            records.append(
                CarRecord(
                    car_id=car.id,
                    entered_tick=car.entered_tick,
                    exited_tick=car.exited_tick,
                    stopped_ticks=car.stopped_ticks,
                    entry_link=car.route.origin,
                    exit_link=exit_link,
                    completed=exited,
                )
            )
        return tuple(records)

    def summary(self) -> RunSummary:
        measured_ticks = self.ticks - self.warmup_ticks
        waits: list[float] = []
        trips: list[float] = []
        waits_a: list[float] = []
        waits_b: list[float] = []
        waits_cross: list[float] = []

        for car in self._cars:
            if car.exited_tick is not None and self.warmup_ticks <= car.exited_tick < self.ticks:
                w = float(car.stopped_ticks)
                waits.append(w)
                trips.append(float(car.exited_tick - car.entered_tick))
                bucket = _bucket_for_entry(car.route.origin)
                if bucket == "A":
                    waits_a.append(w)
                elif bucket == "B":
                    waits_b.append(w)
                else:
                    waits_cross.append(w)

        completed_cars = len(waits)
        throughput = (completed_cars * 3600.0 / measured_ticks) if measured_ticks > 0 else 0.0
        mean_total_queue = (
            self._measured_queue_sum / self._measured_tick_count
            if self._measured_tick_count > 0
            else 0.0
        )

        return RunSummary(
            policy=self.policy,
            seed=self.seed,
            measured_ticks=measured_ticks,
            mean_wait_s=_mean_or_nan(waits),
            mean_trip_time_s=_mean_or_nan(trips),
            throughput_per_hour=throughput,
            mean_total_queue=mean_total_queue,
            completed_cars=completed_cars,
            cars_left_queued=sum(self._final_queues.values()),
            cars_left_in_transit=self._last_n_transit,
            switches_total=self._switches_total,
            mean_wait_a_s=_mean_or_nan(waits_a),
            mean_wait_b_s=_mean_or_nan(waits_b),
            mean_wait_cross_s=_mean_or_nan(waits_cross),
            completed_a=len(waits_a),
            completed_b=len(waits_b),
            completed_cross=len(waits_cross),
        )

    def write_summary(self, path: str) -> None:
        write_summaries_csv(path, (self.summary(),))

    def write_cars(self, path: str) -> None:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(CARS_HEADER)
            for rec in self.car_records():
                writer.writerow(
                    [
                        self.policy,
                        self.seed,
                        rec.car_id,
                        rec.entered_tick,
                        "" if rec.exited_tick is None else rec.exited_tick,
                        rec.stopped_ticks,
                        rec.entry_link,
                        "" if rec.exit_link is None else rec.exit_link,
                        1 if rec.completed else 0,
                    ]
                )

    def write_queues(self, path: str) -> None:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tick = self._final_tick if self._final_tick >= 0 else max(0, self.ticks - 1)
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(QUEUES_HEADER)
            for ap_id in sorted(self._final_queues.keys()):
                inter = ap_id.split(":", 1)[0]
                writer.writerow(
                    [self.policy, self.seed, tick, inter, ap_id, self._final_queues[ap_id]]
                )

    def write_trace(self, path: str) -> None:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(TRACE_HEADER)
            writer.writerows(self._trace_rows)

    def write_positions(self, path: str) -> None:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(POSITIONS_HEADER)
            writer.writerows(self._position_rows)

"""Metrics recording, mass-balance verification, CSV output, and aggregation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

CORRIDOR_A_ENTRY = frozenset({"L:W0-I00", "L:E0-I01"})
CORRIDOR_B_ENTRY = frozenset({"L:W1-I10", "L:E1-I11"})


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


class MetricsRecorder:
    """Collects per-vehicle and per-tick metrics with mass-balance checks."""

    def __init__(self, policy: str, seed: int, warmup_ticks: int, ticks: int) -> None:
        self.policy = policy
        self.seed = seed
        self.warmup_ticks = warmup_ticks
        self.ticks = ticks

        self._cars: list[Any] = []
        self._n_entered = 0
        self._n_exited = 0
        self._measured_queue_sum = 0
        self._measured_tick_count = 0
        self._switches_total = 0
        self._prev_states: dict[str, str] | None = None
        self._final_queues: dict[str, int] = {}
        self._last_n_transit = 0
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
        self._last_n_transit = n_transit

    def car_records(self) -> tuple[CarRecord, ...]:
        records: list[CarRecord] = []
        for car in self._cars:
            completed = (
                car.exited_tick is not None
                and self.warmup_ticks <= car.exited_tick < self.ticks
            )
            exit_link = car.route.destination if car.exited_tick is not None else None
            records.append(
                CarRecord(
                    car_id=car.id,
                    entered_tick=car.entered_tick,
                    exited_tick=car.exited_tick,
                    stopped_ticks=car.stopped_ticks,
                    entry_link=car.route.origin,
                    exit_link=exit_link,
                    completed=completed,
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
        raise NotImplementedError("Implemented in Step 4 (M4)")

    def write_cars(self, path: str) -> None:
        raise NotImplementedError("Implemented in Step 4 (M4)")

    def write_queues(self, path: str) -> None:
        raise NotImplementedError("Implemented in Step 4 (M4)")

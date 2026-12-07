"""Metrics recording, mass-balance verification, CSV output, and aggregation."""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

T_CRIT_20 = 2.093

_T_CRIT_95_TABLE: dict[int, float] = {
    1: 12.706,
    2: 4.303,
    3: 3.182,
    4: 2.776,
    5: 2.571,
    6: 2.447,
    7: 2.365,
    8: 2.306,
    9: 2.262,
    10: 2.228,
    11: 2.201,
    12: 2.179,
    13: 2.160,
    14: 2.145,
    15: 2.131,
    16: 2.120,
    17: 2.110,
    18: 2.101,
    19: 2.093,
    20: 2.086,
    21: 2.080,
    22: 2.074,
    23: 2.069,
    24: 2.064,
    25: 2.060,
    26: 2.056,
    27: 2.052,
    28: 2.048,
    29: 2.045,
    30: 2.042,
}


def t_crit_for_n(n: int) -> float:
    """Two-tailed 95% Student's t critical value for sample size n (df = n - 1)."""
    if n < 2:
        return 0.0
    df = n - 1
    if df in _T_CRIT_95_TABLE:
        return _T_CRIT_95_TABLE[df]
    z = 1.959963984540054
    return z + (z**3 + z) / (4.0 * df) + (5.0 * z**5 + 16.0 * z**3 + 3.0 * z) / (96.0 * df**2)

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


@dataclass(frozen=True)
class MetricAggregate:
    mean: float
    sd: float
    ci_half: float
    ci_low: float
    ci_high: float
    n: int


def _parse_optional_float(raw: str) -> float:
    return math.nan if raw == "" else float(raw)


def load_summary_csv(path: str) -> list[RunSummary]:
    """Load per-run rows from a summary.csv file into RunSummary objects."""
    summaries: list[RunSummary] = []
    with Path(path).open("r", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            summaries.append(
                RunSummary(
                    policy=row["policy"],
                    seed=int(row["seed"]),
                    measured_ticks=int(row["measured_ticks"]),
                    mean_wait_s=_parse_optional_float(row["mean_wait_s"]),
                    mean_trip_time_s=_parse_optional_float(row["mean_trip_time_s"]),
                    throughput_per_hour=float(row["throughput_per_hour"]),
                    mean_total_queue=float(row["mean_total_queue"]),
                    completed_cars=int(row["completed_cars"]),
                    cars_left_queued=int(row["cars_left_queued"]),
                    cars_left_in_transit=int(row["cars_left_in_transit"]),
                    switches_total=int(row["switches_total"]),
                    mean_wait_a_s=_parse_optional_float(row["mean_wait_a_s"]),
                    mean_wait_b_s=_parse_optional_float(row["mean_wait_b_s"]),
                    mean_wait_cross_s=_parse_optional_float(row["mean_wait_cross_s"]),
                    completed_a=int(row["completed_a"]),
                    completed_b=int(row["completed_b"]),
                    completed_cross=int(row["completed_cross"]),
                )
            )
    return summaries


def compute_aggregate(values: Sequence[float], t_crit: float | None = None) -> MetricAggregate:
    """Compute mean, sample SD, and 95% confidence interval using Student's t for df=n-1."""
    clean = [float(v) for v in values if not math.isnan(float(v))]
    n = len(clean)
    if n == 0:
        return MetricAggregate(math.nan, math.nan, math.nan, math.nan, math.nan, 0)
    mean = sum(clean) / n
    if n == 1:
        return MetricAggregate(mean, 0.0, 0.0, mean, mean, 1)
    var = sum((x - mean) ** 2 for x in clean) / (n - 1)
    sd = math.sqrt(var)
    crit = t_crit_for_n(n) if t_crit is None else t_crit
    ci_half = crit * sd / math.sqrt(n)
    return MetricAggregate(mean, sd, ci_half, mean - ci_half, mean + ci_half, n)


def _agg_dict(agg: MetricAggregate) -> dict[str, Any]:
    return {
        "mean": agg.mean,
        "sd": agg.sd,
        "ci_half": agg.ci_half,
        "ci_low": agg.ci_low,
        "ci_high": agg.ci_high,
        "n": agg.n,
    }


def evaluate_hypotheses(
    rows: Sequence[RunSummary],
    *,
    h2_tolerance_pct: float = 5.0,
    t_crit: float | None = None,
) -> dict[str, Any]:
    """Aggregate per-seed policy metrics and evaluate H1 and H2 independently."""
    by_policy: dict[str, dict[int, RunSummary]] = {}
    for r in rows:
        by_policy.setdefault(r.policy, {})[r.seed] = r

    agg_fields = (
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
    )

    policy_stats: dict[str, dict[str, Any]] = {}
    for pol in sorted(by_policy.keys()):
        pol_rows = [by_policy[pol][s] for s in sorted(by_policy[pol].keys())]
        stats: dict[str, Any] = {}
        for fname in agg_fields:
            stats[fname] = _agg_dict(
                compute_aggregate([float(getattr(r, fname)) for r in pol_rows], t_crit=t_crit)
            )
        policy_stats[pol] = stats

    fixed_rows = by_policy.get("fixed", {})
    if fixed_rows:
        fixed_mean_wait = policy_stats["fixed"]["mean_wait_s"]["mean"]
        for pol, stats in policy_stats.items():
            pol_rows = by_policy[pol]
            shared = sorted(set(fixed_rows.keys()) & set(pol_rows.keys()))
            if shared and fixed_mean_wait > 0.0:
                rel_vals = [
                    (fixed_rows[s].mean_wait_s - pol_rows[s].mean_wait_s)
                    / fixed_mean_wait
                    * 100.0
                    for s in shared
                    if not (
                        math.isnan(fixed_rows[s].mean_wait_s)
                        or math.isnan(pol_rows[s].mean_wait_s)
                    )
                ]
                stats["rel_improvement_vs_fixed_pct"] = _agg_dict(
                    compute_aggregate(rel_vals, t_crit=t_crit)
                )

    def _paired_h1(policy_name: str, baseline_name: str) -> dict[str, Any]:
        p_map = by_policy.get(policy_name, {})
        b_map = by_policy.get(baseline_name, {})
        shared = sorted(set(p_map.keys()) & set(b_map.keys()))
        diffs = [
            p_map[s].mean_wait_s - b_map[s].mean_wait_s
            for s in shared
            if not (math.isnan(p_map[s].mean_wait_s) or math.isnan(b_map[s].mean_wait_s))
        ]
        agg = compute_aggregate(diffs, t_crit=t_crit)
        passed = bool(agg.n > 0 and not math.isnan(agg.ci_high) and agg.ci_high < 0.0)
        return {**_agg_dict(agg), "pass": passed}

    def _ratio_h2(policy_name: str, baseline_name: str) -> dict[str, Any]:
        p_map = by_policy.get(policy_name, {})
        b_map = by_policy.get(baseline_name, {})
        p_vals = [r.mean_wait_b_s for r in p_map.values() if not math.isnan(r.mean_wait_b_s)]
        b_vals = [r.mean_wait_b_s for r in b_map.values() if not math.isnan(r.mean_wait_b_s)]
        p_mean = sum(p_vals) / len(p_vals) if p_vals else math.nan
        b_mean = sum(b_vals) / len(b_vals) if b_vals else math.nan
        limit = 1.0 + h2_tolerance_pct / 100.0
        if math.isnan(p_mean) or math.isnan(b_mean) or b_mean == 0.0:
            ratio = math.nan
            pct_change = math.nan
            passed = False
        else:
            ratio = p_mean / b_mean
            pct_change = (ratio - 1.0) * 100.0
            passed = bool(p_mean <= b_mean * limit)
        return {
            "coop_mean_wait_b_s": p_mean,
            "baseline_mean_wait_b_s": b_mean,
            "ratio": ratio,
            "pct_change": pct_change,
            "limit_ratio": limit,
            "pass": passed,
        }

    h1_vs_fixed = _paired_h1("cooperative", "fixed")
    h1_vs_local = _paired_h1("cooperative", "local")
    h2_vs_fixed = _ratio_h2("cooperative", "fixed")
    h2_vs_local = _ratio_h2("cooperative", "local")

    n_seeds = max((len(m) for m in by_policy.values()), default=0)
    resolved_t_crit = t_crit_for_n(n_seeds) if t_crit is None else t_crit

    return {
        "h1_pass_vs_fixed": h1_vs_fixed["pass"],
        "h1_pass_vs_local": h1_vs_local["pass"],
        "h2_pass_vs_fixed": h2_vs_fixed["pass"],
        "h2_pass_vs_local": h2_vs_local["pass"],
        "h2_tolerance_pct": h2_tolerance_pct,
        "t_crit": resolved_t_crit,
        "policies": policy_stats,
        "h1_vs_fixed": h1_vs_fixed,
        "h1_vs_local": h1_vs_local,
        "h2_vs_fixed": h2_vs_fixed,
        "h2_vs_local": h2_vs_local,
    }


def format_aggregate_table(report: dict[str, Any]) -> str:
    """Format a human-readable aggregate summary table covering network + 3 buckets + verdicts."""
    lines = [
        "Policy       | Wait(all) [95% CI]          | Wait(A)   | Wait(B)   | Wait(cross) | Trip(s)  | Thru(v/h) | Comp  | Q_left | T_left | Sw",
        "-" * 130,
    ]
    policies = report["policies"]
    for pol in ("fixed", "local", "cooperative"):
        if pol not in policies:
            continue
        st = policies[pol]
        w = st["mean_wait_s"]
        wa = st["mean_wait_a_s"]["mean"]
        wb = st["mean_wait_b_s"]["mean"]
        wc = st["mean_wait_cross_s"]["mean"]
        tr = st["mean_trip_time_s"]["mean"]
        th = st["throughput_per_hour"]["mean"]
        comp = st["completed_cars"]["mean"]
        ql = st["cars_left_queued"]["mean"]
        tl = st["cars_left_in_transit"]["mean"]
        sw = st["switches_total"]["mean"]
        lines.append(
            f"{pol:<12} | {w['mean']:6.2f} [{w['ci_low']:6.2f}, {w['ci_high']:6.2f}] | "
            f"{wa:9.2f} | {wb:9.2f} | {wc:11.2f} | {tr:8.2f} | {th:9.1f} | "
            f"{comp:5.0f} | {ql:6.1f} | {tl:6.1f} | {sw:5.1f}"
        )
    lines.append("-" * 130)
    h1f = report["h1_vs_fixed"]
    h1l = report["h1_vs_local"]
    h2f = report["h2_vs_fixed"]
    h2l = report["h2_vs_local"]
    lines.append(
        f"H1 vs fixed: pass={report['h1_pass_vs_fixed']} "
        f"(mean_diff={h1f['mean']:.4f}, 95% CI=[{h1f['ci_low']:.4f}, {h1f['ci_high']:.4f}])"
    )
    lines.append(
        f"H1 vs local: pass={report['h1_pass_vs_local']} "
        f"(mean_diff={h1l['mean']:.4f}, 95% CI=[{h1l['ci_low']:.4f}, {h1l['ci_high']:.4f}])"
    )
    lines.append(
        f"H2 vs fixed: pass={report['h2_pass_vs_fixed']} "
        f"(B_ratio={h2f['ratio']:.4f}, pct_change={h2f['pct_change']:+.2f}%, tol=+{report['h2_tolerance_pct']:.1f}%)"
    )
    lines.append(
        f"H2 vs local: pass={report['h2_pass_vs_local']} "
        f"(B_ratio={h2l['ratio']:.4f}, pct_change={h2l['pct_change']:+.2f}%, tol=+{report['h2_tolerance_pct']:.1f}%)"
    )
    return "\n".join(lines)


def write_hypothesis_json(path: str, report: dict[str, Any]) -> None:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

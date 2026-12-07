"""Command-line interface for Tayyar."""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path
from typing import Sequence

from tayyar.agent import IntersectionAgent
from tayyar.animate import animate
from tayyar.arrivals import ArrivalProcess
from tayyar.bus import MessageBus
from tayyar.config import ConfigError, ExperimentConfig, load_demand, load_experiment
from tayyar.metrics import (
    MetricsRecorder,
    RunSummary,
    evaluate_hypotheses,
    format_aggregate_table,
    write_hypothesis_json,
    write_summaries_csv,
)
from tayyar.network import load_network
from tayyar.policies import make_policy
from tayyar.simulator import AgentConfig, PolicyConfig, RunResult, SimConfig, Simulator


def _resolve_path(raw_path: str, exp_file: str) -> str:
    p = Path(raw_path)
    if p.is_file():
        return str(p)
    alt = Path(exp_file).resolve().parent.parent / p
    if alt.is_file():
        return str(alt)
    return raw_path


def run_single(
    exp: ExperimentConfig,
    *,
    exp_file: str = "configs/experiment_default.json",
    network_override: str | None = None,
    demand_override: str | None = None,
    policy_override: str | None = None,
    seed_override: int | None = None,
    w_neighbour_override: float | None = None,
    ticks_override: int | None = None,
    warmup_override: int | None = None,
    trace_vehicles: bool = False,
) -> tuple[RunResult, MetricsRecorder]:
    net_path = _resolve_path(network_override or exp.network, exp_file)
    dem_path = _resolve_path(demand_override or exp.demand, exp_file)
    policy_name = policy_override or exp.policy
    seed = exp.seed if seed_override is None else seed_override
    w_neighbour = exp.w_neighbour if w_neighbour_override is None else w_neighbour_override
    ticks = exp.ticks if ticks_override is None else ticks_override
    warmup_ticks = exp.warmup_ticks if warmup_override is None else warmup_override

    if not (0 <= seed <= 4294967295):
        raise ConfigError(f"Invalid 'seed': {seed}")
    if not (1 <= ticks <= 86400):
        raise ConfigError(f"Invalid 'ticks': {ticks}")
    if not (0 <= warmup_ticks < ticks):
        raise ConfigError(f"Invalid 'warmup_ticks': {warmup_ticks} must be in [0, {ticks - 1}]")
    if not (0.0 <= w_neighbour <= 1.0):
        raise ConfigError(f"Invalid 'w_neighbour': {w_neighbour}")

    network = load_network(net_path)
    od = load_demand(dem_path)
    entry_links = {lk.id for lk in network.links if lk.from_ is None}
    exit_links = {lk.id for lk in network.links if lk.to is None}
    for origin, destination in sorted(od.keys()):
        if origin not in entry_links:
            raise ConfigError(
                f"Invalid demand 'origin' {origin!r}: not an entry link in network '{net_path}'"
            )
        if destination not in exit_links:
            raise ConfigError(
                f"Invalid demand 'destination' {destination!r}: not an exit link in network '{net_path}'"
            )
    arrivals = ArrivalProcess(od, network.routes, random.Random(seed))
    bus = MessageBus(delay_ticks=exp.message_delay_ticks)

    policy_cfg = PolicyConfig(
        green_min_s=exp.green_min_s,
        green_max_s=exp.green_max_s,
        fixed_green_s=exp.fixed_green_s,
        k_s_per_vehicle=exp.k_s_per_vehicle,
        w_neighbour=w_neighbour,
        hysteresis_vehicles=exp.hysteresis_vehicles,
    )
    agents = {
        inter: IntersectionAgent(
            AgentConfig(
                intersection_id=inter,
                clearance_s=exp.clearance_s,
                lost_time_s=exp.lost_time_s,
                stale_after_ticks=exp.stale_after_ticks,
            ),
            network,
            make_policy(policy_name),
            policy_cfg=policy_cfg,
        )
        for inter in network.intersections
    }
    sim_cfg = SimConfig(
        seed=seed,
        ticks=ticks,
        warmup_ticks=warmup_ticks,
        message_delay_ticks=exp.message_delay_ticks,
        service_ticks_per_vehicle=exp.service_ticks_per_vehicle,
        policy=policy_name,
        agents={inter: a.cfg for inter, a in agents.items()},
        policy_cfg=policy_cfg,
    )
    recorder = MetricsRecorder(
        policy_name, seed, warmup_ticks, ticks, trace_vehicles=trace_vehicles
    )
    result = Simulator(network, agents, bus, arrivals, sim_cfg, recorder).run()
    return result, recorder


def write_run_outputs(
    out_dir: Path, recorder: MetricsRecorder, *, write_summary_file: bool = True
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    if write_summary_file:
        recorder.write_summary(str(out_dir / "summary.csv"))
    recorder.write_cars(str(out_dir / "cars.csv"))
    recorder.write_queues(str(out_dir / "queues.csv"))
    recorder.write_trace(str(out_dir / "trace.csv"))
    if recorder.trace_vehicles:
        recorder.write_positions(str(out_dir / "positions.csv"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tayyar",
        description="Multi-agent traffic signal control simulation on a 2x2 grid.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_p = subparsers.add_parser("run", help="Run a single simulation experiment.")
    run_p.add_argument("--experiment", default="configs/experiment_default.json")
    run_p.add_argument("--seed", type=int, required=True)
    run_p.add_argument("--out", required=True)
    run_p.add_argument("--network", default=None)
    run_p.add_argument("--demand", default=None)
    run_p.add_argument("--policy", choices=["fixed", "local", "cooperative"], default=None)
    run_p.add_argument("--w-neighbour", type=float, default=None)
    run_p.add_argument("--ticks", type=int, default=None)
    run_p.add_argument("--warmup-ticks", type=int, default=None)
    run_p.add_argument("--trace-vehicles", action="store_true")

    cmp_p = subparsers.add_parser("compare", help="Run 20-seed comparison across all policies.")
    cmp_p.add_argument("--experiment", default="configs/experiment_default.json")
    cmp_p.add_argument("--out", required=True)

    anim_p = subparsers.add_parser("animate", help="Render animation from trace.csv and positions.csv.")
    anim_p.add_argument("--trace", required=True)
    anim_p.add_argument("--out", required=True)
    anim_p.add_argument("--stride", type=int, default=10)
    anim_p.add_argument("--network", default=None)
    anim_p.add_argument("--experiment", default="configs/experiment_default.json")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        if args.command == "run":
            exp = load_experiment(args.experiment)
            _, recorder = run_single(
                exp,
                exp_file=args.experiment,
                network_override=args.network,
                demand_override=args.demand,
                policy_override=args.policy,
                seed_override=args.seed,
                w_neighbour_override=args.w_neighbour,
                ticks_override=args.ticks,
                warmup_override=args.warmup_ticks,
                trace_vehicles=args.trace_vehicles,
            )
            write_run_outputs(Path(args.out), recorder, write_summary_file=True)
            return 0

        if args.command == "compare":
            exp = load_experiment(args.experiment)
            out_root = Path(args.out)
            out_root.mkdir(parents=True, exist_ok=True)
            summaries: list[RunSummary] = []

            for policy_name in ("fixed", "local", "cooperative"):
                for seed in exp.seeds:
                    trace_vehicles = seed == 7
                    result, recorder = run_single(
                        exp,
                        exp_file=args.experiment,
                        policy_override=policy_name,
                        seed_override=seed,
                        trace_vehicles=trace_vehicles,
                    )
                    summaries.append(result.summary)
                    run_dir = out_root / "runs" / f"{policy_name}_seed{seed}"
                    write_run_outputs(run_dir, recorder, write_summary_file=False)

            write_summaries_csv(str(out_root / "summary.csv"), summaries)
            report = evaluate_hypotheses(summaries, h2_tolerance_pct=exp.h2_tolerance_pct)
            print(format_aggregate_table(report))
            write_hypothesis_json(str(out_root / "hypothesis.json"), report)
            return 0

        if args.command == "animate":
            net_path = args.network
            if net_path is None:
                exp_path = Path(args.experiment)
                if exp_path.is_file():
                    net_path = _resolve_path(
                        load_experiment(args.experiment).network, args.experiment
                    )
                else:
                    net_path = "configs/network_grid2x2.json"
            animate(args.trace, args.out, stride=args.stride, network_path=net_path)
            return 0
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    raise NotImplementedError(f"Subcommand '{args.command}' is scheduled for a later milestone")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

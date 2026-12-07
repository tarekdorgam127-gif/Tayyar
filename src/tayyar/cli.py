"""Command-line interface for Tayyar."""

from __future__ import annotations

import argparse
import sys
from typing import Sequence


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

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    raise NotImplementedError(f"Subcommand '{args.command}' is scheduled for a later milestone")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

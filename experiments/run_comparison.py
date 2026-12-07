"""Thin driver for the 60-run 20-seed policy comparison."""

from __future__ import annotations

import argparse
import sys

from tayyar.cli import main as tayyar_main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run 3-policy x 20-seed Tayyar comparison.")
    parser.add_argument("--experiment", default="configs/experiment_default.json")
    parser.add_argument("--out", default="results/")
    args = parser.parse_args(argv)
    return tayyar_main(["compare", "--experiment", args.experiment, "--out", args.out])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

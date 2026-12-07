"""Aggregate comparison results, evaluate H1/H2, and optionally render plots."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tayyar.metrics import (
    evaluate_hypotheses,
    format_aggregate_table,
    load_summary_csv,
    write_hypothesis_json,
)


def render_charts(report: dict, figures_dir: Path) -> None:
    """Render matplotlib summary charts from the aggregated report."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figures_dir.mkdir(parents=True, exist_ok=True)
    policies = ["fixed", "local", "cooperative"]
    labels = ["Fixed", "Local", "Cooperative"]
    colors = ["#7f8c8d", "#2980b9", "#27ae60"]

    # 1. Network-wide mean wait with 95% CIs
    means = [report["policies"][p]["mean_wait_s"]["mean"] for p in policies]
    errs = [report["policies"][p]["mean_wait_s"]["ci_half"] for p in policies]

    fig, ax = plt.subplots(figsize=(7, 4.5), dpi=150)
    bars = ax.bar(labels, means, yerr=errs, capsize=6, color=colors, edgecolor="#222222")
    ax.set_ylabel("Mean Wait Time (s)")
    ax.set_title("Network-Wide Mean Wait Time (20 Seeds, 95% CI)")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    for bar, m in zip(bars, means):
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            bar.get_height() + max(errs) * 0.15,
            f"{m:.2f}s",
            ha="center",
            va="bottom",
            fontsize=9,
        )
    fig.tight_layout()
    fig.savefig(figures_dir / "network_wait_ci.png")
    plt.close(fig)

    # 2. Per-corridor bucket comparison (A busy, B light, Cross)
    buckets = [("mean_wait_a_s", "Corridor A (Busy)"), ("mean_wait_b_s", "Corridor B (Light)"), ("mean_wait_cross_s", "Cross Streets")]
    x = list(range(len(buckets)))
    width = 0.25

    fig, ax = plt.subplots(figsize=(8.5, 4.8), dpi=150)
    for idx, (pol, lbl, col) in enumerate(zip(policies, labels, colors)):
        b_means = [report["policies"][pol][k]["mean"] for k, _ in buckets]
        b_errs = [report["policies"][pol][k]["ci_half"] for k, _ in buckets]
        offsets = [xi + (idx - 1) * width for xi in x]
        ax.bar(offsets, b_means, width=width, yerr=b_errs, capsize=4, label=lbl, color=col, edgecolor="#222222")

    ax.set_xticks(x)
    ax.set_xticklabels([b[1] for b in buckets])
    ax.set_ylabel("Mean Wait Time (s)")
    ax.set_title("Corridor Wait Breakdown by Entry Bucket (95% CI)")
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    fig.savefig(figures_dir / "corridor_buckets.png")
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print aggregates and write hypothesis.json.")
    parser.add_argument("--summary", default="results/summary.csv")
    parser.add_argument("--out", default="results/hypothesis.json")
    parser.add_argument("--tolerance", type=float, default=5.0)
    parser.add_argument("--figures-dir", default=None)
    args = parser.parse_args(argv)

    rows = load_summary_csv(args.summary)
    report = evaluate_hypotheses(rows, h2_tolerance_pct=args.tolerance)
    print(format_aggregate_table(report))
    write_hypothesis_json(args.out, report)
    if args.figures_dir:
        render_charts(report, Path(args.figures_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

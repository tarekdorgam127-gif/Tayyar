"""Tests for determinism (byte-identical CSVs) and mid-green termination edge cases."""

from __future__ import annotations

from pathlib import Path

from tayyar.cli import main as cli_main
from tayyar.config import load_experiment


def test_same_seed_produces_byte_identical_csvs(tmp_path: Path) -> None:
    out1 = tmp_path / "run_a"
    out2 = tmp_path / "run_b"

    for out_dir in (out1, out2):
        rc = cli_main(
            [
                "run",
                "--experiment",
                "configs/experiment_default.json",
                "--policy",
                "cooperative",
                "--seed",
                "3",
                "--ticks",
                "600",
                "--warmup-ticks",
                "100",
                "--out",
                str(out_dir),
            ]
        )
        assert rc == 0

    for fname in ("summary.csv", "cars.csv", "queues.csv", "trace.csv"):
        assert (out1 / fname).read_bytes() == (out2 / fname).read_bytes()


def test_run_ending_mid_green_preserves_counts_and_mass_balance(tmp_path: Path) -> None:
    from tayyar.cli import run_single

    exp = load_experiment("configs/experiment_default.json")
    # 5 ticks ends mid-initial-green (green_min_s=10)
    result, _ = run_single(
        exp,
        policy_override="fixed",
        seed_override=3,
        ticks_override=5,
        warmup_override=0,
    )
    assert result.mass_balance_ok is True
    n_entered = len(result.cars)
    n_exited = sum(1 for c in result.cars if c.exited_tick is not None)
    assert n_entered == n_exited + result.summary.cars_left_queued + result.summary.cars_left_in_transit

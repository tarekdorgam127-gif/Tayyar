"""End-to-end CLI tests: compare vs reference baseline, animate, and override checks."""

from __future__ import annotations

import json
from pathlib import Path

from tayyar.cli import main as cli_main

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_compare_matches_reference_summary_byte_for_byte(tmp_path: Path) -> None:
    out_dir = tmp_path / "cmp_out"
    rc = cli_main(
        [
            "compare",
            "--experiment",
            str(REPO_ROOT / "configs" / "experiment_default.json"),
            "--out",
            str(out_dir),
        ]
    )
    assert rc == 0
    ref_bytes = (REPO_ROOT / "results" / "reference" / "summary.csv").read_bytes()
    assert (out_dir / "summary.csv").read_bytes() == ref_bytes


def test_animate_works_on_grid2x2_and_single_network(tmp_path: Path) -> None:
    # 1. grid2x2 trace -> GIF
    run_grid = tmp_path / "run_grid"
    assert (
        cli_main(
            [
                "run",
                "--experiment",
                str(REPO_ROOT / "configs" / "experiment_default.json"),
                "--policy",
                "cooperative",
                "--seed",
                "7",
                "--ticks",
                "120",
                "--warmup-ticks",
                "20",
                "--trace-vehicles",
                "--out",
                str(run_grid),
            ]
        )
        == 0
    )
    grid_gif = tmp_path / "grid.gif"
    assert (
        cli_main(
            [
                "animate",
                "--trace",
                str(run_grid / "trace.csv"),
                "--network",
                str(REPO_ROOT / "configs" / "network_grid2x2.json"),
                "--out",
                str(grid_gif),
                "--stride",
                "10",
            ]
        )
        == 0
    )
    assert grid_gif.is_file() and grid_gif.stat().st_size > 0

    # 2. network_single trace -> GIF (P0 #2 regression test)
    dem_single = tmp_path / "dem_single.json"
    dem_single.write_text(
        json.dumps({"od": [{"origin": "L:W0-I00", "destination": "L:I00-E0", "rate_vph": 600}]}),
        encoding="utf-8",
    )
    run_single = tmp_path / "run_single"
    assert (
        cli_main(
            [
                "run",
                "--network",
                str(REPO_ROOT / "configs" / "network_single.json"),
                "--demand",
                str(dem_single),
                "--seed",
                "1",
                "--ticks",
                "60",
                "--warmup-ticks",
                "10",
                "--trace-vehicles",
                "--out",
                str(run_single),
            ]
        )
        == 0
    )
    single_gif = tmp_path / "single.gif"
    assert (
        cli_main(
            [
                "animate",
                "--trace",
                str(run_single / "trace.csv"),
                "--network",
                str(REPO_ROOT / "configs" / "network_single.json"),
                "--out",
                str(single_gif),
                "--stride",
                "10",
            ]
        )
        == 0
    )
    assert single_gif.is_file() and single_gif.stat().st_size > 0


def test_cli_override_mismatch_returns_clean_error_code_2(tmp_path: Path, capsys) -> None:
    rc = cli_main(
        [
            "run",
            "--experiment",
            str(REPO_ROOT / "configs" / "experiment_default.json"),
            "--network",
            str(REPO_ROOT / "configs" / "network_single.json"),
            "--seed",
            "1",
            "--out",
            str(tmp_path / "bad_run"),
        ]
    )
    captured = capsys.readouterr()
    assert rc == 2
    assert "error:" in captured.err
    assert "origin" in captured.err or "destination" in captured.err

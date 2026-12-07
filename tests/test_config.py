"""Tests for configuration loading and validation (M0 / §12)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tayyar.config import ConfigError, load_demand, load_experiment, validate_network_data

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_json(path: Path, data: dict) -> str:
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_default_configs_load_cleanly() -> None:
    net_grid = json.loads((REPO_ROOT / "configs" / "network_grid2x2.json").read_text(encoding="utf-8"))
    validate_network_data(net_grid)
    assert len(net_grid["intersections"]) == 4
    assert len(net_grid["links"]) == 24

    net_single = json.loads((REPO_ROOT / "configs" / "network_single.json").read_text(encoding="utf-8"))
    validate_network_data(net_single)
    assert net_single["intersections"] == ["I00"]
    assert len(net_single["links"]) == 8

    demand = load_demand(str(REPO_ROOT / "configs" / "demand_busy_corridor.json"))
    assert len(demand) == 9
    assert demand[("L:W0-I00", "L:I11-E1")] == 250.0

    exp = load_experiment(str(REPO_ROOT / "configs" / "experiment_default.json"))
    assert exp.ticks == 3600
    assert exp.warmup_ticks == 300
    assert exp.seeds == tuple(range(20))
    assert exp.h2_tolerance_pct == 5.0


def test_experiment_fatal_validation_errors(tmp_path: Path) -> None:
    base = json.loads((REPO_ROOT / "configs" / "experiment_default.json").read_text(encoding="utf-8"))
    base["network"] = str(REPO_ROOT / "configs" / "network_grid2x2.json")
    base["demand"] = str(REPO_ROOT / "configs" / "demand_busy_corridor.json")

    def expect_error(mutated: dict, expected_key: str) -> None:
        p = _write_json(tmp_path / "exp.json", mutated)
        with pytest.raises(ConfigError) as exc_info:
            load_experiment(p)
        assert expected_key in str(exc_info.value)

    # Unknown key
    expect_error({**base, "unexpected_param": 1}, "unexpected_param")

    # Missing required key
    no_seed = dict(base)
    del no_seed["seed"]
    expect_error(no_seed, "seed")

    # green_min_s >= green_max_s
    expect_error({**base, "green_min_s": 45, "green_max_s": 45}, "green_max_s")

    # fixed_green_s outside [green_min_s, green_max_s]
    expect_error({**base, "fixed_green_s": 50}, "fixed_green_s")

    # warmup_ticks >= ticks
    expect_error({**base, "ticks": 600, "warmup_ticks": 600}, "warmup_ticks")

    # lost_time_s >= green_min_s
    expect_error({**base, "green_min_s": 10, "lost_time_s": 10}, "lost_time_s")


def test_demand_fatal_validation_errors(tmp_path: Path) -> None:
    exp = json.loads((REPO_ROOT / "configs" / "experiment_default.json").read_text(encoding="utf-8"))
    exp["network"] = str(REPO_ROOT / "configs" / "network_grid2x2.json")

    # Origin is not an entry link
    dem_bad_origin = _write_json(
        tmp_path / "dem_origin.json",
        {"od": [{"origin": "L:I00-W0", "destination": "L:I01-E0", "rate_vph": 100}]},
    )
    exp_path = _write_json(tmp_path / "exp1.json", {**exp, "demand": dem_bad_origin})
    with pytest.raises(ConfigError, match="origin"):
        load_experiment(exp_path)

    # Destination is not an exit link
    dem_bad_dest = _write_json(
        tmp_path / "dem_dest.json",
        {"od": [{"origin": "L:W0-I00", "destination": "L:E0-I01", "rate_vph": 100}]},
    )
    exp_path2 = _write_json(tmp_path / "exp2.json", {**exp, "demand": dem_bad_dest})
    with pytest.raises(ConfigError, match="destination"):
        load_experiment(exp_path2)

    # Duplicate OD pair
    dem_dup = _write_json(
        tmp_path / "dem_dup.json",
        {
            "od": [
                {"origin": "L:W0-I00", "destination": "L:I01-E0", "rate_vph": 100},
                {"origin": "L:W0-I00", "destination": "L:I01-E0", "rate_vph": 200},
            ]
        },
    )
    with pytest.raises(ConfigError, match="od"):
        load_demand(dem_dup)

    # Rate outside 0..3600
    dem_rate = _write_json(
        tmp_path / "dem_rate.json",
        {"od": [{"origin": "L:W0-I00", "destination": "L:I01-E0", "rate_vph": 3601}]},
    )
    with pytest.raises(ConfigError, match="rate_vph"):
        load_demand(dem_rate)

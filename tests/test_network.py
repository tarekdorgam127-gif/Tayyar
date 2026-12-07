"""Tests for network topology, feeding approaches, and shortest-path routing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tayyar.config import ConfigError
from tayyar.network import load_network

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_grid2x2_topology_and_feeding_approaches() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_grid2x2.json"))
    assert net.intersections == ("I00", "I01", "I10", "I11")
    assert len(net.links) == 24
    assert len(net.approaches) == 16

    assert net.neighbours("I00") == ("I01", "I10")
    assert net.approaches_of("I00", "NS") == ("I00:N", "I00:S")
    assert net.approaches_of("I00", "EW") == ("I00:E", "I00:W")

    fa_ew = net.feeding_approaches("I01", "EW")
    assert fa_ew == {"I00": ("I00:E",), "I11": ()}

    fa_ns = net.feeding_approaches("I01", "NS")
    assert fa_ns == {"I00": (), "I11": ("I11:N",)}


def test_cross_corridor_routing() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_grid2x2.json"))
    route = net.route_for("L:W0-I00", "L:I11-E1")
    # Shortest cost is equal via I01 or I10; lexicographic tie-breaker chooses L:I00-I01
    assert route.links == ("L:W0-I00", "L:I00-I01", "L:I01-I11", "L:I11-E1")


def test_network_validation_rejects_bad_topology(tmp_path: Path) -> None:
    base = json.loads((REPO_ROOT / "configs" / "network_single.json").read_text(encoding="utf-8"))

    # Duplicate link id
    dup_links = dict(base)
    dup_links["links"] = base["links"] + [dict(base["links"][0])]
    p1 = tmp_path / "dup.json"
    p1.write_text(json.dumps(dup_links), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_network(str(p1))

    # Dangling intersection
    dangling = dict(base)
    dangling["links"] = [dict(x) for x in base["links"]]
    dangling["links"][0]["to"] = "I99"
    p2 = tmp_path / "dangling.json"
    p2.write_text(json.dumps(dangling), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_network(str(p2))

    # Zero travel time
    zero_tt = dict(base)
    zero_tt["links"] = [dict(x) for x in base["links"]]
    zero_tt["links"][0]["travel_ticks"] = 0
    p3 = tmp_path / "zero_tt.json"
    p3.write_text(json.dumps(zero_tt), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_network(str(p3))

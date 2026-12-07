"""Tests for vehicle lifecycle transitions, travel ticks, and mass balance."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from tayyar.arrivals import ArrivalProcess
from tayyar.config import load_demand
from tayyar.metrics import MassBalanceError, MetricsRecorder
from tayyar.network import Route, load_network
from tayyar.simulator import AgentConfig, PolicyConfig, SimConfig, Simulator

REPO_ROOT = Path(__file__).resolve().parent.parent


class _ScriptedArrivals(ArrivalProcess):
    def __init__(self, script: dict[int, tuple[tuple[str, Route], ...]]) -> None:
        self._script = script

    def arrivals(self, tick: int) -> tuple[tuple[str, Route], ...]:
        return self._script.get(tick, ())


def test_crossing_and_travel_ticks_timing() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_single.json"))
    # network_single.json links have travel_ticks = 3
    route = net.route_for("L:W0-I00", "L:I00-E0")
    arrivals = _ScriptedArrivals({0: (("L:W0-I00", route),)})

    cfg = SimConfig(
        seed=0,
        ticks=6,
        warmup_ticks=0,
        message_delay_ticks=1,
        service_ticks_per_vehicle=1,
        policy="fixed",
        agents={"I00": AgentConfig("I00", 3, 3, 5)},
        policy_cfg=PolicyConfig(),
    )
    rec = MetricsRecorder("fixed", 0, 0, 6)
    sim = Simulator(net, {}, None, arrivals, cfg, rec)

    # Tick 0: arrives in step 5c -> QUEUED
    sim.step()
    assert len(sim._queues["I00:E"]) == 1
    assert len(sim._in_transit) == 0

    # Tick 1: crosses in step 5a -> IN_TRANSIT with remaining=3 (exempt from 5b on tick 1)
    sim.step()
    assert len(sim._queues["I00:E"]) == 0
    assert len(sim._in_transit) == 1
    car = next(iter(sim._in_transit.values()))
    assert car.remaining == 3

    # Tick 2: remaining=2; Tick 3: remaining=1
    sim.step()
    assert car.remaining == 2
    sim.step()
    assert car.remaining == 1
    assert car.exited_tick is None

    # Tick 4 (1 + 3): remaining=0 -> EXITED
    sim.step()
    assert len(sim._in_transit) == 0
    assert car.state == "EXITED"
    assert car.exited_tick == 4
    assert car.stopped_ticks == 1


def test_single_link_route_edge_case() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_single.json"))
    route = net.route_for("L:W0-I00", "L:W0-I00")
    arrivals = _ScriptedArrivals({0: (("L:W0-I00", route),)})

    cfg = SimConfig(
        seed=0,
        ticks=6,
        warmup_ticks=0,
        message_delay_ticks=1,
        service_ticks_per_vehicle=1,
        policy="fixed",
        agents={"I00": AgentConfig("I00", 3, 3, 5)},
        policy_cfg=PolicyConfig(),
    )
    rec = MetricsRecorder("fixed", 0, 0, 6)
    sim = Simulator(net, {}, None, arrivals, cfg, rec)
    res = sim.run()

    assert res.mass_balance_ok is True
    assert res.summary.completed_cars == 1
    assert res.cars[0].exited_tick == 4


def test_mass_balance_600_tick_run_and_conservation_check() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_grid2x2.json"))
    od = load_demand(str(REPO_ROOT / "configs" / "demand_busy_corridor.json"))
    arrivals = ArrivalProcess(od, net.routes, random.Random(5))

    cfg = SimConfig(
        seed=5,
        ticks=600,
        warmup_ticks=100,
        message_delay_ticks=1,
        service_ticks_per_vehicle=1,
        policy="fixed",
        agents={},
        policy_cfg=PolicyConfig(),
    )
    rec = MetricsRecorder("fixed", 5, 100, 600)
    sim = Simulator(net, {}, None, arrivals, cfg, rec)
    res = sim.run()

    assert res.mass_balance_ok is True
    n_entered = len(res.cars)
    n_exited = sum(1 for c in res.cars if c.exited_tick is not None)
    assert n_entered == n_exited + res.summary.cars_left_queued + res.summary.cars_left_in_transit

    # Direct conservation check: 50 entered, 30 exited, 12 queued, 8 in transit
    rec_check = MetricsRecorder("fixed", 0, 0, 10)
    for i in range(50):
        rec_check.record_arrival(object())
    for i in range(30):
        rec_check.record_exit(object())
    rec_check.record_tick(0, {"I00:E": 12}, {"I00": "GREEN_EW"}, 8)
    with pytest.raises(MassBalanceError):
        rec_check.record_tick(1, {"I00:E": 11}, {"I00": "GREEN_EW"}, 8)

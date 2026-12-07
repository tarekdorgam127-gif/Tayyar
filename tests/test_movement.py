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


class _AllOpenTestAgent:
    """Test-only agent fixture keeping all approaches open for M1 movement checks."""

    def __init__(self, intersection_id: str, network) -> None:
        self.intersection_id = intersection_id
        self.state = "GREEN_EW"
        self.state_remaining = 999
        self._approaches = tuple(
            ap.id for ap in network.approaches if ap.intersection == intersection_id
        )

    def observe(self, queues: dict[str, int], tick: int) -> dict[str, int]:
        _ = tick
        return queues

    def receive(self, msg) -> None:
        _ = msg

    def step_decide(self, obs) -> None:
        _ = obs

    def served_approaches(self) -> tuple[str, ...]:
        return self._approaches

    def outbox(self, tick: int) -> tuple:
        _ = tick
        return ()


def _open_agents(network) -> dict[str, _AllOpenTestAgent]:
    return {inter: _AllOpenTestAgent(inter, network) for inter in network.intersections}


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
    sim = Simulator(net, _open_agents(net), None, arrivals, cfg, rec)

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
    sim = Simulator(net, _open_agents(net), None, arrivals, cfg, rec)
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
    sim = Simulator(net, _open_agents(net), None, arrivals, cfg, rec)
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


def test_service_ticks_per_vehicle_throttles_crossing_rate() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_single.json"))
    route = net.route_for("L:W0-I00", "L:I00-E0")

    def run_saturated(service_ticks: int) -> int:
        # 20 vehicles queued at tick 0 -> saturated for 10 ticks of crossing (ticks 1..10)
        script = {0: tuple(("L:W0-I00", route) for _ in range(20))}
        cfg = SimConfig(
            seed=0,
            ticks=15,
            warmup_ticks=0,
            message_delay_ticks=1,
            service_ticks_per_vehicle=service_ticks,
            policy="fixed",
            agents={"I00": AgentConfig("I00", 3, 3, 5)},
            policy_cfg=PolicyConfig(),
        )
        rec = MetricsRecorder("fixed", 0, 0, 15)
        res = Simulator(net, _open_agents(net), None, _ScriptedArrivals(script), cfg, rec).run()
        return res.summary.completed_cars

    # Crossings happen on ticks 1..11 (11 ticks total, travel_ticks=3 -> exit on ticks 4..14):
    # service=1 crosses 11 cars (ticks 1..11), service=2 crosses 6 cars (1,3,5,7,9,11),
    # service=3 crosses 4 cars (1,4,7,10).
    c1 = run_saturated(1)
    c2 = run_saturated(2)
    c3 = run_saturated(3)
    assert c1 == 11
    assert c2 == 6
    assert c3 == 4
    assert c2 < c1 and c3 < c2

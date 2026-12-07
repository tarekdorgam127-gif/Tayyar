"""Tests for seeded Poisson arrivals and tick-0 behaviour."""

from __future__ import annotations

import math
import random
from pathlib import Path

from tayyar.agent import IntersectionAgent
from tayyar.arrivals import ArrivalProcess
from tayyar.bus import MessageBus
from tayyar.config import load_demand
from tayyar.metrics import MetricsRecorder
from tayyar.network import load_network
from tayyar.policies import FixedPolicy
from tayyar.simulator import AgentConfig, PolicyConfig, SimConfig, Simulator

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_od_rates_within_four_standard_deviations() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_grid2x2.json"))
    od = load_demand(str(REPO_ROOT / "configs" / "demand_busy_corridor.json"))
    proc = ArrivalProcess(od, net.routes, random.Random(42))

    counts: dict[tuple[str, str], int] = {pair: 0 for pair in od}
    ticks = 3600
    for t in range(ticks):
        for _, route in proc.arrivals(t):
            counts[(route.origin, route.destination)] += 1

    for pair, rate_vph in od.items():
        expected = rate_vph * ticks / 3600.0
        sd = math.sqrt(expected)
        assert abs(counts[pair] - expected) <= 4.0 * sd


def test_identical_arrival_stream_for_same_seed() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_grid2x2.json"))
    od = load_demand(str(REPO_ROOT / "configs" / "demand_busy_corridor.json"))

    p1 = ArrivalProcess(od, net.routes, random.Random(7))
    p2 = ArrivalProcess(od, net.routes, random.Random(7))

    stream1 = [p1.arrivals(t) for t in range(300)]
    stream2 = [p2.arrivals(t) for t in range(300)]
    assert stream1 == stream2


def test_tick_zero_arrivals_not_served_at_tick_zero() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_single.json"))
    # High rate guarantees arrivals at tick 0 with seed 0 (or pick deterministic seed)
    od = {("L:W0-I00", "L:I00-E0"): 3600.0}
    rng = random.Random(1)
    # Find a seed that yields >= 1 arrival at tick 0
    for s in range(50):
        probe = ArrivalProcess(od, net.routes, random.Random(s))
        if probe.arrivals(0):
            rng = random.Random(s)
            break

    proc = ArrivalProcess(od, net.routes, rng)
    cfg = SimConfig(
        seed=0,
        ticks=1,
        warmup_ticks=0,
        message_delay_ticks=1,
        service_ticks_per_vehicle=1,
        policy="fixed",
        agents={"I00": AgentConfig("I00", 3, 3, 5)},
        policy_cfg=PolicyConfig(),
    )
    rec = MetricsRecorder("fixed", 0, 0, 1)
    agent = IntersectionAgent(
        AgentConfig("I00", 3, 3, 5), net, FixedPolicy(), policy_cfg=PolicyConfig()
    )
    sim = Simulator(net, {"I00": agent}, MessageBus(), proc, cfg, rec)
    res = sim.run()

    assert len(res.cars) >= 1
    assert all(c.entered_tick == 0 and c.exited_tick is None for c in res.cars)
    assert res.final_queues["I00:E"] == len(res.cars)
    assert res.mass_balance_ok is True

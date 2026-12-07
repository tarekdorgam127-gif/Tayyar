"""Tests for policy bounds, purity, cooperative boost, and w=0 equivalence."""

from __future__ import annotations

import copy
import random
from pathlib import Path

from tayyar.agent import IntersectionAgent
from tayyar.arrivals import ArrivalProcess
from tayyar.bus import MessageBus
from tayyar.config import load_demand
from tayyar.metrics import MetricsRecorder
from tayyar.network import load_network
from tayyar.policies import (
    FixedPolicy,
    LocalCooperativePolicy,
    NeighbourView,
    Observation,
)
from tayyar.simulator import AgentConfig, PolicyConfig, RunResult, SimConfig, Simulator

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_short(policy_name: str, w_neighbour: float, ticks: int = 200, seed: int = 1) -> RunResult:
    net = load_network(str(REPO_ROOT / "configs" / "network_grid2x2.json"))
    od = load_demand(str(REPO_ROOT / "configs" / "demand_busy_corridor.json"))
    arrivals = ArrivalProcess(od, net.routes, random.Random(seed))
    bus = MessageBus(delay_ticks=1)
    p_cfg = PolicyConfig(
        green_min_s=10,
        green_max_s=45,
        fixed_green_s=28,
        k_s_per_vehicle=2.0,
        w_neighbour=w_neighbour,
        hysteresis_vehicles=1,
    )
    agents = {
        inter: IntersectionAgent(
            AgentConfig(inter, clearance_s=3, lost_time_s=3, stale_after_ticks=5),
            net,
            LocalCooperativePolicy(use_neighbours=(policy_name == "cooperative")),
            policy_cfg=p_cfg,
        )
        for inter in net.intersections
    }
    cfg = SimConfig(
        seed=seed,
        ticks=ticks,
        warmup_ticks=50,
        message_delay_ticks=1,
        service_ticks_per_vehicle=1,
        policy=policy_name,
        agents={inter: a.cfg for inter, a in agents.items()},
        policy_cfg=p_cfg,
    )
    rec = MetricsRecorder(policy_name, seed, 50, ticks)
    return Simulator(net, agents, bus, arrivals, cfg, rec).run()


def test_bounds_and_purity_1000_random_observations() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_grid2x2.json"))
    cfg = PolicyConfig(
        green_min_s=10,
        green_max_s=45,
        fixed_green_s=28,
        k_s_per_vehicle=2.0,
        w_neighbour=0.5,
        hysteresis_vehicles=1,
    )
    rng = random.Random(99)
    policies = [
        FixedPolicy(),
        LocalCooperativePolicy(use_neighbours=False),
        LocalCooperativePolicy(use_neighbours=True),
    ]
    states = ("GREEN_NS", "ALL_RED_AFTER_NS", "GREEN_EW", "ALL_RED_AFTER_EW")

    for i in range(1000):
        obs = Observation(
            tick=i,
            queues={
                "I01:N": rng.randint(0, 30),
                "I01:S": rng.randint(0, 30),
                "I01:E": rng.randint(0, 30),
                "I01:W": rng.randint(0, 30),
            },
            state=rng.choice(states),
            state_remaining=rng.randint(0, 5),
        )
        neighbours = {
            "I00": NeighbourView(
                queues={"I00:E": rng.randint(0, 30), "I00:W": rng.randint(0, 30)},
                tick=i - 1,
                state="GREEN_EW",
            ),
            "I11": NeighbourView(
                queues={"I11:N": rng.randint(0, 30), "I11:S": rng.randint(0, 30)},
                tick=i - 1,
                state="GREEN_NS",
            ),
        }
        obs_snap = copy.deepcopy(obs)
        nbr_snap = copy.deepcopy(neighbours)
        for pol in policies:
            d1 = pol.choose(obs, neighbours, net, cfg)
            d2 = pol.choose(obs, neighbours, net, cfg)
            assert d1 == d2
            assert cfg.green_min_s <= d1.green_ticks <= cfg.green_max_s
            assert obs == obs_snap
            assert neighbours == nbr_snap


def test_cooperative_above_zero_boosts_only_fed_phase() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_grid2x2.json"))
    cfg = PolicyConfig(
        green_min_s=10,
        green_max_s=45,
        fixed_green_s=28,
        k_s_per_vehicle=2.0,
        w_neighbour=0.5,
        hysteresis_vehicles=1,
    )
    coop = LocalCooperativePolicy(use_neighbours=True)
    local = LocalCooperativePolicy(use_neighbours=False)

    # §8.1 cooperative vector: own NS=6, neighbour feeding NS=8 -> pressure=10, green=30
    obs_ns = Observation(
        tick=20,
        queues={"I01:N": 6, "I01:S": 0, "I01:E": 0, "I01:W": 0},
        state="ALL_RED_AFTER_NS",
        state_remaining=0,
    )
    # I11:N feeds I01:N (phase NS at I01); I00:E feeds I01:E (phase EW at I01)
    nbrs = {
        "I11": NeighbourView(queues={"I11:N": 8, "I11:S": 99}, tick=19, state="GREEN_NS"),
        "I00": NeighbourView(queues={"I00:E": 0}, tick=19, state="GREEN_EW"),
    }
    d_local_ns = local.choose(obs_ns, nbrs, net, cfg)
    d_coop_ns = coop.choose(obs_ns, nbrs, net, cfg)
    assert d_local_ns.green_ticks == 22
    assert d_coop_ns.phase == "NS"
    assert d_coop_ns.green_ticks == 30

    # When current phase is EW with own EW=4 and only NS neighbour has a long queue (8 -> 4.0)
    # p(EW)=4, p(NS)=4 -> difference 0 <= hysteresis 1 -> EW stays at 18 (not raised by NS neighbour)
    obs_ew = Observation(
        tick=20,
        queues={"I01:N": 0, "I01:S": 0, "I01:E": 4, "I01:W": 0},
        state="ALL_RED_AFTER_EW",
        state_remaining=0,
    )
    d_local_ew = local.choose(obs_ew, nbrs, net, cfg)
    d_coop_ew = coop.choose(obs_ew, nbrs, net, cfg)
    assert d_coop_ew.phase == "EW"
    assert d_coop_ew.green_ticks == d_local_ew.green_ticks == 18


def test_w_zero_in_memory_equivalence() -> None:
    res_local = _run_short("local", w_neighbour=0.5, ticks=200, seed=1)
    res_coop0 = _run_short("cooperative", w_neighbour=0.0, ticks=200, seed=1)

    assert res_local.mass_balance_ok is True
    assert res_coop0.mass_balance_ok is True
    assert res_local.cars == res_coop0.cars
    assert res_local.final_queues == res_coop0.final_queues

    s1 = res_local.summary
    s2 = res_coop0.summary
    assert s1.policy == "local"
    assert s2.policy == "cooperative"
    for field_name in s1.__dataclass_fields__:
        if field_name == "policy":
            continue
        v1, v2 = getattr(s1, field_name), getattr(s2, field_name)
        if isinstance(v1, float) and (v1 != v1):
            assert v2 != v2
        else:
            assert v1 == v2

"""Tests for signal state machine, §5 timeline, and switches_total counting."""

from __future__ import annotations

from pathlib import Path

from tayyar.arrivals import ArrivalProcess
from tayyar.bus import MessageBus
from tayyar.metrics import MetricsRecorder
from tayyar.network import Network, Route, load_network
from tayyar.policies import Decision, FixedPolicy, NeighbourView, Observation
from tayyar.agent import IntersectionAgent
from tayyar.simulator import AgentConfig, PolicyConfig, SimConfig, Simulator

REPO_ROOT = Path(__file__).resolve().parent.parent


class _TimelinePolicy:
    """Test policy producing g_ns=12 and g_ew=9 to verify the §5 numeric timeline."""

    name = "timeline"

    def choose(self, obs: Observation, neighbours, network: Network, cfg: PolicyConfig) -> Decision:
        _ = (neighbours, network, cfg)
        if obs.state in ("GREEN_NS", "ALL_RED_AFTER_NS"):
            return Decision(phase="EW", green_ticks=9, at_tick=obs.tick)
        return Decision(phase="NS", green_ticks=12, at_tick=obs.tick)


class _EmptyArrivals(ArrivalProcess):
    def __init__(self) -> None:
        pass

    def arrivals(self, tick: int) -> tuple[tuple[str, Route], ...]:
        _ = tick
        return ()


def test_section_5_numeric_timeline_and_crossing_windows() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_single.json"))
    agent_cfg = AgentConfig("I00", clearance_s=3, lost_time_s=3, stale_after_ticks=5)
    policy_cfg = PolicyConfig(green_min_s=5, green_max_s=45, fixed_green_s=12)
    agent = IntersectionAgent(agent_cfg, net, _TimelinePolicy(), policy_cfg=policy_cfg)
    bus = MessageBus(delay_ticks=1)
    rec = MetricsRecorder("timeline", 0, 0, 39)
    cfg = SimConfig(
        seed=0,
        ticks=39,
        warmup_ticks=0,
        message_delay_ticks=1,
        service_ticks_per_vehicle=1,
        policy="timeline",
        agents={"I00": agent_cfg},
        policy_cfg=policy_cfg,
    )
    sim = Simulator(net, {"I00": agent}, bus, _EmptyArrivals(), cfg, rec)

    observed_states: list[str] = []
    served_ns: list[bool] = []
    served_ew: list[bool] = []

    for _ in range(39):
        sim.step()
        observed_states.append(agent.state)
        served = set(agent.served_approaches())
        served_ns.append("I00:N" in served and "I00:S" in served)
        served_ew.append("I00:E" in served and "I00:W" in served)

    for t in range(0, 12):
        assert observed_states[t] == "GREEN_NS"
        assert served_ns[t] is (t >= 3)
        assert served_ew[t] is False
    for t in range(12, 15):
        assert observed_states[t] == "ALL_RED_AFTER_NS"
        assert not served_ns[t] and not served_ew[t]
    for t in range(15, 24):
        assert observed_states[t] == "GREEN_EW"
        assert served_ew[t] is (t >= 18)
        assert served_ns[t] is False
    for t in range(24, 27):
        assert observed_states[t] == "ALL_RED_AFTER_EW"
        assert not served_ns[t] and not served_ew[t]
    for t in range(27, 39):
        assert observed_states[t] == "GREEN_NS"
        assert served_ns[t] is (t >= 30)
        assert served_ew[t] is False


def test_switches_total_over_three_cycles() -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_single.json"))
    # Fixed cycle: 10 green + 3 clearance + 10 green + 3 clearance = 26 ticks -> 3 cycles = 78 ticks
    agent_cfg = AgentConfig("I00", clearance_s=3, lost_time_s=3, stale_after_ticks=5)
    policy_cfg = PolicyConfig(green_min_s=10, green_max_s=45, fixed_green_s=10)
    agent = IntersectionAgent(agent_cfg, net, FixedPolicy(), policy_cfg=policy_cfg)
    bus = MessageBus(delay_ticks=1)
    ticks = 78
    rec = MetricsRecorder("fixed", 0, 0, ticks)
    cfg = SimConfig(
        seed=0,
        ticks=ticks,
        warmup_ticks=0,
        message_delay_ticks=1,
        service_ticks_per_vehicle=1,
        policy="fixed",
        agents={"I00": agent_cfg},
        policy_cfg=policy_cfg,
    )
    sim = Simulator(net, {"I00": agent}, bus, _EmptyArrivals(), cfg, rec)
    res = sim.run()

    # 3 cycles each have GREEN_NS -> ALL_RED_AFTER_NS and GREEN_EW -> ALL_RED_AFTER_EW = 6 switches
    assert res.summary.switches_total == 6

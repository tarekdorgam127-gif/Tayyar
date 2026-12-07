"""Tests for message bus delivery timing, staleness boundary, and 9-step validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from tayyar.agent import IntersectionAgent
from tayyar.bus import MessageBus
from tayyar.messages import Message, MessageError
from tayyar.network import load_network
from tayyar.policies import LocalCooperativePolicy
from tayyar.simulator import AgentConfig, PolicyConfig

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_agent(intersection_id: str = "I01") -> IntersectionAgent:
    net = load_network(str(REPO_ROOT / "configs" / "network_grid2x2.json"))
    cfg = AgentConfig(intersection_id, clearance_s=3, lost_time_s=3, stale_after_ticks=5)
    policy_cfg = PolicyConfig(
        green_min_s=10,
        green_max_s=45,
        fixed_green_s=28,
        k_s_per_vehicle=2.0,
        w_neighbour=0.5,
        hysteresis_vehicles=1,
    )
    return IntersectionAgent(
        cfg, net, LocalCooperativePolicy(use_neighbours=True), policy_cfg=policy_cfg
    )


def test_bus_delivery_tick_and_order() -> None:
    bus = MessageBus(delay_ticks=1)
    m1 = Message(0, "I00", "I01", {"I00:E": 2}, "GREEN_EW", 5)
    m2 = Message(0, "I11", "I01", {"I11:N": 1}, "GREEN_NS", 4)
    m3 = Message(0, "I01", "I00", {"I01:E": 0}, "GREEN_EW", 5)
    bus.send(m1)
    bus.send(m2)
    bus.send(m3)

    assert bus.deliver(0) == {}
    delivered = bus.deliver(1)
    assert list(delivered.keys()) == ["I00", "I01"]
    assert delivered["I01"] == (m1, m2)
    assert delivered["I00"] == (m3,)
    assert bus.deliver(1) == {}


def test_staleness_boundary_5_vs_6() -> None:
    agent = _make_agent("I01")
    agent.observe({"I01:N": 0, "I01:S": 0, "I01:E": 0, "I01:W": 0}, tick=5)
    agent.receive(Message(5, "I00", "I01", {"I00:E": 8, "I00:N": 0, "I00:S": 0, "I00:W": 0}, "GREEN_EW", 5))

    # At tick 10: 10 - 5 == 5 <= 5 -> view is fresh and raises EW pressure (0 + 0.5*8 = 4)
    obs10 = agent.observe({"I01:N": 0, "I01:S": 0, "I01:E": 0, "I01:W": 0}, tick=10)
    assert "I00" not in agent.stale_neighbours(10)
    dec10 = agent.decide(obs10)
    assert dec10.phase == "EW"
    assert dec10.green_ticks == 18

    # At tick 11: 11 - 5 == 6 > 5 -> view is stale, contributes 0
    obs11 = agent.observe({"I01:N": 0, "I01:S": 0, "I01:E": 0, "I01:W": 0}, tick=11)
    assert "I00" in agent.stale_neighbours(11)
    dec11 = agent.decide(obs11)
    assert dec11.green_ticks == 10


def test_malformed_and_ordered_message_validation() -> None:
    # 1. Missing required field
    with pytest.raises(MessageError):
        Message.from_json({"tick": 0, "sender": "I00", "recipient": "I01", "queues": {}, "state": "GREEN_NS"})

    # 2. Wrong type (bool / float instead of int)
    with pytest.raises(MessageError):
        Message.from_json(
            {
                "tick": 0,
                "sender": "I00",
                "recipient": "I01",
                "queues": {"I00:E": True},
                "state": "GREEN_NS",
                "state_remaining": 3,
            }
        )

    # 3. Negative queue length
    with pytest.raises(MessageError):
        Message.from_json(
            {
                "tick": 0,
                "sender": "I00",
                "recipient": "I01",
                "queues": {"I00:E": -1},
                "state": "GREEN_NS",
                "state_remaining": 3,
            }
        )

    agent = _make_agent("I01")
    agent.observe({"I01:N": 0, "I01:S": 0, "I01:E": 0, "I01:W": 0}, tick=5)

    # 4. Unknown sender intersection -> fatal
    with pytest.raises(MessageError):
        agent.receive(Message(5, "I99", "I01", {"I99:E": 1}, "GREEN_NS", 2))

    # 5. Non-neighbour (I10 is not a neighbour of I01) -> dropped, no error
    agent.receive(Message(5, "I10", "I01", {"I10:E": 5}, "GREEN_NS", 2))
    assert "I10" not in agent._views

    # Valid baseline message from neighbour I00 at tick 4
    agent.receive(Message(4, "I00", "I01", {"I00:E": 3}, "GREEN_EW", 2))
    assert agent._views["I00"].tick == 4

    # 6. Future tick (6 > 5) -> dropped, stored view unchanged
    agent.receive(Message(6, "I00", "I01", {"I00:E": 99}, "GREEN_EW", 2))
    assert agent._views["I00"].tick == 4
    assert agent._views["I00"].queues["I00:E"] == 3

    # 7. Not newer than stored view (4 <= 4) -> dropped
    agent.receive(Message(4, "I00", "I01", {"I00:E": 50}, "GREEN_EW", 2))
    assert agent._views["I00"].queues["I00:E"] == 3

    # 8. Unknown approach id ignored, valid approach stored
    agent.receive(Message(5, "I00", "I01", {"I00:E": 7, "BAD:X": 42}, "GREEN_EW", 2))
    assert agent._views["I00"].tick == 5
    assert agent._views["I00"].queues == {"I00:E": 7}

    # 9. Invalid state -> dropped, previous valid view preserved
    agent.receive(Message(5, "I00", "I01", {"I00:E": 1}, "YELLOW", 2))
    assert agent._views["I00"].queues == {"I00:E": 7}

"""Tests for §8.1 phase selection vectors, hysteresis boundary, and half-up rounding."""

from __future__ import annotations

from pathlib import Path

import pytest

from tayyar.network import load_network
from tayyar.policies import LocalCooperativePolicy, Observation, round_half_up
from tayyar.simulator import PolicyConfig

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "ns_q,ew_q,cur_phase,expected_phase,expected_green",
    [
        (10, 5, "NS", "NS", 30),
        (5, 10, "NS", "EW", 30),
        (10, 10, "NS", "NS", 30),
        (10, 11, "NS", "NS", 30),
        (10, 12, "NS", "EW", 34),
        (3, 3, "EW", "EW", 16),
        (0, 0, "EW", "EW", 10),
    ],
)
def test_section_8_1_vectors(
    ns_q: int, ew_q: int, cur_phase: str, expected_phase: str, expected_green: int
) -> None:
    net = load_network(str(REPO_ROOT / "configs" / "network_single.json"))
    policy = LocalCooperativePolicy(use_neighbours=False)
    cfg = PolicyConfig(
        green_min_s=10,
        green_max_s=45,
        fixed_green_s=28,
        k_s_per_vehicle=2.0,
        w_neighbour=0.5,
        hysteresis_vehicles=1,
    )
    state = "ALL_RED_AFTER_NS" if cur_phase == "NS" else "ALL_RED_AFTER_EW"
    obs = Observation(
        tick=14,
        queues={"I00:N": ns_q, "I00:S": 0, "I00:E": ew_q, "I00:W": 0},
        state=state,
        state_remaining=0,
    )
    dec = policy.choose(obs, {}, net, cfg)
    assert dec.phase == expected_phase
    assert dec.green_ticks == expected_green

    # Symmetric check with flipped starting phase and swapped queues
    other_state = "ALL_RED_AFTER_EW" if cur_phase == "NS" else "ALL_RED_AFTER_NS"
    flipped_expected = ("EW" if expected_phase == "NS" else "NS")
    obs_sym = Observation(
        tick=14,
        queues={"I00:N": ew_q, "I00:S": 0, "I00:E": ns_q, "I00:W": 0},
        state=other_state,
        state_remaining=0,
    )
    dec_sym = policy.choose(obs_sym, {}, net, cfg)
    assert dec_sym.phase == flipped_expected
    assert dec_sym.green_ticks == expected_green


def test_hysteresis_boundary_and_rounding() -> None:
    assert round_half_up(27.5) == 28
    assert round_half_up(2.5) == 3
    assert round_half_up(0.5) == 1

    net = load_network(str(REPO_ROOT / "configs" / "network_single.json"))
    policy = LocalCooperativePolicy(use_neighbours=False)
    cfg = PolicyConfig(
        green_min_s=10,
        green_max_s=45,
        fixed_green_s=28,
        k_s_per_vehicle=1.5,
        w_neighbour=0.0,
        hysteresis_vehicles=2,
    )

    # Difference == hysteresis (7 - 5 == 2): keeps NS; 10 + 1.5*5 = 17.5 -> 18 (half up!)
    obs_eq = Observation(
        tick=14,
        queues={"I00:N": 5, "I00:S": 0, "I00:E": 7, "I00:W": 0},
        state="ALL_RED_AFTER_NS",
        state_remaining=0,
    )
    dec_eq = policy.choose(obs_eq, {}, net, cfg)
    assert dec_eq.phase == "NS"
    assert dec_eq.green_ticks == 18

    # Difference == hysteresis + 1 (8 - 5 == 3): switches to EW; 10 + 1.5*8 = 22
    obs_gt = Observation(
        tick=14,
        queues={"I00:N": 5, "I00:S": 0, "I00:E": 8, "I00:W": 0},
        state="ALL_RED_AFTER_NS",
        state_remaining=0,
    )
    dec_gt = policy.choose(obs_gt, {}, net, cfg)
    assert dec_gt.phase == "EW"
    assert dec_gt.green_ticks == 22

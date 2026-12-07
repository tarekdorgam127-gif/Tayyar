"""Traffic signal control policies: fixed, local, and cooperative."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping, Protocol

from tayyar.network import Network
from tayyar.simulator import PolicyConfig


def round_half_up(x: float) -> int:
    """Round half up via math.floor(x + 0.5), avoiding Python banker's rounding."""
    return math.floor(x + 0.5)


@dataclass(frozen=True)
class Observation:
    tick: int
    queues: dict[str, int]
    state: str
    state_remaining: int


@dataclass(frozen=True)
class NeighbourView:
    queues: dict[str, int]
    tick: int
    state: str


@dataclass(frozen=True)
class Decision:
    phase: str
    green_ticks: int
    at_tick: int


class Policy(Protocol):
    name: str

    def choose(
        self,
        obs: Observation,
        neighbours: Mapping[str, NeighbourView],
        network: Network,
        cfg: PolicyConfig,
    ) -> Decision: ...


def _current_phase_from_state(state: str) -> str:
    if state in ("GREEN_NS", "ALL_RED_AFTER_NS"):
        return "NS"
    if state in ("GREEN_EW", "ALL_RED_AFTER_EW"):
        return "EW"
    return "NS"


def _infer_intersection(obs: Observation, network: Network) -> str:
    for ap_id in sorted(obs.queues.keys()):
        if ":" in ap_id:
            return ap_id.split(":", 1)[0]
        ap = network.approach_by_id(ap_id)
        return ap.intersection
    raise ValueError("Cannot infer intersection id from empty Observation.queues")


class FixedPolicy:
    """Alternates NS and EW with constant duration fixed_green_s."""

    name: str = "fixed"

    def choose(
        self,
        obs: Observation,
        neighbours: Mapping[str, NeighbourView],
        network: Network,
        cfg: PolicyConfig,
    ) -> Decision:
        _ = (neighbours, network)
        if obs.state in ("GREEN_NS", "ALL_RED_AFTER_NS"):
            next_phase = "EW"
        else:
            next_phase = "NS"
        green = max(cfg.green_min_s, min(cfg.green_max_s, cfg.fixed_green_s))
        return Decision(phase=next_phase, green_ticks=green, at_tick=obs.tick)


class LocalCooperativePolicy:
    """Parameterized pressure-based policy shared by `local` and `cooperative`."""

    def __init__(self, use_neighbours: bool) -> None:
        self._use_neighbours = use_neighbours
        self.name = "cooperative" if use_neighbours else "local"

    def choose(
        self,
        obs: Observation,
        neighbours: Mapping[str, NeighbourView],
        network: Network,
        cfg: PolicyConfig,
    ) -> Decision:
        inter = _infer_intersection(obs, network)
        current_phase = _current_phase_from_state(obs.state)
        other_phase = "EW" if current_phase == "NS" else "NS"
        w_eff = cfg.w_neighbour if self._use_neighbours else 0.0

        def pressure(phase: str) -> float:
            own_sum = sum(obs.queues.get(a, 0) for a in network.approaches_of(inter, phase))
            nbr_sum = 0
            if w_eff != 0.0:
                feeding = network.feeding_approaches(inter, phase)
                for nbr_id in sorted(neighbours.keys()):
                    view = neighbours[nbr_id]
                    for ap_id in feeding.get(nbr_id, ()):
                        nbr_sum += view.queues.get(ap_id, 0)
            return float(own_sum) + w_eff * float(nbr_sum)

        p_current = pressure(current_phase)
        p_other = pressure(other_phase)
        if p_other - p_current > cfg.hysteresis_vehicles:
            chosen_phase = other_phase
            chosen_pressure = p_other
        else:
            chosen_phase = current_phase
            chosen_pressure = p_current

        raw_green = cfg.green_min_s + cfg.k_s_per_vehicle * chosen_pressure
        green_ticks = max(cfg.green_min_s, min(cfg.green_max_s, round_half_up(raw_green)))
        return Decision(phase=chosen_phase, green_ticks=green_ticks, at_tick=obs.tick)


def make_policy(policy_name: str) -> Policy:
    if policy_name == "fixed":
        return FixedPolicy()
    if policy_name == "local":
        return LocalCooperativePolicy(use_neighbours=False)
    if policy_name == "cooperative":
        return LocalCooperativePolicy(use_neighbours=True)
    raise ValueError(f"Unknown policy: {policy_name!r}")

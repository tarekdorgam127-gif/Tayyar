"""Discrete-tick traffic simulator enforcing exact 7-step ordering and mass balance."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from tayyar.arrivals import ArrivalProcess
from tayyar.metrics import CarRecord, MassBalanceError, MetricsRecorder, RunSummary
from tayyar.network import Network, Route


@dataclass(frozen=True)
class AgentConfig:
    intersection_id: str
    clearance_s: int
    lost_time_s: int
    stale_after_ticks: int


@dataclass(frozen=True)
class PolicyConfig:
    green_min_s: int = 10
    green_max_s: int = 45
    fixed_green_s: int = 28
    k_s_per_vehicle: float = 2.0
    w_neighbour: float = 0.5
    hysteresis_vehicles: int = 1


@dataclass(frozen=True)
class SimConfig:
    seed: int
    ticks: int
    warmup_ticks: int
    message_delay_ticks: int
    service_ticks_per_vehicle: int
    policy: str
    agents: dict[str, AgentConfig]
    policy_cfg: PolicyConfig


@dataclass
class Car:
    id: int
    route: Route
    entered_tick: int
    exited_tick: int | None
    stopped_ticks: int
    state: str
    link: str
    remaining: int
    next_index: int


@dataclass(frozen=True)
class RunResult:
    summary: RunSummary
    cars: tuple[CarRecord, ...]
    final_queues: dict[str, int]
    mass_balance_ok: bool


class Simulator:
    """Runs deterministic discrete-tick simulation over a Network."""

    def __init__(
        self,
        network: Network,
        agents: dict[str, Any],
        bus: Any,
        arrivals: ArrivalProcess,
        cfg: SimConfig,
        recorder: MetricsRecorder,
    ) -> None:
        self.network = network
        self.agents = agents
        self.bus = bus
        self.arrivals = arrivals
        self.cfg = cfg
        self.recorder = recorder

        self._tick = 0
        self._next_car_id = 0
        self._queues: dict[str, deque[Car]] = {
            ap.id: deque() for ap in sorted(network.approaches, key=lambda a: a.id)
        }
        self._service_counters: dict[str, int] = {ap_id: 0 for ap_id in self._queues}
        self._in_transit: dict[int, Car] = {}
        self._sorted_intersections = tuple(sorted(network.intersections))
        self._sorted_approach_ids = tuple(sorted(self._queues.keys()))
        self._approaches_by_inter: dict[str, tuple[str, ...]] = {
            inter: tuple(
                ap.id
                for ap in sorted(network.approaches, key=lambda a: a.id)
                if ap.intersection == inter
            )
            for inter in self._sorted_intersections
        }

    def _own_queues(self, inter: str) -> dict[str, int]:
        return {aid: len(self._queues[aid]) for aid in self._approaches_by_inter[inter]}

    def step(self) -> None:
        t = self._tick

        # 1. Deliver
        if self.bus is not None:
            delivered = self.bus.deliver(t)
            for aid in sorted(delivered.keys()):
                agent = self.agents.get(aid)
                if agent is not None:
                    for msg in delivered[aid]:
                        agent.receive(msg)

        # 2. Sense
        obs_by_inter: dict[str, Any] = {}
        for inter in self._sorted_intersections:
            agent = self.agents.get(inter)
            if agent is not None:
                obs_by_inter[inter] = agent.observe(self._own_queues(inter), t)

        # 3. Decide
        for inter in self._sorted_intersections:
            agent = self.agents.get(inter)
            if agent is not None:
                if hasattr(agent, "step_decide"):
                    agent.step_decide(obs_by_inter[inter])
                else:
                    decision = agent.decide(obs_by_inter[inter])
                    agent.apply(decision)

        # 4. Act
        states: dict[str, str] = {}
        state_remaining: dict[str, int] = {}
        served_approaches: set[str] = set()
        for inter in self._sorted_intersections:
            agent = self.agents.get(inter)
            if agent is None:
                # M1 movement tests without IntersectionAgent serve all approaches.
                states[inter] = "GREEN_ALL"
                state_remaining[inter] = 0
                served_approaches.update(self._approaches_by_inter[inter])
            else:
                states[inter] = agent.state
                state_remaining[inter] = getattr(agent, "state_remaining", 0)
                if hasattr(agent, "served_approaches"):
                    served_approaches.update(agent.served_approaches())

        # 5. Move
        # 5a: decrement service counters, then cross head vehicle on served approaches.
        crossed_ids: set[int] = set()
        for ap_id in self._sorted_approach_ids:
            if self._service_counters[ap_id] > 0:
                self._service_counters[ap_id] -= 1
            if (
                ap_id in served_approaches
                and self._service_counters[ap_id] == 0
                and self._queues[ap_id]
            ):
                car = self._queues[ap_id].popleft()
                self._service_counters[ap_id] = self.cfg.service_ticks_per_vehicle - 1
                if car.next_index < len(car.route.links):
                    next_link_id = car.route.links[car.next_index]
                    car.next_index += 1
                else:
                    # §20 single-link route boundary traversal
                    next_link_id = car.link
                next_link = self.network.link_by_id(next_link_id)
                car.state = "IN_TRANSIT"
                car.link = next_link_id
                car.remaining = next_link.travel_ticks
                self._in_transit[car.id] = car
                crossed_ids.add(car.id)

        # 5b: decrement remaining for cars already IN_TRANSIT prior to 5a of tick t.
        for cid in sorted(list(self._in_transit.keys())):
            if cid in crossed_ids:
                continue
            car = self._in_transit[cid]
            car.remaining -= 1
            if car.remaining == 0:
                del self._in_transit[cid]
                lk = self.network.link_by_id(car.link)
                if lk.to is None or car.next_index >= len(car.route.links):
                    car.state = "EXITED"
                    car.exited_tick = t
                    self.recorder.record_exit(car)
                else:
                    ap = self.network.approach_for_link(car.link)
                    if ap is None:
                        raise RuntimeError(f"Link {car.link!r} has no downstream approach")
                    car.state = "QUEUED"
                    self._queues[ap.id].append(car)

        # 5c: generate arrivals for tick t and append to entry queues.
        for origin_link_id, route in self.arrivals.arrivals(t):
            ap = self.network.approach_for_link(origin_link_id)
            if ap is None:
                raise ValueError(f"Origin link {origin_link_id!r} does not feed an approach")
            car = Car(
                id=self._next_car_id,
                route=route,
                entered_tick=t,
                exited_tick=None,
                stopped_ticks=0,
                state="QUEUED",
                link=origin_link_id,
                remaining=0,
                next_index=1,
            )
            self._next_car_id += 1
            self._queues[ap.id].append(car)
            self.recorder.record_arrival(car)

        # 6. Send
        if self.bus is not None:
            for inter in self._sorted_intersections:
                agent = self.agents.get(inter)
                if agent is not None:
                    for msg in agent.outbox(t):
                        self.bus.send(msg)

        # 7. Record
        live_cars: list[Car] = []
        trace_vehicles = getattr(self.recorder, "trace_vehicles", False)
        for ap_id in self._sorted_approach_ids:
            for car in self._queues[ap_id]:
                car.stopped_ticks += 1
                if trace_vehicles:
                    live_cars.append(car)
        if trace_vehicles:
            live_cars.extend(self._in_transit.values())

        queue_counts = {ap_id: len(self._queues[ap_id]) for ap_id in self._sorted_approach_ids}
        self.recorder.record_tick(
            t,
            queue_counts,
            states,
            len(self._in_transit),
            state_remaining=state_remaining,
            live_cars=live_cars,
        )
        self._tick += 1

    def run(self) -> RunResult:
        while self._tick < self.cfg.ticks:
            self.step()
        final_queues = {ap_id: len(self._queues[ap_id]) for ap_id in self._sorted_approach_ids}
        return RunResult(
            summary=self.recorder.summary(),
            cars=self.recorder.car_records(),
            final_queues=final_queues,
            mass_balance_ok=self.recorder.mass_balance_ok,
        )

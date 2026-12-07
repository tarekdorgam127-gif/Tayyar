"""Autonomous intersection agent and 4-state signal machine."""

from __future__ import annotations

import logging
from typing import Any

from tayyar.messages import VALID_SIGNAL_STATES, Message, MessageError
from tayyar.network import Network
from tayyar.policies import Decision, NeighbourView, Observation, Policy
from tayyar.simulator import AgentConfig, PolicyConfig

_logger = logging.getLogger(__name__)


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


class IntersectionAgent:
    """Manages one signalised intersection's state machine, inbox, and decisions."""

    def __init__(
        self,
        cfg: AgentConfig,
        network: Network,
        policy: Policy,
        *,
        policy_cfg: PolicyConfig | None = None,
    ) -> None:
        self.cfg = cfg
        self.network = network
        self.policy = policy
        self.policy_cfg = policy_cfg if policy_cfg is not None else PolicyConfig()

        self.state: str = "ALL_RED_AFTER_EW"
        self.state_remaining: int = 0
        self._elapsed_in_state: int = 0
        self._initialized: bool = False
        self._pending_decision: Decision | None = None

        self._current_tick: int = 0
        self._last_obs: Observation | None = None
        self._views: dict[str, NeighbourView] = {}

        self._valid_intersections = frozenset(network.intersections)
        self._neighbours = frozenset(network.neighbours(cfg.intersection_id))
        self._approaches_by_inter: dict[str, frozenset[str]] = {
            inter: frozenset(
                ap.id for ap in network.approaches if ap.intersection == inter
            )
            for inter in network.intersections
        }

        # Rate-limited once-per-sender / once-per-(sender, approach) log guards.
        self._logged_non_neighbour: set[str] = set()
        self._logged_future_tick: set[str] = set()
        self._logged_bad_state: set[str] = set()
        self._logged_unknown_approach: set[tuple[str, str]] = set()

    def observe(self, queues: dict[str, int], tick: int) -> Observation:
        self._current_tick = tick
        obs = Observation(
            tick=tick,
            queues=dict(queues),
            state=self.state,
            state_remaining=self.state_remaining,
        )
        self._last_obs = obs
        return obs

    def receive(self, msg: Message) -> None:
        # Check 1-3 (also enforced if Message was constructed directly without from_json)
        for fname in ("tick", "sender", "recipient", "queues", "state", "state_remaining"):
            if getattr(msg, fname, None) is None:
                raise MessageError(f"Missing required message field: '{fname}'")
        if not _is_int(msg.tick) or msg.tick < 0:
            raise MessageError(f"Invalid message 'tick': {msg.tick!r}")
        if not isinstance(msg.sender, str) or not msg.sender:
            raise MessageError(f"Invalid message 'sender': {msg.sender!r}")
        if not isinstance(msg.recipient, str) or not msg.recipient:
            raise MessageError(f"Invalid message 'recipient': {msg.recipient!r}")
        if not isinstance(msg.queues, dict):
            raise MessageError("Invalid message 'queues': must be a dict")
        if not isinstance(msg.state, str):
            raise MessageError(f"Invalid message 'state': {msg.state!r}")
        if not _is_int(msg.state_remaining) or msg.state_remaining < 0:
            raise MessageError(f"Invalid message 'state_remaining': {msg.state_remaining!r}")

        for ap_id, q_len in msg.queues.items():
            if not isinstance(ap_id, str) or not _is_int(q_len):
                raise MessageError(f"Invalid queue entry ({ap_id!r}: {q_len!r})")
            if q_len < 0:
                raise MessageError(f"Negative queue length for {ap_id!r}: {q_len}")

        # Check 4: sender not in network -> fatal MessageError
        if msg.sender not in self._valid_intersections:
            raise MessageError(f"Unknown sender intersection: {msg.sender!r}")

        # Check 5: sender not a neighbour -> drop, log once per sender
        if msg.sender not in self._neighbours:
            if msg.sender not in self._logged_non_neighbour:
                _logger.warning(
                    "Agent %s dropped message from non-neighbour %s",
                    self.cfg.intersection_id,
                    msg.sender,
                )
                self._logged_non_neighbour.add(msg.sender)
            return

        # Check 6: future tick -> drop, log once per sender (before check 7)
        if msg.tick > self._current_tick:
            if msg.sender not in self._logged_future_tick:
                _logger.warning(
                    "Agent %s dropped future-tick message (%d > %d) from %s",
                    self.cfg.intersection_id,
                    msg.tick,
                    self._current_tick,
                    msg.sender,
                )
                self._logged_future_tick.add(msg.sender)
            return

        # Check 7: duplicate / not newer than stored view -> drop, debug log
        prev = self._views.get(msg.sender)
        if prev is not None and msg.tick <= prev.tick:
            _logger.debug(
                "Agent %s dropped non-newer message (tick %d <= %d) from %s",
                self.cfg.intersection_id,
                msg.tick,
                prev.tick,
                msg.sender,
            )
            return

        # Check 8: unknown approach id in queues -> ignore key, log once per (sender, approach)
        sender_approaches = self._approaches_by_inter[msg.sender]
        filtered_queues: dict[str, int] = {}
        for ap_id, q_len in msg.queues.items():
            if ap_id not in sender_approaches:
                key = (msg.sender, ap_id)
                if key not in self._logged_unknown_approach:
                    _logger.warning(
                        "Agent %s ignored unknown approach %s in message from %s",
                        self.cfg.intersection_id,
                        ap_id,
                        msg.sender,
                    )
                    self._logged_unknown_approach.add(key)
                continue
            filtered_queues[ap_id] = q_len

        # Check 9: invalid signal state -> drop, log once per sender
        if msg.state not in VALID_SIGNAL_STATES:
            if msg.sender not in self._logged_bad_state:
                _logger.warning(
                    "Agent %s dropped message with invalid state %r from %s",
                    self.cfg.intersection_id,
                    msg.state,
                    msg.sender,
                )
                self._logged_bad_state.add(msg.sender)
            return

        self._views[msg.sender] = NeighbourView(
            queues=filtered_queues,
            tick=msg.tick,
            state=msg.state,
        )

    def _fresh_views(self, tick: int) -> dict[str, NeighbourView]:
        fresh: dict[str, NeighbourView] = {}
        for nbr in sorted(self._neighbours):
            view = self._views.get(nbr)
            if view is not None and (tick - view.tick) <= self.cfg.stale_after_ticks:
                fresh[nbr] = view
        return fresh

    def stale_neighbours(self, tick: int) -> tuple[str, ...]:
        stale: list[str] = []
        for nbr in sorted(self._neighbours):
            view = self._views.get(nbr)
            if view is None or (tick - view.tick) > self.cfg.stale_after_ticks:
                stale.append(nbr)
        return tuple(stale)

    def decide(self, obs: Observation) -> Decision:
        fresh = self._fresh_views(obs.tick)
        return self.policy.choose(obs, fresh, self.network, self.policy_cfg)

    def apply(self, decision: Decision) -> None:
        if decision.at_tick < 0:
            self.state = f"GREEN_{decision.phase}"
            self.state_remaining = decision.green_ticks - 1
            self._elapsed_in_state = 0
            self._initialized = True
            self._pending_decision = None
        else:
            self._pending_decision = decision

    def step_decide(self, obs: Observation) -> None:
        """Execute step 3 of Simulator.step(t) for this agent."""
        self._current_tick = obs.tick

        if not self._initialized and obs.tick == 0:
            init_obs = Observation(
                tick=0,
                queues=dict(obs.queues),
                state="ALL_RED_AFTER_EW",
                state_remaining=0,
            )
            chosen = self.decide(init_obs)
            # Tick 0 always starts in GREEN_NS as if decided at tick -1.
            self.apply(
                Decision(phase="NS", green_ticks=chosen.green_ticks, at_tick=-1)
            )
            self._last_obs = Observation(
                tick=0,
                queues=dict(obs.queues),
                state=self.state,
                state_remaining=self.state_remaining,
            )
            return

        if self._pending_decision is not None and obs.tick == self._pending_decision.at_tick + 1:
            dec = self._pending_decision
            self._pending_decision = None
            self.state = f"GREEN_{dec.phase}"
            self.state_remaining = dec.green_ticks - 1
            self._elapsed_in_state = 0
        elif self.state_remaining > 0:
            self.state_remaining -= 1
            self._elapsed_in_state += 1
        elif self.state == "GREEN_NS":
            self.state = "ALL_RED_AFTER_NS"
            self.state_remaining = self.cfg.clearance_s - 1
            self._elapsed_in_state = 0
        elif self.state == "GREEN_EW":
            self.state = "ALL_RED_AFTER_EW"
            self.state_remaining = self.cfg.clearance_s - 1
            self._elapsed_in_state = 0

        if self.state.startswith("ALL_RED_") and self.state_remaining == 0:
            dec_obs = Observation(
                tick=obs.tick,
                queues=dict(obs.queues),
                state=self.state,
                state_remaining=self.state_remaining,
            )
            dec = self.decide(dec_obs)
            self.apply(dec)

        self._last_obs = Observation(
            tick=obs.tick,
            queues=dict(obs.queues),
            state=self.state,
            state_remaining=self.state_remaining,
        )

    def served_approaches(self) -> tuple[str, ...]:
        if self.state == "GREEN_NS" and self._elapsed_in_state >= self.cfg.lost_time_s:
            return self.network.approaches_of(self.cfg.intersection_id, "NS")
        if self.state == "GREEN_EW" and self._elapsed_in_state >= self.cfg.lost_time_s:
            return self.network.approaches_of(self.cfg.intersection_id, "EW")
        return ()

    def outbox(self, tick: int) -> tuple[Message, ...]:
        queues = dict(self._last_obs.queues) if self._last_obs is not None else {}
        return tuple(
            Message(
                tick=tick,
                sender=self.cfg.intersection_id,
                recipient=nbr,
                queues=dict(queues),
                state=self.state,
                state_remaining=self.state_remaining,
            )
            for nbr in sorted(self._neighbours)
        )

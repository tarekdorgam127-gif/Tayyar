"""Deterministic tick-delayed message bus."""

from __future__ import annotations

from collections import defaultdict

from tayyar.messages import Message


class MessageBus:
    """Delivers inter-agent messages after a fixed tick delay in sorted recipient order."""

    def __init__(self, delay_ticks: int = 1) -> None:
        if delay_ticks < 1:
            raise ValueError(f"delay_ticks must be >= 1, got {delay_ticks}")
        self.delay_ticks = delay_ticks
        self._pending: dict[int, dict[str, list[Message]]] = defaultdict(
            lambda: defaultdict(list)
        )

    def send(self, msg: Message) -> None:
        deliver_at = msg.tick + self.delay_ticks
        self._pending[deliver_at][msg.recipient].append(msg)

    def deliver(self, tick: int) -> dict[str, tuple[Message, ...]]:
        due = self._pending.pop(tick, None)
        if not due:
            return {}
        return {recipient: tuple(due[recipient]) for recipient in sorted(due.keys())}

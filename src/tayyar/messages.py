"""Inter-agent message dataclass, JSON serialization, and validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

VALID_SIGNAL_STATES = frozenset(
    {"GREEN_NS", "ALL_RED_AFTER_NS", "GREEN_EW", "ALL_RED_AFTER_EW"}
)
_REQUIRED_FIELDS = ("tick", "sender", "recipient", "queues", "state", "state_remaining")


class MessageError(Exception):
    """Raised on fatal malformed message errors (checks 1-4 of §9)."""


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


@dataclass(frozen=True)
class Message:
    tick: int
    sender: str
    recipient: str
    queues: dict[str, int]
    state: str
    state_remaining: int

    def to_json(self) -> dict[str, Any]:
        return {
            "tick": self.tick,
            "sender": self.sender,
            "recipient": self.recipient,
            "queues": dict(self.queues),
            "state": self.state,
            "state_remaining": self.state_remaining,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Message:
        if not isinstance(data, dict):
            raise MessageError("Message payload must be a dict")
        # Check 1: missing required field
        for field_name in _REQUIRED_FIELDS:
            if field_name not in data or data[field_name] is None:
                raise MessageError(f"Missing required message field: '{field_name}'")

        tick = data["tick"]
        sender = data["sender"]
        recipient = data["recipient"]
        queues = data["queues"]
        state = data["state"]
        state_remaining = data["state_remaining"]

        # Check 2: wrong field/value types
        if not _is_int(tick) or tick < 0:
            raise MessageError(f"Invalid message 'tick': {tick!r}")
        if not isinstance(sender, str) or not sender:
            raise MessageError(f"Invalid message 'sender': {sender!r}")
        if not isinstance(recipient, str) or not recipient:
            raise MessageError(f"Invalid message 'recipient': {recipient!r}")
        if not isinstance(queues, dict):
            raise MessageError("Invalid message 'queues': must be a dict")
        if not isinstance(state, str):
            raise MessageError(f"Invalid message 'state': {state!r}")
        if not _is_int(state_remaining) or state_remaining < 0:
            raise MessageError(f"Invalid message 'state_remaining': {state_remaining!r}")

        validated_queues: dict[str, int] = {}
        for ap_id, q_len in queues.items():
            if not isinstance(ap_id, str):
                raise MessageError(f"Invalid approach key in 'queues': {ap_id!r}")
            if not _is_int(q_len):
                raise MessageError(f"Non-integer queue length for {ap_id!r}: {q_len!r}")
            # Check 3: negative queue length
            if q_len < 0:
                raise MessageError(f"Negative queue length for {ap_id!r}: {q_len}")
            validated_queues[ap_id] = q_len

        return cls(
            tick=tick,
            sender=sender,
            recipient=recipient,
            queues=validated_queues,
            state=state,
            state_remaining=state_remaining,
        )

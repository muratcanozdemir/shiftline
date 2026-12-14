"""Domain types and the JSON wire format."""

import json
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum, StrEnum


class Actor(StrEnum):
    USER = "user"
    RESTAURANT = "restaurant"
    COURIER = "courier"


class Kind(StrEnum):
    """What an actor did. Events at one instant are tried in the order listed here."""

    GO_ONLINE = "go_online"
    END_BREAK = "end_break"
    PLACE = "place"
    ACCEPT = "accept"
    DENY = "deny"
    TAKE_ORDER = "take_order"
    ARRIVE_RESTAURANT = "arrive_restaurant"
    PICK_UP = "pick_up"
    ARRIVE_DOOR = "arrive_door"
    DELIVER = "deliver"
    CANCEL = "cancel"
    SEND_BACK = "send_back"
    REFUND = "refund"
    REFUSE_REFUND = "refuse_refund"
    TAKE_BREAK = "take_break"
    GO_OFFLINE = "go_offline"


ACTOR_OF: dict[Kind, Actor] = {
    Kind.PLACE: Actor.USER,
    Kind.CANCEL: Actor.USER,
    Kind.SEND_BACK: Actor.USER,
    Kind.ACCEPT: Actor.RESTAURANT,
    Kind.DENY: Actor.RESTAURANT,
    Kind.REFUND: Actor.RESTAURANT,
    Kind.REFUSE_REFUND: Actor.RESTAURANT,
    Kind.GO_ONLINE: Actor.COURIER,
    Kind.GO_OFFLINE: Actor.COURIER,
    Kind.TAKE_BREAK: Actor.COURIER,
    Kind.END_BREAK: Actor.COURIER,
    Kind.TAKE_ORDER: Actor.COURIER,
    Kind.ARRIVE_RESTAURANT: Actor.COURIER,
    Kind.PICK_UP: Actor.COURIER,
    Kind.ARRIVE_DOOR: Actor.COURIER,
    Kind.DELIVER: Actor.COURIER,
}

SHIFT_KINDS = frozenset({Kind.GO_ONLINE, Kind.GO_OFFLINE, Kind.TAKE_BREAK, Kind.END_BREAK})


class Status(IntEnum):
    """What a courier is doing. With stacked orders, the highest order step wins."""

    OFFLINE = 0
    WAITING = 1
    ON_BREAK = 2
    TO_PICKUP = 3
    AT_RESTAURANT = 4
    DELIVERING = 5
    AT_DOOR = 6


class OrderState(StrEnum):
    PLACED = "placed"
    ACCEPTED = "accepted"
    PICKED_UP = "picked_up"
    DELIVERED = "delivered"
    DENIED = "denied"
    CANCELLED = "cancelled"
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"
    NOT_REFUNDED = "not_refunded"


class Subject(StrEnum):
    COURIER = "courier"
    ORDER = "order"


@dataclass(frozen=True, slots=True)
class Event:
    kind: Kind
    actor_id: str
    at: datetime
    order_id: str | None = None
    restaurant_id: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.at.utcoffset() is None:
            raise ValueError("timestamp needs a UTC offset")
        if self.kind not in SHIFT_KINDS and not self.order_id:
            raise ValueError(f"{self.kind} needs order_id")
        if self.kind is Kind.PLACE and not self.restaurant_id:
            raise ValueError("place needs restaurant_id")


@dataclass(frozen=True, slots=True)
class Segment:
    """Time a courier or order spent in one state. An order's last state has no end."""

    subject: Subject
    subject_id: str
    state: str
    start: datetime
    end: datetime | None


def parse_event(line: str) -> Event:
    """Parse one JSON line. Raises ValueError for anything malformed."""
    raw = json.loads(line)
    if not isinstance(raw, dict):
        raise ValueError("event must be a JSON object")

    def text(name: str) -> str | None:
        value = raw.get(name)
        if value is not None and (not isinstance(value, str) or not value):
            raise ValueError(f"field must be a non-empty string: {name}")
        return value

    def required(name: str) -> str:
        value = text(name)
        if value is None:
            raise ValueError(f"missing field: {name}")
        return value

    return Event(
        kind=Kind(required("event")),
        actor_id=required("actor_id"),
        at=datetime.fromisoformat(required("at")),
        order_id=text("order_id"),
        restaurant_id=text("restaurant_id"),
        reason=text("reason"),
    )


def dump_event(event: Event) -> str:
    fields = {
        "event": event.kind.value,
        "actor_id": event.actor_id,
        "order_id": event.order_id,
        "restaurant_id": event.restaurant_id,
        "reason": event.reason,
        "at": event.at.isoformat(),
    }
    return json.dumps({name: value for name, value in fields.items() if value is not None})


def dump_segment(segment: Segment) -> str:
    return json.dumps(
        {
            "subject": segment.subject.value,
            "id": segment.subject_id,
            "state": segment.state,
            "start": segment.start.isoformat(),
            "end": None if segment.end is None else segment.end.isoformat(),
        }
    )

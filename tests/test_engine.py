from datetime import UTC, datetime, timedelta

import pytest

from shiftline.engine import Engine, Problem
from shiftline.model import (
    Event,
    Kind,
    OrderState,
    Segment,
    Subject,
    dump_event,
    parse_event,
)

T0 = datetime(2030, 1, 1, tzinfo=UTC)


def event(kind: Kind, minute: int, actor: str | None = None, order: str = "o1") -> Event:
    if actor is None:
        if kind in (Kind.PLACE, Kind.CANCEL, Kind.SEND_BACK):
            actor = "user"
        elif kind in (Kind.ACCEPT, Kind.DENY, Kind.REFUND, Kind.REFUSE_REFUND):
            actor = "restaurant"
        else:
            actor = "courier"
    restaurant = "restaurant" if kind is Kind.PLACE else None
    return Event(kind, actor, T0 + timedelta(minutes=minute), order, restaurant)


def run(*events: Event) -> tuple[Engine, list[Segment]]:
    engine = Engine()
    segments = [s for e in events for s in engine.add(e)]
    segments += engine.flush()
    return engine, segments


def problems(engine: Engine) -> list[Problem]:
    return [r.problem for r in engine.rejections]


DELIVERY = [
    event(Kind.GO_ONLINE, 0),
    event(Kind.PLACE, 1),
    event(Kind.ACCEPT, 2),
    event(Kind.TAKE_ORDER, 3),
    event(Kind.ARRIVE_RESTAURANT, 4),
    event(Kind.PICK_UP, 5),
    event(Kind.ARRIVE_DOOR, 6),
    event(Kind.DELIVER, 7),
]


def states(segments: list[Segment], subject: Subject) -> list[str]:
    return [s.state for s in segments if s.subject is subject]


def test_a_delivery_walks_both_machines() -> None:
    engine, segments = run(*DELIVERY, event(Kind.GO_OFFLINE, 8))
    assert states(segments, Subject.ORDER) == ["placed", "accepted", "picked_up", "delivered"]
    assert states(segments, Subject.COURIER) == [
        "waiting",
        "to_pickup",
        "at_restaurant",
        "delivering",
        "at_door",
        "waiting",
    ]
    assert problems(engine) == []


@pytest.mark.parametrize(
    ("decision", "state"),
    [(Kind.REFUND, OrderState.REFUNDED), (Kind.REFUSE_REFUND, OrderState.NOT_REFUNDED)],
)
def test_restaurant_decides_on_a_sent_back_order(decision: Kind, state: OrderState) -> None:
    engine, _ = run(*DELIVERY, event(Kind.SEND_BACK, 8), event(decision, 9))
    assert engine.orders["o1"].state is state


def test_restaurant_can_deny() -> None:
    engine, _ = run(event(Kind.PLACE, 0), event(Kind.DENY, 1), event(Kind.ACCEPT, 2))
    assert engine.orders["o1"].state is OrderState.DENIED
    assert problems(engine) == [Problem.ILLEGAL_TRANSITION]


def test_cancel_before_acceptance_needs_no_refund_decision() -> None:
    engine, _ = run(event(Kind.PLACE, 0), event(Kind.CANCEL, 1), event(Kind.REFUND, 2))
    assert engine.orders["o1"].state is OrderState.CANCELLED
    assert problems(engine) == [Problem.ILLEGAL_TRANSITION]


def test_late_cancel_releases_the_courier() -> None:
    engine, segments = run(
        *DELIVERY[:4],
        event(Kind.CANCEL, 4),
        event(Kind.ARRIVE_RESTAURANT, 5),
        event(Kind.REFUND, 6),
        event(Kind.GO_OFFLINE, 7),
    )
    assert states(segments, Subject.COURIER) == ["waiting", "to_pickup", "waiting"]
    assert engine.orders["o1"].state is OrderState.REFUNDED
    assert problems(engine) == [Problem.ILLEGAL_TRANSITION]


def test_cannot_cancel_after_pickup() -> None:
    engine, _ = run(*DELIVERY[:6], event(Kind.CANCEL, 6))
    assert engine.orders["o1"].state is OrderState.PICKED_UP
    assert problems(engine)[0] is Problem.ILLEGAL_TRANSITION


def test_only_the_orders_own_restaurant_may_accept() -> None:
    engine, _ = run(event(Kind.PLACE, 0), event(Kind.ACCEPT, 1, actor="other"))
    assert problems(engine) == [Problem.WRONG_ACTOR, Problem.UNFINISHED]


def test_courier_cannot_take_a_break_while_holding_an_order() -> None:
    engine, _ = run(*DELIVERY[:4], event(Kind.TAKE_BREAK, 4))
    assert problems(engine)[0] is Problem.ILLEGAL_TRANSITION


def test_stacked_orders_show_the_furthest_step() -> None:
    second = [event(k, m, order="o2") for k, m in ((Kind.PLACE, 1), (Kind.ACCEPT, 2))]
    events = [*DELIVERY[:6], *second, event(Kind.TAKE_ORDER, 6, order="o2")]
    _, segments = run(*sorted(events, key=lambda e: e.at))
    assert states(segments, Subject.COURIER)[-1] == "delivering"


def test_repeat_of_an_applied_event_is_a_duplicate_not_late() -> None:
    engine, _ = run(event(Kind.PLACE, 0), event(Kind.DENY, 10), event(Kind.PLACE, 0))
    assert problems(engine) == [Problem.DUPLICATE]


def test_event_older_than_the_watermark_is_late() -> None:
    engine, _ = run(event(Kind.GO_ONLINE, 10), event(Kind.PLACE, 5))
    assert problems(engine)[0] is Problem.LATE


def test_wire_format_round_trips() -> None:
    original = Event(Kind.PLACE, "u", T0, "o", "r", "hungry")
    assert parse_event(dump_event(original)) == original


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        "[]",
        "{}",
        '{"event":"fly","actor_id":"a","at":"2030-01-01T00:00:00+00:00"}',
        '{"event":"go_online","actor_id":"a","at":"2030-01-01T00:00:00"}',
        '{"event":"accept","actor_id":"a","at":"2030-01-01T00:00:00+00:00"}',
        '{"event":"place","actor_id":"a","order_id":"o","at":"2030-01-01T00:00:00+00:00"}',
    ],
)
def test_bad_input_raises_value_error(line: str) -> None:
    with pytest.raises(ValueError):
        parse_event(line)


@pytest.mark.parametrize("couriers", [("a", "b"), ("b", "a")])
def test_events_at_one_instant_do_not_depend_on_arrival_order(couriers: tuple[str, str]) -> None:
    """Two couriers take one order at once: the winner is not whoever arrived first."""
    engine, _ = run(
        *(event(Kind.GO_ONLINE, 0, actor=c) for c in couriers),
        event(Kind.PLACE, 1),
        event(Kind.ACCEPT, 2),
        *(event(Kind.TAKE_ORDER, 3, actor=c) for c in couriers),
    )
    assert engine.orders["o1"].courier_id == "a"


def test_after_settling_an_event_at_an_applied_time_is_late() -> None:
    engine = Engine()
    list(engine.add(event(Kind.PLACE, 1)))
    list(engine.settle())
    # Within the allowed lateness, but that instant has already been applied.
    assert list(engine.add(event(Kind.ACCEPT, 1))) == []
    assert problems(engine) == [Problem.LATE]

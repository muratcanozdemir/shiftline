"""Seeded, entirely made-up orders and courier shifts."""

import random
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

from shiftline.model import Event, Kind

EPOCH = datetime(2030, 1, 7, 10, 0, tzinfo=UTC)


def _shift(number: int, couriers: int, restaurants: int, rng: random.Random) -> Iterator[Event]:
    courier = f"courier-{number:03}"
    now = EPOCH + timedelta(seconds=rng.randint(0, 3600))

    def event(
        kind: Kind,
        actor: str,
        order: str | None = None,
        restaurant: str | None = None,
        reason: str | None = None,
    ) -> Event:
        nonlocal now
        now += timedelta(seconds=rng.randint(30, 420))
        return Event(kind, actor, now, order, restaurant, reason)

    yield event(Kind.GO_ONLINE, courier)
    for index in range(rng.randint(4, 10)):
        order = f"{courier}-order-{index}"
        user = f"user-{rng.randrange(couriers * 4):03}"
        restaurant = f"restaurant-{rng.randrange(restaurants):03}"
        yield event(Kind.PLACE, user, order, restaurant)
        fate = rng.random()
        if fate < 0.08:
            yield event(Kind.DENY, restaurant, order, reason="kitchen closed")
            continue
        if fate < 0.14:
            yield event(Kind.CANCEL, user, order, reason="changed my mind")
            continue
        yield event(Kind.ACCEPT, restaurant, order)
        yield event(Kind.TAKE_ORDER, courier, order)
        refund = Kind.REFUND if rng.random() < 0.6 else Kind.REFUSE_REFUND
        if fate < 0.22:
            yield event(Kind.CANCEL, user, order, reason="taking too long")
            yield event(refund, restaurant, order)
            continue
        for kind in (Kind.ARRIVE_RESTAURANT, Kind.PICK_UP, Kind.ARRIVE_DOOR, Kind.DELIVER):
            yield event(kind, courier, order)
        if fate < 0.34:
            yield event(Kind.SEND_BACK, user, order, reason="wrong items")
            yield event(refund, restaurant, order)
        if rng.random() < 0.15:
            yield event(Kind.TAKE_BREAK, courier)
            yield event(Kind.END_BREAK, courier)
    yield event(Kind.GO_OFFLINE, courier)


def events(
    couriers: int,
    seed: int,
    max_delay: timedelta = timedelta(seconds=90),
    restaurants: int | None = None,
) -> list[Event]:
    """Events in arrival order: each one is delayed by up to max_delay."""
    rng = random.Random(seed)
    restaurants = restaurants or couriers // 2 + 2
    arrivals: list[tuple[datetime, int, Event]] = []
    for number in range(couriers):
        for event in _shift(number, couriers, restaurants, rng):
            delay = timedelta(seconds=rng.uniform(0, max_delay.total_seconds()))
            arrivals.append((event.at + delay, len(arrivals), event))
    return [event for _, _, event in sorted(arrivals)]

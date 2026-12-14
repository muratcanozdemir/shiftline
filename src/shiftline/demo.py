"""Data for the web demo: synthetic events replayed through the real engine.

The page needs the tables too, because what an operator enters changes how later events
are judged. They are exported from here, so there is one list of legal moves. Run as
`python -m shiftline.demo > site/data.js`.
"""

import json
from dataclasses import replace
from datetime import timedelta
from itertools import groupby
from typing import Any

from shiftline import synthetic
from shiftline.engine import Engine
from shiftline.machines import LEG, ORDER, SHIFT
from shiftline.model import ACTOR_OF, Event, Kind, OrderState, Status

COURIERS = 100
RESTAURANTS = 40


def _restaurants(first: int, last: int) -> list[str]:
    return [f"restaurant-{n:03}" for n in range(first, last + 1)]


# Who may act for callers, by restaurant. Orders of a restaurant missing here are view only.
OPERATORS = {
    "operator-1": _restaurants(0, 11),
    "operator-2": _restaurants(12, 21),
    "operator-3": _restaurants(22, 31),
}


def _stream(couriers: int, restaurants: int, seed: int) -> list[Event]:
    """Synthetic events in time order, plus the mistakes a call center gets asked about."""
    events = sorted(synthetic.events(couriers, seed, restaurants=restaurants), key=lambda e: e.at)
    numbers = {
        e.order_id: n for n, e in enumerate((e for e in events if e.kind is Kind.PLACE), 1001)
    }
    events = [
        replace(e, order_id=f"ORD-{numbers[e.order_id]}") if e.order_id else e for e in events
    ]

    second = timedelta(seconds=1)
    placed = {e.order_id: e for e in events if e.kind is Kind.PLACE}
    picked = [e for e in events if e.kind is Kind.PICK_UP]
    accepted = [e for e in events if e.kind is Kind.ACCEPT]
    extra: list[Event] = []
    for e in picked[2::25]:
        user = placed[e.order_id].actor_id
        extra.append(
            replace(e, kind=Kind.CANCEL, actor_id=user, at=e.at + second, reason="taking too long")
        )
    for e in accepted[3::40]:
        extra.append(replace(e, at=e.at + second, actor_id="restaurant-999"))
    extra += [replace(e) for e in picked[4::30]]
    # Leave a few refund decisions open, so that there is work waiting for somebody.
    decisions = [e for e in events if e.kind in (Kind.REFUND, Kind.REFUSE_REFUND)]
    undecided = set(decisions[1::5])
    return sorted([e for e in events if e not in undecided] + extra, key=lambda e: e.at)


def replay(
    couriers: int = COURIERS, restaurants: int = RESTAURANTS, seed: int = 11
) -> dict[str, Any]:
    engine = Engine(timedelta(0))
    records: list[dict[str, Any]] = []
    for at, group in groupby(_stream(couriers, restaurants, seed), key=lambda e: e.at):
        batch = list(group)
        states = {i: o.state.value for i, o in engine.orders.items()}
        seen = len(engine.rejections)
        for event in batch:
            list(engine.add(event))
        list(engine.settle())
        refused = [(r.subject_id, r.kind, r.problem.value) for r in engine.rejections[seen:]]
        for event in batch:
            key = (event.order_id or event.actor_id, event.kind)
            problem = next((p for subject, kind, p in refused if (subject, kind) == key), None)
            if problem:
                refused.remove((*key, problem))
            order = engine.orders.get(event.order_id) if event.order_id else None
            records.append(
                {
                    "at": at.isoformat(),
                    "kind": event.kind.value,
                    "by": ACTOR_OF[event.kind].value,
                    "actor": event.actor_id,
                    "order": event.order_id,
                    "restaurant": order.restaurant_id if order else None,
                    "user": order.user_id if order else None,
                    "courier": order.courier_id if order else None,
                    "reason": event.reason,
                    "problem": problem,
                    "before": states.get(event.order_id) if event.order_id else None,
                    "after": order.state.value if order else None,
                }
            )

    moves = [
        {"from": before.value, "kind": kind.value, "by": ACTOR_OF[kind].value, "to": after.value}
        for (before, kind), after in ORDER.items()
    ]

    def name(status: Status | None) -> str | None:
        return None if status is None else status.name.lower()

    steps = [
        {"from": name(leg), "kind": kind.value, "to": name(to)} for (leg, kind), to in LEG.items()
    ]
    shift = [
        {"from": name(before), "kind": kind.value, "to": name(after)}
        for (before, kind), after in SHIFT.items()
    ]
    return {
        "states": [state.value for state in OrderState],
        "operators": OPERATORS,
        "moves": moves,
        "courierSteps": steps,
        "shift": shift,
        "statuses": [name(status) for status in Status],
        "events": records,
    }


def main() -> None:
    print(f"window.SHIFTLINE = {json.dumps(replay(), separators=(',', ':'))};")


if __name__ == "__main__":
    main()

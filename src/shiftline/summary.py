"""Totals per courier, restaurant and user."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import timedelta

from shiftline.engine import Order
from shiftline.model import Kind, OrderState, Segment, Status, Subject

BUSY = frozenset({Status.TO_PICKUP, Status.AT_RESTAURANT, Status.DELIVERING, Status.AT_DOOR})


def totals(segments: Iterable[Segment]) -> dict[str, dict[Status, timedelta]]:
    result: defaultdict[str, defaultdict[Status, timedelta]] = defaultdict(
        lambda: defaultdict(timedelta)
    )
    for s in segments:
        if s.subject is Subject.COURIER and s.end is not None:
            result[s.subject_id][Status[s.state.upper()]] += s.end - s.start
    return {courier: dict(by_status) for courier, by_status in result.items()}


def utilisation(by_status: dict[Status, timedelta]) -> float:
    """Share of online time, breaks excluded, spent on an order."""
    available = sum(
        (d for s, d in by_status.items() if s in BUSY or s is Status.WAITING), timedelta()
    )
    busy = sum((d for s, d in by_status.items() if s in BUSY), timedelta())
    return busy / available if available else 0.0


def restaurant_counts(orders: Iterable[Order]) -> dict[str, Counter[str]]:
    result: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for order in orders:
        result[order.restaurant_id].update(
            orders=1,
            accepted=int(Kind.ACCEPT in order.history),
            denied=int(Kind.DENY in order.history),
            refunded=int(order.state is OrderState.REFUNDED),
            refund_refused=int(order.state is OrderState.NOT_REFUNDED),
        )
    return dict(result)


def user_counts(orders: Iterable[Order]) -> dict[str, Counter[str]]:
    result: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for order in orders:
        result[order.user_id].update(
            orders=1,
            cancelled=int(Kind.CANCEL in order.history),
            sent_back=int(Kind.SEND_BACK in order.history),
        )
    return dict(result)

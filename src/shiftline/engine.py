"""Runs the state machines over a stream that is late, out of order and repeated.

Events are held until the watermark (newest timestamp seen, minus the allowed lateness)
passes them, then applied in time order. The watermark is shared by all actors, because
one order is moved by three of them. Events at one instant are applied for as long as any
of them is legal, so their arrival order does not matter.
"""

import heapq
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from itertools import count

from shiftline.machines import LEG, ORDER, SHIFT, UNFINISHED
from shiftline.model import (
    ACTOR_OF,
    SHIFT_KINDS,
    Actor,
    Event,
    Kind,
    OrderState,
    Segment,
    Status,
    Subject,
)

_RANK = {kind: rank for rank, kind in enumerate(Kind)}


class Problem(StrEnum):
    LATE = "late"
    DUPLICATE = "duplicate"
    ILLEGAL_TRANSITION = "illegal_transition"
    WRONG_ACTOR = "wrong_actor"
    UNFINISHED = "unfinished"


@dataclass(frozen=True, slots=True)
class Rejection:
    problem: Problem
    subject_id: str
    at: datetime
    kind: Kind | None = None


@dataclass(slots=True)
class Order:
    user_id: str
    restaurant_id: str
    state: OrderState
    since: datetime
    courier_id: str | None = None
    history: set[Kind] = field(default_factory=set)


@dataclass(slots=True)
class _Courier:
    since: datetime
    shift: Status = Status.OFFLINE
    legs: dict[str, Status] = field(default_factory=dict)
    shown: Status = Status.OFFLINE

    @property
    def status(self) -> Status:
        return max(self.legs.values(), default=self.shift)


def _sort_key(event: Event) -> tuple[int, str, str, str, str]:
    return (
        _RANK[event.kind],
        event.order_id or "",
        event.actor_id,
        event.restaurant_id or "",
        event.reason or "",
    )


class Engine:
    def __init__(self, allowed_lateness: timedelta = timedelta(minutes=2)) -> None:
        if allowed_lateness < timedelta(0):
            raise ValueError("allowed_lateness cannot be negative")
        self._lateness = allowed_lateness
        self._pending: list[tuple[datetime, int, Event]] = []
        self._seen: set[Event] = set()
        self._number = count()
        self._newest: datetime | None = None
        self._applied_up_to: datetime | None = None
        self._couriers: dict[str, _Courier] = {}
        self.orders: dict[str, Order] = {}
        self.rejections: list[Rejection] = []

    def add(self, event: Event) -> Iterator[Segment]:
        """Accept one event and return the segments that it made final."""
        # Checked first, so a repeat of an applied event is not counted as late.
        if event in self._seen:
            self._reject(Problem.DUPLICATE, event)
            return iter(())
        too_old = self._newest is not None and event.at < self._newest - self._lateness
        passed = self._applied_up_to is not None and event.at <= self._applied_up_to
        if too_old or passed:
            self._reject(Problem.LATE, event)
            return iter(())
        self._seen.add(event)
        heapq.heappush(self._pending, (event.at, next(self._number), event))
        self._newest = event.at if self._newest is None else max(self._newest, event.at)
        # Strictly before the watermark: an event exactly on it may still arrive.
        return iter(list(self._drain(before=self._newest - self._lateness)))

    def settle(self) -> Iterator[Segment]:
        """Apply everything pending now, without waiting for the watermark."""
        yield from self._drain(before=None)

    def flush(self) -> Iterator[Segment]:
        """Apply everything still pending. Call once, when the input ends."""
        yield from self.settle()
        last = self._applied_up_to
        if last is None:
            return
        for courier_id, courier in sorted(self._couriers.items()):
            if courier.shown is Status.OFFLINE:
                continue
            self.rejections.append(Rejection(Problem.UNFINISHED, courier_id, courier.since))
            if last > courier.since:
                yield self._courier_segment(courier_id, courier, last)
        for order_id, order in sorted(self.orders.items()):
            if order.state in UNFINISHED:
                self.rejections.append(Rejection(Problem.UNFINISHED, order_id, order.since))
            yield Segment(Subject.ORDER, order_id, order.state.value, order.since, None)

    def _drain(self, before: datetime | None) -> Iterator[Segment]:
        while self._pending and (before is None or self._pending[0][0] < before):
            now = self._pending[0][0]
            batch: list[Event] = []
            while self._pending and self._pending[0][0] == now:
                batch.append(heapq.heappop(self._pending)[2])
            yield from self._apply_instant(now, sorted(batch, key=_sort_key))
            self._applied_up_to = now

    def _apply_instant(self, now: datetime, batch: list[Event]) -> Iterator[Segment]:
        order_ids = {e.order_id for e in batch if e.order_id}
        before = {i: self.orders[i].state for i in order_ids if i in self.orders}
        progress = True
        while progress:
            progress = False
            for index, event in enumerate(batch):
                if self._try(event, now) is None:
                    del batch[index]
                    progress = True
                    break
        for event in batch:
            self._reject(self._try(event, now) or Problem.ILLEGAL_TRANSITION, event)

        for courier_id, courier in sorted(self._couriers.items()):
            if courier.status is courier.shown:
                continue
            if courier.shown is not Status.OFFLINE:
                yield self._courier_segment(courier_id, courier, now)
            courier.shown, courier.since = courier.status, now

        for order_id in sorted(order_ids):
            order = self.orders.get(order_id)
            if order is None or order_id not in before or order.state is before[order_id]:
                continue
            yield Segment(Subject.ORDER, order_id, before[order_id].value, order.since, now)
            order.since = now

    def _courier_segment(self, courier_id: str, courier: _Courier, end: datetime) -> Segment:
        state = courier.shown.name.lower()
        return Segment(Subject.COURIER, courier_id, state, courier.since, end)

    def _try(self, event: Event, now: datetime) -> Problem | None:
        """Apply the event if it is legal. Otherwise change nothing and say why."""
        if event.kind in SHIFT_KINDS:
            return self._try_shift(event, now)
        assert event.order_id is not None
        order = self.orders.get(event.order_id)
        if event.kind is Kind.PLACE:
            if order is not None:
                return Problem.ILLEGAL_TRANSITION
            assert event.restaurant_id is not None
            self.orders[event.order_id] = Order(
                event.actor_id, event.restaurant_id, OrderState.PLACED, now, history={Kind.PLACE}
            )
            return None
        if order is None:
            return Problem.ILLEGAL_TRANSITION

        actor = ACTOR_OF[event.kind]
        if actor is Actor.COURIER:
            return self._try_courier(event, order)
        owner = order.user_id if actor is Actor.USER else order.restaurant_id
        if event.actor_id != owner:
            return Problem.WRONG_ACTOR
        state = ORDER.get((order.state, event.kind))
        if state is None:
            return Problem.ILLEGAL_TRANSITION
        order.state = state
        order.history.add(event.kind)
        if event.kind is Kind.CANCEL and order.courier_id is not None:
            self._couriers[order.courier_id].legs.pop(event.order_id, None)
        return None

    def _try_shift(self, event: Event, now: datetime) -> Problem | None:
        courier = self._couriers.get(event.actor_id) or _Courier(now)
        shift = SHIFT.get((courier.shift, event.kind))
        if shift is None or courier.legs:
            return Problem.ILLEGAL_TRANSITION
        courier.shift = shift
        self._couriers[event.actor_id] = courier
        return None

    def _try_courier(self, event: Event, order: Order) -> Problem | None:
        assert event.order_id is not None
        if event.kind is Kind.TAKE_ORDER:
            taken = order.courier_id is not None
            if order.state is not OrderState.ACCEPTED or taken:
                return Problem.ILLEGAL_TRANSITION
        elif order.courier_id is None:
            return Problem.ILLEGAL_TRANSITION
        elif order.courier_id != event.actor_id:
            return Problem.WRONG_ACTOR

        courier = self._couriers.get(event.actor_id)
        if courier is None or courier.shift is not Status.WAITING:
            return Problem.ILLEGAL_TRANSITION
        step = (courier.legs.get(event.order_id), event.kind)
        if step not in LEG:
            return Problem.ILLEGAL_TRANSITION
        # Picking up and delivering move the order too, so both tables must allow it.
        if event.kind in (Kind.PICK_UP, Kind.DELIVER):
            state = ORDER.get((order.state, event.kind))
            if state is None:
                return Problem.ILLEGAL_TRANSITION
            order.state = state

        leg = LEG[step]
        if leg is None:
            del courier.legs[event.order_id]
        else:
            courier.legs[event.order_id] = leg
        order.courier_id = event.actor_id
        order.history.add(event.kind)
        return None

    def _reject(self, problem: Problem, event: Event) -> None:
        subject_id = event.order_id or event.actor_id
        self.rejections.append(Rejection(problem, subject_id, event.at, event.kind))


def build(
    events: Iterable[Event], allowed_lateness: timedelta = timedelta(minutes=2)
) -> Iterator[Segment]:
    engine = Engine(allowed_lateness)
    for event in events:
        yield from engine.add(event)
    yield from engine.flush()

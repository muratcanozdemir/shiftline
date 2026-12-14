"""The transition tables. A move that is not listed here is illegal."""

from shiftline.model import Kind, OrderState, Status

# The order, moved by users, restaurants and couriers. PLACE creates it.
ORDER: dict[tuple[OrderState, Kind], OrderState] = {
    (OrderState.PLACED, Kind.ACCEPT): OrderState.ACCEPTED,
    (OrderState.PLACED, Kind.DENY): OrderState.DENIED,
    (OrderState.PLACED, Kind.CANCEL): OrderState.CANCELLED,
    (OrderState.ACCEPTED, Kind.CANCEL): OrderState.REFUND_PENDING,
    (OrderState.ACCEPTED, Kind.PICK_UP): OrderState.PICKED_UP,
    (OrderState.PICKED_UP, Kind.DELIVER): OrderState.DELIVERED,
    (OrderState.DELIVERED, Kind.SEND_BACK): OrderState.REFUND_PENDING,
    (OrderState.REFUND_PENDING, Kind.REFUND): OrderState.REFUNDED,
    (OrderState.REFUND_PENDING, Kind.REFUSE_REFUND): OrderState.NOT_REFUNDED,
}

# The courier's shift. Breaks and going offline also require that no order is held.
SHIFT: dict[tuple[Status, Kind], Status] = {
    (Status.OFFLINE, Kind.GO_ONLINE): Status.WAITING,
    (Status.WAITING, Kind.GO_OFFLINE): Status.OFFLINE,
    (Status.WAITING, Kind.TAKE_BREAK): Status.ON_BREAK,
    (Status.ON_BREAK, Kind.END_BREAK): Status.WAITING,
}

# One courier's progress on one order. None means the courier does not hold it.
LEG: dict[tuple[Status | None, Kind], Status | None] = {
    (None, Kind.TAKE_ORDER): Status.TO_PICKUP,
    (Status.TO_PICKUP, Kind.ARRIVE_RESTAURANT): Status.AT_RESTAURANT,
    (Status.AT_RESTAURANT, Kind.PICK_UP): Status.DELIVERING,
    (Status.DELIVERING, Kind.ARRIVE_DOOR): Status.AT_DOOR,
    (Status.AT_DOOR, Kind.DELIVER): None,
}

# Orders in these states are still waiting for somebody to act.
UNFINISHED = frozenset(
    {OrderState.PLACED, OrderState.ACCEPTED, OrderState.PICKED_UP, OrderState.REFUND_PENDING}
)

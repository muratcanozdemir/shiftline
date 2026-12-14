# shiftline

Users place orders, restaurants cook them and couriers carry them. `shiftline` runs that
stream of events, which arrive late and arrive twice, through state machines, and writes how
long each order and each courier spent in each state.

```console
$ uv run shiftline generate --couriers 3 --seed 7 > events.jsonl
$ uv run shiftline run < events.jsonl > timeline.jsonl
$ uv run shiftline summary < events.jsonl
```

All data is synthetic.

## Demo

`site/` is a call center console: an operator replays the orders, finds one, reads where it
is, what can happen next and which requests were rejected. An operator can also act for a
customer or a restaurant, using only moves the order table allows, and only on orders from
the restaurants assigned to them (`OPERATORS` in `demo.py`). Everything else is view only. This
is a demo of the rule, not access control: it runs in the browser, and the engine has no
operators. Later events are then
judged against the new state. Those entries stay in the browser tab. The data and the tables
come from the Python code, and `.github/workflows/pages.yml` publishes it to GitHub Pages from `main`.

```console
$ uv run python -m shiftline.demo > site/data.js
$ python3 -m http.server -d site
```

## Actors

| Actor | Events |
| --- | --- |
| User | `place`, `cancel`, `send_back` |
| Restaurant | `accept`, `deny`, `refund`, `refuse_refund` |
| Courier | `go_online`, `go_offline`, `take_break`, `end_break`, `take_order`, `arrive_restaurant`, `pick_up`, `arrive_door`, `deliver` |

## Order states

```mermaid
stateDiagram-v2
    [*] --> placed: place
    placed --> accepted: accept
    placed --> denied: deny
    placed --> cancelled: cancel
    accepted --> picked_up: pick_up
    accepted --> refund_pending: cancel
    picked_up --> delivered: deliver
    delivered --> refund_pending: send_back
    refund_pending --> refunded: refund
    refund_pending --> not_refunded: refuse_refund
```

The rules behind it:

- A denial, or a cancellation before acceptance, needs no refund decision.
- A user cannot cancel once the food is picked up, only send it back after delivery.
- Sending food back does not create a return trip for a courier.
- Only the order's own user, restaurant and courier can move it.

## Courier states

A shift goes `offline`, `waiting` and `on_break`. Each order a courier holds has its own
steps: `to_pickup`, `at_restaurant`, `delivering`, `at_door`. With stacked orders the courier
shows the furthest step. Breaks and going offline need empty hands, and a cancelled order is
released at once. The tables are in `src/shiftline/machines.py`.

## Input

One JSON object per line. `at` must carry a UTC offset. Order events need `order_id`, `place`
also needs `restaurant_id`, and `reason` is optional.

```json
{"event": "place", "actor_id": "user-001", "order_id": "order-1",
 "restaurant_id": "restaurant-000", "at": "2030-01-07T10:30:00+00:00"}
```

(Wrapped here for reading; each event is a single line.)

## Design decisions

| Decision | Why | Cost |
| --- | --- | --- |
| Transition tables | Every legal move is listed; anything else is rejected | A missed event blocks the later moves of that order |
| One machine per order, one per courier shift | Stacked orders keep their own progress | A courier's status is derived from several |
| One shared watermark | Three actors move one order, so events need one time order | One fast clock can make other events late |
| Events at one instant apply while any is legal | Arrival order does not matter | Ties follow the order of `Kind` |
| No runtime dependencies | Small image, little to patch | Hand-written validation |

One test sends random events, legal or not, out of order and checks that the result matches
an in-order run.

## Limits

This is a single process that reads standard input. State lives in memory, so a restart
needs a replay, and memory is not bounded for a stream that never ends. A production version
would partition by order or region on a log such as Kafka and checkpoint the machines.

## Development

```console
$ uv sync
$ uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest
$ docker build -t shiftline . && docker run -i --rm shiftline run < events.jsonl
```

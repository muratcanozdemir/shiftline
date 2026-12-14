"""The console applies the tables in JavaScript. It must agree with the Python engine."""

import json
import random
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from shiftline.demo import replay
from shiftline.engine import Engine
from shiftline.model import Actor, Event, Kind

MACHINE = Path(__file__).parent.parent / "site" / "machine.js"
SCRIPT = """
const replay = require(process.argv[1]);
const { data, runs } = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(runs.map((actions) => {
  const world = replay(data, actions, data.events.length);
  return {
    orders: Object.fromEntries([...world.orders].map(([id, o]) => [id, o.state])),
    couriers: world.couriers,
  };
})));
"""


def python_result(data: dict[str, Any], actions: list[dict[str, Any]]) -> dict[str, Any]:
    engine = Engine(timedelta(0))
    orders: dict[str, tuple[str, str]] = {}
    stream: list[Event] = []
    for number, record in enumerate(data["events"], start=1):
        kind = Kind(record["kind"])
        at = datetime.fromisoformat(record["at"])
        if kind is Kind.PLACE:
            orders[record["order"]] = (record["actor"], record["restaurant"])
        stream.append(
            Event(
                kind,
                record["actor"],
                at,
                record["order"],
                record["restaurant"] if kind is Kind.PLACE else None,
                record["reason"],
            )
        )
        for action in actions:
            if action["after"] != number:
                continue
            user, restaurant = orders[action["order"]]
            if restaurant not in data["operators"][action["operator"]]:
                continue  # The console must ignore it, so the engine never hears of it.
            move = next(m for m in data["moves"] if m["kind"] == action["kind"])
            actor = user if Actor(move["by"]) is Actor.USER else restaurant
            later = at + timedelta(microseconds=1)
            stream.append(Event(Kind(action["kind"]), actor, later, action["order"]))
    for event in stream:
        list(engine.add(event))
    list(engine.settle())
    return {
        "orders": {i: o.state.value for i, o in engine.orders.items()},
        "couriers": engine_couriers(engine),
    }


def engine_couriers(engine: Engine) -> dict[str, str]:
    return {i: courier.status.name.lower() for i, courier in engine._couriers.items()}


def random_actions(data: dict[str, Any], rng: random.Random) -> list[dict[str, Any]]:
    events = data["events"]
    placed: list[str] = []
    actions = []
    moves = [m for m in data["moves"] if m["by"] != "courier"]
    for number, record in enumerate(events, start=1):
        if record["kind"] == "place":
            placed.append(record["order"])
        next_is_later = number == len(events) or events[number]["at"] != record["at"]
        if placed and next_is_later and rng.random() < 0.3:
            move = rng.choice(moves)
            order = rng.choice(placed[-6:])
            operator = rng.choice(list(data["operators"]))
            actions.append(
                {"after": number, "order": order, "kind": move["kind"], "operator": operator}
            )
    return actions


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_console_agrees_with_the_engine_after_operator_entries() -> None:
    data = replay(couriers=4)
    runs: list[list[dict[str, Any]]] = [[]]
    runs += [random_actions(data, random.Random(seed)) for seed in range(200)]
    output = subprocess.run(
        ["node", "-e", SCRIPT, str(MACHINE)],
        input=json.dumps({"data": data, "runs": runs}),
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for actions, result in zip(runs, json.loads(output), strict=True):
        assert result == python_result(data, actions), actions

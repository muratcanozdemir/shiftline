from shiftline.demo import replay
from shiftline.machines import ORDER


def test_replay_covers_what_an_operator_needs_to_see() -> None:
    data = replay()
    events = data["events"]
    problems = {e["problem"] for e in events}
    assert problems >= {None, "illegal_transition", "wrong_actor", "duplicate"}
    final = {e["order"]: e["after"] for e in events if e["order"]}
    assert len(final) > 500
    assert "refund_pending" in final.values()
    assert len(data["moves"]) == len(ORDER)


def test_rejected_events_leave_the_order_where_it_was() -> None:
    refused = [
        e for e in replay()["events"] if e["problem"] in ("illegal_transition", "wrong_actor")
    ]
    assert refused
    assert all(e["before"] == e["after"] for e in refused)

"""Random events, legal or not: arrival order must not matter and the tables must hold."""

from datetime import UTC, datetime, timedelta
from itertools import pairwise

from hypothesis import given, settings
from hypothesis import strategies as st

from shiftline import synthetic
from shiftline.engine import Engine, build
from shiftline.machines import ORDER
from shiftline.model import SHIFT_KINDS, Event, Kind, Segment, Subject

T0 = datetime(2030, 1, 1, tzinfo=UTC)
LATENESS = timedelta(seconds=10)

events = st.builds(
    lambda kind, actor, order, second: Event(
        kind, actor, T0 + timedelta(seconds=second), order, "a"
    ),
    st.sampled_from(list(Kind)),
    st.sampled_from(["a", "b"]),
    st.sampled_from(["o1", "o2"]),
    st.integers(0, 40),
)


@settings(max_examples=300)
@given(st.lists(events, max_size=40, unique=True), st.data())
def test_arrival_order_within_lateness_does_not_matter(
    stream: list[Event], data: st.DataObject
) -> None:
    delayed = [
        (e.at + timedelta(seconds=data.draw(st.integers(0, 10))), number, e)
        for number, e in enumerate(stream)
    ]
    shuffled = [e for *_, e in sorted(delayed)]
    in_order = sorted(stream, key=lambda e: e.at)
    assert list(build(shuffled, LATENESS)) == list(build(in_order, LATENESS))


@settings(max_examples=300)
@given(st.lists(events, max_size=60))
def test_segments_are_ordered_and_order_moves_follow_the_table(stream: list[Event]) -> None:
    legal = {(before.value, after.value) for (before, _), after in ORDER.items()}
    by_subject: dict[tuple[Subject, str], list[Segment]] = {}
    for segment in build(sorted(stream, key=lambda e: e.at)):
        by_subject.setdefault((segment.subject, segment.subject_id), []).append(segment)
    for (subject, _), segments in by_subject.items():
        for first, second in pairwise(segments):
            assert first.end is not None
            assert first.start < first.end <= second.start
            if subject is Subject.ORDER:
                # Several moves can happen at one instant, so follow the table transitively.
                reachable = {first.state}
                for _ in ORDER:
                    reachable |= {after for before, after in legal if before in reachable}
                assert second.state in reachable - {first.state}


strangers = st.builds(
    lambda kind, order, second: Event(kind, "x", T0 + timedelta(seconds=second), order, "x"),
    st.sampled_from([k for k in Kind if k is not Kind.PLACE and k not in SHIFT_KINDS]),
    st.sampled_from(["o1", "o2"]),
    st.integers(0, 40),
)


@settings(max_examples=300)
@given(st.lists(events, max_size=60), st.lists(strangers, min_size=1, max_size=20))
def test_a_stranger_cannot_move_an_order(stream: list[Event], extra: list[Event]) -> None:
    # Nothing after the stream's last event, which would move where flush ends.
    last = max((e.at for e in stream), default=T0 - timedelta(seconds=1))
    mixed = stream + [e for e in extra if e.at <= last]
    assert list(build(sorted(mixed, key=lambda e: e.at))) == list(
        build(sorted(stream, key=lambda e: e.at))
    )


def test_generated_data_is_entirely_legal() -> None:
    for seed in range(50):
        engine = Engine()
        for event in synthetic.events(4, seed):
            list(engine.add(event))
        list(engine.flush())
        assert engine.rejections == []

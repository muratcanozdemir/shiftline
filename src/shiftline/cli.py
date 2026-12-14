"""Command line: JSON lines in, JSON lines out."""

import argparse
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from datetime import timedelta
from typing import TextIO

from shiftline import synthetic
from shiftline.engine import Engine
from shiftline.model import Segment, dump_event, dump_segment, parse_event
from shiftline.summary import restaurant_counts, totals, user_counts, utilisation


def _segments(source: TextIO, engine: Engine, invalid: list[int]) -> Iterator[Segment]:
    for number, line in enumerate(source, start=1):
        if not line.strip():
            continue
        try:
            event = parse_event(line)
        except ValueError as error:
            invalid.append(number)
            print(f"line {number}: {error}", file=sys.stderr)
            continue
        yield from engine.add(event)
    yield from engine.flush()


def _lateness(text: str) -> timedelta:
    try:
        value = timedelta(seconds=float(text))
    except (ValueError, OverflowError):
        raise argparse.ArgumentTypeError(f"not a number of seconds: {text}") from None
    if value < timedelta(0):
        raise argparse.ArgumentTypeError("cannot be negative")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="shiftline")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="write synthetic events")
    generate.add_argument("--couriers", type=int, default=5)
    generate.add_argument("--seed", type=int, default=1)
    for name, text in (("run", "write timeline segments"), ("summary", "print totals")):
        command = commands.add_parser(name, help=f"read events on stdin, {text}")
        command.add_argument("--lateness", type=_lateness, default="120", help="seconds")
    args = parser.parse_args(argv)

    if args.command == "generate":
        for event in synthetic.events(args.couriers, args.seed):
            print(dump_event(event))
        return 0

    engine = Engine(args.lateness)
    invalid: list[int] = []
    segments = _segments(sys.stdin, engine, invalid)
    if args.command == "run":
        for segment in segments:
            print(dump_segment(segment), flush=True)
    else:
        for courier, by_status in sorted(totals(segments).items()):
            parts = " ".join(
                f"{s.name.lower()}={d.total_seconds() / 60:.0f}m"
                for s, d in sorted(by_status.items())
            )
            print(f"{courier} utilisation={utilisation(by_status):.0%} {parts}")
        orders = engine.orders.values()
        for counts in (restaurant_counts(orders), user_counts(orders)):
            for name, values in sorted(counts.items()):
                print(name, " ".join(f"{key}={value}" for key, value in values.items()))

    for problem, number in sorted(Counter(r.problem for r in engine.rejections).items()):
        print(f"rejected {problem}: {number}", file=sys.stderr)
    return 1 if invalid else 0


if __name__ == "__main__":
    sys.exit(main())

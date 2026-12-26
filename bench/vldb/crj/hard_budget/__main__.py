"""Run public deterministic prefix examples without a store or private traces."""
from dataclasses import asdict
import json

from .choose import choose
from .examples import cycle, linked


def example(name, profiles, cap):
    streams, batch = profiles
    result = choose(streams, batch.meeting, cap=cap)
    row = asdict(result)
    lengths = row["plan"].pop("lengths")
    row["plan"]["forward_exhaustions"] = sum(bool(n) for (side, _), n in lengths.items() if side == "f")
    return dict(case=name, cap=cap, **row)


if __name__ == "__main__":
    for cap in (15, None):
        print(json.dumps(example("cycle", cycle(), cap), default=str, sort_keys=True))
    for count, cap in ((1, 101), (1, None), (2, 196), (9, 876), (9, None)):
        print(json.dumps(example(f"linked-{count}", linked(count), cap), default=str, sort_keys=True))

"""Replay admission changes, including folded-mask invalidation in a crowded alphabet."""
import argparse
from itertools import product
import json
from pathlib import Path
import re

from .slot_checks import Grid, shape
from .traces import _expect


NATIVE = ("reset", "fill", "deficit", "discount")


def verify(capture):
    rows = {}
    for line in capture.read_text().splitlines():
        left, _, raw = line.partition("{")
        match = re.search(r"contact_slots (\w+) (\d+) (Row|Column) $", left)
        if not match or not raw:
            continue
        record = json.loads("{" + raw)
        name, n, direction = match.groups()
        key = name, int(n), direction == "Column"
        policy = record["contact_policy"]
        group = rows.setdefault(key, {})
        if policy in group:
            raise ValueError("duplicate policy")
        group[policy] = record
    shapes = ("skew", "split", "striped", "front", "surplus")
    if rows.keys() != set(product(shapes, (127, 128, 256), (False, True))):
        raise ValueError("incomplete shape matrix")
    result = []
    for (name, n, inverse), records in sorted(rows.items()):
        if records.keys() != {"fold", *NATIVE}:
            raise ValueError("incomplete plan set")
        grid = Grid(shape(name, n), inverse)
        for policy, raw in sorted(records.items()):
            expected = grid.measure(policy)
            for field, value in expected.items():
                _expect(value, raw[field], f"{name} {n} {inverse} {policy} {field}")
            for field in raw:
                if field.startswith("slot_") and field not in expected:
                    raise ValueError(f"unexpected slot field {field}")
            result.append(dict(name=name, optimum=grid.optimum, observed_peak=raw["peak_bytes"],
                               **expected))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    print(json.dumps(verify(parser.parse_args().capture), sort_keys=True))

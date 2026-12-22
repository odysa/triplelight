"""Hand-counted discovery and replay work for the generated graph only."""

from dataclasses import dataclass

from . import controls
from audit_pack import require
from factor_diagnostic import encoded, write
from prepare import digest


@dataclass(frozen=True)
class Component:
    keys: int
    witnesses: int
    rows: int
    spokes: int = 0
    leaves: int = 0
    leaf_ids: int = 0

    def __mul__(self, rhs):
        # A zero stops all later discovery. The plan still knows every leaf.
        if not self.rows:
            return Component(self.keys, self.witnesses, 0, self.spokes, self.leaves + rhs.leaves)
        return Component(self.keys + rhs.keys, self.witnesses + rhs.witnesses, self.rows * rhs.rows,
                         self.spokes + rhs.spokes, self.leaves + rhs.leaves, (self.leaf_ids + rhs.leaf_ids) if rhs.rows else 0)


def products():
    # All ordinary closures from t contain m,n,t. Two prefix witnesses
    # carry root r and one carries s. The nullable missing step has only t.
    plain = Component(3, 3, 3)
    pair = plain * plain
    yield "parallel", pair, 6
    yield "positive", pair, 6
    yield "unknown_step", Component(1, 1, 1) * plain, 4
    yield "empty", Component(0, 0, 0), 0
    yield "late_empty", plain * Component(3, 3, 0, 3, 1), 3

    # All four q edges are exposed with a reverse prefix from m,n,t.
    # A forward q+ from m reaches n,t. Their predecessor bag is m,m,n,t.
    yield "reverse_prefix", plain * Component(3, 4, 4), 6
    yield "reverse_closure", plain * Component(2, 4, 4), 5
    yield "reverse_guard", plain * Component(2, 4, 3, 4), 3
    yield "reverse_leaf", plain * Component(2, 4, 4, 4, 1, 4), 3
    yield "literal_anchor", plain * Component(1, 1, 1), 4

    # The first equality guard rejects s. Both witnesses of r pass twice.
    yield "repeat_guard", Component(3, 3, 2, 2 + 2 + 1) * plain, 3
    fanout = (3, 3, 2)
    leaf = Component(3, 3, sum(fanout), 3, 1, sum(fanout))
    yield "one_leaf", leaf * plain, 3
    yield "cross_leaves", leaf * leaf, 0
    twice = Component(3, 3, sum(f * f for f in fanout), 6, 2, 2 * sum(fanout))
    yield "same_predicate", twice * plain, 3
    yield "roots_3", pair * plain, 9
    yield "roots_4", pair * pair, 12


def ledger(component, bare, parts):
    def trace(replay):
        copies = 1 + int(replay)
        work = copies * component.keys
        return dict(components=parts, leaves=component.leaves, passes=copies, keys=work, links=work,
                    witnesses=copies * component.witnesses, counts=bare + copies * component.spokes,
                    leaf_ids=component.leaf_ids if replay else 0,
                    cells=component.rows * (parts + component.leaves) if replay else 0,
                    bits=component.rows.bit_length())

    return trace(False), trace(bool(component.rows))


def prediction():
    questions = {case.label: case.request for case in controls.generated() if case.request.family == "eligible"}
    rows = []
    for name, component, bare in products():
        query = questions.pop(name)
        require(query.size == component.rows, "different manual bag")
        count, select = ledger(component, bare, len(query.names) - component.leaves)
        rows.append(dict(label=name, rows=query.size, count=count, select=select))
    require(not questions, "uncovered generated case")
    return dict(controls=len(rows), rows=sum(item["rows"] for item in rows),
                counters=digest(encoded(rows)), details=rows)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, prediction())

"""Match pricing and stopping decisions to the independently checked positive family."""

from fractions import Fraction as Q
from itertools import product
from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brute import Graph, Inspector, robust, trace, vector, direct_support, value
from positive.check import tree, bundles, enumerate_costs, S, T


def exercise(t, meeting):
    edges = tree(t)
    shift = 7 * t + 1
    arcs = [(u + shift, v + shift) for u, v in edges]
    pairs = [(s + shift, g + shift) for s, g in product(S, T)]
    active = {x for arc in arcs for x in arc}
    streams, data, old, _, _ = trace(arcs, pairs, True, False, meeting)
    inspector = Inspector(Graph(active, arcs), data, old, None)
    patterns = set(enumerate_costs(*bundles(t), meeting))
    seen = {}

    def query(weights):
        if weights in seen:
            return seen[weights]
        curve = inspector(weights)
        target = min(value(row, weights) for row in patterns)
        assert target == value(vector(curve, 3), weights)
        receipt = inspector.work[-1]
        mask = {}
        for root, n in inspector.plans[receipt["plan"]].items():
            for cell in streams[root].cells[:n]:
                mask[cell] = mask.get(cell, 0) + 1
        assert vector(curve, 3) == tuple(sum(min(k, m) for m in mask.values()) for k in range(1, 4))
        assert all(row["lower"] <= target for row in receipt["steps"])
        seen[weights] = curve
        return curve

    answers = []
    for general in (False, True):
        result = robust(query, 3, all_caps=general)
        v = direct_support(result, patterns, 3, general)
        if meeting:
            a, b, c = Q(2 * t - 2, 6 * t + 29), Q(16, 12 * t + 47), Q(2 * t + 11, 10 * t + 37)
            expected = [1 + a * b / (a + b), 1 + a * c / (a + c)]
        else:
            expected = [Q(1), 1 + Q(2 * t * (t + 1), 16 * t * t + 81 * t + 29)]
        assert expected[general] == v
        answers.append(str(v))
    return dict(
        t=t,
        meeting=meeting,
        scalar=answers[0],
        common=answers[1],
        cuts=len(seen),
        steps=sum(len(rec["steps"]) for rec in inspector.work),
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    print(
        json.dumps(
            [exercise(t, mode) for t in (1, 2, 3, 5, 10, 31) for mode in (False, True)],
            indent=2,
            sort_keys=True,
        )
    )

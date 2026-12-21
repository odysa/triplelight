"""Indistinguishable three-tape inputs with the same observed root degrees."""
import argparse
from fractions import Fraction
import json
from pathlib import Path

from .credit import breakpoints, credited_count
from .graph import Cursor, Graph

SIZES = (1, 2, 4, 8, 16)


def padded(width, lengths=None, role=None):
    """Start negative, or insert a hidden positive into both adjacency orders."""
    target = 3 * width
    source, anchor, sink = 5 * width + 1, 5 * width + 2, 5 * width + 3
    tail = sink + width + 1
    rows = [list(range(i * width, (i + 1) * width)) for i in range(3)]
    arcs = [(source, anchor), (target, sink)]
    if lengths is not None:
        # Tape order is source, reverse target, continuation. Only two
        # lists change. Distinct padding IDs remain active but isolated.
        if role not in (0, 2) or not all(0 <= i < width for i in lengths):
            raise ValueError("hidden hit needs a valid forward role and three prefixes")
        root = anchor if role == 2 else source
        start = target + 1 + (width if role == 2 else 0)
        for j, hit, high in [(role, target, start), (1, root, sink + 1)]:
            used = lengths[j]
            rows[j][used:] = [hit, *range(high, high + width - used - 1)]
        # One physical edge now appears in both lists.
        arcs.append((tail, tail + 1))
    arcs.extend((source, x) for x in rows[0])
    arcs.extend((x, target) for x in rows[1])
    arcs.extend((anchor, x) for x in rows[2])
    return Graph(range(tail + 2), arcs), source, target, anchor, sink


def instance(n, lengths=None):
    role = None if lengths is None else (2 if lengths.index(min(lengths)) == 2 else 0)
    return padded(3 * n + 1, lengths, role)


def view(case, lengths):
    graph, s, t, a, d = case
    tapes = [(s, graph.forward), (t, graph.reverse), (a, graph.forward)]
    prefixes = []
    for (root, edges), length in zip(tapes, lengths):
        cursor = Cursor(root, edges)
        prefixes.append((len(edges[root]), [cursor.step() for _ in range(length)]))
    return (graph.nodes, sum(map(len, graph.forward.values())), graph.reverse[a], graph.reverse[d], prefixes)


def prices(negative, positive, lengths):
    if view(negative, lengths) != view(positive, lengths):
        raise ArithmeticError("visible histories differ")
    graph, s, t, anchor, _ = positive
    choices = list(breakpoints(graph, [s], [t], anchor))
    return choices[0].cost, min(plan.cost for plan in choices)


def verify(n):
    negative = instance(n)
    trials = 0
    hardest = 0
    for x in range(3 * n + 1):
        for y in range(3 * n + 1 - x):
            lengths = (x, y, 3 * n - x - y)
            direct = prices(negative, padded(3 * n + 1, lengths, 0), lengths)
            shared = prices(negative, padded(3 * n + 1, lengths, 2), lengths)
            z = lengths[2]
            if direct != (min(x, y) + 1,) * 2 or shared != (y + 1, min(z, y) + 1):
                raise ArithmeticError("hidden price changed")
            trials += 1
            hardest = max(hardest, min(direct[1], shared[1]))
    if hardest != n + 1:
        raise ArithmeticError("balanced price was missed")
    return dict(n=n, allocations=trials, purchases=3 * n, max_alternative_optimum=hardest)


def completion_bound(length, rho, sigma):
    slopes = (Fraction(rho), Fraction(rho), Fraction(sigma))
    counts = [length // c for c in slopes]
    total = sum(counts)
    floor = total * (total + 1) // 2
    ceiling = sum(c * k * (k + 1) / 2 for c, k in zip(slopes, counts))
    return dict(rho=str(rho), sigma=str(sigma), counts=counts, min_slots=floor,
                max_expected=str(ceiling), impossible=floor > ceiling)


def oblivious(length):
    """Verify each fixed hidden input for the unit-cost randomized lower bound."""
    width = 4 * length + 1
    negative = padded(width)
    for tape in range(3):
        for h in range(1, length + 1):
            lengths = [width - 1] * 3
            lengths[tape] = h - 1
            positive = padded(width, lengths, 2 if tape == 2 else 0)
            base, enriched = prices(negative, positive, lengths)
            if enriched != h or base != (width if tape == 2 else h):
                raise ArithmeticError("backup was visible too early")
    limits = [("3", "3"), ("5/2", "5"), ("2", "4"), ("5/2", "5/2")]
    return dict(horizon=length, width=width, alternatives=3 * length,
                bounds=[completion_bound(length, *costs) for costs in limits])


def stress(length, rate):
    """Isolate all three hidden hits. Reverse and forward buys remain coupled."""
    p, q = rate.numerator, rate.denominator
    deadline = (q * length + p - 1) // p
    width = max(length, deadline) + 1
    negative = padded(width)
    work = []
    for tape in range(3):
        lengths = [width - 1] * 3
        lengths[tape] = length - 1
        positive = padded(width, lengths, 2 if tape == 2 else 0)
        graph, s, t, anchor, _ = positive
        base, rich = prices(negative, positive, lengths)
        trial = credited_count(graph, [s], [t], anchor, rate=rate)
        expected = (2 * (deadline - 1) + length if tape == 2 else
                    2 * length + p * length // q)
        if (trial.count != 1 or trial.work != expected or rich != length or
                base != (width if tape == 2 else length)):
            raise ArithmeticError("incorrect hidden hit purchase")
        work.append(trial.work)
    return dict(rate=str(rate), depth=length, backup=width, work=work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as out:
        for n in SIZES:
            print(json.dumps(dict(deterministic=verify(n), oblivious=oblivious(3 * n)),
                             sort_keys=True), file=out, flush=True)

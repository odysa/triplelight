"""Causal color adversaries and exact shifted pulse constructions."""

from itertools import product

from .batch import Cost, Limits, Oracle, direct
from .batch_cap import fan
from .batch_cap_verify import run
from .batch_cases import identical, parity
from .batch_edge import intersections
from .batch_edge_cases import plan
from .batch_padding import policy, readiness_price
from .model import Instance
from .validate import prove


def colors(cuts, length):
    """Each wider batch terminates one run and begins the next."""
    active, runs = [], []
    color = previous = size = 0
    for end in cuts:
        width = end - len(active)
        if width == 1:
            active.append(color)
            size += 1
            continue
        first = int(size % length != 0)
        runs.append((size, previous, first))
        active.append(color if first else None)
        active.extend([None] * (width - 2))
        color = 1 - color
        active.append(color)
        size = 1
        previous = first
    runs.append((size, previous, 0))
    return tuple(active), tuple(runs)


def compare(active, length):
    i, cuts = 0, []
    while i < len(active):
        first = i
        i += 1
        if active[first] is not None:
            while i < len(active) and i - first < length and active[i] == active[first]:
                i += 1
        cuts.append(i)
    return tuple(cuts)


def residual(runs, k, length, ratio):
    learner = aligned = 0
    for i, (size, previous, first) in enumerate(runs):
        groups = (size + first + length - 1) // length
        a = (k + 1) * size + previous + (k + 2) * first
        b = k * groups + size + first
        slack = ratio * k if i + 1 == len(runs) else 0
        prove(a - ratio * b >= previous - first - slack, "residue inequality")
        learner += a
        aligned += b
    prove(learner >= ratio * (aligned - k), "telescoping failed")
    return learner, aligned


def contrast(limits, data, cuts, predicted, active, q):
    k = len(data.fixed)
    overhead = 0
    for i, j in limits.spans(cuts):
        visible = [x for x in active[i:j] if x is not None]
        if visible and not any(visible):
            overhead += k + len(visible)
    actual = Oracle(limits, data).cost(cuts)
    prove(actual == direct(limits, data, cuts), "direct color price")
    prove(actual.total == limits.n + q // 2 * predicted + overhead, "truncation charge")
    return actual


def partitions():
    q = 8
    for n, h, k in product(range(1, 10), (3, 4, 5), (2, 3, 8)):
        limits = Limits((n,) * n, h)
        length = 3 if h == 3 or k >= 3 else 4
        ratio = readiness_price(h, k)
        prefixes = {}
        for cuts in limits.partitions():
            active, runs = colors(cuts, length)
            for i, end in enumerate(cuts, 1):
                sample = active[:end]
                prove(prefixes.setdefault(cuts[:i], sample) == sample, "future-dependent list")
            data = parity(active, k, q)
            a, b = residual(runs, k, length, ratio)
            chosen = compare(active, length)
            first = contrast(limits, data, cuts, a, active, q)
            second = contrast(limits, data, chosen, b, active, q)
            optimum, solution = Oracle(limits, data).optimum()
            ref = direct(limits, data, solution)
            prove(not ref.supported and ref.total == optimum <= second.total, "color optimum")
            yield "colors", (n, h, k, cuts), (active, chosen, a, b, first, second, ref)


def pulsed(n, k, first, end, cuts, q, terminal):
    owners = [[] for _ in range(n)]
    for j, (lo, hi) in enumerate(intersections(cuts, first, end)):
        for r in range(q):
            slot = owners[lo + r % min(hi - lo, 2)]
            if r != int(j == 0):
                slot.append(4 * r)
            slot.append(4 * r + 2)
    fixed = (tuple(range(1, 4 * (q + 1 - terminal), 4)),) + (tuple(range(3, 4 * (q + 1), 4)),) * (k - 1)
    return Instance(tuple(map(tuple, owners)), fixed)


def scans(h, k, d, a, m, price):
    base = fan(h, 3 * h, h - 1)
    online = base.augment(d)
    cuts = policy(base, d, a)
    first, end = h - 2, 2 * h - 2
    aligned = plan(base.n, [(first, end)])
    for q, terminal, arm in product((2, 16), (False, True), ("shift", "separated")):
        if arm == "shift":
            data = pulsed(base.n, k, first, end, cuts, q, terminal)
        else:
            data = identical(base.n, (h, h + 1), k, q, terminal)
        ref, achieved = run(base, online, data, cuts)
        comparison = direct(base, data, aligned)
        normal = direct(online, data, online.greedy())
        prove(comparison == Oracle(base, data).cost(aligned), "aligned comparison")
        prove(normal == Oracle(online, data).cost(online.greedy()), "saturation bill")
        prove(achieved.total <= price * ref.total, "price exceeded")
        if arm == "shift":
            prove(comparison == Cost(base.n + q * m, k * q, False), "pulse comparison")
            moves = q * (2 * m - a) - (m - a) - 1 - m * terminal
            prove(achieved == Cost(base.n + moves, k * m * q, False), "pulse price")
        else:
            prove(achieved.fixed == normal.fixed * 2 == 2 * k * q, "separation should double fixed work")
        yield arm, (h, k, d, q, terminal), (cuts, ref, comparison, normal, achieved)

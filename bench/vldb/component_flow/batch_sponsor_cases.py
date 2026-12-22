"""Direct finite scans of the waiting and interleaving alternatives."""

from itertools import product

from .batch import Cost, Oracle, direct
from .batch_cap import tail
from .batch_cap_verify import run
from .batch_edge_cases import plan
from .batch_sponsor import check, frontier
from .model import Instance
from .validate import prove


def responses(h, d):
    shapes = {(d, h - 1 - d), (1,) * (h - 1)}
    if h == d + 3:
        shapes.add((1, 1, d))
    for parts in sorted(shapes):
        yield parts, 0
        if parts[-1] < d:
            yield parts, d - parts[-1]


def cases(h, d):
    yield (h, 0, 0, 0), (), 0
    for t, first in product((0, h - 1), (2, h)):
        yield (t, first, h - 2, 0), (), 0
        for s in sorted({0, h - 4}):
            for second in sorted({2, h - 2 - s}):
                for parts, extra in responses(h, d):
                    yield (t, first, s, second), parts, extra


def outward(primary, start, count, pulses, odd):
    """One owner per pulse, alternating when there are two slots."""
    for i in range(pulses):
        x = 8 * i + 4 * odd
        row = primary[start + i % min(2, count)]
        if i:
            row.append(x)
        row.append(x + 4)


def shared(primary, owner, pulses, odd):
    for i in range(pulses):
        x = 8 * i + 4 * odd
        primary[owner].extend((x, x + 2))


def witness(h, k, d, q, choices, parts, extra):
    t, first, s, second = choices
    end, at = check(h, d, *choices) if first else (0, 0)
    base = frontier(h, end, at)
    online = base.augment(d)
    n = base.n
    pulses = q * q
    primary = [[] for _ in range(n)]
    cuts = list(range(1, t + 1))
    for i in range(t):
        primary[i] = [8 * j for j in range(q)]

    if not first:
        comparison = plan(n, [(0, h)])
        predicted = Cost(n + q * h, q * k * h, False)
        aligned = Cost(n + q * h, q * k, False)
    else:
        outward(primary, end - 2, 2, pulses, False)
        cuts.extend(range(end, end + s + 1))
        for i in range(end, end + s):
            shared(primary, i, pulses, False)
        if not second:
            comparison = plan(n, [(end - 2, end + s)])
            predicted = Cost(n + t * q + pulses * (s + 2) - 1, k * (t * q + pulses * (s + 1)), False)
            aligned = Cost(n + t * q + pulses * (s + 1), k * (t * q + pulses), False)
        else:
            shared(primary, at - 1, pulses, False)
            shared(primary, at, pulses, True)
            cuts.append(at + 1)
            for length in parts:
                outward(primary, cuts[-1], length, pulses, True)
                cuts.append(cuts[-1] + length)
            prove(cuts[-1] == at + h, "incomplete target")
            cuts[-1] += extra
            comparison = plan(n, [(end - 2, at), (at, at + h)])
            m = 1 + len(parts)
            a = 1 + parts.count(1)
            movements = pulses * (2 * m + 5 - a + s) - (m + 2 - a)
            predicted = Cost(n + t * q + movements, k * (t * q + pulses * (m + 2 + s)), False)
            aligned = Cost(n + t * q + pulses * (s + 2 + m), k * (t * q + 2 * pulses), False)

    fixed = (tuple(range(2, 8 * (pulses + 1), 8)),) + (tuple(range(6, 8 * (pulses + 1), 8)),) * (k - 1)
    data = Instance(tuple(map(tuple, primary)), fixed)
    return base, data, (*cuts, *tail(online, cuts[-1])), comparison, predicted, aligned


def scans(h, k, d):
    for q in (2, 4):
        seen = {}
        for choices, parts, extra in cases(h, d):
            base, data, cuts, plan, predicted, aligned = witness(h, k, d, q, choices, parts, extra)
            for i, last in enumerate(cuts, 1):
                prefix = base.ready[: last + 1], data.primary[:last]
                prove(seen.setdefault(cuts[:i], prefix) == prefix, "future information in committed prefix")
            ref, actual = run(base, base.augment(d), data, cuts)
            compared = direct(base, data, plan)
            prove(compared == aligned == Oracle(base, data).cost(plan), "comparison cost")
            prove(ref.total <= compared.total, "cheaper than optimum")
            prove(actual == predicted, "learner cost")
            yield "scan", (h, k, d, q, choices, parts, extra), (ref, compared, actual)

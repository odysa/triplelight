"""RDF degree-preserving hidden hits and exact finite scheduling checks."""
from fractions import Fraction
from itertools import product
import json

from .shared_cut import frontier
from .shared_keys import Instance, schedule
from .walks import Snapshot


def hidden(d, width, *, arm=None, depth=None, inverse=False):
    """Return one demand whose ordinary and shared root lists all have fixed degrees."""
    if d < 1 or width < 2:
        raise ValueError("positive number of anchors and nontrivial tapes required")
    if arm is not None and (not 0 <= arm < d + 2 or not 1 <= depth < width):
        raise ValueError("hit must precede the backup slot")
    size = d + 2
    t = size * width
    s = t + 1 + (d + 1) * width
    anchors = list(range(s + 1, s + 1 + d))
    sink = anchors[-1] + 1
    roots = [s, t, *anchors]
    reserve = sink + 1 + width
    low = [[i * width + j for j in range(width)] for i in range(size)]
    high, private = [], []
    for i in range(size):
        base = sink + 1 if i == 1 else t + 1 + max(0, i - 1) * width
        high.append(list(range(base, base + width)))
        private.append([reserve + i * width + j for j in range(width)])

    edges = {(s, a) for a in anchors} | {(t, sink)}
    for i, root in enumerate(roots):
        for l, u, v in zip(low[i], high[i], private[i]):
            if i == 1:
                edges.update(((l, root), (u, v)))
            else:
                edges.update(((root, l), (v, u)))

    def swap(x, y, u, v):
        # Exchange destinations of two arcs. Every vertex keeps both degrees.
        edges.remove((x, y))
        edges.remove((u, v))
        edges.update(((x, v), (u, y)))

    if arm is not None:
        f = 0 if arm == 1 else arm
        left, right = (width, depth) if arm == 1 else (depth, width)
        root = roots[f]
        swap(root, low[f][left - 1], low[1][right - 1], t)
        for j in range(left, width):
            swap(root, low[f][j], private[f][j], high[f][j])
        for j in range(right, width):
            swap(low[1][j], t, high[1][j], private[1][j])
    if inverse:
        edges = {(v, u) for u, v in edges}
    nodes = range(reserve + size * width)
    g = Snapshot(nodes, edges)
    if g.nodes != {u for edge in edges for u in edge}:
        raise ArithmeticError("inactive padding ID")
    reverse = g._edges[int(not inverse)]
    if reverse[sink] != [t] or any(reverse[a] != [s] for a in anchors):
        raise ArithmeticError("outer factors changed")
    problem = Instance(g, [(s, t)], {s: anchors}, inverse=inverse, meeting=True)
    ordered = [problem.arms[0, s], problem.arms[1, t], *(problem.arms[2, a] for a in anchors)]
    degrees = tuple(tuple(len(adj.get(u, ())) for u in nodes) for adj in g._edges)
    return problem, degrees, [tape.events for tape in ordered]


def consistency(d, width):
    cases = tight = 0
    for inv in (False, True):
        negative, base, tapes = hidden(d, width, inverse=inv)
        if schedule(negative, 1)[1] != [False]:
            raise ArithmeticError("base instance is not negative")
        for arm, depth in product(range(d + 2), range(1, width)):
            pos, degrees, changed = hidden(d, width, arm=arm, depth=depth, inverse=inv)
            if degrees != base:
                raise ArithmeticError("degree side information differs")
            backup = 0 if arm == 1 else 1
            for i, (before, after) in enumerate(zip(tapes, changed)):
                first = next((j for j, (x, y) in enumerate(zip(before, after), 1)
                              if x != y), width + 1)
                expected = depth if i == arm else width if i == backup else width + 1
                if min(first, width + 1) != expected:
                    raise ArithmeticError("a prefix differs before its designated slot")
            choices = list(frontier(pos))
            if min(p.total for p in choices) != depth:
                raise ArithmeticError("wrong augmented price")
            want = depth if arm < 2 else width
            if choices[0].total != want:
                raise ArithmeticError("wrong ordinary price")
            cases += 1
            for rate in map(Fraction, ("1", "2/3", "3/4", "1/5")):
                expected = (2 + d * rate) * depth / (rate if arm >= 2 else 1)
                if expected > width:
                    continue
                stats, answers = schedule(pos, rate)
                if answers != [True] or stats.cost > expected:
                    raise ArithmeticError("violated simultaneous guarantee")
                if depth % (rate.denominator if arm < 2 else rate.numerator) == 0:
                    if stats.cost != expected:
                        raise ArithmeticError("missed exact endpoint")
                    tight += 1
    return dict(anchors=d, width=width, alternatives=cases, attained=tight)


def _interleavings(lengths):
    if not any(lengths):
        yield ()
        return
    for i, n in enumerate(lengths):
        if n:
            rest = lengths[:i] + (n - 1,) + lengths[i + 1:]
            for seq in _interleavings(rest):
                yield (i, *seq)


def _times(order, prices):
    times = [[] for _ in prices]
    elapsed = 0
    for i in order:
        elapsed += prices[i]
        times[i].append(elapsed)
    return tuple(c for row in times for c in row)


def _prefixes(lengths, prices, bounds):
    for sizes in product(*(range(n + 1) for n in lengths)):
        busy = sum(n * p for n, p in zip(sizes, prices))
        squares = sum(n * p * p for n, p in zip(sizes, prices))
        budget = sum(c * p * p * n * (n + 1) for n, p, c in zip(sizes, prices, bounds))
        yield budget - busy * busy - squares


def uniform(lengths):
    total = sum(lengths)
    prices = [1] * len(lengths)
    bounds = [Fraction(total + 1, n + 1) for n in lengths]
    expectation = [c * i for n, c in zip(lengths, bounds) for i in range(1, n + 1)]
    sums = [0] * total
    runs = 0
    for order in _interleavings(lengths):
        runs += 1
        sums = [a + b for a, b in zip(sums, _times(order, prices))]
    if sums != [runs * t for t in expectation] or min(_prefixes(lengths, prices, bounds)) < 0:
        raise ArithmeticError("uniform interleaving failed")
    return dict(horizons=lengths, ratios=list(map(str, bounds)), schedules=runs)


def _blocks(lengths, prices, normal):
    """Pool adjacent inverted mean weights within each tape, then order by density."""
    start = 0
    chunks = []
    for i, (n, price) in enumerate(zip(lengths, prices)):
        groups = []
        for a in normal[start:start + n]:
            groups.append((a, 1))
            while len(groups) >= 2:
                x, m = groups[-2]
                y, k = groups[-1]
                if x * k >= y * m:
                    break
                groups[-2:] = [(x + y, m + k)]
        chunks.extend((Fraction(x, k * price), i, k) for x, k in groups)
        start += n
    return tuple(i for _, i, k in sorted(chunks, key=lambda block: -block[0]) for _ in range(k))


def supports(lengths, prices):
    vectors = [_times(order, prices) for order in _interleavings(lengths)]
    trials = 0
    for normal in product(range(4), repeat=sum(lengths)):
        def dot(vector):
            return sum(x * y for x, y in zip(normal, vector))
        direct = min(map(dot, vectors))
        test = _times(_blocks(lengths, prices, normal), prices)
        if direct != dot(test):
            raise ArithmeticError("block order missed the support optimum")
        trials += 1
    return dict(horizons=lengths, prices=prices, schedules=len(vectors), normals=trials)


if __name__ == "__main__":
    results = dict(graphs=[consistency(d, 19) for d in (1, 2, 4)],
                   uniform=[uniform(ns) for ns in [(1, 1, 1), (2, 2, 1), (3, 3, 3),
                                                   (4, 4, 2), (2, 2, 1, 1), (2, 2, 2, 2)]],
                   weighted=[supports((2, 2, 1), (1, 1, 1)),
                             supports((2, 2, 1), (3, 1, 2)),
                             supports((3, 1, 2), (1, 2, 3))])
    print(json.dumps(results, indent=2, sort_keys=True))

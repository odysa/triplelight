"""Prefix-only prices checked even at arbitrary cuts on cyclic graphs."""
from collections import Counter
from itertools import islice, product
import json
from random import Random

from ..oracle.cut import brute_force, minimum
from .center_cases import matrix, shortcut
from .layer_price import certify
from .rectangle_checks import _staircase


def verify(price, optimum):
    if not (0 <= price.single <= price.layers <= price.ends <= price.combined <= optimum
            and max(price.equal, price.proportional) <= price.ends
            and price.packing_only <= price.combined <= price.paid):
        raise ArithmeticError((price, optimum))


def _record(receipt, price, optimum):
    verify(price, optimum)
    receipt["cuts"] += 1
    receipt["sum_opt"] += optimum
    for field in ("single", "layers", "ends", "packing_only", "combined"):
        value = getattr(price, field)
        receipt[field + "_sum"] += value
        receipt[field + "_exact"] += value == optimum
    for a, b in (("layers", "single"), ("ends", "layers"), ("combined", "ends"),
                 ("equal", "proportional"), ("proportional", "equal")):
        receipt[a + "_beats_" + b] += getattr(price, a) > getattr(price, b)


def prefixes(n, graphs, trials, rng):
    receipt = Counter(graphs=graphs)
    nodes = range(1, n + 1)
    for step in range(graphs):
        mask = step if n <= 3 else rng.randrange(1 << (n * n))
        graph = matrix(n, mask)
        logs = [{s: [v for v, _ in graph.stream(z, s)] for s in nodes} for z in (0, 1)]
        points = {(s, t): _staircase(graph, set(), s, t, True, False, "meeting")
                  for s, t in product(nodes, repeat=2)}
        full = 1 << (2 * n)
        for bits in (range(1, full) if not trials else (full - 1, rng.randrange(1, full))):
            axes = [[s for s in nodes if bits >> (z * n + s - 1) & 1] for z in (0, 1)]
            if not all(axes):
                continue
            pairs = {p: points[p] for p in product(*axes)}
            opt = minimum(pairs).cost
            if n == 2 and brute_force(pairs, limit=10000).cost != opt:
                raise ArithmeticError("vector enumeration disagrees")
            receipt["products"] += 1
            caps = [range(len(logs[z][s]) + 1) for z in (0, 1) for s in axes[z]]
            cuts = (product(*caps) if not trials else
                    (tuple(rng.choice(c) for c in caps) for _ in range(trials)))
            for cut in cuts:
                it = iter(cut)
                price = certify(*[{s: logs[z][s][:next(it)] for s in axes[z]} for z in (0, 1)])
                _record(receipt, price, opt)
    return receipt


def hidden(d):
    evidence, optimum = [], []
    for bit in (False, True):
        graph, left, right, degrees = shortcut(d, bit)
        pair = next(iter(left)), next(iter(right))
        cut = [{s: [v for v, _ in islice(graph.stream(z, s), 2 * d + 1)]}
               for z, s in enumerate(pair)]
        evidence.append((degrees, cut))
        opt = minimum({pair: _staircase(graph, set(), *pair, True, False, "meeting")}).cost
        optimum.append(opt)
        price = certify(*cut)
        verify(price, opt)
        if price.ends != 4 * d or price.combined != 4 * d + 1:
            raise ArithmeticError("missing completion certificate")
    if evidence[0] != evidence[1] or optimum != [4 * d + 2, 4 * d + 1]:
        raise ArithmeticError("shortcut exposed or not beneficial")
    return dict(depth=d, ordinary=optimum[0], shortcut=optimum[1], lower=price.combined)


def audit():
    seed = 934
    rng = Random(seed)
    specs = ((2, 16, 0), (3, 512, 12), (4, 2000, 5))
    return dict(seed=seed, prefix=[dict(nodes=n, trials=t, **prefixes(n, g, t, rng))
                                  for n, g, t in specs],
                hidden=[hidden(d) for d in (*range(1, 17), 32, 64, 128)])


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))

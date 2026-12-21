"""Compare two exact temporal relaxation networks, retaining size regressions."""
from collections import Counter
import json

from . import envelope, temporal
from .checks import _graphs, _grids


def compare(rows, options, h, prices, unit):
    profiles = {}
    objective = None
    for name, method in (("time", temporal), ("price", envelope)):
        def inspect(net, source, sink):
            profiles[name] = dict(vertices=len(net.edges), arcs=len(net.to) // 2)
            return net.cut(source, sink)

        value, _ = method.solve(rows, options, h, prices, unit, inspect)
        if objective is not None and value != objective:
            raise ArithmeticError("the two priced minima disagree")
        objective = value
    return dict(value=value, **profiles)


def _cases():
    for family, source in (("grid", _grids()), ("graph", _graphs())):
        counts = Counter()
        losses = []
        for i, (rows, certs, _) in enumerate(source):
            unit = 1 + i % 8
            prices = [(17 * j + 31 * i) % (unit + 1) for j in range(len(rows))]
            for h in (1, 2, 4):
                choices = [tuple((x, y) for x, y in certs[p].points if x + y <= h) for p in rows]
                if not all(choices):
                    counts["blocked"] += 1
                    continue
                result = compare(rows, choices, h, prices, unit)
                counts["checked"] += 1
                if any(result["price"][key] > result["time"][key] for key in ("arcs", "vertices")):
                    losses.append([i, h, result["time"]["vertices"], result["price"]["vertices"],
                                   result["time"]["arcs"], result["price"]["arcs"]])
                for key in ("arcs", "vertices"):
                    a, b = result["time"][key], result["price"][key]
                    verdict = "smaller" if b < a else "larger" if b > a else "equal"
                    counts[key + "_" + verdict] += 1
                    counts["time_" + key] += a
                    counts["price_" + key] += b
        yield family, dict(totals=counts, regressions=losses)


def benchmarks():
    samples = []
    for n in (32, 128, 256):
        pairs = [(0, v) for v in range(n)]
        for pattern in ("constant", "staircase"):
            options = [((1 if pattern == "constant" else i + 1, 0),) for i in range(n)]
            for unit, fee in ((1, 0), (8, 1), (n, 1)):
                result = compare(pairs, options, n, [fee] * n, unit)
                samples.append(dict(rows=n, pattern=pattern, denominator=unit, fee=fee, **result))
    return dict(finite=dict(_cases()), shapes=samples)


if __name__ == "__main__":
    print(json.dumps(benchmarks(), separators=(",", ":"), sort_keys=True))

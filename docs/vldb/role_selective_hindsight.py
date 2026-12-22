"""Exact hindsight charges when a search tree can depend on the two spans alone."""

from collections import Counter, defaultdict
from functools import lru_cache
import json

from . import role_regret as model, role_regret_profile as prior, role_selective as selective
from .role_costs import require
from .role_prices import digest


PACKET = prior.PACKET.with_name("selective-hindsight.json")


def optimum(freq, deadlines):
    """Optimal unnormalized comparison count for ordered keys and external gaps."""
    size = len(deadlines)
    require(len(freq) == 2*size+1 and min(freq) >= 0, "shape")
    sums = [0]
    for value in freq:
        sums.append(sums[-1]+value)
    impossible = 1+size*sums[-1]

    @lru_cache(maxsize=None)
    def visit(i, j, depth):
        if i == j:
            return 0
        if min(deadlines[i:j]) < depth:
            return impossible
        extra = sums[2*j+1]-sums[2*i]
        result = impossible
        for h in range(i, j):
            left = visit(i, h, depth+1)
            if left < impossible:
                result = min(result, extra+left+visit(h+1, j, depth+1))
        return result

    answer = visit(0, size, 1)
    require(answer < impossible, "no feasible shape")
    return answer


def prices(n, m, buckets):
    row = Counter()
    if not n:
        charge = sum(f*count for (_, _, f), count in buckets.items())
        return Counter(clipped=charge, static=charge, static_three=charge, static_fixed=charge)
    dynamic, finger, clipped = prior.paths(n, m)
    freq = [0]*(2*m+1)
    for (y, _, _), mult in buckets.items():
        freq[y] += mult
    cost = sum(value*prior.gap(clipped, y) for y, value in enumerate(freq))
    row["clipped"] = cost
    if n == m:
        # Every deadline is exactly the price in the incumbent tree.
        row.update(static=cost, static_three=cost, static_fixed=cost)
        return row
    caps = model.caps(dynamic[-m:], finger, 2)
    rule = selective.select(n, m)
    row["static"] = optimum(freq, caps)
    row["static_three"] = optimum(freq, model.caps(caps, clipped, 2))
    row["static_fixed"] = optimum(freq, model.caps(caps, clipped, rule.slack))
    if rule.low > 1:
        row["left_payments"] = (rule.low-1)*(freq[0]+freq[1])
    if not rule.order:
        require(row["static_fixed"] == cost, "unnecessary exception")
    require(row["static"] <= row["static_three"] <= row["static_fixed"], "bad lower bounds")
    return row


def summary():
    prior_data = json.loads(prior.PACKET.read_bytes())
    raw = prior.calls.unpack()
    require(prior_data["calls"] == digest(raw), "changed data")
    data = json.loads(raw)
    reference = json.loads(prior.calls.threshold.PACKET.read_bytes())
    groups = {}
    for family in ("panels", "extras"):
        census = defaultdict(Counter)
        for name, lines in data[family].items():
            for line, sample in zip(reference[family][name], lines, strict=True):
                weight = 2 if line.startswith("Marks ") else 1
                words = iter(map(int, sample.split()))
                for n, m, y, d, f, mult in zip(*(words,)*6, strict=True):
                    census[n, m][y, d, f] += mult*weight
        aggregate = Counter()
        for (n, m), counts in census.items():
            aggregate.update(prices(n, m, counts))
        require(aggregate["clipped"] == prior_data["groups"][family]["clipped"], "total")
        groups[family] = aggregate
    return dict(inputs=prior_data["calls"], groups=groups)


if __name__ == "__main__":
    print(json.dumps(summary(), indent=2, sort_keys=True))

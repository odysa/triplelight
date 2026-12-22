"""Count ordered direct-response states without building the mixed-radix encoder."""

from collections import Counter
import json
from pathlib import Path
import sys

from .role_costs import require
from .role_cutless import Register, maximum
from .role_prices import digest


HORIZON = "634d04803b8c3ad4ecad7ebc5014b387054353abf6ecf6e7709cf23a7ef094dc"


def combine(a, b):
    """Compose two adjacent affine maps from right to left."""
    p, q = a
    x, y = b
    return p*x, p*y+q


class Weight:
    """Evaluate g[0]+w[0]*(g[1]+...+w[m-1]*1) and partial derivatives."""

    def __init__(self, m):
        self.n = 1 << (max(1, m)-1).bit_length()
        self.tree = [(1, 0)]*(2*self.n)
        for i in range(m):
            self.tree[i+self.n] = (1, 1 << (m-i-1))
        for i in reversed(range(1, self.n)):
            self.tree[i] = combine(self.tree[2*i], self.tree[2*i+1])

    def update(self, i, w):
        i += self.n
        self.tree[i] = w, self.tree[i][1]
        while i > 1:
            i //= 2
            self.tree[i] = combine(self.tree[2*i], self.tree[2*i+1])

    def coefficient(self, i):
        i += self.n
        prefix = 1
        suffix = (1, 0)
        while i > 1:
            if i % 2:
                prefix *= self.tree[i-1][0]
            else:
                suffix = combine(suffix, self.tree[i+1])
            i //= 2
        return prefix * sum(suffix)

    @property
    def value(self):
        return sum(self.tree[1])


def count(groups, instrumented=False):
    """A delayed threshold contributes its coefficient even when the final phase is merged."""
    weights = Weight(len(groups))
    starts = []
    delayed = 0
    values = set()
    last = None
    for i, (a, *z) in enumerate(groups):
        require((last is None or last < a) and 1 <= len(z) <= 2 and
                z[0] >= a and z == sorted(set(z)) and not values.intersection((a, *z)),
                "invalid owners")
        last = a
        values.update((a, *z))
        starts.append((a, i, False, a == z[-1]))
        starts.extend((x, i, True, x == z[-1]) for x in z if x > a)
    for _, i, alias, final in sorted(starts):
        if alias:
            delayed += weights.coefficient(i)
        if final and not instrumented:
            weights.update(i, 2)
        elif not alias:
            weights.update(i, 3)
    return weights.value + delayed


def summary(path):
    """The input contains only relative orders of selected IDs and class minima."""
    data = path.read_bytes()
    require(digest(data) == HORIZON, "different production order inventory")
    report = {}
    cache = {}
    for rows in json.loads(data)["panels"].values():
        for kind, _, _, _, _, owners in rows:
            key = tuple(tuple(g) for g in owners)
            if key not in cache:
                pair = []
                for flag in (False, True):
                    n = count(key, flag)
                    require(n == Register(key, flag).states <= maximum(len(key), flag),
                            "different fixed-order price")
                    pair.append((n-1).bit_length())
                cache[key] = pair
            truth, instrumented = cache[key]
            m = len(key)
            metadata = 24*m + (m+7)//8
            for category in (kind, f"{kind}/"+("over" if m > 128 else "within")):
                group = report.setdefault(category, Counter())
                group.update(axes=1, fit_32=int(instrumented <= 32), fit_64=int(instrumented <= 64),
                             fit_128=int(instrumented <= 128), extra_bits=int(instrumented > truth),
                             template_bytes_sum=metadata)
                for label, value in (("truth", truth), ("instrumented", instrumented),
                                     ("metadata", metadata)):
                    group["max_"+label] = max(group["max_"+label], value)
    return report


if __name__ == "__main__":
    print(json.dumps(summary(Path(sys.argv[1])), indent=2, sort_keys=True))

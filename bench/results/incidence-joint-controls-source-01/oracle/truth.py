"""Reference 1 enumerates concrete bindings. Reference 2 only sees occupied degree cells."""
from collections import Counter
from itertools import product
from common import SCORE, require


def enumerate_bindings(relation):
    edges = frozenset(relation)
    totals = Counter()
    classes = set()
    for x, y in edges:
        outgoing = [u for s, u in edges if s == x]
        incoming = [v for v, o in edges if o == y]
        multiplicity = 0
        for u, v in product(outgoing, incoming):
            totals["q11"] += 1
            multiplicity += 1
            totals["wedge"] += int(u != y and v != x)
        totals["q21"] += sum(1 for _ in product(outgoing, outgoing, incoming))
        totals["q12"] += sum(1 for _ in product(outgoing, incoming, incoming))
        totals["q22"] += sum(1 for _ in product(outgoing, outgoing, incoming, incoming))
        totals["q31"] += sum(1 for _ in product(outgoing, outgoing, outgoing, incoming))
        totals["maxprod"] = max(totals["maxprod"], multiplicity)
        left, right = len(outgoing), len(incoming)
        classes.add((left, right))
        totals["balanced"] += int(left == right)
        totals["upper"] += int(left < right)
        totals["hubs"] += int(left >= 16 and right >= 16)
        totals["bin62"] += int((left, right) == (6, 2))
    totals["n"], totals["nnz"] = len(edges), len(classes)
    return {k: totals[k] for k in SCORE + ["q31", "bin62"]}


def margins(relation):
    edges = set(relation)
    return Counter(s for s, _ in edges), Counter(o for _, o in edges)


def histogram(relation):
    edges = set(relation)
    out, inc = margins(edges)
    return Counter((out[x], inc[y]) for x, y in edges)


def reduce_cells(h):
    require(all(d > 0 and e > 0 and n > 0 for (d, e), n in h.items()), "nonpositive bin")
    def dot(weight):
        return sum(n * weight(d, e) for (d, e), n in h.items())
    result = dict(n=sum(h.values()), nnz=len(h),
                  wedge=dot(lambda d, e: (d-1)*(e-1)),
                  balanced=dot(lambda d, e: d == e), upper=dot(lambda d, e: d < e),
                  hubs=dot(lambda d, e: min(d, e) >= 16),
                  maxprod=max((d*e for d, e in h), default=0), bin62=h.get((6, 2), 0))
    for i, j in ((1, 1), (2, 1), (1, 2), (2, 2), (3, 1)):
        result[f"q{i}{j}"] = dot(lambda d, e: d**i * e**j)
    require(result["wedge"] == result["q11"] - dot(lambda d, e: d+e) + result["n"],
            "wedge identity")
    return result


def exclusions(edges, center):
    pairs = [(u, v) for x, y in edges
             for s, u in edges if s == x for v, o in edges if o == y]
    closed = sum(1 for x, y in edges
                 for s, u in edges if x == s and u != y
                 for v, o in edges if y == o and v != x and (v, u) in edges)
    mixed = sum(1 for x, y in center
                for s, u in edges if x == s for v, o in edges if o == y)
    return dict(self=sum(x == y for x, y in edges),
                chain=sum(y == u for x, y in edges for u, v in edges),
                anchor=sum(y == "a" for x, y in edges), closed=closed,
                distinct_ends=len(set(pairs)), mixed=mixed)

"""Execute each solver on tiny complete universes, signed scores and structured cases."""
from collections import Counter
from itertools import product
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from priced import batch, matrix
from reconstruct import Batch, Explicit, execute


def check(ok):
    if not ok:
        raise AssertionError("execution or cost mismatch")


def verify(m, n, edges, x, y, a, b, w, count):
    r = [0]*m
    c = [0]*n
    graph = {"R": [[] for _ in r], "C": [[] for _ in c]}
    for i, j in edges:
        graph["R"][i].append(j)
        graph["C"][j].append(i)
        r[i] += 1
        c[j] += 1
    d = len(a[0] if a else b[0]) if m+n else 1
    obj = Batch(a, b, d)
    explicit = [[obj.cell(i, j) for j in range(n)] for i in range(m)]

    def run(p, z):
        seen = {"R": set(), "C": set()}

        def read(side, key):
            check(key not in seen[side])
            seen[side].add(key)
            return iter(graph[side][key])

        output = execute(p, r, c, z, read)
        direct = tuple(sum(z.cell(i, j)[k] for i, j in edges) for k in range(z.d))
        check(output == direct)
        check(tuple(sorted(seen["R"])) == p.rows and tuple(sorted(seen["C"])) == p.cols)
        check(p.price == sum(x[i] for i in p.rows) + sum(y[j] for j in p.cols))
        count.update(part.mode for part in p.parts)
        count["outputs"] += 1
        return p.price

    prices = [run(batch(r, c, x, y, a, b, engine=e), obj) for e in ("cuts", "splits", "auto")]
    prices.append(run(matrix(r, c, x, y, explicit), Explicit(explicit, d)))
    check(len(set(prices)) == 1)
    run(matrix(r, c, x, y, w), Explicit(w, 2))
    count["relations"] += 1


def simple(m, n, count):
    for z in range(1 << (m*n)):
        edges = [(i, j) for i, j in product(range(m), range(n)) if (z >> (i*n+j)) & 1]
        x = [((i+3)*z+1) % 7 for i in range(m)]
        y = [(5*j+z) % 11 for j in range(n)]
        a = [((i+z) % 3, i % 2, i-1) for i in range(m)]
        b = [(3*j-3, (z+j+1) % 2, (j+z) % 3) for j in range(n)]
        w = [[(int(i != j), ((i+2)*(j+z)) % 5-3) for j in range(n)] for i in range(m)]
        verify(m, n, edges, x, y, a, b, w, count)


def corners(count):
    # A 3x3 full core and one tail on each side of its first endpoint.
    # The second filling moves that core cell to a matched low-low edge.
    for flip in (False, True):
        high = set(product(range(3), repeat=2)) | {(0, 3), (3, 0), (4, 4)}
        if flip:
            high ^= {(1, 1), (1, 4), (4, 1), (4, 4)}
        for edges in (high, set(product(range(5), repeat=2))-high):
            r = [sum(i == u for i, _ in edges) for u in range(5)]
            c = [sum(j == v for _, j in edges) for v in range(5)]
            a, b = [(u, 2*u) for u in r], [(v, -v) for v in c]
            w = [[(u*v, u+v) for v in c] for u in r]
            x = [20, 20, 20, 1, 1]
            verify(5, 5, edges, x, x, a, b, w, count)


def test():
    count = Counter()
    for m, n in [(0, 0), (0, 2), (3, 0), (1, 3), (2, 2), (2, 3), (3, 3), (3, 4)]:
        simple(m, n, count)
    corners(count)
    check(count["high"] and count["low"])
    print(sorted(count.items()))


if __name__ == "__main__":
    test()

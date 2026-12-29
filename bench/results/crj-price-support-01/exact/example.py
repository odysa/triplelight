"""Generate explicit degree-three positive matching instances and their certificates."""

import argparse
from fractions import Fraction as Q
import json


def role_counts(m):
    """Each list uses mathematical one-based indexing. Zero entries are unused."""
    if m < 2:
        raise ValueError("Use width at least two.")
    A, G = 20 * m**3 + 1, 8 * m**2 + 2 * m + 1
    P = G + 4 * m**2 + 4 * m
    f = [0, 0] + [G - 2 * i for i in range(2, m + 1)]
    g = [0, 0] + [f[i] + 4 * m for i in range(2, m + 1)]
    alpha = [0, 0] + [P - f[i] for i in range(2, m + 1)]
    alpha[1] = A - sum(alpha)
    beta = [0, P - 4 * m**2] + [P + 2 - g[i] for i in range(2, m)] + [2 * A]
    return (alpha, f), (beta, g)


def graph(m):
    """All edges are directed. Target i is paired with source m+1-i."""
    if m == 1:
        return {"arcs": [(1, 2)], "paths": [[1, 2]], "demands": [(1, 2)], "vertices": 2}
    left, right = role_counts(m)
    L = 4 * m + 4
    edges = []
    last = 0

    def fresh(n):
        nonlocal last
        last += n
        return range(last - n + 1, last + 1)

    paths = [list(fresh(2 * L + 2)) for _ in range(m)]
    for path in paths:
        edges.extend(zip(path, path[1:]))

    def branches(reverse, counts):
        private, shared = counts

        def add(u, v):
            edges.append((v, u) if reverse else (u, v))

        def heap(parent, count):
            nodes = fresh(count)
            for j, v in enumerate(nodes):
                add(parent if j == 0 else nodes[(j - 1) // 2], v)

        marker = dict(zip(range(2, m + 1), fresh(m - 1)))
        for i in range(2, m):
            add(marker[i], marker[i + 1])
        heap(marker[m], (shared[m] - 1) // 2)
        for i in range(1, m + 1):
            attachment = paths[m - i][-2] if reverse else paths[i - 1][1]
            q = private[i] - (shared[2] if i == 1 else 0)
            assert q >= 4 and q % 2 == 0
            (z,) = fresh(1)
            add(attachment, z)
            add(z, marker[max(i, 2)])
            heap(z, q // 2 - 1)

    branches(False, left)
    branches(True, right)
    return {
        "arcs": edges,
        "paths": paths,
        "demands": [(p[0], p[-1]) for p in paths],
        "vertices": last,
    }


def split_rows(m, meeting):
    """Build cap costs in split order, retaining the physical path overhead."""
    (alpha, f), (beta, g) = role_counts(m)
    extra = m * (16 * m + 18 - int(meeting))
    rows = []
    for j in range(1, m + 1):
        base = extra + sum(alpha[: j + 1]) + sum(beta[: m - j + 1])
        row = []
        for k in range(1, m + 1):
            base += (f[k] if k <= j else 0) + (g[k] if k <= m - j else 0)
            row.append(base)
        rows.append(row)
    return rows


def certificate(m, rows):
    """Return the common ratio, cap multipliers and split probabilities."""
    (_, f), _ = role_counts(m)
    G = f[2] + 4
    d = 2 * m * (G + m - 1)
    x = [Q(G + 2 * i - 2, d) for i in range(m)]
    h = [Q(1)] + [1 - x[i] for i in range(2, m)] + [Q(4 * m**2 + 1, f[m]), Q(0)]
    weights = [a - b for a, b in zip(h, h[1:])]
    D = sum(w * y for w, y in zip(weights, rows[-1], strict=True))
    v = D / (D - 4 * m**2 * h[-2])
    cdf = [Q(0)] + [(v - 1) * f[i] * x[i] / 2 for i in range(m - 1, 1, -1)]
    cdf.extend([1 - v * h[-2], Q(1)])
    return v, weights, [b - a for a, b in zip(cdf, cdf[1:])]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("width", type=int, help="number of roots per role")
    args = parser.parse_args()
    if args.width < 1:
        parser.error("Use a positive width.")
    print(json.dumps(graph(args.width), separators=(",", ":")))

"""Deterministic sharp and diagonal reachability products, weighted in occurrence order."""

import json
from pathlib import Path
import sys

from .role_costs import require
from .role_prices import digest
from .role_support_family import write
from .role_support_stress import distances


WIDTH = 128


def lag(k):
    """The fourth cell is a free diagonal in the reflexive query."""
    require(k >= 2, "width")
    x, t, s, d = k, 2*k-1, 4*k-1, 4*k
    rows = [(s, 0, a) for a in [*range(k, 2*k), d]]
    rows += [(d, 0, a) for a in [*range(k+1), t]]
    rows += [(b, 0, a) for b in range(2*k, 3*k-1) for a in (x, t)]
    rows += [(z, 0, d) for z in range(3*k-1, 4*k-1)]
    rows += [(a, 1, a) for a in range(d+1) if a not in (0, x, t)]
    # The common continuation stays live even under the global mask.
    rows += [(x, 2, s), (0, 3, s), (t, 3, s)]
    return sorted(rows), [[s, 2], [d, 3]], [[t, 5], [d, 7]]


def collision(k):
    """Exercise both choices of second endpoint and a four-test nonidentity cell."""
    require(k >= 2, "width")
    x, y, z = k-1, 2*k-1, 2*k+1
    targets = range(k, y+1)
    rows = [(s, 0, t) for s in range(k) for t in [x, *targets]]
    rows += [(y, 0, t) for t in targets]
    rows += [(s, 0, t) for s in (z-1, z) for t in (z-1, z)]
    left = [[0, 0], [x, 2], [y, 3], [z, 4], [z-1, 5], [x, 7]]
    left += [[s, 1+s % 3] for s in reversed(range(x))]
    right = [[y, 11], [x, 13], [z, 17], [y, 19], [z-1, 23]]
    right += [[t, 1+t % 5] for t in reversed(range(k, y))]
    return sorted(rows), left, right


def packet(rows, left, right):
    require(rows == sorted(set(rows)), "noncanonical triples")
    lengths = distances(rows, [x for x, _ in left], [y for y, _ in right])
    count = sum(d > 0 for line in lengths for d in line)
    mass = sum(u*v for i, (_, u) in enumerate(left) for j, (_, v) in enumerate(right)
               if lengths[i][j])
    return dict(schema="ordered-positive-product-v1", rows=len(rows), outer="left", predicate=0,
                predicate_edges=sum(p == 0 for _, p, _ in rows), left=left, right=right,
                distance=lengths, pairs=count, positive=mass)


def save(directory):
    directory.mkdir()
    names = {}
    for recipe in (lag, collision):
        rows, left, right = recipe(WIDTH)
        folder = directory / recipe.__name__
        folder.mkdir()
        data = packet(rows, left, right)
        write(rows, folder / "rows.bin")
        (folder / "packet.json").write_text(json.dumps(data, indent=2, sort_keys=True)+"\n")
        names[folder.name] = {p.name: digest(p.read_bytes()) for p in folder.iterdir()}
    return names


if __name__ == "__main__":
    print(json.dumps(save(Path(sys.argv[1])), indent=2, sort_keys=True))
